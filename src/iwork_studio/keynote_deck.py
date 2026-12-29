"""iWork Studio — build Keynote decks from an outline, and set a slide's text.

  build_deck(path, slides, theme=…)       new .key from a theme + outline (layout,
                                          title, body bullets, notes, image)
  set_slide_text(path, slide, title, body) fill a slide's title / body boxes

Keynote's slide `title` / `body` properties throw -1700 (trap K1), so the boxes
are found from the text items themselves: the title is the top-most box, the body
the largest of the rest. Writes and checks go through Keynote's own default
title / body boxes; the text-item list can't be trusted for this — it repeats
placeholder boxes and its order changes between sessions (trap L4). A size-based
fallback (duplicates ignored) is used only if Keynote doesn't expose those boxes.

Safety: set_slide_text rides the theming protocol (backup → app edit → re-read →
rollback). build_deck makes a new file that never overwrites; if any slide reads
back wrong, the new file is deleted and the error says which slide.
"""

from __future__ import annotations

from pathlib import Path

from iwork_studio import keynote_slides as ks
from iwork_studio import keynote_theme as kt

__all__ = ["build_deck", "add_slide", "set_slide_text", "DeckError", "pick_roles"]

_TITLE_LAYOUTS = ("Title", "Title - Center", "Title & Subtitle", "Title - Top")
_CONTENT_LAYOUTS = ("Title & Bullets", "Title, Bullets & Photo", "Bullets", "Title - Top")
_CHART_LAYOUTS = ("Title Only", "Title - Top", "Title & Bullets")
_MAX_SLIDES = 200


class DeckError(ValueError):
    """Bad outline (unknown layout, too many slides, a layout with no room for the text…)."""


def _norm(text: str | None) -> str:
    return "\n".join(line.rstrip() for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()


def _body_text(body) -> str | None:
    if body is None:
        return None
    if isinstance(body, (list, tuple)):
        return "\n".join(str(b) for b in body)
    return str(body)


def pick_roles(items: list[dict]) -> dict:
    """Fallback when Keynote doesn't expose its default title/body boxes: {"title": index,
    "body": index} by type size. Keynote lists placeholder boxes twice, so boxes with the
    same geometry are one box. Title = largest type (ties: higher on the slide); body =
    the largest type among the other boxes (ties: larger area)."""
    seen, boxes = set(), []
    for it in items:
        geo = (it.get("x"), it.get("y"), it.get("area"))
        if it.get("y") is not None and geo in seen:
            continue
        seen.add(geo)
        boxes.append(it)
    if not boxes:
        return {"title": None, "body": None}
    title = max(boxes, key=lambda i: (i.get("size") or 0, -(i.get("y") or 0)))
    rest = [i for i in boxes if i["index"] != title["index"]]
    body = max(rest, key=lambda i: (i.get("size") or 0, i.get("area") or 0)) if rest else None
    return {"title": title["index"], "body": body["index"] if body else None}


def _role_text(slide: dict, role: str) -> str | None:
    """Text in the slide's title or body box: Keynote's own box first, else the fallback."""
    box = slide.get(f"{role}_box")
    if box is not None:
        return box.get("text")
    roles = pick_roles(slide["items"])
    idx = roles[role] if role == "title" or roles["body"] is not None else roles["title"]
    return next((it["text"] for it in slide["items"] if it["index"] == idx), None)


def _check_fits(slide: dict, title: str | None, body: str | None, where: str) -> None:
    roles = pick_roles(slide["items"])
    has_title = slide.get("title_box") is not None or roles["title"] is not None
    has_body = slide.get("body_box") is not None or roles["body"] is not None
    if title is not None and body is not None and not has_body:
        raise DeckError(f"{where}: this layout has one text box; give only a title or only a body, "
                        "or choose a layout like 'Title & Bullets'")
    if (title is not None or body is not None) and not (has_title or has_body):
        raise DeckError(f"{where}: this layout has no text box")


def _check_roles(slide: dict, title: str | None, body: str | None, where: str) -> None:
    if title is not None and _norm(_role_text(slide, "title")) != _norm(title):
        raise ks.SlideOpVerificationError(f"{where}: title box reads {_role_text(slide, 'title')!r}, wanted {title!r}")
    if body is not None and _norm(_role_text(slide, "body")) != _norm(body):
        raise ks.SlideOpVerificationError(f"{where}: body box reads {_role_text(slide, 'body')!r}, wanted {body!r}")


def _other_texts(slide: dict):
    from collections import Counter

    skip = {_role_text(slide, "title"), _role_text(slide, "body")}
    return Counter(it["text"] for it in slide["items"] if it["text"].strip() and it["text"] not in skip)


# Writes go through Keynote's own default title / body boxes (reliable; the text-item
# list repeats placeholder boxes). Fallback, only if Keynote doesn't expose them: the
# same size rule as pick_roles, chosen in this session.
_FILL_JS = """    const fallback = (s) => {
      const items = s.textItems();
      const seen = {}, boxes = [];
      items.forEach((it, i) => {
        let y = null, x = null, area = 0, size = 0;
        try { const p = it.position(); x = p.x; y = p.y; area = it.width() * it.height(); } catch (e) {}
        try { size = it.objectText.size(); } catch (e) {}
        const key = x + "," + y + "," + area;
        if (y !== null && seen[key]) return;
        seen[key] = true;
        boxes.push({i: i, y: y || 0, area: area, size: size});
      });
      if (!boxes.length) return {items: items, title: null, body: null};
      const title = boxes.reduce((p, q) => (q.size > p.size || (q.size === p.size && q.y < p.y) ? q : p));
      const rest = boxes.filter(o => o.i !== title.i);
      const body = rest.length ? rest.reduce((p, q) => (q.size > p.size || (q.size === p.size && q.area > p.area) ? q : p)) : null;
      return {items: items, title: title.i, body: body ? body.i : null};
    };
    const put = (s, role, text) => {
      try {
        (role === "title" ? s.defaultTitleItem : s.defaultBodyItem).objectText = text;
        return;
      } catch (e) {}
      const r = fallback(s);
      const idx = role === "title" ? r.title : (r.body !== null ? r.body : r.title);
      r.items[idx].objectText = text;
    };
    for (const sp of params.specs) {
      const s = doc.slides[sp.n - 1];
      if (sp.title !== null) put(s, "title", sp.title);
      if (sp.body !== null) put(s, "body", sp.body);
      if (sp.notes !== null) s.presenterNotes = sp.notes;
    }
"""


def set_slide_text(path, slide: int, *, title: str | None = None, body=None, **kw) -> dict:
    """Fill the title and/or body box of `slide` (1-based). `body` may be a list of bullet lines."""
    body = _body_text(body)
    if title is None and body is None:
        raise DeckError("give a title and/or a body")

    def plan(before):
        n = len(before["slides"])
        if not isinstance(slide, int) or not 1 <= slide <= n:
            raise kt.ThemeError(f"slide {slide!r} out of range (deck has {n})")
        _check_fits(before["slides"][slide - 1], title, body, f"slide {slide}")

        def expect(b, a):
            kt._same_slide_count(b, a)
            for i, (x, y) in enumerate(zip(b["slides"], a["slides"]), start=1):
                if i != slide and kt._sig(x) != kt._sig(y):
                    raise ks.SlideOpVerificationError(f"slide {i} changed collaterally")
            sa, sb = a["slides"][slide - 1], b["slides"][slide - 1]
            if sa.get("layout") != sb.get("layout"):
                raise ks.SlideOpVerificationError(f"slide {slide} layout changed")
            _check_roles(sa, title, body, f"slide {slide}")
            if _other_texts(sa) != _other_texts(sb):
                raise ks.SlideOpVerificationError(f"slide {slide}: another text box changed")

        return _FILL_JS, {"specs": [{"n": slide, "title": title, "body": body, "notes": None}]}, \
            expect, {"slide": slide, "title": title, "body": body}

    return kt._run(path, "set_slide_text", plan, **kw)


def _pick_layout(available: list[str], wanted: str | None, first: bool, chart: bool = False) -> str:
    if wanted:
        if wanted not in available:
            raise DeckError(f"unknown layout {wanted!r}; this theme has: {available}")
        return wanted
    for name in (_CHART_LAYOUTS if chart else _TITLE_LAYOUTS if first else _CONTENT_LAYOUTS):
        if name in available:
            return name
    return available[0]


# argv: path, position (-1 = end), layout, then a flag and a value for title, body and notes.
# The slide is made at the end, filled there, then moved, so its number is known throughout.
_ADD_AS = """        set a to (item 2 of argv) as integer
        set c to count of slides
        make new slide at end of slides with properties {base slide:master slide (item 3 of argv)}
        set s to slide (c + 1)
        if (item 4 of argv) is "1" then
          set shown to true
          try
            set shown to title showing of s
          end try
          if shown is false then error "this layout has no title box"
          set object text of default title item of s to (item 5 of argv)
        end if
        if (item 6 of argv) is "1" then
          set shown to true
          try
            set shown to body showing of s
          end try
          if shown is false then error "this layout has no body box"
          set object text of default body item of s to (item 7 of argv)
        end if
        if (item 8 of argv) is "1" then set presenter notes of s to (item 9 of argv)
        if a = 0 then
          move slide (c + 1) to before slide 1
        else if a > 0 and a < c then
          move slide (c + 1) to after slide a
        end if"""


def add_slide(path, after: int | None = None, *, layout: str | None = None, title: str | None = None,
              body=None, notes: str | None = None, **kw) -> dict:
    """Add a finished slide (layout, title, body, notes) after slide `after` (0 = first, None =
    end) in one open/save. Without any content this is keynote_slides.add_slide."""
    body = _body_text(body)
    if layout is None and title is None and body is None and notes is None:
        return ks.add_slide(path, after=after, **kw)

    def plan(before):
        n = len(before["slides"])
        if after is not None and (type(after) is not int or not 0 <= after <= n):
            raise ks.SlideOpError(f"after={after!r} out of range 0..{n}")
        at = n if after is None else after
        chosen = _pick_layout(before["layouts"], layout, first=False)
        args = [-1 if after is None else after, chosen]
        for text in (title, body, notes):
            args += [0 if text is None else 1, text or ""]

        def expect(b, a):
            if len(a["slides"]) != n + 1:
                raise ks.SlideOpVerificationError(f"slide count {n} → {len(a['slides'])}, expected {n + 1}")
            new = a["slides"][at]
            kept = a["slides"][:at] + a["slides"][at + 1:]
            for i, (x, y) in enumerate(zip(b["slides"], kept), start=1):
                if kt._sig(x) != kt._sig(y) or _norm(x.get("notes")) != _norm(y.get("notes")):
                    raise ks.SlideOpVerificationError(f"slide {i} changed collaterally")
            if new.get("layout") != chosen:
                raise ks.SlideOpVerificationError(f"the new slide's layout reads {new.get('layout')!r}, wanted {chosen!r}")
            _check_roles(new, title, body, "the new slide")
            if notes is not None and _norm(new.get("notes")) != _norm(notes):
                raise ks.SlideOpVerificationError("the new slide's presenter notes didn't land")

        return {"applescript": _ADD_AS, "args": args}, {}, expect, {
            "slide": at + 1, "layout": chosen, "title": title, "body": body, "notes": notes, "slides_after": n + 1}

    return kt._run(path, "add_slide", plan, **kw)


def _chart_spec(chart, where: str) -> dict:
    """Validate a slide's chart and resolve a Numbers source into rows/columns/data.

    {"type": "bar", "rows": [...], "columns": [...], "data": [[...], ...], "group_by": "row"}
    or {"type": "line", "from": "/path/report.numbers", "sheet": …, "table": …,
        "rows": [subset], "columns": [subset]} — the table's header row gives the column
    names, its first column the row names, and the cells in between the numbers."""
    from iwork_studio import app_ops

    if not isinstance(chart, dict):
        raise DeckError(f"{where}: chart must be an object with type and data (or from)")
    kind = str(chart.get("type", "bar")).lower()
    if kind not in app_ops.CHART_TYPES:
        raise DeckError(f"{where}: unknown chart type {kind!r}; choose one of: {', '.join(app_ops.CHART_TYPES)}")
    group_by = chart.get("group_by", "row")
    if group_by not in ("row", "column"):
        raise DeckError(f'{where}: group_by must be "row" or "column"')
    if chart.get("from"):
        rows, columns, data = _numbers_series(chart, where)
    else:
        rows, columns, data = chart.get("rows"), chart.get("columns"), chart.get("data")
        if not rows or not columns or not isinstance(data, list):
            raise DeckError(f"{where}: give rows, columns and data (or from: a .numbers file)")
        if len(data) != len(rows) or any(not isinstance(r, list) or len(r) != len(columns) for r in data):
            raise DeckError(f"{where}: data must be {len(rows)} rows × {len(columns)} values")
    if len(rows) > 100 or len(columns) > 100:
        raise DeckError(f"{where}: at most 100 rows × 100 columns")
    for r in data:
        for v in r:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
                raise DeckError(f"{where}: chart value {v!r} isn't a finite number")
    return {"type": kind, "group_by": group_by, "rows": [str(x) for x in rows],
            "columns": [str(x) for x in columns], "data": data}


def _numbers_series(chart: dict, where: str):
    from numbers_parser import Document

    from iwork_studio.numbers_io import _resolve_cell

    src = Path(str(chart["from"])).expanduser()
    if src.suffix.lower() != ".numbers" or not src.is_file():
        raise DeckError(f"{where}: chart source {chart['from']!r} must be an existing .numbers file")
    try:
        _, tb = _resolve_cell(Document(str(src)), chart.get("sheet"), chart.get("table"))
    except Exception as exc:  # noqa: BLE001
        raise DeckError(f"{where}: {exc}") from exc
    h = max(1, tb.num_header_rows)
    columns = [str(tb.cell(h - 1, c).value or "").strip() for c in range(1, tb.num_cols)]
    rows, data = [], []
    for r in range(h, tb.num_rows):
        name = str(tb.cell(r, 0).value or "").strip()
        values = [tb.cell(r, c).value for c in range(1, tb.num_cols)]
        if not name and all(v in (None, "") for v in values):
            continue  # blank row
        rows.append(name)
        data.append(values)
    want_cols, want_rows = chart.get("columns"), chart.get("rows")
    if want_cols:
        missing = [c for c in want_cols if c not in columns]
        if missing:
            raise DeckError(f"{where}: columns {missing} not in the table's header: {columns}")
        idx = [columns.index(c) for c in want_cols]
        columns, data = list(want_cols), [[r[i] for i in idx] for r in data]
    if want_rows:
        missing = [r for r in want_rows if r not in rows]
        if missing:
            raise DeckError(f"{where}: rows {missing} not in the table's first column: {rows}")
        data = [data[rows.index(r)] for r in want_rows]
        rows = list(want_rows)
    if not rows or not columns:
        raise DeckError(f"{where}: the table has no data rows or columns to chart")
    for r, vals in zip(rows, data):
        for c, v in zip(columns, vals):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise DeckError(f"{where}: {r!r} / {c!r} is {v!r}, not a number; pick numeric columns with columns=[…]")
    return rows, columns, data


def _table_spec(table, where: str) -> dict:
    """{"rows": [[…], …], "header_rows": 1} or {"from": "report.numbers", "sheet": …,
    "table": …, "columns": [subset], "max_rows": n} → {"rows", "header_rows"} (validated)."""
    from iwork_studio import keynote_table as ktab

    if not isinstance(table, dict):
        raise DeckError(f"{where}: table must be an object with rows (or from: a .numbers file)")
    try:
        if table.get("from"):
            rows, h = ktab.table_rows_from_numbers(table["from"], sheet=table.get("sheet"), table=table.get("table"),
                                                   columns=table.get("columns"), max_rows=table.get("max_rows"))
        else:
            rows, h = table.get("rows"), table.get("header_rows", 1)
        rows = ktab._normalise(rows)
    except ktab.TableError as exc:
        raise DeckError(f"{where}: {exc}") from exc
    if not isinstance(h, int) or not 0 <= h < max(len(rows), 2):
        raise DeckError(f"{where}: header_rows must be between 0 and {max(len(rows) - 1, 1)}")
    return {"rows": rows, "header_rows": h}


def build_deck(path, slides: list[dict], *, theme: str | None = None, transition: str | None = None,
               kit=None) -> dict:
    """slides = [{"title": "…", "body": ["point", "point"], "layout": "Title & Bullets",
    "notes": "…", "image": "/path/logo.png", "chart": {…}}, …]. The first slide defaults to a
    title layout, chart and table slides to Title Only, the rest to Title & Bullets. A chart is
    {"type": "bar", "rows": […], "columns": […], "data": [[…]]} or {"type": "line", "from":
    "report.numbers"} (header row → column names, first column → row names). A table is
    {"rows": [[header…], [row…]], "header_rows": 1} or {"from": "report.numbers", "columns":
    […], "max_rows": 8}; the kit styles it. `kit` (a design
    kit name or dict) sets the theme and styles every slide. Kits with their own look also read
    "type" (cover, section, statement, number, bullets, chart, table, quote, closing; judged from
    the content when absent), "number", "kicker", "note" and "marker"; kicker and marker given on
    the first slide repeat on the others. Creates a new deck (never overwrites)."""
    from iwork_studio import app_ops, keynote_native

    target = Path(path).expanduser().resolve()
    if target.suffix.lower() != ".key":
        raise DeckError("the new deck must end in .key")
    if target.exists():
        raise DeckError(f"{target} already exists; choose another name")
    if not slides or len(slides) > _MAX_SLIDES:
        raise DeckError(f"give 1–{_MAX_SLIDES} slides")
    for i, sp in enumerate(slides, start=1):
        if not isinstance(sp, dict) or not any(sp.get(k) for k in ("title", "body", "image", "notes", "chart", "table", "number")):
            raise DeckError(f"slide {i}: give at least a title, body, notes, image, chart or table")
        if sp.get("chart") and sp.get("table"):
            raise DeckError(f"slide {i}: a chart or a table, not both (one idea per slide)")
        if sp.get("image") and not Path(str(sp["image"])).expanduser().is_file():
            raise DeckError(f"slide {i}: image {sp['image']!r} not found")
    if transition:
        if transition.strip().lower() not in app_ops.TRANSITIONS + ("none", "no transition"):
            raise DeckError(f"unknown transition {transition!r}")
    charts = {i: _chart_spec(sp["chart"], f"slide {i}") for i, sp in enumerate(slides, start=1) if sp.get("chart")}
    tables = {i: _table_spec(sp["table"], f"slide {i}") for i, sp in enumerate(slides, start=1) if sp.get("table")}

    design_kit = None
    if kit is not None:
        from iwork_studio import design

        design_kit = design.get_kit(kit)
        if design_kit.get("look") and theme in (None, design_kit["theme"]):
            return _build_with_look(target, slides, design_kit, charts, tables, transition)
        theme = theme or design_kit.get("theme")
    created = app_ops.create_document(target, theme)
    try:
        available = kt.read_style(target)["layouts"]
        layouts = [_pick_layout(available, sp.get("layout"), i == 0, chart=bool(sp.get("chart") or sp.get("table")))
                   for i, sp in enumerate(slides)]
        body = """        set n to (item 2 of argv) as integer
        set base slide of slide 1 to master slide (item 3 of argv)
        repeat with i from 2 to n
          make new slide at end of slides with properties {base slide:master slide (item (i + 2) of argv)}
        end repeat"""
        kt._applescript_op(target, body, [len(slides), *layouts])

        shaped = kt.read_style(target)
        if len(shaped["slides"]) != len(slides):
            raise ks.SlideOpVerificationError(f"deck has {len(shaped['slides'])} slides, expected {len(slides)}")
        specs = []
        for i, (sp, sl) in enumerate(zip(slides, shaped["slides"]), start=1):
            _check_fits(sl, sp.get("title"), _body_text(sp.get("body")), f"slide {i} ({layouts[i - 1]})")
            specs.append({"n": i, "title": sp.get("title"), "body": _body_text(sp.get("body")), "notes": sp.get("notes")})
        ks._jxa("  const doc = app.open(Path(params.path));\n  try {\n" + _CLEAR_SAMPLES_JS + _FILL_JS
                + "    app.save(doc);\n  } finally {\n    app.close(doc, {saving: 'no'});\n  }\n"
                + "  return JSON.stringify({ok: true});", {"path": str(target), "specs": specs, "samples": _samples(shaped)})

        after = kt.read_style(target)
        notes = ks.read_slides(target)
        for i, (sp, spec, sl) in enumerate(zip(slides, specs, after["slides"]), start=1):
            if sl.get("layout") != layouts[i - 1]:
                raise ks.SlideOpVerificationError(f"slide {i} layout reads {sl.get('layout')!r}, wanted {layouts[i - 1]!r}")
            _check_roles(sl, spec["title"], spec["body"], f"slide {i}")
            if sp.get("notes") is not None and _norm(notes[i - 1].get("notes")) != _norm(sp["notes"]):
                raise ks.SlideOpVerificationError(f"slide {i} presenter notes didn't land")
        # Text direction and chart colours aren't scriptable: set in the file, before any chart goes in.
        keynote_native.prepare(target, design_kit)
        for i, sp in enumerate(slides, start=1):
            if sp.get("image"):
                app_ops.add_image(target, i, sp["image"], x=sp.get("image_x"), y=sp.get("image_y"),
                                  width=sp.get("image_width"), backup_dir=target.parent / f".{target.name}.build")
            if i in charts:
                c = charts[i]
                spot = _chart_box(after, i) if design_kit else None
                app_ops.add_chart(target, i, c["rows"], c["columns"], c["data"], type=c["type"], group_by=c["group_by"],
                                  **({"box": spot} if spot else {}),
                                  backup_dir=target.parent / f".{target.name}.build")
            if i in tables:
                from iwork_studio import keynote_table as ktab

                place = _table_place(after, i, len(tables[i]["rows"])) if design_kit else {}
                ktab.add_table(target, i, tables[i]["rows"], header_rows=tables[i]["header_rows"], kit=design_kit, **place,
                               backup_dir=target.parent / f".{target.name}.build")
            if transition:
                app_ops.set_transition(target, i, transition, backup_dir=target.parent / f".{target.name}.build")
        if tables:
            keynote_native.rtl_tables(target)
        if design_kit is not None:
            from iwork_studio import design

            design.apply_to_keynote(target, design_kit, set_theme=False, new_deck=True, backup_dir=target.parent / f".{target.name}.build")
    except Exception:
        target.unlink(missing_ok=True)
        _cleanup(target)
        raise
    _cleanup(target)
    return {"ok": True, "file": str(target), "theme": created["template"], "slides": len(slides),
            "layouts": layouts, "transition": transition, "kit": design_kit["name"] if design_kit else None,
            "charts": {i: {"type": c["type"], "rows": len(c["rows"]), "columns": len(c["columns"])} for i, c in charts.items()},
            "tables": {i: {"rows": len(t["rows"]), "columns": len(t["rows"][0])} for i, t in tables.items()}}


def _build_with_look(target: Path, slides: list[dict], kit: dict, charts: dict, tables: dict, transition: str | None) -> dict:
    """A deck in a kit's own look: its layouts are restyled in the file first (keynote_look),
    then the app makes every slide from them and writes all the text."""
    from iwork_studio import app_ops, keynote_look as kl, keynote_native, keynote_table as ktab

    data = kl.look(kit["look"])
    try:
        kinds = kl.slide_types(slides)
        rtl = kl.reads_right_to_left(slides)
        installed = kl.installed_fonts()
        specs = kl.fill_specs(slides, kinds, data, rtl, installed)
    except kl.LookError as exc:
        raise DeckError(str(exc)) from exc
    for sp in specs:
        for e in sp["extras"]:
            e["rgb"] = kt._rgb16(e["color"])
    scratch = {"backup_dir": target.parent / f".{target.name}.build"}
    created = app_ops.create_document(target, kit["theme"], size=kl.SIZE)
    try:
        kl.dress(target, kit["look"], rtl, installed)
        kt._applescript_op(target, kl.SLIDES_AS, [sp["layout"] for sp in specs])
        ks._jxa("  const doc = app.open(Path(params.path));\n  try {\n" + _FILL_JS + kl.EXTRAS_JS
                + "    app.save(doc);\n  } finally {\n    app.close(doc, {saving: 'no'});\n  }\n"
                + "  return JSON.stringify({ok: true});", {"path": str(target), "specs": specs})
        after, notes = kt.read_style(target), ks.read_slides(target)
        if len(after["slides"]) != len(slides):
            raise ks.SlideOpVerificationError(f"deck has {len(after['slides'])} slides, expected {len(slides)}")
        for sp, sl, note in zip(specs, after["slides"], notes):
            where = f"slide {sp['n']}"
            if sl.get("layout") != sp["layout"]:
                raise ks.SlideOpVerificationError(f"{where} layout reads {sl.get('layout')!r}, wanted {sp['layout']!r}")
            _check_roles(sl, sp["title"], sp["body"], where)
            for e in sp["extras"]:
                there = [it for it in sl["items"] if _norm(it["text"]) == _norm(e["text"])]
                if not there:
                    raise ks.SlideOpVerificationError(f"{where}: the {e['role']} {e['text']!r} didn't land")
                if not any(e["x"] - 3 <= it["x"] <= e["x"] + e["w"] + 3 and abs(it["y"] - e["y"]) <= 3
                           for it in there if it.get("x") is not None):
                    raise ks.SlideOpVerificationError(
                        f"{where}: the {e['role']} sits at {[(it.get('x'), it.get('y')) for it in there]}, "
                        f"wanted ({e['x']}, {e['y']})")
            if sp["notes"] is not None and _norm(note.get("notes")) != _norm(sp["notes"]):
                raise ks.SlideOpVerificationError(f"{where} presenter notes didn't land")
        keynote_native.prepare(target, kit)
        for i, sp in enumerate(slides, start=1):
            if sp.get("image"):
                app_ops.add_image(target, i, sp["image"], x=sp.get("image_x"), y=sp.get("image_y"),
                                  width=sp.get("image_width"), **scratch)
            if i in charts:
                c = _mirror_chart(charts[i]) if rtl else charts[i]
                x, y, w, h = kl.place("chart", "chart", data, rtl)  # axis labels are drawn outside the plot area
                app_ops.add_chart(target, i, c["rows"], c["columns"], c["data"], type=c["type"], group_by=c["group_by"],
                                  box=(x + 70, y + 20, w - 70, h - 70), **scratch)
            if i in tables:
                x, y, w, h = kl.place("table", "table", data, rtl)
                row = min(100, h / len(tables[i]["rows"]))
                ktab.add_table(target, i, tables[i]["rows"], header_rows=tables[i]["header_rows"], kit=kit, x=x, y=y, width=w,
                               row_height=round(row, 1), font_size=round(min(38, row * 0.42), 1), **scratch)
            if transition:
                app_ops.set_transition(target, i, transition, **scratch)
        if tables:
            keynote_native.rtl_tables(target)
    except Exception:
        target.unlink(missing_ok=True)
        _cleanup(target)
        raise
    _cleanup(target)
    return {"ok": True, "file": str(target), "theme": created["template"], "slides": len(slides),
            "layouts": [sp["layout"] for sp in specs], "types": kinds, "direction": "rtl" if rtl else "ltr",
            "transition": transition, "kit": kit["name"],
            "left_out": {sp["n"]: sp["left_out"] for sp in specs if sp["left_out"]},  # no place for these in this look
            "charts": {i: {"type": c["type"], "rows": len(c["rows"]), "columns": len(c["columns"])} for i, c in charts.items()},
            "tables": {i: {"rows": len(t["rows"]), "columns": len(t["rows"][0])} for i, t in tables.items()}}


def _mirror_chart(c: dict) -> dict:
    """Categories from right to left, the way an Arabic reader goes through them."""
    if c["type"] == "scatter" or c["type"].startswith(("pie", "horizontal", "stacked_horizontal")):
        return c
    if c["group_by"] == "row":
        return {**c, "columns": c["columns"][::-1], "data": [r[::-1] for r in c["data"]]}
    return {**c, "rows": c["rows"][::-1], "data": c["data"][::-1]}


# Some themes print sample words ("Date", "TEXT") in extra boxes; blank them on a new deck.
_CLEAR_SAMPLES_JS = """    for (const sample of params.samples) {
      doc.slides[sample.n - 1].textItems().forEach(it => {
        try { if (sample.texts.includes(it.objectText().toString())) it.objectText = " "; } catch (e) {}
      });
    }
"""


def _samples(shaped: dict) -> list[dict]:
    """The theme's own words on each slide of a deck nobody has written in yet (slide numbers stay)."""
    out = []
    for i, s in enumerate(shaped["slides"], start=1):
        texts = sorted({it["text"] for it in s.get("items", []) if it["text"].strip() and not it["text"].strip().isdigit()})
        if texts:
            out.append({"n": i, "texts": texts})
    return out


def _content_area(style: dict, slide: int) -> tuple[float, float, float, float] | None:
    """(x, y, width, height) under the slide's title, or None when Keynote didn't report the geometry."""
    w, h = style.get("width"), style.get("height")
    if not w or not h:
        return None
    sl = style["slides"][slide - 1]
    title = (sl.get("title_box") or {}).get("text")
    bottoms = [it["y"] + it["h"] for it in sl["items"]
               if title and it["text"] == title and it.get("y") is not None and it.get("h") is not None]
    top = min(max((max(bottoms) if bottoms else 0.2 * h) + 0.03 * h, 0.2 * h), 0.4 * h)
    return round(0.07 * w), round(top), round(0.86 * w), round(0.92 * h - top)


def _chart_box(style: dict, slide: int) -> tuple[float, float, float, float] | None:
    """The plot area. Keynote draws axis labels outside it, so leave them room on the left and below."""
    area = _content_area(style, slide)
    if area is None:
        return None
    x, y, width, height = area
    side, h = round(0.04 * style["width"]), style["height"]
    return x + side, y + round(0.02 * h), width - side, height - round(0.07 * h)


def _table_place(style: dict, slide: int, rows: int) -> dict:
    """A table takes the full content width, with type and rows sized for the slide."""
    area = _content_area(style, slide)
    if area is None:
        return {}
    x, y, width, height = area
    h = style["height"]
    row = min(0.1 * h, height / rows)
    return {"x": x, "y": y, "width": width, "row_height": round(row, 1), "font_size": round(min(0.036 * h, row * 0.45), 1)}


def _cleanup(target: Path) -> None:
    import shutil

    shutil.rmtree(target.parent / f".{target.name}.build", ignore_errors=True)
