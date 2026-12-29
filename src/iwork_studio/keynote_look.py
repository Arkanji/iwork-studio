"""iWork Studio — looks: the kits that bring their own artwork, layouts and type.

A look turns the layouts of a brand new deck into the kit's own: full-slide artwork as the
layout's background, and title and body boxes placed, set and coloured for it. Everything on
the slides themselves stays live: Keynote's own title and body boxes, text boxes, charts and
tables. The user can keep adding slides from the same layouts by hand.

  look(name)                    the look's data (looks/looks.json), or None
  slide_types(slides)           which of the nine slide types each outline entry is
  dress(path, name, rtl, …)     restyle the layouts of a deck, in the file (keynote_restyle: an existing one)
  fill_specs(…)                 what the app step writes on each slide

The nine types: cover, section, statement, number, bullets, chart, table, quote, closing.
Boxes are in points on a 1920 × 1080 slide, for the look's own direction. A deck that reads
the other way gets the mirror image: boxes, alignment and artwork.
"""

from __future__ import annotations

import json
import re
import struct
import subprocess
import tempfile
from functools import cache
from pathlib import Path

__all__ = ["TYPES", "SIZE", "LAYOUTS", "look", "slide_types", "reads_right_to_left", "dress", "fill_specs", "place", "LookError"]

TYPES = ("cover", "section", "statement", "number", "bullets", "chart", "table", "quote", "closing")
SIZE = (1920, 1080)
# The theme layout each type takes over. Chart and table slides share one.
LAYOUTS = {"cover": "Title", "section": "Section", "statement": "Statement", "number": "Big Fact",
           "bullets": "Title & Bullets", "chart": "Title Only", "table": "Title Only", "quote": "Quote",
           "closing": "Agenda"}
_BY_LAYOUT = {"Title": "cover", "Section": "section", "Statement": "statement", "Title & Bullets": "bullets",
              "Quote": "quote", "Closing": "closing"}
_NEW_NAMES = {"Agenda": "Closing"}
_BODY_ROLE = {"number": "number"}   # what the body box holds, where it isn't the body
_EXTRAS = ("kicker", "number", "note", "marker")
_CARRIED = ("kicker", "marker")     # set once on the first slide, repeated where the look shows them
_GRID = ("v_strokes_visible", "h_strokes_visible", "table_border_visible", "table_header_border_visible",
         "hr_separator_visible", "hc_separator_visible", "table_hr_divider_visible", "table_hc_divider_visible")
_DIR = Path(__file__).parent / "looks"
_ALIGN = {"right": 1, "center": 2, "natural": 4}
_ANCHOR = {"top": "kFrameAlignTop", "middle": "kFrameAlignMiddle", "bottom": "kFrameAlignBottom"}


class LookError(ValueError):
    """The outline or the theme doesn't fit the look."""


@cache
def _looks() -> dict:
    return json.loads((_DIR / "looks.json").read_text(encoding="utf-8"))


def look(name: str) -> dict | None:
    return _looks().get(name)


# ── what goes where ───────────────────────────────────────────────────────────


def slide_types(slides: list[dict]) -> list[str]:
    """`type` when given, else judged from the content."""
    out = []
    for i, s in enumerate(slides):
        kind = s.get("type") or _BY_LAYOUT.get(s.get("layout"))
        if kind is None and s.get("layout"):
            raise LookError(f"slide {i + 1}: with this kit, choose a type instead of a layout: {', '.join(TYPES)}")
        if kind is not None:
            if kind not in TYPES:
                raise LookError(f"slide {i + 1}: unknown type {kind!r}; choose one of: {', '.join(TYPES)}")
        elif s.get("chart") or s.get("table"):
            kind = "chart" if s.get("chart") else "table"
        elif i == 0:
            kind = "cover"
        elif s.get("number"):
            kind = "number"
        elif isinstance(s.get("body"), (list, tuple)) and s["body"]:
            kind = "bullets"
        elif i == len(slides) - 1:
            kind = "closing"
        elif not s.get("body"):
            kind = "section" if len(str(s.get("title") or "").split()) <= 5 else "statement"
        else:
            kind = "bullets"
        for need in ("chart", "table"):
            if (kind == need) != bool(s.get(need)):
                raise LookError(f"slide {i + 1}: a {need} goes on a slide of type {need!r}, and that type needs one")
        out.append(kind)
    return out


def place(kind: str, role: str, data: dict, rtl: bool) -> tuple[float, float, float, float]:
    x, y, w, h = data["slides"][kind][role]["box"]
    return (SIZE[0] - x - w if rtl != (data["direction"] == "rtl") else x), y, w, h


def reads_right_to_left(slides: list[dict]) -> bool:
    """The deck's direction: that of most letters in its titles (or bodies, if it has none)."""
    titles = " ".join(str(s.get("title") or "") for s in slides)
    return _is_arabic(titles if titles.strip() else " ".join(str(s.get("body") or "") for s in slides))


def _is_arabic(text) -> bool:
    from iwork_studio.keynote_native import reads_rtl

    return reads_rtl(str(text))


def _type(data: dict, box: dict, arabic: bool, installed: set[str] | None) -> tuple[str, float]:
    """The font (the first one this Mac has) and size for a box."""
    fonts = data["fonts"][box["font"]]["arabic" if arabic else "latin"]
    font = next((f for f in fonts if installed is None or f in installed), fonts[-1])
    scale = data["arabic_scale"]["display" if box["font"] in ("display", "quote") else "text"] if arabic else 1
    return font, round(box["size"] * scale)


def type_scale(size: float, fx: float, fy: float) -> float:
    """How much smaller type gets on a slide that isn't 1920 × 1080. On a narrower shape (4:3)
    the largest type follows the width, so its words still fit; small type follows the height,
    so it stays readable; what lies between, moves between."""
    if fy <= fx:
        return fy
    small = min(1.0, max(0.0, (160 - size) / 80))
    return fx ** (1 - small) * fy ** small


def fill_specs(slides: list[dict], kinds: list[str], data: dict, rtl: bool, installed: set[str] | None = None) -> list[dict]:
    """Per slide: its layout, the title and body text, and the small text boxes around them."""
    specs = []
    for i, (s, kind) in enumerate(zip(slides, kinds), start=1):
        boxes = data["slides"][kind]
        words = {**{k: slides[0].get(k) for k in _CARRIED if kind not in ("section", "number")},
                 **{k: s[k] for k in _EXTRAS if s.get(k) is not None}}
        body = s.get("body")
        body = "\n".join(map(str, body)) if isinstance(body, (list, tuple)) else body
        if kind == "number":
            words.setdefault("note", body)
            body = words.get("number")
            if body is None:
                raise LookError(f"slide {i}: a number slide needs number, for example \"87%\"")
        elif body and "body" not in boxes:
            raise LookError(f"slide {i}: a {kind} slide has no body text; use note, or another type")
        texts = {"title": s.get("title"), "body": None if body is None else str(body)}
        fonts = {}
        for role, text in texts.items():  # the layouts are set in the deck's language: fix the odd one out
            box = boxes.get(_BODY_ROLE.get(kind, role) if role == "body" else role)
            set_in = rtl and box is not boxes.get("number")  # figures are set in the Latin face
            if text and box and box["font"] != "numeral" and re.search(r"[^\W\d_]", text) and _is_arabic(text) != set_in:
                font, size = _type(data, box, not set_in, installed)
                fonts[role] = {"font": font, "size": size}
        extras = []
        for role in _EXTRAS:
            text, box = words.get(role), boxes.get(role)
            if text in (None, "") or not box or (role == "number" and kind == "number"):
                continue
            text = str(text)
            font, size = _type(data, box, _is_arabic(text), installed)
            x, y, w, h = place(kind, role, data, rtl)
            align = box.get("align", "start")
            if rtl and align != "center":
                align = "end" if align == "start" else "start"
            extras.append({"role": role, "text": text.upper() if box.get("caps") else text, "font": font, "size": size,
                           "color": box["color"], "x": x, "y": y, "w": w, "h": h, "align": align, "rtl": _is_arabic(text),
                           "wrap": role == "note" and len(text) * size * 0.55 > w})
        left_out = [r for r in _EXTRAS if s.get(r) not in (None, "") and r not in boxes]
        specs.append({"n": i, "layout": _NEW_NAMES.get(LAYOUTS[kind], LAYOUTS[kind]), "title": texts["title"],
                      "body": texts["body"], "notes": s.get("notes"), "fonts": fonts, "extras": extras, "left_out": left_out})
    return specs


# ── the app step ──────────────────────────────────────────────────────────────

# Slides are made in AppleScript (JXA can't reach layouts). The first slide was made before
# the layouts were restyled, so it goes and every slide is new. argv: path, then the layouts.
SLIDES_AS = """        repeat with i from 2 to count of argv
          make new slide at end of slides with properties {base slide:master slide (item i of argv)}
        end repeat
        delete slide 1"""
# Then the text around the title and body boxes, which keynote_deck fills.
EXTRAS_JS = """    for (const sp of params.specs) {
      const s = doc.slides[sp.n - 1];
      for (const role of ["title", "body"]) {
        const f = sp.fonts[role];
        if (!f) continue;
        const ot = (role === "title" ? s.defaultTitleItem : s.defaultBodyItem).objectText;
        ot.font = f.font; ot.size = f.size;
      }
      // Keynote reorders a slide's text boxes as they fill, so a new box is found by its text, never by its place.
      const find = (text) => {
        const all = s.textItems, n = all.length;
        for (let i = n - 1; i >= 0; i--) if (all[i].objectText().toString() === text) return all[i];
        throw new Error("a text box is missing on slide " + sp.n);
      };
      sp.extras.forEach((e, k) => {
        const mark = "\u241F" + sp.n + "." + k;
        s.textItems.push(app.TextItem({objectText: mark}));
        let ot = find(mark).objectText;
        ot.font = e.font; ot.size = e.size; ot.color = e.rgb;
        find(mark).position = {x: e.x, y: 0};
        const near = () => {
          const all = s.textItems, n = all.length;
          for (let i = 0; i < n; i++) {
            const p = all[i].position();
            if (all[i].objectText().toString() === e.text && Math.abs(p.y) < 60 && Math.abs(p.x - e.x) < e.w + 60 &&
                Math.abs(all[i].objectText.size() - e.size) < 1) return all[i];
          }
          throw new Error("a text box is missing on slide " + sp.n);
        };
        find(mark).objectText = e.text;
        if (e.wrap || near().width() > e.w) near().width = e.w;
        const it = near(), own = it.width(), free = e.w - own;
        // A box as wide as its text hangs from its right edge once its text runs right to left (keynote_native).
        const hang = e.rtl && free > 0.5 ? own : 0;
        it.position = {x: e.x + (e.align === "start" ? 0 : e.align === "center" ? free / 2 : free) + hang, y: e.y};
      });
    }
"""


def installed_fonts() -> set[str]:
    """PostScript names of the fonts this Mac has ready. Opens no app."""
    script = ("ObjC.import('AppKit'); "
              "JSON.stringify(ObjC.deepUnwrap($.NSFontManager.sharedFontManager.availableFonts))")
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise LookError(f"couldn't list this Mac's fonts: {r.stderr.strip()[:200]}")
    return set(json.loads(r.stdout))


# ── the file step ─────────────────────────────────────────────────────────────


def _picture_size(data: bytes) -> tuple[int, int]:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    at = 2
    while at < len(data):  # JPEG: walk the segments to the frame header
        marker, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[at + 5:at + 9])
            return w, h
        at += 2 + length
    raise LookError("unreadable picture")


def _plate(name: str, mirrored: bool) -> bytes:
    source = _DIR / name
    if not mirrored:
        return source.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / name
        r = subprocess.run(["sips", "--flip", "horizontal", str(source), "--out", str(out)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not out.exists():
            raise LookError(f"couldn't mirror {name}: {r.stderr.strip()[:200]}")
        return out.read_bytes()


def _set_box(shape, x: float, y: float, w: float, h: float) -> None:
    drawable = shape.super.super
    g = drawable.geometry
    path = shape.super.pathsource.bezier_path_source
    old = path.naturalSize.width or g.size.width, path.naturalSize.height or g.size.height
    g.position.x, g.position.y, g.size.width, g.size.height = x, y, w, h
    path.naturalSize.width, path.naturalSize.height = w, h
    for element in path.path.elements:
        for p in element.points:
            p.x, p.y = p.x * w / old[0], p.y * h / old[1]


def _set_type(style, *, font: str, color: str, size: float | None = None, align: int | None = None,
              line: float | None = None, after: float | None = None, caps: bool = False) -> None:
    from iwork_studio.keynote_native import _set_color

    c, p = style.char_properties, style.para_properties
    c.bold = c.italic = False  # the font's own cut carries the weight
    c.font_name = font
    _set_color(c.font_color, color)
    if c.HasField("tsd_fill"):
        _set_color(c.tsd_fill.color, color)
    if size is not None:
        c.font_size = size
    c.capitalization = 1 if caps else 0
    if align is not None:
        p.alignment = align
    if line is not None:
        p.line_spacing.amount = line
    if after is not None:
        p.space_before, p.space_after = 0.0, after


def _own_paragraph_style(deck, slide_name: str, shape, slide=None) -> tuple[int, int, object]:
    """The box's paragraph style, copied so that only this box changes: (old id, new id, the copy)."""
    storage_id = shape.owned_storage.identifier
    storage = deck.objects[storage_id][1]
    old = storage.table_para_style.entries[0].object.identifier
    new = deck.twin(old)
    if new is None:
        raise LookError("the theme isn't laid out as expected")
    for e in storage.table_para_style.entries:
        if e.object.identifier == old:
            e.object.identifier = new
    deck.repoint(slide_name, storage_id, {old: new})
    if slide is not None:
        for ref in slide.bodyParagraphStyles:
            ref.identifier = new
    return old, new, deck.objects[new][1]


def fits(names) -> bool:
    """Does a deck have every layout the slide types take over (or took over earlier)?"""
    return all(t in names or _NEW_NAMES.get(t) in names for t in LAYOUTS.values())


def layout_ids(path) -> dict[str, int]:
    """Each layout's identifier in the file, by name. A name used twice is left out."""
    from iwork_studio import keynote_native as kn

    found = [(s.name, i) for i, _, s in kn._Deck(path).of_type("SlideArchive") if s.name]
    names = [n for n, _ in found]
    return {n: i for n, i in found if names.count(n) == 1}


def dress(path, name: str, rtl: bool, installed: set[str] | None = None, *, size: tuple[float, float] = SIZE) -> dict:
    """Restyle the layouts of a deck. Nothing but the layouts, their styles and the look of
    tables added later changes. The slides are made `size`; on any other size than 1920 × 1080
    the design is fitted to it, artwork and boxes alike."""
    from iwork_studio import keynote_native as kn

    data = look(name)
    mirrored = rtl != (data["direction"] == "rtl")
    deck = kn._Deck(path)
    for _, file, show in deck.of_type("ShowArchive"):
        if (show.size.width, show.size.height) != tuple(size):
            show.size.width, show.size.height = size
            deck.touched.add(file)
    fx, fy = size[0] / SIZE[0], size[1] / SIZE[1]
    technique = "ScaleToFill" if abs(fx / fy - 1) < 0.01 else "Stretch"  # boxes and artwork stay in step
    layouts = {s.name: (i, n, s) for i, n, s in deck.of_type("SlideArchive") if s.name}
    for ours, new in _NEW_NAMES.items():  # dressed before, in another kit
        if ours not in layouts and new in layouts:
            layouts[ours] = layouts.pop(new)
    missing = {t for t in LAYOUTS.values() if t not in layouts}
    if missing:
        raise LookError(f"this theme has no layout named {sorted(missing)}")
    plates: dict[str, str] = {}
    pictures: dict[str, int] = {}

    def background(slide, plate: str) -> None:
        style_id = slide.style.identifier
        file, style = deck.objects[style_id]
        if plate not in pictures:
            blob = _plate(plate, mirrored)
            pictures[plate] = deck.add_picture(plate, blob, _picture_size(blob))
        ident = pictures[plate]
        deck.use_picture(ident, style_id)
        fill = style.slide_properties.fill
        fill.Clear()
        fill.image.imagedata.identifier = ident
        fill.image.technique = fill.image.DESCRIPTOR.fields_by_name["technique"].enum_type.values_by_name[technique].number
        fill.image.fillsize.width, fill.image.fillsize.height = size
        fill.image.interpretsUntaggedImageDataAsGeneric = False
        plates[slide.name] = plate
        deck.touched.add(file)

    done = set()
    for kind in TYPES:
        layout = LAYOUTS[kind]
        if layout in done:
            continue
        done.add(layout)
        slide_id, file, slide = layouts[layout]
        boxes = data["slides"][kind]
        background(slide, boxes["plate"])
        shown = []
        for role in ("title", "body"):
            ref = slide.titlePlaceholder if role == "title" else slide.bodyPlaceholder
            box = boxes.get(_BODY_ROLE.get(kind, role) if role == "body" else role)
            if box is None:
                continue
            shown.append(ref.identifier)
            shape = deck.objects[ref.identifier][1].super
            x, y, w, h = place(kind, _BODY_ROLE.get(kind, role) if role == "body" else role, data, rtl)
            _set_box(shape, x * fx, y * fy, w * fx, h * fy)
            old = shape.super.style.identifier
            own = deck.twin(old)
            if own is None:
                raise LookError("the theme isn't laid out as expected")
            shape.super.style.identifier = own
            frame = deck.objects[own][1].shape_properties
            frame.shrink_to_fit = True
            frame.vertical_alignment = frame.DESCRIPTOR.fields_by_name["vertical_alignment"].enum_type.values_by_name[
                _ANCHOR[box.get("anchor", "top")]].number
            deck.repoint(file, ref.identifier, {old: own})
            before, after, para = _own_paragraph_style(deck, file, shape, slide if role == "body" else None)
            if role == "body":
                deck.repoint(file, slide_id, {before: after})
            figure = kind == "number" and role == "body"  # digits: many Arabic display faces have none
            arabic = rtl and box["font"] != "numeral" and not figure
            font, points = _type(data, box, arabic, installed)
            points = round(points * type_scale(points, fx, fy), 1)
            display = box["font"] in ("display", "quote", "numeral")
            _set_type(para, font=font, color=box["color"], size=points, caps=box.get("caps", False) and not arabic,
                      align=_ALIGN["center"] if box.get("align") == "center" else _ALIGN["right" if rtl else "natural"],
                      line=0.85 if display else 1.0, after=round(points * 0.6) if kind == "bullets" and role == "body" else 0.0)
            if kind != "bullets":
                p = para.para_properties
                p.first_line_indent = p.left_indent = 0.0  # the theme hangs its quotes
            if role == "body":
                _bullets(deck, file, slide_id, slide, shape, para, data["bullet"] if kind == "bullets" else None)
        _only(deck, file, slide_id, slide, shown)
        slide.name = _NEW_NAMES.get(layout, layout)
        deck.touched.add(file)
    # The layouts no slide type uses still belong to the kit: its content artwork, type and colour.
    content = data["slides"]["bullets"]
    for layout, (_, file, slide) in layouts.items():
        if layout in done:
            continue
        background(slide, content["plate"])
        for role, ref in (("title", slide.titlePlaceholder), ("body", slide.bodyPlaceholder)):
            if ref.identifier not in deck.objects:
                continue
            storage = deck.objects[deck.objects[ref.identifier][1].super.owned_storage.identifier][1]
            style_file, style = deck.get(storage.table_para_style.entries[0].object)
            _set_type(style, font=_type(data, content[role], rtl, installed)[0], color=content[role]["color"])
            deck.touched.add(style_file)
    for _, file, style in deck.of_type("TableStyleArchive", "CellStyleArchive"):  # tables: bands, no grid
        if type(style).__name__ == "TableStyleArchive":
            for line in _GRID:
                setattr(style.table_properties, line, False)
        else:
            pad = style.cell_properties.padding
            pad.left = pad.right = 20
            pad.top = pad.bottom = 6
        deck.touched.add(file)
    for _, file, style in deck.of_type("ParagraphStyleArchive"):  # the theme centres every cell
        if style.super.name.startswith("Table Style"):
            style.para_properties.alignment = _ALIGN["natural"]
            deck.touched.add(file)
    for _, file, node in deck.of_type("SlideNodeArchive"):
        node.thumbnailsAreDirty = True
        deck.touched.add(file)
    deck.save()
    return {"layouts": plates, "mirrored": mirrored}


def _bullets(deck, file: str, slide_id: int, slide, shape, para, mark: str | None) -> None:
    """The kit's own bullet, or none."""
    lists = {o.super.name: i for i, _, o in deck.of_type("ListStyleArchive")}
    new = lists.get("Bullet" if mark else "None")
    if new is None:
        return
    if mark:
        new = deck.twin(new) or new
        style_file, style = deck.objects[new]
        for i in range(len(style.strings)):
            style.strings[i] = mark
        deck.touched.add(style_file)
    storage_id = shape.owned_storage.identifier
    swap = {}
    for ref in [e.object for e in deck.objects[storage_id][1].table_list_style.entries] + list(slide.bodyListStyles):
        swap[ref.identifier] = new
        ref.identifier = new
    for ident in (storage_id, slide_id):
        deck.repoint(file, ident, swap)


def _only(deck, file: str, slide_id: int, slide, shown: list[int]) -> None:
    """Show the title and body boxes this layout uses, and drop the theme's extra text box."""
    old = [r.identifier for r in slide.owned_drawables]
    for refs in (slide.owned_drawables, slide.drawables_z_order):
        del refs[:]
        for ident in shown:
            refs.add(identifier=ident)
    dropped = set(old) - set(shown) - {slide.titlePlaceholder.identifier, slide.bodyPlaceholder.identifier}
    for entries, info in ((slide.sage_tag_to_info_map, lambda e: e.info),
                          (slide.instructional_text_map.instructional_text_for_infos, lambda e: e.info)):
        keep = [e for e in entries if info(e).identifier not in dropped]
        kept = [type(e).FromString(e.SerializeToString()) for e in keep]
        del entries[:]
        entries.extend(kept)
    deck.repoint(file, slide_id, {i: None for i in dropped})
