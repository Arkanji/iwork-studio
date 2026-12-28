"""Design kits: contrast-checked palettes, Arabic-aware fonts, applied under the write protocol."""

from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from iwork_studio import design, motif, keynote_io, keynote_slides as ks, keynote_theme as kt, numbers_structure as ns  # noqa: E402
from iwork_studio.numbers_format import read_layout  # noqa: E402


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@pytest.mark.parametrize("name", sorted(design.KITS))
def test_every_kit_meets_wcag_aa(name):
    k = design.KITS[name]
    c, bg = k["colors"], k["background"]
    assert design.contrast(c["title"], bg) >= 4.5
    assert design.contrast(c["body"], bg) >= 4.5
    assert design.contrast(c["header_text"], c["header_fill"]) >= 4.5
    assert design.contrast(c.get("table_text", c["body"]), c["band"]) >= 4.5
    assert design.contrast(c.get("subtitle", c["body"]), bg) >= 4.5
    assert k["use_for"]
    assert {"heading", "body", "heading_ar", "body_ar", "family", "family_ar"} <= set(k["fonts"])


def test_numbers_knows_every_kit_family():
    from numbers_parser.model import FONT_FAMILY_TO_NAME

    for k in design.KITS.values():
        assert k["fonts"]["family"] in FONT_FAMILY_TO_NAME and k["fonts"]["family_ar"] in FONT_FAMILY_TO_NAME


def test_twelve_kits_and_two_start_from_arabic():
    kits = design.list_kits()
    presets = [k for k in kits if not k.get("saved")]
    assert len(presets) == 12 and all(k["use_for"] for k in presets)
    assert sum(k["about"].startswith("Arabic first") for k in presets) >= 2


def test_every_kit_font_is_a_font_numbers_lists():
    """All presets use fonts that ship with macOS; a typo in a PostScript name shows up here."""
    for name, k in design.KITS.items():
        for role in ("heading", "body", "heading_ar", "body_ar"):
            assert design._family_of(k["fonts"][role]), (name, role, k["fonts"][role])


def test_contrast_values():
    assert design.contrast("#000000", "#FFFFFF") == 21.0
    assert design.contrast("#777777", "#777777") == 1.0


def test_custom_kit_is_contrast_checked():
    with pytest.raises(design.DesignError, match="contrast"):
        design.get_kit({"colors": {"title": "#EEEEEE"}})
    with pytest.raises(design.DesignError, match="#RRGGBB"):
        design.get_kit({"colors": {"accent": "teal"}})
    k = design.get_kit({"name": "brand", "colors": {"title": "#0B1F3A", "accent": "#2DD4BF"}})
    assert k["colors"]["title"] == "#0B1F3A" and k["fonts"]["family"] == "Helvetica Neue"


def test_custom_kit_subtitle_and_scale():
    k = design.get_kit({"colors": {"subtitle": "#9A3412"}, "scale": {"content": {"title": 60}}})
    assert k["colors"]["subtitle"] == "#9A3412" and k["scale"] == {"content": {"title": 60}}
    with pytest.raises(design.DesignError, match="subtitle"):
        design.get_kit({"colors": {"subtitle": "#FDE68A"}})
    for bad in ({"content": {"title": 300}}, {"content": {"footer": 30}}, {"cover": {"title": 60}}, {"content": {"title": "60"}}):
        with pytest.raises(design.DesignError, match="scale"):
            design.get_kit({"scale": bad})
    # A base's own subtitle is dropped, not refused, when the new background doesn't suit it.
    k = design.get_kit({"base": "ledger", "background": "#000000", "colors": {"title": "#FFFFFF", "body": "#CBD5E1"}})
    assert "subtitle" not in k["colors"] and k["scale"]


def test_unknown_kit():
    with pytest.raises(design.DesignError, match="unknown kit"):
        design.get_kit("neon")


@pytest.fixture()
def table(tmp_path):
    p = tmp_path / "t.numbers"
    ns.create(p, [{"name": "S", "tables": [{"name": "T", "rows": [
        ["المنطقة", "Revenue", "Growth"], ["الرياض", 1200, 0.1], ["Jeddah", 950.5, 0.2], ["الدمام", 700, 0.3]]}]}])
    return p


def test_numbers_design_applied(table):
    out = design.apply_to_numbers(table, "banking")
    assert out["number_columns"] == ["B", "C"] and Path(out["backup"]).exists()
    cells = {c["ref"]: c for c in read_layout(table)["cells"]}
    assert cells["B1"]["style"]["bold"] and cells["B1"]["style"]["bg_color"] == "#1e3a8a"
    assert cells["A2"]["style"]["font_name"] == "Damascus"  # Arabic cell → Arabic family
    assert cells["A3"]["style"]["font_name"] == "Avenir Next" and cells["A3"]["style"]["bg_color"] == "#f8fafc"
    assert cells["B2"]["style"]["align"] == "right"
    assert [cells[r]["value"] for r in ("A2", "B2", "C3")] == ["الرياض", 1200, 0.2]  # values untouched


def test_numbers_design_no_banding(table):
    design.apply_to_numbers(table, "executive", banding=False)
    cells = {c["ref"]: c for c in read_layout(table)["cells"]}
    assert "bg_color" not in cells["A3"]["style"]


# ── Keynote (app stubbed) ────────────────────────────────────────────────────

def _item(i, text, y, area, font="Helvetica", size=30.0, color="#000000"):
    return {"index": i, "text": text, "font": font, "size": size, "color": color, "y": y, "area": area}


STYLE = {"theme": "Basic White", "layouts": ["Title", "Title & Bullets"], "slides": [
    {"slide": 1, "layout": "Title", "items": [_item(0, "شمس", 300, 9000), _item(1, "Clean energy for every home", 420, 5000)]},
    {"slide": 2, "layout": "Title & Bullets", "items": [_item(0, "Growth\rScale", 600, 90000), _item(1, "Plan", 40, 8000)]},
]}


def _designed(kit="executive", break_font=False):
    k = design.get_kit(kit)
    a = copy.deepcopy(STYLE)
    fill = {(1, 0): ("GeezaPro-Bold", 88, "title"), (1, 1): ("HelveticaNeue", 32, "body"),
            (2, 0): ("HelveticaNeue", 28, "body"), (2, 1): ("HelveticaNeue-Bold", 52, "title")}
    for s in a["slides"]:
        for it in s["items"]:
            f, size, role = fill[(s["slide"], it["index"])]
            it.update(font=f, size=float(size), color=k["colors"][role].lower())
    if break_font:
        a["slides"][1]["items"][1]["font"] = "Helvetica"
    return a


@pytest.fixture()
def deck(tmp_path, monkeypatch):
    d = tmp_path / "d.key"
    d.write_bytes((REPO / "tests" / "fixtures" / "arabic.key").read_bytes())
    state = {"after": None, "reads": 0, "params": None}

    def read(path):
        state["reads"] += 1
        return copy.deepcopy(STYLE if state["reads"] == 1 else state["after"])

    def jxa(body, params, timeout=None):
        state["params"] = params
        Path(params["path"]).write_bytes(b"app wrote this")
        return {"ok": True}

    monkeypatch.delenv("IWORK_STUDIO_DISABLE_SLIDE_OPS", raising=False)
    monkeypatch.setattr(kt, "read_style", read)
    monkeypatch.setattr(ks, "_jxa", jxa)
    monkeypatch.setattr(keynote_io, "read_key", lambda p: {})
    return d, state


def test_keynote_design_ok(deck):
    d, state = deck
    state["after"] = _designed()
    out = design.apply_to_keynote(d, "executive", set_theme=False)
    assert out["ok"] and out["text_boxes"] == 4
    sp1, sp2 = state["params"]["specs"]
    assert sp1["title_ar"] == {"font": "GeezaPro-Bold", "size": 88, "rgb": kt._rgb16("#0F172A")}  # title slide
    assert sp2["title_lat"]["font"] == "HelveticaNeue-Bold" and sp2["title_lat"]["size"] == 52
    assert sp2["body_lat"]["size"] == 28 and sp2["other_lat"]["size"] is None


def test_keynote_design_uses_the_kits_subtitle_and_scale(deck):
    d, state = deck
    kit = {"colors": {"subtitle": "#9A3412"}, "scale": {"title_slide": {"title": 120}, "content": {"title": 60}}}
    a = _designed()
    a["slides"][0]["items"][0]["size"], a["slides"][1]["items"][1]["size"] = 120.0, 60.0
    a["slides"][0]["items"][1]["color"] = "#9a3412"
    state["after"] = a
    assert design.apply_to_keynote(d, kit, set_theme=False)["ok"]
    cover, content = state["params"]["specs"]
    assert cover["title_ar"]["size"] == 120 and content["title_lat"]["size"] == 60
    assert cover["body_lat"] == {"font": "HelveticaNeue", "size": 32, "rgb": kt._rgb16("#9A3412")}
    assert content["body_lat"]["rgb"] == kt._rgb16("#334155") and content["body_lat"]["size"] == 28


def test_keynote_design_survives_text_box_reordering(deck):
    d, state = deck
    a = _designed()
    for sl in a["slides"]:  # Keynote lists the boxes in another order next session (trap L4)
        sl["items"].reverse()
        for n, it in enumerate(sl["items"]):
            it["index"] = n
    state["after"] = a
    assert design.apply_to_keynote(d, "executive", set_theme=False)["ok"]


def test_keynote_design_missing_font_rolls_back(deck):
    d, state = deck
    before = _sha(d)
    state["after"] = _designed(break_font=True)
    with pytest.raises(ks.SlideOpVerificationError, match="installed"):
        design.apply_to_keynote(d, "executive", set_theme=False)
    assert _sha(d) == before


def test_keynote_design_text_change_rolls_back(deck):
    d, state = deck
    before = _sha(d)
    a = _designed()
    a["slides"][1]["items"][0]["text"] = "lost"
    state["after"] = a
    with pytest.raises(ks.SlideOpVerificationError):
        design.apply_to_keynote(d, "executive", set_theme=False)
    assert _sha(d) == before


@pytest.mark.aqua
def test_live_designed_deck(tmp_path):
    from iwork_studio import keynote_deck

    out = keynote_deck.build_deck(tmp_path / "designed.key", [
        {"title": "شمس", "body": "طاقة نظيفة لكل بيت"},
        {"title": "Why now", "body": ["Clean energy for every home", "Built to last", "Affordable for all"]},
    ], kit="midnight")
    assert out["ok"] and out["kit"] == "midnight"
    # The kit comes back out of the deck it designed.
    got = design.extract_kit(tmp_path / "designed.key")["kit"]
    want = design.get_kit("midnight")
    assert got["background"] == "#000000" and got["colors"]["title"] == want["colors"]["title"].upper()
    assert got["fonts"]["heading"] == want["fonts"]["heading"] and got["fonts"]["heading_ar"] == want["fonts"]["heading_ar"]


@pytest.mark.aqua
def test_live_designed_table(table):
    assert design.apply_to_numbers(table, "teal")["ok"]


def _with_boxes(a, title_font="HelveticaNeue-Bold"):
    """Keynote reports its own title/body boxes (the normal case on a Mac)."""
    k = design.get_kit("executive")
    a["slides"][1]["title_box"] = {"text": "Plan", "font": title_font, "size": 52.0, "color": k["colors"]["title"].lower()}
    a["slides"][1]["body_box"] = {"text": "Growth\rScale", "font": "HelveticaNeue", "size": 28.0,
                                  "color": k["colors"]["body"].lower()}
    return a


def test_keynote_design_checks_keynotes_own_boxes(deck):
    d, state = deck
    state["after"] = _with_boxes(_designed())
    assert design.apply_to_keynote(d, "executive", set_theme=False)["ok"]


def test_keynote_design_title_box_wrong_rolls_back(deck):
    d, state = deck
    before = _sha(d)
    state["after"] = _with_boxes(_designed(), title_font="Helvetica")
    with pytest.raises(ks.SlideOpVerificationError, match="title"):
        design.apply_to_keynote(d, "executive", set_theme=False)
    assert _sha(d) == before


# ── Brand kits: extract from your own file, save by name ──────────────────────


@pytest.fixture()
def kits_dir(tmp_path, monkeypatch):
    d = tmp_path / "kits"
    monkeypatch.setenv("IWORK_STUDIO_KITS_DIR", str(d))
    return d


def test_extract_kit_from_styled_table(table, kits_dir):
    design.apply_to_numbers(table, "banking")
    before = _sha(table)
    out = design.extract_kit(table, name="Brand")
    k = out["kit"]
    assert _sha(table) == before  # the file is never changed
    assert k["colors"]["header_fill"] == "#1E3A8A" and k["colors"]["title"] == "#1E3A8A"
    assert k["fonts"]["family"] == "Avenir Next" and k["fonts"]["family_ar"] == "Damascus"
    assert k["fonts"]["heading"].startswith("AvenirNext") and "Bold" in k["fonts"]["heading"]
    assert out["contrast_ok"] and not out["notes"]
    assert design.contrast(k["colors"]["header_text"], k["colors"]["header_fill"]) >= 4.5


def test_extracted_kit_saves_and_applies_by_name(table, kits_dir):
    design.apply_to_numbers(table, "teal")
    out = design.extract_kit(table, name="Acme", save=True)
    assert Path(out["saved"]).parent == kits_dir
    assert "Acme" in [k["name"] for k in design.list_kits() if k.get("saved")]
    applied = design.apply_to_numbers(table, "Acme")
    assert applied["kit"] == "Acme"


def test_save_kit_never_overwrites_or_shadows_presets(kits_dir):
    kit = {"colors": {"title": "#0B1F3A", "accent": "#2DD4BF"}}
    design.save_kit("Brand", kit)
    with pytest.raises(design.DesignError, match="already saved"):
        design.save_kit("Brand", kit)
    design.save_kit("Brand", {"colors": {"title": "#1E3A8A"}}, overwrite=True)
    assert design.get_kit("Brand")["colors"]["title"] == "#1E3A8A"
    with pytest.raises(design.DesignError, match="preset"):
        design.save_kit("Banking", kit)
    with pytest.raises(design.DesignError, match="kit name"):
        design.save_kit("../evil", kit)


def test_saved_kit_keeps_its_scale(kits_dir):
    design.save_kit("Loud", {"base": "launch"})
    assert design.get_kit("Loud")["scale"] == design.KITS["launch"]["scale"]


def test_save_kit_checks_contrast(kits_dir):
    with pytest.raises(design.DesignError, match="contrast"):
        design.save_kit("Pale", {"colors": {"title": "#EEEEEE"}})
    assert not list(kits_dir.glob("*.json")) if kits_dir.exists() else True


def test_delete_kit_returns_contents(kits_dir):
    design.save_kit("Brand", {"colors": {"title": "#0B1F3A"}})
    out = design.delete_kit("Brand")
    assert out["kit"]["colors"]["title"] == "#0B1F3A"
    with pytest.raises(design.DesignError, match="unknown kit"):
        design.get_kit("Brand")
    with pytest.raises(design.DesignError, match="no saved kit"):
        design.delete_kit("Brand")


def test_damaged_saved_kit_is_skipped(kits_dir):
    kits_dir.mkdir()
    (kits_dir / "broken.json").write_text("{not json")
    assert [k["name"] for k in design.list_kits()] == sorted(design.KITS, key=list(design.KITS).index)


def test_custom_kit_base_preset():
    k = design.get_kit({"base": "midnight", "colors": {"accent": "#22D3EE"}})
    assert k["background"] == "#000000" and k["colors"]["title"] == "#F8FAFC"
    with pytest.raises(design.DesignError, match="base kit"):
        design.get_kit({"base": "neon"})


def test_extract_kit_from_deck(monkeypatch, tmp_path, kits_dir):
    d = tmp_path / "d.key"
    d.write_bytes(b"deck")
    style = {"theme": "Basic Black", "slides": [
        {"slide": 1, "items": [], "title_box": {"text": "Acme", "font": "AvenirNext-Bold", "size": 80, "color": "#ffffff"},
         "body_box": {"text": "Clean energy for every home", "font": "AvenirNext-Regular", "size": 30, "color": "#cbd5e1"}},
        {"slide": 2, "items": [_item(3, "Note", 900, 100, font="AvenirNext-Regular", color="#34d399")],
         "title_box": {"text": "شمس", "font": "DamascusBold", "size": 52, "color": "#ffffff"},
         "body_box": {"text": "طاقة نظيفة", "font": "Damascus", "size": 28, "color": "#cbd5e1"}},
    ]}
    monkeypatch.setattr(kt, "read_style", lambda p: copy.deepcopy(style))
    out = design.extract_kit(d)
    k = out["kit"]
    assert k["background"] == "#000000" and k["base"] == "midnight" and k["theme"] == "Basic Black"
    assert k["colors"]["title"] == "#FFFFFF" and k["colors"]["accent"] == "#34D399"
    assert k["fonts"]["heading"] == "AvenirNext-Bold" and k["fonts"]["heading_ar"] == "DamascusBold"
    assert k["fonts"]["family"] == "Avenir Next" and k["fonts"]["family_ar"] == "Damascus"
    assert any("background judged" in n for n in out["notes"]) and out["contrast_ok"]
    assert design.contrast(k["colors"]["header_text"], k["colors"]["header_fill"]) >= 4.5


def test_extract_kit_rejects_other_files(tmp_path):
    p = tmp_path / "x.pages"
    p.write_bytes(b"")
    with pytest.raises(design.DesignError, match=".key or .numbers"):
        design.extract_kit(p)


def test_keynote_design_scales_type_to_deck_height(deck):
    d, state = deck
    narrow = copy.deepcopy(STYLE)
    narrow["width"], narrow["height"] = 1024, 768
    k = design.get_kit("executive")
    after = _designed()
    for sl in after["slides"]:
        for it in sl["items"]:
            it["size"] = float(round(it["size"] * 768 / 1080))
    after["width"], after["height"] = 1024, 768
    reads = {"n": 0}

    def read(path):
        reads["n"] += 1
        return copy.deepcopy(narrow if reads["n"] == 1 else after)

    import iwork_studio.keynote_theme as ktm
    ktm_read = ktm.read_style
    ktm.read_style = read
    try:
        design.apply_to_keynote(d, "executive", set_theme=False)
    finally:
        ktm.read_style = ktm_read
    sizes = {sp["title_lat"]["size"] for sp in state["params"]["specs"]}
    assert sizes == {63, 37} and k  # 88 → 63 on the title slide, 52 → 37 on content slides


# ── motifs ───────────────────────────────────────────────────────────────────


def _pixels(png: bytes):
    import struct
    import zlib

    w, h = struct.unpack(">II", png[16:24])
    size = struct.unpack(">I", png[33:37])[0]
    raw = zlib.decompress(png[41:41 + size])
    return w, h, lambda x, y: tuple(raw[y * (w * 4 + 1) + 1 + x * 4:][:4])


@pytest.mark.parametrize("style", sorted(motif.STYLES))
def test_motif_png_is_valid_and_reaches_the_bottom(style):
    data = motif.png(style, 200, 60, "#14532D", "#C9A227", unit=40)
    assert data.startswith(b"\x89PNG") and data.endswith(b"IEND\xaeB`\x82")
    w, h, at = _pixels(data)
    assert (w, h) == (200, 60)
    assert any(at(x, h - 5)[3] == 255 for x in range(w))


def _box(text, y, h):
    return {"text": text, "x": 50, "y": y, "w": 900, "h": h}


def test_motif_keeps_clear_of_text():
    cover = {"slide": 1, "items": [_box("Title", 146, 260), _box("Sub", 402, 115), _box("", 682, 36)]}
    y, h = motif.layout(cover, 1024, 768, True)
    assert y > 517 and y + h == 768
    cover["items"].append(_box("Author", 690, 40))
    assert motif.layout(cover, 1024, 768, True) is None  # no room under the text
    assert motif.layout({"items": [_box("T", 60, 80)]}, 1024, 768, False) == (0.0, 11)
    assert motif.layout({"items": [_box("T", 2, 80)]}, 1024, 768, False) is None
    assert motif.layout({"items": [{"text": "T"}]}, 1024, 768, True) is None  # position unknown


def test_add_motif_places_and_checks(tmp_path, monkeypatch):
    d = tmp_path / "d.key"
    d.write_bytes((REPO / "tests" / "fixtures" / "arabic.key").read_bytes())
    before_bytes = d.read_bytes()
    style = {"width": 1024, "height": 768, "slides": [
        {"slide": 1, "layout": "Title", "images": 0, "items": [_item(0, "T", 100, 10) | {"w": 900, "h": 200}]},
        {"slide": 2, "layout": "Title - Top", "images": 1, "items": [_item(0, "U", 50, 10) | {"w": 900, "h": 80}]}]}
    state = {"done": False, "land": True}

    def read(p):
        st = copy.deepcopy(style)
        if state["done"] and state["land"]:
            for s in st["slides"]:
                s["images"] += 1
        return st

    def jxa(body, params, timeout=None):
        state["done"], state["places"] = True, params["places"]
        assert all(Path(p["image"]).is_file() for p in params["places"])
        Path(params["path"]).write_bytes(b"app wrote this")
        return {"ok": True}

    monkeypatch.setattr(kt, "read_style", read)
    monkeypatch.setattr(ks, "_jxa", jxa)
    monkeypatch.setattr(keynote_io, "read_key", lambda p: {})
    assert design.add_motif(d, "executive") is None  # no motif: nothing opened or written
    assert design.add_motif(d, "diwan")["slides"] == [1, 2]
    assert state["places"][0]["y"] > 300 and state["places"][1]["y"] == 0  # "Title - Top" isn't a cover
    d.write_bytes(before_bytes)
    state.update(done=False, land=False)
    with pytest.raises(ks.SlideOpVerificationError, match="images"):
        design.add_motif(d, "diwan")
    assert d.read_bytes() == before_bytes


def test_custom_kit_motif_and_arabic_scale():
    k = design.get_kit({"motif": {"style": "solid", "color": "#0055AA"}, "arabic_scale": 1.2})
    assert k["motif"]["color"] == "#0055AA" and k["arabic_scale"] == 1.2
    assert "motif" not in design.get_kit({"base": "diwan"})  # a preset's pattern isn't your brand's
    assert "arabic_scale" not in design.get_kit({"base": "majlis", "fonts": {"heading_ar": "GeezaPro-Bold"}})
    for bad in ({"motif": {"style": "neon", "color": "#000000"}}, {"motif": {"style": "solid", "color": "red"}},
                {"arabic_scale": 3}):
        with pytest.raises(design.DesignError):
            design.get_kit(bad)
