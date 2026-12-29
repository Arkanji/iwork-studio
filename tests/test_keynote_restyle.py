"""Restyling a deck that already exists into a kit's own look (no app: Keynote is played by the file)."""

from __future__ import annotations

import shutil
import sys
from collections import Counter
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from iwork_studio import design, keynote_look as kl, keynote_native as kn, keynote_restyle as kr  # noqa: E402
from iwork_studio import keynote_slides as ks, keynote_theme as kt  # noqa: E402

FIXTURES = REPO / "tests" / "fixtures"
LOOKS = sorted(k for k, v in design.KITS.items() if v.get("look"))


def slide(title="", body="", layout="Title & Bullets", loose=(), data=(), other=(), y=None):
    return {"layout": layout, "template": 1, "title": title, "body": body, "loose": list(loose),
            "loose_y": list(y or [500] * len(loose)), "data": list(data), "other": Counter(other), "notes": "",
            "boxes": {r: (76.0, 100.0 + 200 * n, 800.0, 150.0) for n, r in enumerate(("title", "body")) if (title, body)[n]}}


def plan(*slides, kit="ledger", size=(1920, 1080), **kw):
    return kr.plan_slides({"size": size, "slides": list(slides)}, kl.look(kit), None, **kw)


# ── which layout each slide gets ──────────────────────────────────────────────


def test_slides_move_to_the_layout_that_fits():
    specs = plan(slide("A clearer service", "Report 2026", "Title"),
                 slide("What got better", layout="Section"),
                 slide("Three steps", "One\nTwo\nThree"),
                 slide("Waiting time fell", layout="Title Only", data=["chart"]),
                 slide("The numbers", layout="Title Only", data=["table"]),
                 slide(body="87%", layout="Big Fact", loose=["of requests"]),
                 slide(body="A good service needs no manual", layout="Statement"),
                 slide(body="It took three days", layout="Quote", loose=["A visitor"]),
                 slide("Thank you", "report@example.com", "Title"))
    assert [s["type"] for s in specs] == ["cover", "section", "bullets", "chart", "table", "number", "statement", "quote", "closing"]
    assert [s["layout"] for s in specs] == ["Title", "Section", "Title & Bullets", "Title Only", "Title Only", "Big Fact",
                                            "Statement", "Quote", "Closing"]
    assert specs[5]["loose"][0]["place"] == "title" and specs[5]["boxes"]["body"]["size"] == 250
    assert specs[6]["say"] == "A good service needs no manual" and set(specs[6]["boxes"]) == {"title"}
    assert specs[7]["loose"][0]["place"] == "body"
    assert specs[3]["data"]["kind"] == "chart" and specs[3]["data"]["w"] == 1600


@pytest.mark.parametrize("s,why", [(slide("Team", "Us", other=["ImageArchive"]), "pictures"),
                                   (slide("Two", data=["chart", "table"]), "several"),
                                   (slide("Mix", "Some\ntext", data=["chart"]), "beside its chart"),
                                   (slide("Many", "a\nb", loose=["x", "y", "z", "w"]), "no place"),
                                   (slide("Same", "a\nb", loose=["Same"]), "no place"),
                                   (slide(), "no title or body")])
def test_slides_arranged_by_hand_keep_their_arrangement(s, why):
    spec = plan(slide("Cover"), s)[1]
    assert spec["type"] is None and why in spec["why"]
    for role, box in spec["boxes"].items():
        assert (box["x"], box["y"], box["w"], box["h"]) == s["boxes"][role]


def test_a_kept_slide_leaves_the_designed_layouts_but_not_the_photo_ones():
    pic = ["ImageArchive"]
    specs = plan(slide("A", "b", "Title", other=pic), slide("A", layout="Statement", other=pic),
                 slide(body="b", layout="Quote", other=pic), slide(layout="Title", other=pic),
                 slide("A", "b", "Title & Photo", other=pic), sizes=[{"title": 44.0, "body": None}] + [{}] * 4)
    assert [s["layout"] for s in specs] == ["Title & Bullets", "Title Only", "Bullets", "Blank", None]
    assert "x" not in specs[4]["boxes"]["title"]
    assert specs[0]["boxes"]["title"]["size"] == 44.0 and specs[0]["boxes"]["body"]["size"] == 58 * 1  # its own size, else the kit's


def test_every_kit_has_a_place_for_every_planned_slide():
    deck = [slide("Cover", "Sub", "Title"), slide("Part", layout="Section"), slide("T", "a\nb"), slide("C", data=["chart"]),
            slide("T", data=["table"]), slide(body="4", layout="Big Fact", loose=["days"]), slide(body="S", layout="Statement"),
            slide(body="Q", layout="Quote", loose=["Who"]), slide("Bye", "x", "Title")]
    for name in LOOKS:
        for size in ((1920, 1080), (1024, 768)):
            for spec in plan(*deck, kit=name, size=size):
                assert spec["type"], (name, spec)
                for b in [*spec["boxes"].values(), *spec["loose"], *([spec["data"]] if spec["data"] else [])]:
                    assert b["x"] >= 0 and b["x"] + b["w"] <= size[0] + .2 and b["y"] + b["h"] <= size[1] + .2


def test_a_deck_from_another_kit_keeps_its_small_text_in_place():
    s = slide("Growth", "2026", "Title", loose=["Edition", "Annual report"], y=[900, 40])
    spec = plan(s, kit="diwan")[0]
    assert {w["text"]: w["place"] for w in spec["loose"]} == {"Edition": "marker", "Annual report": "kicker"}
    part = plan(slide("C"), slide("Part", layout="Section", loose=["2"]), slide("End"), kit="console")[1]
    assert part["loose"][0]["place"] == "number" and part["loose"][0]["align"] == "end"


def test_restyled_text_is_larger_than_the_plain_themes_on_4_3():
    """The plain result that started this: 28 pt bullets on a 1080-high slide."""
    for name in LOOKS:
        body = plan(slide("C"), slide("T", "a\nb"), slide("E"), kit=name, size=(1024, 768))[1]["boxes"]["body"]
        assert body["size"] >= 1.5 * 28 * 768 / 1080


# ── the file ──────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _mac(monkeypatch):
    real = kl._plate
    monkeypatch.setattr(kl, "_plate", lambda name, mirrored: real(name, False))
    monkeypatch.setattr(kl, "installed_fonts", lambda: None)
    monkeypatch.delenv("IWORK_STUDIO_DISABLE_SLIDE_OPS", raising=False)


def test_dress_fits_the_design_to_a_4_3_deck_and_can_be_done_twice(tmp_path):
    deck = Path(shutil.copy(FIXTURES / "arabic.key", tmp_path / "d.key"))
    kl.dress(deck, "console", False, size=(1024, 768))
    kl.dress(deck, "ledger", False, size=(1024, 768))
    d = kn._Deck(deck)
    assert kr.read_shape(deck)["size"] == (1024, 768)
    layouts = {s.name: s for _, _, s in d.of_type("SlideArchive") if s.name}
    assert "Closing" in layouts and "Agenda" not in layouts
    cover = layouts["Title"]
    fill = d.get(cover.style)[1].slide_properties.fill.image
    assert fill.technique == fill.DESCRIPTOR.fields_by_name["technique"].enum_type.values_by_name["Stretch"].number
    g = d.get(cover.titlePlaceholder)[1].super.super.super.geometry
    x, y, w, h = kl.look("ledger")["slides"]["cover"]["title"]["box"]
    assert (g.position.x, g.position.y, g.size.width, g.size.height) == pytest.approx(
        (x * 1024 / 1920, y * 768 / 1080, w * 1024 / 1920, h * 768 / 1080))


class Keynote:
    """Plays the app on the file: layouts, text styles and positions, the way the scripts ask for them."""

    def __init__(self, monkeypatch):
        self.style: dict = {}
        self.theme, self.break_with, self.calls = "Basic White", None, []
        monkeypatch.setattr(kt, "read_style", self.read)
        monkeypatch.setattr(kt, "_applescript_op", self.layouts)
        monkeypatch.setattr(ks, "_jxa", self.run)
        monkeypatch.setattr(kt, "list_themes", lambda: ["Basic White", "Basic Black"])
        monkeypatch.setattr(kt, "set_theme", self.set_theme)

    def set_theme(self, path, theme, **kw):
        self.calls.append("theme")
        self.theme = theme

    def read(self, path):
        shape = kr.read_shape(path)
        slides = []
        for i, s in enumerate(shape["slides"], start=1):
            box = {r: ({"text": s[r], "size": 40.0, **self.style.get((i, r), {})} if s[r] else None) for r in ("title", "body")}
            slides.append({"slide": i, "layout": s["layout"], "items": [], "title_box": box["title"], "body_box": box["body"],
                           "charts": s["data"].count("chart"), "tables": [], "images": 0})
        names = list(kl.layout_ids(path))
        return {"theme": self.theme, "layouts": names, "slides": slides, "width": shape["size"][0], "height": shape["size"][1]}

    def layouts(self, path, body, args):
        self.calls.append(("layouts", list(args)))
        ids, d = kl.layout_ids(path), kn._Deck(path)
        slides = [d.get(d.get(r)[1].slide)[1] for r in next(d.of_type("ShowArchive"))[2].slideTree.slides]
        for n, name in zip(args[::2], args[1::2]):
            slides[n - 1].template_slide.identifier = ids[name]
        self.write(d)

    def run(self, body, params, timeout=None):
        self.calls.append("style")
        for sp in params["specs"]:
            for role, w in sp["boxes"].items():
                self.style[(sp["n"], role)] = {"font": w["font"], "size": w["size"], "color": w["color"].lower()}
        if self.break_with:
            self.break_with(Path(params["path"]))
        return {"ok": True}

    @staticmethod
    def write(d):
        """Save every slide, charts or not: the app may."""
        import zipfile

        with zipfile.ZipFile(d.path) as z:
            parts = {i.filename: z.read(i) for i in z.infolist()}
        for name, f in d.files.items():
            if "/Slide-" in name:
                parts[name] = f.to_buffer()
        with zipfile.ZipFile(d.path, "w") as z:
            for name, blob in parts.items():
                z.writestr(name, blob)


@pytest.fixture(params=["arabic.key", "chart.key"])
def deck(request, tmp_path, monkeypatch):
    return Path(shutil.copy(FIXTURES / request.param, tmp_path / "deck.key")), Keynote(monkeypatch)


def test_restyle_uses_the_kits_layouts_and_keeps_everything_else(deck):
    path, app = deck
    before = path.read_bytes()
    shape = kr.read_shape(path)
    out = design.apply_to_keynote(path, "diwan")
    assert out["ok"] and out["direction"] == "rtl" and "theme_set_to" not in out and "theme" not in app.calls
    assert Path(out["backup"]).read_bytes() == before
    after = kr.read_shape(path)
    assert kr._signature(shape) == kr._signature(after)
    d = kn._Deck(path)
    s = d.get(d.get(next(d.of_type("ShowArchive"))[2].slideTree.slides[0])[1].slide)[1]
    layout = d.get(s.template_slide)[1]
    assert d.get(layout.style)[1].slide_properties.fill.HasField("image")
    if "chart" in shape["slides"][0]["data"]:
        assert out["types"] == {1: "chart"} and after["slides"][0]["layout"] == "Title Only"
    assert not list(path.parent.glob(".*.restyle"))


def test_another_theme_is_swapped_first(deck):
    path, app = deck
    app.theme = "Modern Portfolio"
    assert design.apply_to_keynote(path, "ledger")["theme_set_to"] == "Basic White"
    assert app.calls[0] == "theme"


def test_each_slide_goes_through_another_layout_first(deck):
    path, app = deck
    design.apply_to_keynote(path, "launch")
    args = next(c[1] for c in app.calls if c[0] == "layouts")
    half = len(args) // 2
    assert all(a != b for a, b in zip(args[1:half:2], args[half + 1::2]))


def test_a_lost_word_leaves_the_deck_untouched(deck):
    path, app = deck

    def lose(p):
        d = kn._Deck(p)
        for _, name, st in d.of_type("StorageArchive"):
            if "/Slide-" in name and "".join(st.text).strip():
                st.text[0] = "gone"
        Keynote.write(d)

    app.break_with = lose
    before = path.read_bytes()
    with pytest.raises(ks.SlideOpVerificationError, match="text changed"):
        design.apply_to_keynote(path, "diwan")
    assert path.read_bytes() == before and not list(path.parent.glob(".*.restyle"))


def test_a_deck_changed_meanwhile_is_not_overwritten(deck):
    path, app = deck
    app.break_with = lambda p: path.write_bytes(b"someone else's save")
    with pytest.raises(ks.SlideOpVerificationError, match="meanwhile"):
        design.apply_to_keynote(path, "diwan")
    assert path.read_bytes() == b"someone else's save"


def test_keeping_the_theme_keeps_the_old_route(deck, monkeypatch):
    path, _ = deck
    monkeypatch.setattr(kr, "restyle", lambda *a, **kw: pytest.fail("the deck's own artwork was asked for"))
    monkeypatch.setattr(kt, "_run", lambda *a, **kw: {"ok": True})
    assert design.apply_to_keynote(path, "diwan", set_theme=False)["ok"]


def test_tables_get_the_kit_and_their_place(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(kt, "_applescript_op", lambda p, body, args: seen.update(body=body, args=args))
    monkeypatch.setattr(ks, "_jxa", lambda *a, **kw: {"cells": [[{"font": "x"}] * 2] * 3})
    spec = plan(slide("C"), slide("Costs", data=["table"]))
    values = [["Line", "2026"], ["Direct", 11], ["Total", 11]]
    missed = kr._style_tables(tmp_path / "d.key", spec, [[], [{"rows": 3, "cols": 2, "header_rows": 1, "values": values}]],
                              design.get_kit("ledger"), 1)
    assert missed == [2]  # what didn't land is reported, never hidden
    assert "tell table 1 of slide 2" in seen["body"] and "set width to 1600" in seen["body"]
    assert "item 2 of argv" in seen["body"] and seen["args"][0] == "BigCaslon-Medium"


# ── the plain kits ────────────────────────────────────────────────────────────


def test_plain_kits_never_shrink_a_decks_text(monkeypatch, tmp_path):
    style = {"theme": "Basic White", "height": 768, "layouts": [], "slides": [
        {"slide": 1, "layout": "Title", "items": [], "title_box": {"text": "A", "size": 82.0}, "body_box": None},
        {"slide": 2, "layout": "Title & Bullets", "items": [], "title_box": {"text": "B", "size": 60.0},
         "body_box": {"text": "x", "size": 200.0}}]}
    got = {}

    def run(path, op, planner, **kw):
        got["specs"] = planner(style)[1]["specs"]
        return {"ok": True}

    monkeypatch.setattr(kt, "read_style", lambda p: style)
    monkeypatch.setattr(kt, "_run", run)
    design.apply_to_keynote(tmp_path / "d.key", "executive")
    one, two = got["specs"]
    assert one["title_lat"]["size"] == 82 and two["title_lat"]["size"] == 60
    assert two["body_lat"]["size"] == 36  # up to a limit: 200 pt bullets aren't kept
    design.apply_to_keynote(tmp_path / "d.key", "executive", set_theme=False, new_deck=True)
    assert got["specs"][1]["title_lat"]["size"] == 37
