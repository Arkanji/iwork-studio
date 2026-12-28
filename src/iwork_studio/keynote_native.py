"""iWork Studio — the parts of a new deck's look that Keynote can't script.

Keynote's scripting has no text direction, no table direction and no chart colours. Those
live in the .key file, so `build_deck` sets them there, between app steps, on the deck it
is building (never on a file that existed before):

  prepare(path, kit)   Arabic paragraphs read right to left; the theme's chart colours and
                       label font follow the kit. Runs before any chart is added.
  rtl_tables(path)     tables written in Arabic start from the right.

Only the parts of the file that change are rewritten; every other part is copied byte for
byte, and the result is read back before it replaces the deck.
"""

from __future__ import annotations

import os
import re
import uuid
import warnings
import zipfile
from pathlib import Path

from keynote_parser.codec import IWAFile

from iwork_studio.keynote_io import CHART_INSTANCE_MESSAGE_TYPES, WriteVerificationError

__all__ = ["prepare", "rtl_tables", "reads_rtl"]

_RTL = 1                 # ParaDataAttributeTable "first": 0 left to right, 1 right to left
_LEFT, _NATURAL = 0, 4   # paragraph alignment: explicit left, or follow the text's direction
_STRONG = re.compile(r"[A-Za-z\u00C0-\u024F]|(?P<rtl>[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFC])")
_LINE_STROKES = ("tschchartserieslinestroke", "tschchartseriesmixedlinestroke", "tschchartseriesscatterstroke")


def reads_rtl(text: str) -> bool:
    """Does this text read right to left? Decided by most of its letters, so an Arabic line
    that opens with an English name still does; digits and signs don't count."""
    letters = [bool(m.group("rtl")) for m in _STRONG.finditer(text or "")]
    return sum(letters) * 2 > len(letters)


class _Deck:
    """The .key package: decode what we look at, rewrite only what we touch."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.files: dict[str, IWAFile] = {}
        self.objects: dict[int, tuple[str, object]] = {}
        self.touched: set[str] = set()
        with zipfile.ZipFile(self.path) as z, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for name in z.namelist():
                if name.endswith(".iwa"):
                    self.files[name] = f = IWAFile.from_buffer(z.read(name), name)
                    for chunk in f.chunks:
                        for a in chunk.archives:
                            if a.objects:
                                self.objects[a.header.identifier] = (name, a.objects[0])

    def of_type(self, *types: str):
        for ident, (name, o) in self.objects.items():
            if type(o).__name__ in types:
                yield ident, name, o

    def get(self, ref):
        return self.objects.get(ref.identifier, (None, None))

    def has_charts(self, name: str) -> bool:
        return any(mi.type in CHART_INSTANCE_MESSAGE_TYPES for c in self.files[name].chunks
                   for a in c.archives for mi in a.header.message_infos)

    def save(self) -> None:
        if not self.touched:
            return
        for name in self.touched:
            if self.has_charts(name):
                raise WriteVerificationError(f"{name} holds a chart; not rewriting it")
        new = {name: self.files[name].to_buffer() for name in self.touched}
        tmp = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            with zipfile.ZipFile(self.path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as dst:
                for info in src.infolist():
                    dst.writestr(info, new.get(info.filename, src.read(info)), compress_type=info.compress_type)
            with zipfile.ZipFile(self.path) as src, zipfile.ZipFile(tmp) as out, warnings.catch_warnings():
                warnings.simplefilter("ignore")
                if out.namelist() != src.namelist():
                    raise WriteVerificationError("the rewritten deck lost a part")
                for name in src.namelist():
                    if name not in new:
                        if out.read(name) != src.read(name):
                            raise WriteVerificationError(f"{name} changed but shouldn't have")
                    elif IWAFile.from_buffer(out.read(name), name).to_dict() != self.files[name].to_dict():
                        raise WriteVerificationError(f"{name} didn't read back as written")
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)


def _utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _set_paragraph_direction(storage) -> int:
    """Mark each Arabic paragraph right to left. Returns how many there are."""
    text = "".join(storage.text)
    old = [(e.character_index, e.first, e.second) for e in storage.table_para_bidi.entries]
    entries, count, at = [], 0, 0
    for para in re.split(r"(?<=[\r\n\u2029])", text):
        if not para and at:
            break
        second = next((s for i, _, s in reversed(old) if i <= at), 0)
        first = next((f for i, f, _ in reversed(old) if i <= at), 0)
        if reads_rtl(para):
            first, count = _RTL, count + 1
        if not entries or entries[-1][1:] != (first, second):
            entries.append((at, first, second))
        at += _utf16(para)
    if count and entries != old:
        del storage.table_para_bidi.entries[:]
        for i, f, s in entries:
            storage.table_para_bidi.entries.add(character_index=i, first=f, second=s)
    return count


def _follow_direction(deck: _Deck, storage) -> None:
    """Left-aligned styles become "natural": the same for English, from the right for Arabic."""
    for entry in storage.table_para_style.entries:
        name, style = deck.get(entry.object)
        for _ in range(20):
            if style is None or type(style).__name__ != "ParagraphStyleArchive":
                break
            if style.para_properties.HasField("alignment"):
                if style.para_properties.alignment == _LEFT:
                    style.para_properties.alignment = _NATURAL
                    deck.touched.add(name)
                break
            if not style.super.HasField("parent"):
                break
            name, style = deck.get(style.super.parent)


def _set_color(color, hexcolor: str) -> None:
    color.Clear()
    color.model = 1  # rgb
    color.r, color.g, color.b = (int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    color.a = 1.0
    color.rgbspace = 1  # sRGB


def chart_palette(kit: dict) -> list[str]:
    """Six series colours from the kit: its accent first, then its heading colour, then quieter mixes."""
    from iwork_studio.design import _mix

    c, bg = kit["colors"], kit["background"]
    return [c["accent"], c["title"], _mix(c["accent"], bg, 0.45), _mix(c["title"], bg, 0.45),
            _mix(c["accent"], c["title"], 0.5), _mix(c["body"], bg, 0.35)]


def _style_charts(deck: _Deck, kit: dict) -> int:
    palette, count = chart_palette(kit), 0
    for _, _, preset in list(deck.of_type("ChartStylePreset")):
        for ref, hexcolor in zip(preset.series_styles, palette):
            name, series = deck.get(ref)
            if series is None:
                continue
            for ext, props in series.ListFields():
                if ext.name != "current":
                    continue
                for field, value in list(props.ListFields()):
                    if field.name.endswith("fill") and field.message_type and "color" in field.message_type.fields_by_name:
                        value.Clear()
                        _set_color(value.color, hexcolor)
                    elif field.name in _LINE_STROKES and value.HasField("color"):
                        _set_color(value.color, hexcolor)
                deck.touched.add(name)
                count += 1
        for ref in preset.paragraph_styles:
            name, style = deck.get(ref)
            if style is not None and style.char_properties.HasField("font_name"):
                style.char_properties.font_name = kit["fonts"]["body"]
                deck.touched.add(name)
    return count


def prepare(path, kit: dict | None = None) -> dict:
    """Right-to-left paragraphs, and the kit's chart colours and label font, on a deck without charts yet."""
    deck = _Deck(path)
    paragraphs = 0
    for _, name, storage in deck.of_type("StorageArchive"):
        if re.search(r"(^|/)Slide(-\d+)*\.iwa$", name) and not deck.has_charts(name):
            n = _set_paragraph_direction(storage)
            if n:
                paragraphs += n
                deck.touched.add(name)
                _follow_direction(deck, storage)
    series = _style_charts(deck, kit) if kit else 0
    deck.save()
    return {"rtl_paragraphs": paragraphs, "chart_series_styles": series}


def _cell_strings(deck: _Deck, model) -> list[str]:
    _, strings = deck.get(model.base_data_store.stringTable)
    return [e.string for e in strings.entries if e.HasField("string")] if strings is not None else []


def rtl_tables(path) -> int:
    """Tables whose text is mostly Arabic start from the right. A style shared with a
    left-to-right table is left alone. Returns the number of tables."""
    deck = _Deck(path)
    by_style: dict[int, list[bool]] = {}
    for _, _, model in deck.of_type("TableModelArchive"):
        texts = [t for t in _cell_strings(deck, model) if _STRONG.search(t)]
        by_style.setdefault(model.table_style.identifier, []).append(
            bool(texts) and sum(map(reads_rtl, texts)) > len(texts) / 2)
    done = 0
    for ident, rtl in by_style.items():
        name, style = deck.objects.get(ident, (None, None))
        if style is None or not all(rtl) or deck.has_charts(name):
            continue
        props = style.table_properties
        props.writing_direction = props.DESCRIPTOR.fields_by_name["writing_direction"].enum_type.values_by_name[
            "kWritingDirectionRightToLeft"].number
        deck.touched.add(name)
        done += len(rtl)
    deck.save()
    return done
