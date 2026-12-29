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

import copy
import hashlib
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
        self.added: dict[str, bytes] = {}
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
                for name, data in self.added.items():
                    dst.writestr(name, data)
            with zipfile.ZipFile(self.path) as src, zipfile.ZipFile(tmp) as out, warnings.catch_warnings():
                warnings.simplefilter("ignore")
                if out.namelist() != [*src.namelist(), *self.added]:
                    raise WriteVerificationError("the rewritten deck lost a part")
                for name, data in self.added.items():
                    if out.read(name) != data:
                        raise WriteVerificationError(f"{name} didn't read back as written")
                for name in src.namelist():
                    if name not in new:
                        if out.read(name) != src.read(name):
                            raise WriteVerificationError(f"{name} changed but shouldn't have")
                    elif IWAFile.from_buffer(out.read(name), name).to_dict() != self.files[name].to_dict():
                        raise WriteVerificationError(f"{name} didn't read back as written")
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)


    def _package(self):
        return next(((n, o) for _, n, o in self.of_type("PackageMetadata")), (None, None))

    def _next_id(self) -> int:
        name, meta = self._package()
        meta.last_object_identifier += 1
        self.touched.add(name)
        return meta.last_object_identifier

    def twin(self, ident: int) -> int | None:
        """A copy of the style `ident`, registered everywhere the original is. Returns its
        identifier, or None when the file isn't laid out as expected."""
        name, style = self.objects[ident]
        sheet_name, sheet = self.get(_base(style).stylesheet)
        _, meta = self._package()
        chunk = next((c for c in self.files[name].chunks for a in c.archives if a.header.identifier == ident), None)
        if sheet is None or meta is None or chunk is None or any(map(self.has_charts, (name, sheet_name))):
            return None
        new = self._next_id()
        segment = copy.deepcopy(next(a for a in chunk.archives if a.header.identifier == ident))
        segment.header.identifier = new
        base = _base(segment.objects[0])
        base.ClearField("style_identifier")  # the theme's own name for the original
        chunk.archives.append(segment)
        self.objects[new] = (name, segment.objects[0])
        sheet.styles.add(identifier=new)
        if base.HasField("parent"):
            for entry in sheet.parent_to_children_style_map:
                if entry.parent.identifier == base.parent.identifier:
                    entry.children.add(identifier=new)
        for component in meta.components:  # the package's own index of who uses what
            for ref in [r for r in component.external_references if r.object_identifier == ident]:
                component.external_references.add().CopyFrom(ref)
                component.external_references[-1].object_identifier = new
            if any(e.identifier == ident for e in component.object_uuid_map_entries):
                entry, value = component.object_uuid_map_entries.add(identifier=new), uuid.uuid4().int
                entry.uuid.lower, entry.uuid.upper = value & (2**64 - 1), value >> 64
        self.touched.update((name, sheet_name))
        return new

    def _infos(self, name: str, ident: int):
        return (info for c in self.files[name].chunks for a in c.archives if a.header.identifier == ident
                for info in a.header.message_infos)

    def repoint(self, name: str, ident: int, swap: dict[int, int | None]) -> None:
        """Keep the object's own list of references in step after swapping some (None: dropped)."""
        for info in self._infos(name, ident):
            refs = [swap.get(r, r) for r in info.object_references]
            del info.object_references[:]
            info.object_references.extend(r for r in refs if r is not None)
        self.touched.add(name)

    def use_style(self, name: str, ident: int) -> None:
        """Note in the package's index that the part `name` uses the style `ident` of another part."""
        _, meta = self._package()
        by_file = {f"Index/{c.locator or c.preferred_locator}.iwa": c for c in meta.components} if meta is not None else {}
        user, owner = by_file.get(name), by_file.get(self.objects[ident][0])
        if user is None or owner is None:
            raise WriteVerificationError(f"{name} isn't listed in the deck as expected")
        if user is owner or any(r.object_identifier == ident for r in user.external_references):
            return
        user.external_references.add(component_identifier=owner.identifier, object_identifier=ident)
        self.touched.add(self._package()[0])

    def add_picture(self, filename: str, data: bytes, size: tuple[float, float]) -> int:
        """Store a picture in the package. Returns its identifier; `use_picture` ties it to an object."""
        _, meta = self._package()
        ident = self._next_id()
        stem, dot, ext = filename.rpartition(".")
        stored = f"{stem}-{ident}{dot}{ext}"
        known = next((d.attributes.ListFields() for d in meta.datas if d.attributes.ListFields()), [])
        info = meta.datas.add(identifier=ident, digest=hashlib.sha1(data).digest(), preferred_file_name=filename,
                              file_name=stored, materialized_length=len(data))
        for field, _ in known:  # what the theme's own pictures carry
            attributes = info.attributes.Extensions[field]
            attributes.pixel_size.width, attributes.pixel_size.height = size
            attributes.should_be_interpreted_as_generic_if_untagged = False
        self.added[f"Data/{stored}"] = data
        return ident

    def use_picture(self, ident: int, owner: int) -> None:
        name, _ = self.objects[owner]
        _, meta = self._package()
        for component in meta.components:
            if any(e.identifier == owner for e in component.object_uuid_map_entries):
                used = next((u for u in component.data_references if u.data_identifier == ident), None)
                if used is None:
                    used = component.data_references.add(data_identifier=ident)
                used.object_reference_list.add(object_identifier=owner, count=1)
        for message in self._infos(name, owner):
            message.data_references.append(ident)
        self.touched.add(name)


def _base(style):
    """The part every style shares (its name, parent and stylesheet), however deep it sits."""
    while "stylesheet" not in style.DESCRIPTOR.fields_by_name:
        style = style.super
    return style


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
    """Six series colours from the kit: its signature colour first, then its heading or accent
    colour, then quieter mixes."""
    from iwork_studio.design import _mix

    c, bg = kit["colors"], kit["background"]
    if kit.get("series"):  # a kit with its own look names its first three
        a, b, d = kit["series"]
        return [a, b, d, _mix(a, bg, 0.45), _mix(b, bg, 0.45), _mix(a, b, 0.5)]
    first = c["accent"]
    second = c["title"] if c["title"].upper() != first.upper() else c["body"]
    return [first, second, _mix(first, bg, 0.45), _mix(second, bg, 0.45), _mix(first, second, 0.5), _mix(c["body"], bg, 0.35)]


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
                if kit.get("series"):  # labels sit on the kit's own artwork, not on the theme's white
                    _set_color(style.char_properties.font_color, kit["colors"]["body"])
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


def _table_width(deck: _Deck, model) -> float:
    _, bucket = deck.get(model.base_data_store.columnHeaders)
    sizes = {h.index: h.size for h in bucket.headers} if bucket is not None else {}
    return sum(sizes.get(i) or model.default_column_width for i in range(model.number_of_columns))


def _own_style(deck: _Deck, ident: int, models: list) -> int | None:
    """Give `models` their own copy of the table style `ident`, which other tables keep using.
    Returns the copy's identifier, or None when the file isn't laid out as expected."""
    if any(deck.has_charts(m[0]) for m in models):
        return None
    new = deck.twin(ident)
    if new is None:
        return None
    for model_name, model_id, model in models:
        model.table_style.identifier = new
        deck.repoint(model_name, model_id, {ident: new})
    return new


def rtl_tables(path) -> int:
    """Tables whose text is mostly Arabic start from the right. When a left-to-right table
    shares the style, the Arabic ones get their own copy of it. Returns the number of tables."""
    deck = _Deck(path)
    placed = {info.tableModel.identifier: (name, info) for _, name, info in deck.of_type("TableInfoArchive")}
    arabic: dict[int, list] = {}
    shared: set[int] = set()
    for model_id, name, model in list(deck.of_type("TableModelArchive")):
        texts = [t for t in _cell_strings(deck, model) if _STRONG.search(t)]
        ident = model.table_style.identifier
        if sum(map(reads_rtl, texts)) * 2 > len(texts):
            arabic.setdefault(ident, []).append((name, model_id, model))
        else:
            shared.add(ident)
    done = 0
    for ident, models in arabic.items():
        if ident not in deck.objects or deck.has_charts(deck.objects[ident][0]):
            continue
        if ident in shared:
            ident = _own_style(deck, ident, models)
            if ident is None:
                continue
        name, style = deck.objects[ident]
        props = style.table_properties
        rtl = props.DESCRIPTOR.fields_by_name["writing_direction"].enum_type.values_by_name[
            "kWritingDirectionRightToLeft"].number
        if props.writing_direction == rtl:
            continue
        props.writing_direction = rtl
        deck.touched.add(name)
        for _, model_id, model in models:  # Keynote draws these leftwards from x: move x to the right edge
            if model_id in placed:
                info_name, info = placed[model_id]
                info.super.geometry.position.x += _table_width(deck, model)
                deck.touched.add(info_name)
        done += len(models)
    deck.save()
    return done
