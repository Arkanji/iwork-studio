"""iWork Studio — put a kit's own look on a deck that already exists.

The kits with a look (keynote_look) are more than fonts and colours: full-slide artwork and
nine designed layouts. A new deck is built from those. This gives an existing deck the same
layouts and moves each slide onto the one that fits what is on it:

  restyle(path, kit)      the whole deck, one backup, all or nothing
  read_shape(path)        what is on each slide, from the file (no app)
  plan_slides(…)          which layout each slide gets, and where its text goes

A slide made of a title, text, one chart or one table moves into the kit's layout. A slide
the user arranged by hand (pictures, shapes, several objects) keeps its arrangement and gets
the kit's background, type and colours; the result names those slides, to be looked at.

Safety: everything runs on a scratch copy beside the deck. Every word, note, chart, table and
picture is checked against the original before the deck is backed up and replaced.
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections import Counter
from pathlib import Path

from iwork_studio import keynote_look as kl

__all__ = ["restyle", "read_shape", "plan_slides"]

_DATA = {"ChartDrawableArchive": "chart", "TableInfoArchive": "table"}
_LONG_LINE = 90       # a loose text box longer than this isn't a label
_COVER_CHARS = 160    # a first slide with more text than this isn't a cover
# Where loose text goes, best place first. The title and body places only when they are empty.
_LOOSE_PLACES = ("title", "body", "note", "marker", "kicker")
# In Apple's own layouts these carry their words in the body box; the kits set them as the title.
_SPOKEN = {"Statement": "statement", "Quote": "quote"}
_LABELS = (70, 50)    # room for a chart's axis labels, left and below (keynote_deck leaves the same)
_BULLETED = (1, 2)    # list styles marked with a picture or a character: the kit's own mark takes over
_TITLE_LAYOUTS = ("Title", "Title - Center", "Title & Subtitle")


def _norm(text) -> str:
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\ufffc", "")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


# ── what is on each slide ─────────────────────────────────────────────────────


def read_shape(path) -> dict:
    """{"size", "slides": [{layout, template, title, body, loose, loose_y, data, data_boxes, other, notes, boxes}]}
    in presentation order. `loose` = text boxes besides title and body, `other` = everything
    that is neither text nor a chart or table, by type. A table's height isn't in the file: None."""
    from iwork_studio import keynote_native as kn

    deck = kn._Deck(path)
    show = next(o for _, _, o in deck.of_type("ShowArchive"))

    def text_of(shape) -> str:
        storage = deck.get(shape.owned_storage)[1] if shape.HasField("owned_storage") else None
        return _norm("".join(storage.text)) if storage is not None else ""

    slides = []
    for ref in show.slideTree.slides:
        node = deck.get(ref)[1]
        slide = deck.get(node.slide)[1] if node is not None else None
        if slide is None:
            raise kl.LookError("this deck isn't laid out as expected")
        layout = deck.get(slide.template_slide)[1]
        note = deck.get(slide.note)[1] if slide.HasField("note") else None
        words = deck.get(note.containedStorage)[1] if note is not None else None
        out = {"layout": layout.name if layout is not None else None, "template": slide.template_slide.identifier,
               "title": "", "body": "", "loose": [], "loose_y": [], "data": [], "data_boxes": [], "other": Counter(), "boxes": {},
               "notes": _norm("".join(words.text)) if words is not None else ""}
        roles = {slide.titlePlaceholder.identifier: "title", slide.bodyPlaceholder.identifier: "body"}
        for item in slide.owned_drawables:
            obj = deck.get(item)[1]
            kind = type(obj).__name__
            if item.identifier == slide.slideNumberPlaceholder.identifier:
                continue
            if kind == "PlaceholderArchive" and item.identifier in roles:
                role, g = roles[item.identifier], obj.super.super.super.geometry
                out[role] = text_of(obj.super)
                out["boxes"][role] = (g.position.x, g.position.y, g.size.width, g.size.height)
            elif kind in _DATA:
                out["data"].append(_DATA[kind])
                g = obj.super.geometry
                x, w, h = g.position.x, g.size.width, g.size.height
                if kind == "TableInfoArchive":
                    model = deck.get(obj.tableModel)[1]
                    w, h = kn._table_width(deck, model), None
                    x -= w if _leftwards(deck, model) else 0
                out["data_boxes"].append((x, g.position.y, w, h))
            elif kind == "ShapeInfoArchive" and obj.is_text_box:
                if text_of(obj):
                    out["loose"].append(text_of(obj))
                    out["loose_y"].append(obj.super.super.geometry.position.y)
            else:
                out["other"][kind] += 1
        slides.append(out)
    return {"size": (show.size.width, show.size.height), "slides": slides}


def _leftwards(deck, model) -> bool:
    """Is this table read from the right? Keynote then keeps its right edge as its x."""
    style = deck.get(model.table_style)[1]
    for _ in range(20):
        if style is None:
            return False
        props = style.table_properties
        if props.HasField("writing_direction"):
            return props.writing_direction == props.DESCRIPTOR.fields_by_name["writing_direction"].enum_type.values_by_name[
                "kWritingDirectionRightToLeft"].number
        style = deck.get(style.super.parent)[1]
    return False


def _signature(shape: dict) -> list:
    """What must be the same before and after, whichever box a text sits in."""
    return [(Counter(t for t in (s["title"], s["body"], *s["loose"]) if t), Counter(s["data"]), s["other"], s["notes"])
            for s in shape["slides"]]


# ── which layout each slide gets ──────────────────────────────────────────────


def _rtl(slides: list[dict]) -> bool:
    return kl.reads_right_to_left([{"title": s["title"], "body": " ".join([s["body"], *s["loose"]])} for s in slides])


def _kind(s: dict, i: int, count: int) -> tuple[str | None, str]:
    """(slide type, "") or (None, why the slide keeps its own arrangement)."""
    title, body, layout = s["title"], s["body"], s["layout"]
    lines = body.split("\n") if body else []
    if s["other"]:
        return None, "has pictures or shapes"
    if len(s["data"]) > 1:
        return None, "has several charts or tables"
    if s["data"]:
        return (None, "has text beside its " + s["data"][0]) if body else (s["data"][0], "")
    if not title and not body:
        return None, "has no title or body text"
    if layout == "Big Fact" and body and len(body) <= 12 and (title or s["loose"]):
        return "number", ""
    if body and not title:
        if layout in _SPOKEN:
            return _SPOKEN[layout], ""
        return "bullets", ""
    if i == 0 and len(lines) <= 2 and len(title) + len(body) <= _COVER_CHARS:
        return "cover", ""
    short = len(lines) <= 2 and len(body) <= _LONG_LINE
    if i == count - 1 and short and layout in (*_TITLE_LAYOUTS, "Closing"):
        return "closing", ""
    if body:
        return ("statement" if short and layout in (*_TITLE_LAYOUTS, "Statement") else
                "quote" if short and layout == "Quote" else "bullets"), ""
    if i == count - 1 and len(title.split()) <= 5:
        return "closing", ""
    return ("section" if layout == "Section" or len(title.split()) <= 5 else "statement"), ""


def _places(kind: str, s: dict, data: dict) -> list[str] | None:
    """A place in the layout for every loose text, or None when they don't all fit."""
    boxes, texts = data["slides"][kind], s["loose"]
    moves_up = kind in _SPOKEN.values() and s["body"] and not s["title"]  # the body's words become the title
    taken = {r for r in ("title", "body") if s[r]} if not moves_up else {"title"}
    if any(len(t) > _LONG_LINE or "\n" in t for t in texts):
        return None
    if len({*texts, s["title"], s["body"]} - {""}) != len(texts) + bool(s["title"]) + bool(s["body"]):
        return None  # two boxes with the same words can't be told apart
    free = [r for r in _LOOSE_PLACES if r in boxes and r not in taken]
    if kind == "section" and "number" in boxes:
        free.append("number")
    top = s["boxes"].get("title", (0, 0, 0, 0))[1]
    out = []
    for text, y in zip(texts, s["loose_y"]):
        fit = [r for r in free if (r == "number") == (kind == "section" and len(text) <= 4)]
        if y < top and "kicker" in fit:
            fit = ["kicker"]
        if not fit:
            return None
        out.append(fit[0])
        free.remove(fit[0])
    return out


def plan_slides(shape: dict, data: dict, installed: set[str] | None = None, sizes: list[dict] | None = None) -> list[dict]:
    """Per slide: type (None = keeps its arrangement, with `why`), layout, and where and how
    each text is set. `sizes` = the title and body type sizes now, for the slides that keep theirs."""
    slides = shape["slides"]
    rtl = _rtl(slides)
    width, height = shape["size"]
    fx, fy = width / kl.SIZE[0], height / kl.SIZE[1]
    dressed = {*kl.LAYOUTS.values(), *kl._NEW_NAMES.values()}
    specs = []
    for i, s in enumerate(slides):
        kind, why = _kind(s, i, len(slides))
        places: list[str] | None = []
        if kind and s["loose"]:
            places = _places(kind, s, data)
            if places is None:
                kind, why = None, "has text boxes with no place in the kit's layout"
        if kind and s["title"] and s["body"] and "body" not in data["slides"][kind]:
            kind = "bullets"
        boxes = data["slides"][kind or "bullets"]

        def look_of(role: str, text: str) -> dict:
            box = boxes.get(role) or boxes["body"]
            font, size = kl._type(data, box, kl._is_arabic(text), installed)
            return {"font": font, "size": round(size * kl.type_scale(size, fx, fy), 1), "color": box["color"]}

        def frame(role: str) -> dict:
            x, y, w, h = kl.place(kind, role, data, rtl)
            return {"x": round(x * fx, 1), "y": round(y * fy, 1), "w": round(w * fx, 1), "h": round(h * fy, 1)}

        spec: dict = {"n": i + 1, "type": kind, "why": why, "layout": None, "say": None, "boxes": {}, "loose": [], "data": None}
        if kind:
            name = kl.LAYOUTS[kind]
            spec["layout"] = kl._NEW_NAMES.get(name, name)
            title, body = s["title"], s["body"]
            if kind in ("statement", "quote") and body and not title:
                spec["say"], title, body = body, body, ""
            for role, text in (("title", title), ("body", body)):
                if text:
                    place = "number" if kind == "number" and role == "body" else role
                    spec["boxes"][role] = {**look_of(place, text), **frame(place)}
            for text, place in zip(s["loose"], places):
                align = boxes[place].get("align", "start")
                if rtl and align == "end":
                    align = "left"
                w = {**look_of(place, text), **frame(place)}
                if boxes[place]["box"][3] <= 60:  # one line high: smaller type rather than a second line
                    w["size"] = round(max(w["size"] * min(fx, fy) / fy, min(w["size"], w["w"] / (0.55 * len(text)))), 1)
                spec["loose"].append({"text": text, "place": place, **w,
                                      "align": align, "rtl": kl._is_arabic(text)})
            if s["data"]:
                box = frame(kind)
                if kind == "chart":  # its axis labels are drawn outside its box, and don't get smaller with the slide
                    left, below, above = _LABELS[0] * max(1, fx), _LABELS[1] * max(1, fy), 20 * fy
                    box = {"x": round(box["x"] + left, 1), "y": round(box["y"] + above, 1),
                           "w": round(box["w"] - left, 1), "h": round(box["h"] - above - below, 1)}
                spec["data"] = {"kind": kind, **box}
        else:
            if s["layout"] in dressed:  # its layout is about to become a designed one: move to the quiet one that fits
                spec["layout"] = ("Title & Bullets" if s["title"] and s["body"] else "Title Only" if s["title"]
                                  else "Bullets" if s["body"] else "Blank")
            for role in ("title", "body"):
                if s[role]:
                    now = (sizes[i] if sizes else {}).get(role)
                    spec["boxes"][role] = {**look_of(role, s[role]), **({"size": now} if now else {})}
                    if spec["layout"] and role in s["boxes"]:  # text stays where the user put it
                        spec["boxes"][role].update(zip("xywh", s["boxes"][role]))
            for text in s["loose"]:
                spec["loose"].append({"text": text, "place": None, **look_of("body", text), "size": None})
        specs.append(spec)
    return specs


# ── the app steps ─────────────────────────────────────────────────────────────

# argv: path, then slide number and layout, over and over. JXA can't reach layouts (trap K1).
_LAYOUTS_AS = """        repeat with i from 2 to (count of argv) by 2
          set base slide of slide ((item i of argv) as integer) to master slide (item (i + 1) of argv)
        end repeat"""

_SAY_JS = """    for (const m of params.say) {
      const s = doc.slides[m.n - 1];
      s.defaultTitleItem.objectText = m.text;
      s.defaultBodyItem.objectText = "";
    }
"""

_STYLE_JS = """    const same = (a, b) => a.replace(/[\\r\\u2028]/g, "\\n").replace(/[ \\t]+(?=\\n|$)/g, "").trim() === b;
    const set = (it, w) => {
      const ot = it.objectText;
      ot.font = w.font; if (w.size !== null) ot.size = w.size; ot.color = w.rgb;
      if (w.x === undefined) return;
      if (w.align !== undefined && w.align !== "start") {  // a label in the middle or at the far side: the box moves, not its text
        if (it.width() > w.w) it.width = w.w;
        const own = it.width(), free = w.w - own;
        // A box as wide as its text hangs from its right edge once its text runs right to left (keynote_look).
        it.position = {x: w.x + (w.align === "left" ? 0 : w.align === "center" ? free / 2 : free) + (w.rtl && free > 0.5 ? own : 0), y: w.y};
        return;
      }
      const p = it.position();
      if (Math.abs(it.width() - w.w) > 2) it.width = w.w;
      if (w.align === undefined && Math.abs(it.height() - w.h) > 2) it.height = w.h;
      if (Math.abs(p.x - w.x) > 2 || Math.abs(p.y - w.y) > 2) it.position = {x: w.x, y: w.y};
    };
    for (const sp of params.specs) {
      const s = doc.slides[sp.n - 1];
      for (const role of Object.keys(sp.boxes))
        set(role === "title" ? s.defaultTitleItem : s.defaultBodyItem, sp.boxes[role]);
      for (const w of sp.loose) {
        // Found by its words: the order of a slide's text boxes isn't stable (trap L4).
        const all = s.textItems, n = all.length;
        let hit = null;
        for (let i = n - 1; i >= 0 && hit === null; i--) if (same(all[i].objectText().toString(), w.text)) hit = i;
        if (hit === null) throw new Error("a text box is missing on slide " + sp.n);
        set(all[hit], w);
      }
      if (sp.data && sp.data.kind === "chart") {
        const c = s.charts[0];
        c.width = sp.data.w; c.height = sp.data.h; c.position = {x: sp.data.x, y: sp.data.y};
      }
    }
"""


def _in_deck(script: str) -> str:
    return ("  const doc = app.open(Path(params.path));\n  try {\n" + script
            + "    app.save(doc);\n  } finally {\n    app.close(doc, {saving: 'no'});\n  }\n"
            + "  return JSON.stringify({ok: true});")


def _style_tables(path: Path, specs: list[dict], tables: list, kit: dict, factor: float) -> list[int]:
    """The kit's header band, fonts and colours on every table. Returns the slides where a
    table couldn't be styled (merged cells, for example); its values are never touched."""
    from iwork_studio import keynote_slides as ks, keynote_table as ktab, keynote_theme as kt

    args: list = []
    lines: list[str] = []
    wanted = []
    for spec, on_slide in zip(specs, tables):
        for index, t in enumerate(on_slide or []):
            if not t.get("values"):
                continue
            styles = ktab._style_plan(t["values"], t["header_rows"], kit)
            wanted.append((spec["n"], index, styles))
            lines += ["        try", f"        tell table {index + 1} of slide {spec['n']}"]
            place = spec["data"] if len(on_slide) == 1 else None
            if place:  # first: a table with merged cells still gets its place
                row = min(100 * factor, place["h"] / t["rows"])
                lines += [f"          set height of every row to {round(row, 1)}",
                          f"          set width to {place['w']}",  # before its place: an Arabic table grows to the left
                          f"          set position to {{{place['x']}, {place['y']}}}",
                          f"          set font size of cell range to {round(min(38 * factor, row * 0.42), 1)}"]
            lines += ktab._style_lines(styles, t["rows"], kit, args, first=2)
            lines += ["        end tell", "        end try"]
    if not wanted:
        return []
    kt._applescript_op(path, "\n".join(lines), args)
    missed = []
    for n, index, styles in wanted:
        cells = ks._jxa(ktab._READ_TABLE_STYLES, {"path": str(path), "slide": n, "index": index})["cells"]
        if not all(kt._font_eq(cells[r][c].get("font"), w["font"]) and
                   kt._close(kt._color_hex(cells[r][c].get("color")), w["color"].lower()) for (r, c), w in styles.items()):
            missed.append(n)
    return sorted(set(missed))


# ── the file steps between them ───────────────────────────────────────────────


def _planned(deck, specs: list[dict]):
    """(spec, slide part's name, slide) of every slide that moved into the kit's layout for it."""
    show = next(o for _, _, o in deck.of_type("ShowArchive"))
    for spec, ref in zip(specs, show.slideTree.slides):
        if spec["type"]:
            yield spec, *deck.get(deck.get(ref)[1].slide)


def _storages(deck, specs: list[dict]):
    """(slide number, part's name, id and text of a filled title or body box, the layout's own text)."""
    for spec, _, slide in _planned(deck, specs):
        layout = deck.get(slide.template_slide)[1]
        for role in ("titlePlaceholder", "bodyPlaceholder"):
            ours, theirs = (deck.get(getattr(s, role))[1] for s in (slide, layout))
            if ours is None or theirs is None:
                continue
            ident = ours.super.owned_storage.identifier
            (name, text), model = deck.objects[ident], deck.get(theirs.super.owned_storage)[1]
            if model is not None and _norm("".join(text.text)):
                yield spec["n"], name, ident, text, model


def follow_layouts(path, specs: list[dict]) -> int:
    """Give the title and body on each moved slide the paragraph and list style of its new layout:
    alignment, line spacing and bullets. Keynote keeps the old ones when a layout changes.
    Numbered lists stay numbered. Slides that hold a chart are left alone (their part of the file
    isn't rewritten). Returns the number of boxes changed."""
    from iwork_studio import keynote_native as kn

    deck = kn._Deck(path)
    done = 0
    for _, name, ident, text, model in _storages(deck, specs):
        if deck.has_charts(name):
            continue
        swap = {}
        para = model.table_para_style.entries[0].object.identifier
        for e in text.table_para_style.entries:
            if e.HasField("object") and e.object.identifier != para:
                swap[e.object.identifier] = e.object.identifier = para
        marks = model.table_list_style.entries[0].object.identifier
        for e in text.table_list_style.entries:
            if e.HasField("object") and e.object.identifier != marks and _bulleted(deck, e.object):
                swap[e.object.identifier] = e.object.identifier = marks
        if swap:
            deck.repoint(name, ident, swap)
            for new in {*swap.values()}:
                deck.use_style(name, new)
            done += 1
    deck.save()
    return done


def _bulleted(deck, ref) -> bool:
    style = deck.get(ref)[1]
    return style is not None and bool(style.label_types) and style.label_types[0] in _BULLETED


def _aligned(deck, storage) -> int | None:
    entry = next((e for e in storage.table_para_style.entries if e.HasField("object")), None)
    style = deck.get(entry.object)[1] if entry is not None else None
    for _ in range(20):
        if style is None or style.para_properties.HasField("alignment"):
            break
        style = deck.get(style.super.parent)[1]
    return style.para_properties.alignment if style is not None else None


def off_layout(path, specs: list[dict]) -> list[int]:
    """Slides whose title or body isn't aligned or bulleted the way their layout is."""
    from iwork_studio import keynote_native as kn

    deck, out = kn._Deck(path), set()
    for n, name, _, text, model in _storages(deck, specs):
        if deck.has_charts(name):
            continue
        marked = any(e.HasField("object") and _bulleted(deck, e.object) for e in text.table_list_style.entries)
        if _aligned(deck, text) != _aligned(deck, model) or (marked and not _bulleted(deck, model.table_list_style.entries[0].object)):
            out.add(n)
    return sorted(out)


def seat_tables(path, specs: list[dict]) -> int:
    """Put a planned table exactly in its place when the app left it elsewhere. Returns how many moved."""
    from iwork_studio import keynote_native as kn

    deck = kn._Deck(path)
    done = 0
    for spec, _, slide in _planned(deck, specs):
        if not spec["data"] or spec["data"]["kind"] != "table":
            continue
        for ref in slide.owned_drawables:
            name, info = deck.get(ref)
            if type(info).__name__ != "TableInfoArchive" or deck.has_charts(name):
                continue
            model = deck.get(info.tableModel)[1]
            x = spec["data"]["x"] + (kn._table_width(deck, model) if _leftwards(deck, model) else 0)
            at = info.super.geometry.position
            if abs(at.x - x) > 2 or abs(at.y - spec["data"]["y"]) > 2:
                at.x, at.y = x, spec["data"]["y"]
                deck.touched.add(name)
                done += 1
    deck.save()
    return done


# ── the whole restyle ─────────────────────────────────────────────────────────


def _check(before: dict, after: dict, was: dict, now: dict, specs: list[dict], dressed: dict[str, int]) -> list[int]:
    """Raise if anything was lost or a slide didn't take its layout, font or colour. Returns
    the slides whose text ended up somewhere else than planned."""
    from iwork_studio import keynote_slides as ks, keynote_theme as kt

    fail = ks.SlideOpVerificationError
    old, new = _signature(before), _signature(after)
    if len(old) != len(new) or len(now["slides"]) != len(new):
        raise fail(f"slide count {len(old)} → {len(new)}")
    moved = []
    for spec, a, b, shape, x, y in zip(specs, old, new, after["slides"], was["slides"], now["slides"]):
        where = f"slide {spec['n']}"
        for what, p, q in zip(("text", "charts or tables", "pictures or shapes", "presenter notes"), a, b):
            if p != q:
                raise fail(f"{where}: {what} changed")
        for what in ("tables", "charts", "images"):
            if x.get(what) is not None and x.get(what) != y.get(what):
                raise fail(f"{where}: {what} changed")
        if spec["layout"] and (shape["layout"] != spec["layout"] or shape["template"] != dressed.get(spec["layout"])):
            raise fail(f"{where}: layout reads {shape['layout']!r}, wanted the kit's {spec['layout']!r}")
        for role, w in spec["boxes"].items():
            got = y.get(f"{role}_box")
            if not got:
                raise fail(f"{where}: Keynote didn't report the {role} box, so its style can't be checked")
            if not kt._font_eq(got.get("font"), w["font"]):
                raise fail(f"{where} {role}: font reads {got.get('font')!r}, wanted {w['font']!r}")
            if not kt._close(got.get("color"), w["color"].lower()):
                raise fail(f"{where} {role}: colour reads {got.get('color')!r}, wanted {w['color']}")
            at = shape["boxes"].get(role)
            if "x" in w and at and (abs(at[0] - w["x"]) > 4 or abs(at[1] - w["y"]) > 4):
                moved.append(spec["n"])
        want = spec["data"]
        for x0, y0, w0, h0 in shape["data_boxes"] if want else ():  # a chart or table off its place runs over the artwork
            if any(abs(p - q) > 4 for p, q in ((x0, want["x"]), (y0, want["y"]), (w0, want["w"]))) or (
                    want["kind"] == "chart" and abs(h0 - want["h"]) > 4):
                moved.append(spec["n"])
    return sorted(set(moved))


def restyle(path, kit: dict, *, backup_dir=None, max_backups: int = 10) -> dict:
    """Give an existing deck the look of `kit` (from design.get_kit, one with a look)."""
    from iwork_studio import keynote_io, keynote_native, keynote_slides as ks, keynote_theme as kt
    from iwork_studio.backups import backup_dir_for

    target = Path(path).resolve()
    if not target.exists():
        raise FileNotFoundError(target)
    if target.suffix.lower() != ".key":
        raise kt.ThemeError(f"{target.name} is not a .key deck")
    ks._gate_op("notes")  # shares the slide-ops on/off switch
    data = kl.look(kit["look"])
    was = kt.read_style(target)  # refuses a deck that is open in Keynote
    if keynote_io.contains_charts(target) and any(s.get("charts") is None for s in was["slides"]):
        raise keynote_io.ChartRefusalError(f"GATE-CHART: {target.name} has charts and this Keynote doesn't report them "
                                           "per slide, so the result can't be checked; refusing")
    before = read_shape(target)
    if len(before["slides"]) != len(was["slides"]):
        raise kl.LookError("this deck isn't laid out as expected")
    installed = kl.installed_fonts()
    sizes = [{r: (s.get(f"{r}_box") or {}).get("size") for r in ("title", "body")} for s in was["slides"]]
    specs = plan_slides(before, data, installed, sizes)
    for sp in specs:
        for w in (*sp["boxes"].values(), *sp["loose"]):
            w["rgb"] = kt._rgb16(w["color"])
    digest = keynote_io._sha256_file(target)

    work = target.parent / f".{target.name}.{uuid.uuid4().hex[:8]}.restyle"
    work.mkdir()
    try:
        scratch = Path(shutil.copy2(target, work / target.name))
        aside = {"backup_dir": work / "steps"}
        themed = was["theme"] != kit["theme"] or not kl.fits(was["layouts"])
        if themed:
            if kit["theme"] not in kt.list_themes():
                raise kt.ThemeError(f"this Keynote has no theme named {kit['theme']!r}, which the kit is built on")
            kt.set_theme(scratch, kit["theme"], **aside)
        rtl = _rtl(before["slides"])
        kl.dress(scratch, kit["look"], rtl, installed, size=before["size"])

        moves = [sp for sp in specs if sp["layout"]]
        # Keynote may do nothing when a slide already has the layout, so each goes through another one first.
        via = [x for sp in moves for x in (sp["n"], "Title" if sp["layout"] == "Title & Bullets" else "Title & Bullets")]
        to = [x for sp in moves for x in (sp["n"], sp["layout"])]
        say = [{"n": sp["n"], "text": sp["say"]} for sp in specs if sp["say"]]
        if say:
            kt._applescript_op(scratch, _LAYOUTS_AS, via)
            ks._jxa(_in_deck(_SAY_JS), {"path": str(scratch), "say": say})
            kt._applescript_op(scratch, _LAYOUTS_AS, to)
        elif moves:
            kt._applescript_op(scratch, _LAYOUTS_AS, via + to)
        follow_layouts(scratch, specs)
        ks._jxa(_in_deck(_STYLE_JS), {"path": str(scratch), "specs": specs})
        fx, fy = before["size"][0] / kl.SIZE[0], before["size"][1] / kl.SIZE[1]
        factor = kl.type_scale(38, fx, fy)
        plain_tables = _style_tables(scratch, specs, [s.get("tables") for s in was["slides"]], kit, factor)
        seat_tables(scratch, specs)
        keynote_native.prepare(scratch, kit)

        now = kt.read_style(scratch)
        moved = _check(before, read_shape(scratch), was, now, specs, kl.layout_ids(scratch))
        moved = sorted({*moved, *off_layout(scratch, specs)})
        keynote_io.read_key(scratch)  # parser re-parse gate
        if keynote_io._sha256_file(target) != digest:
            raise ks.SlideOpVerificationError(f"{target.name} was changed by something else meanwhile; nothing was written")
        bdir = Path(backup_dir) if backup_dir else backup_dir_for(target)
        backup = keynote_io._versioned_backup(target, bdir)
        keynote_io._prune_backups(bdir, max_backups)
        os.replace(scratch, target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    kept = {sp["n"]: sp["why"] for sp in specs if not sp["type"]}
    look_at = sorted({*kept, *moved, *plain_tables})
    out = {"ok": True, "file": str(target), "op": "apply_design", "backup": str(backup), "kit": kit["name"],
           "types": {sp["n"]: sp["type"] for sp in specs if sp["type"]}, "kept_arrangement": kept,
           "direction": "rtl" if rtl else "ltr"}
    if themed:
        out["theme_set_to"] = kit["theme"]
    if plain_tables:
        out["tables_not_styled"] = plain_tables
    if look_at:
        out["look_at"] = look_at
    out["next_step"] = ("Run keynote_review_deck" + (f", then look at slides {', '.join(map(str, look_at))} with "
                        "keynote_slide_image: they were arranged by hand or didn't land exactly." if look_at else "."))
    return out
