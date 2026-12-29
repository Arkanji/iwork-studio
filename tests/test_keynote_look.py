"""Looks: artwork, layouts and type of a new deck, set in the .key file (no app needed)."""

from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from iwork_studio import app_ops, design, keynote_deck as kd, keynote_io, keynote_look as kl  # noqa: E402
from iwork_studio import keynote_native as kn, keynote_slides as ks, keynote_table as ktab, keynote_theme as kt  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "arabic.key"
LOOKS = sorted(k for k, v in design.KITS.items() if v.get("look"))


@pytest.fixture()
def deck(tmp_path):
    return Path(shutil.copy(FIXTURE, tmp_path / "d.key"))


@pytest.fixture(autouse=True)
def _no_sips(monkeypatch):
    real = kl._plate
    monkeypatch.setattr(kl, "_plate", lambda name, mirrored: real(name, False))


# ── the data ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", LOOKS)
def test_look_data_is_complete(name):
    data = kl.look(name)
    assert set(data["slides"]) == set(kl.TYPES)
    assert len(data["series"]) == 3
    for kind, boxes in data["slides"].items():
        plate = (kl._DIR / boxes["plate"]).read_bytes()
        assert kl._picture_size(plate) == kl.SIZE and len(plate) < 500_000
        assert "title" in boxes
        assert (kind == "number") == ("number" in boxes and kind != "section")
        for role, box in boxes.items():
            if role == "plate":
                continue
            x, y, w, h = box["box"]
            assert x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= kl.SIZE[0] and y + h <= kl.SIZE[1], (kind, role)
            if role not in ("chart", "table"):
                assert box["font"] in data["fonts"] and design._HEX.match(box["color"])
                assert box["size"] >= 24


def test_chart_and_table_slides_share_one_layout():
    for name in LOOKS:
        s = kl.look(name)["slides"]
        assert s["chart"]["plate"] == s["table"]["plate"] and s["chart"]["title"] == s["table"]["title"]


# ── the outline ───────────────────────────────────────────────────────────────


def test_types_are_judged_from_content():
    slides = [{"title": "Growth"}, {"title": "Part one"}, {"title": "Every pilot needs an owner before a model"},
              {"title": "of requests", "number": "87%"}, {"title": "Three moves", "body": ["a", "b"]},
              {"title": "Costs", "chart": {}}, {"title": "Lines", "table": {"rows": [[1]]}},
              {"title": "We ran out", "type": "quote"}, {"title": "Thanks"}]
    slides[5]["chart"] = {"rows": [1]}
    assert kl.slide_types(slides) == ["cover", "section", "statement", "number", "bullets", "chart", "table", "quote", "closing"]
    assert kl.slide_types([{"title": "A"}, {"title": "B", "layout": "Quote"}]) == ["cover", "quote"]


@pytest.mark.parametrize("slide,msg", [({"title": "x", "type": "poster"}, "unknown type"),
                                       ({"title": "x", "type": "chart"}, "needs one"),
                                       ({"title": "x", "type": "bullets", "table": {"rows": [[1]]}}, "a table goes on"),
                                       ({"title": "x", "layout": "Photo"}, "choose a type")])
def test_bad_types(slide, msg):
    with pytest.raises(kl.LookError, match=msg):
        kl.slide_types([{"title": "A"}, slide])


def test_direction_follows_the_titles():
    assert kl.reads_right_to_left([{"title": "النمو 2026"}, {"title": "AI"}]) is True
    assert kl.reads_right_to_left([{"title": "Growth"}, {"title": "النمو", "body": "x"}, {"title": "Costs"}]) is False
    assert kl.reads_right_to_left([{"body": ["خطوة"]}]) is True


def test_specs_carry_small_text_and_mirror_it():
    data = kl.look("manuscript")
    slides = [{"title": "النمو", "body": "عام", "kicker": "في الاستراتيجية", "marker": "مقالة 04"},
              {"title": "Costs", "body": ["Cut", "Price"]}]
    cover, bullets = kl.fill_specs(slides, ["cover", "bullets"], data, True, {"GeezaPro"})
    kicker = next(e for e in cover["extras"] if e["role"] == "kicker")
    x, _, w, _ = data["slides"]["cover"]["kicker"]["box"]
    assert kicker["x"] == 1920 - x - w and kicker["align"] == "end" and kicker["font"] == "GeezaPro"
    assert kicker["rtl"] is True
    assert [e["role"] for e in bullets["extras"]] == ["kicker", "marker"]
    assert bullets["fonts"]["title"]["font"] == "Didot" and "title" not in cover["fonts"]  # English slide in an Arabic deck
    assert bullets["body"] == "Cut\nPrice"


def test_number_slide_puts_the_figure_in_the_body_box():
    data = kl.look("diwan")
    sp = kl.fill_specs([{"title": "من الطلبات", "number": "87%", "body": "بيانات توضيحية"}], ["number"], data, True)[0]
    assert sp["body"] == "87%" and sp["title"] == "من الطلبات" and sp["layout"] == "Big Fact"
    assert [(e["role"], e["text"]) for e in sp["extras"]] == [("note", "بيانات توضيحية")]
    with pytest.raises(kl.LookError, match="needs number"):
        kl.fill_specs([{"title": "x"}], ["number"], data, True)
    assert sp["left_out"] == [] and sp["fonts"] == {}
    words = kl.fill_specs([{"title": "من الطلبات", "number": "3 أيام"}], ["number"], data, True)[0]
    assert words["fonts"]["body"]["font"] == "KufiStandardGK"  # words in the figure need the Arabic face
    assert kl.fill_specs([{"title": "x", "number": 4, "marker": "m"}], ["number"], data, True)[0]["left_out"] == ["marker"]


def test_font_falls_back_to_the_last_choice():
    data = kl.look("ledger")
    box = data["slides"]["cover"]["title"]
    assert kl._type(data, box, True, {"GeezaPro-Bold"})[0] == "GeezaPro-Bold"
    assert kl._type(data, box, True, set())[0] == data["fonts"]["display"]["arabic"][-1]


# ── the file ──────────────────────────────────────────────────────────────────


def _layouts(path):
    d = kn._Deck(path)
    return d, {s.name: s for _, _, s in d.of_type("SlideArchive") if s.name}


@pytest.mark.parametrize("name,rtl", [(n, r) for n in LOOKS for r in (False, True)])
def test_dress_restyles_every_layout(deck, name, rtl):
    kl.dress(deck, name, rtl)
    data = kl.look(name)
    d, layouts = _layouts(deck)
    assert "Closing" in layouts and "Agenda" not in layouts
    with zipfile.ZipFile(deck) as z:
        names = set(z.namelist())
    _, meta = d._package()
    stored = {x.identifier: x.file_name for x in meta.datas}
    for s in layouts.values():
        fill = d.get(s.style)[1].slide_properties.fill
        assert fill.HasField("image") and f"Data/{stored[fill.image.imagedata.identifier]}" in names
    for kind, theme_name in kl.LAYOUTS.items():
        s = layouts[kl._NEW_NAMES.get(theme_name, theme_name)]
        shown = [r.identifier for r in s.owned_drawables]
        for role, ref in (("title", s.titlePlaceholder), ("body", s.bodyPlaceholder)):
            box_role = "number" if kind == "number" and role == "body" else role
            box = data["slides"][kind].get(box_role)
            assert (ref.identifier in shown) == (box is not None)
            if box is None:
                continue
            shape = d.get(ref)[1].super
            g = shape.super.super.geometry
            assert (g.position.x, g.position.y, g.size.width, g.size.height) == pytest.approx(kl.place(kind, box_role, data, rtl))
            corners = [p for e in shape.super.pathsource.bezier_path_source.path.elements for p in e.points]
            assert max(p.x for p in corners) == pytest.approx(g.size.width, abs=.01)
            assert max(p.y for p in corners) == pytest.approx(g.size.height, abs=.01)
            storage = d.get(shape.owned_storage)[1]
            style = d.get(storage.table_para_style.entries[0].object)[1]
            assert style.char_properties.font_name == kl._type(data, box, rtl and box["font"] != "numeral" and box_role != "number", None)[0]
            assert kind == "bullets" or (style.para_properties.first_line_indent, style.para_properties.left_indent) == (0, 0)
            assert d.get(shape.super.style)[1].shape_properties.shrink_to_fit
        assert len(shown) <= 2


def test_dress_changes_layouts_only(deck):
    before = [s["texts"] for s in keynote_io.read_key(deck)["slides"]]
    with zipfile.ZipFile(deck) as z:
        slide = {n: z.read(n) for n in z.namelist() if n.startswith("Index/Slide-")}
    kl.dress(deck, "console", False)
    assert [s["texts"] for s in keynote_io.read_key(deck)["slides"]] == before
    with zipfile.ZipFile(deck) as z:
        assert {n: z.read(n) for n in slide} == slide
        assert len([n for n in z.namelist() if n.startswith("Data/console-")]) == 7  # each picture stored once


def test_every_reference_leads_somewhere(deck):
    """Nothing in the restyled deck points at an object or a picture that isn't there."""
    def missing(path):
        d = kn._Deck(path)
        _, meta = d._package()
        datas = {x.identifier for x in meta.datas}
        lost = set()
        for f in d.files.values():
            for c in f.chunks:
                for a in c.archives:
                    for info in a.header.message_infos:
                        lost |= {r for r in info.object_references if r not in d.objects}
                        lost |= {r for r in info.data_references if r not in datas}
        ids = [a.header.identifier for f in d.files.values() for c in f.chunks for a in c.archives]
        assert len(ids) == len(set(ids)) and max(ids) <= meta.last_object_identifier
        for component in meta.components:
            lost |= {r.object_identifier for r in component.external_references
                     if r.HasField("object_identifier") and r.object_identifier not in d.objects}
        return lost

    before = missing(deck)
    kl.dress(deck, "diwan", False)
    assert missing(deck) == before


def test_dress_clears_the_table_grid(deck):
    kl.dress(deck, "ledger", False)
    d = kn._Deck(deck)
    assert all(not s.table_properties.v_strokes_visible for _, _, s in d.of_type("TableStyleArchive"))
    assert all(s.cell_properties.padding.left == 20 for _, _, s in d.of_type("CellStyleArchive"))
    cells = [s for _, _, s in d.of_type("ParagraphStyleArchive") if s.super.name.startswith("Table Style")]
    assert cells and all(s.para_properties.alignment == kl._ALIGN["natural"] for s in cells)


def test_right_to_left_text_and_chart_colours_after_dressing(deck):
    kl.dress(deck, "majlis", True)
    out = kn.prepare(deck, design.get_kit("majlis"))
    assert out["rtl_paragraphs"] == 2 and out["chart_series_styles"] > 0
    assert kn.chart_palette(design.get_kit("majlis"))[:3] == kl.look("majlis")["series"]


def test_dress_needs_the_theme_it_knows(deck, monkeypatch):
    monkeypatch.setitem(kl.LAYOUTS, "cover", "Poster")
    raw = deck.read_bytes()
    with pytest.raises(kl.LookError, match="Poster"):
        kl.dress(deck, "ledger", False)
    assert deck.read_bytes() == raw


# ── the build ─────────────────────────────────────────────────────────────────


@pytest.fixture()
def builder(tmp_path, monkeypatch):
    state = {"calls": [], "specs": None, "layouts": None, "lose_extra": False}

    def create(path, template=None, *, size=None):
        state["size"] = size
        shutil.copy(FIXTURE, path)
        return {"ok": True, "file": str(path), "template": template}

    def read(path):
        slides = []
        for i, (sp, lay) in enumerate(zip(state["specs"], state["layouts"]), start=1):
            items = [{"text": t} for t in (sp["title"], sp["body"]) if t]
            if state["lose_extra"] is not True:
                items += [{"text": e["text"], "x": e["x"], "y": e["y"] + (state["lose_extra"] or 0)} for e in sp["extras"]]
            slides.append({"slide": i, "layout": lay, "title_box": {"text": sp["title"]}, "body_box": {"text": sp["body"]},
                           "items": [{"index": n, **it} for n, it in enumerate(items)]})
        return {"theme": "Basic White", "layouts": [], "slides": slides, "width": 1920, "height": 1080}

    monkeypatch.setattr(app_ops, "create_document", create)
    monkeypatch.setattr(kl, "installed_fonts", lambda: {"Didot", "GeezaPro"})
    monkeypatch.setattr(kt, "_applescript_op", lambda target, body, args: state.update(layouts=args))
    monkeypatch.setattr(ks, "_jxa", lambda body, params, timeout=None: state.update(specs=params["specs"]) or {"ok": True})
    monkeypatch.setattr(kt, "read_style", read)
    monkeypatch.setattr(ks, "read_slides", lambda path: [{"notes": sp["notes"]} for sp in state["specs"]])
    monkeypatch.setattr(app_ops, "add_chart", lambda *a, **kw: state["calls"].append(("chart", a, kw)))
    monkeypatch.setattr(ktab, "add_table", lambda *a, **kw: state["calls"].append(("table", a, kw)))
    return tmp_path, state


OUTLINE = [{"title": "خدمة أوضح", "body": "تقرير 2026", "kicker": "التقرير السنوي"},
           {"title": "زمن الإنجاز", "chart": {"rows": ["أيام"], "columns": ["1", "2", "3"], "data": [[42, 38, 24]]}},
           {"title": "الخدمات", "table": {"rows": [["الخدمة", "2026"], ["التراخيص", 4], ["المجموع", 9]]}},
           {"title": "شكرًا لكم"}]


def test_build_deck_with_a_look(builder):
    tmp, state = builder
    out = kd.build_deck(tmp / "new.key", OUTLINE, kit="diwan")
    assert out["types"] == ["cover", "chart", "table", "closing"] and out["direction"] == "rtl"
    assert out["layouts"] == state["layouts"] == ["Title", "Title Only", "Title Only", "Closing"]
    assert state["size"] == (1920, 1080)
    (_, chart, kw), (_, _, tkw) = state["calls"]
    assert chart[3] == ["3", "2", "1"] and chart[4] == [[24, 38, 42]]  # read from the right
    x, y, w, h = kw["box"]
    assert x + w <= 1920 and y + h <= 936  # clear of the carved line
    assert tkw["kit"]["look"] == "diwan" and tkw["row_height"] <= 100
    assert not list(tmp.glob(".*"))


def test_build_deck_checks_the_small_text(builder):
    tmp, state = builder
    state["lose_extra"] = True
    with pytest.raises(ks.SlideOpVerificationError, match="kicker"):
        kd.build_deck(tmp / "new.key", OUTLINE, kit="diwan")
    assert not (tmp / "new.key").exists()


def test_build_deck_checks_where_the_small_text_sits(builder):
    tmp, state = builder
    state["lose_extra"] = 40
    with pytest.raises(ks.SlideOpVerificationError, match="kicker sits at"):
        kd.build_deck(tmp / "new.key", OUTLINE, kit="diwan")
    assert not (tmp / "new.key").exists()


def test_build_deck_reports_a_bad_type_before_creating(builder):
    tmp, _ = builder
    with pytest.raises(kd.DeckError, match="unknown type"):
        kd.build_deck(tmp / "new.key", [{"title": "A", "type": "poster"}], kit="launch")
    assert not (tmp / "new.key").exists()


def test_total_row_is_marked():
    kit = design.get_kit("ledger")
    plan = ktab._style_plan([["Line", "2026"], ["Direct", 11], ["Partners", 8], ["Total", 19]], 1, kit)
    assert plan[(3, 0)]["fill"] == kit["colors"]["total"] and plan[(1, 0)]["fill"] == kit["background"]
