"""Text direction and chart colours, set in the .key file (no app needed)."""

from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from iwork_studio import design, keynote_io, keynote_native as kn  # noqa: E402

FIXTURES = REPO / "tests" / "fixtures"


@pytest.fixture()
def deck(tmp_path):
    return Path(shutil.copy(FIXTURES / "arabic.key", tmp_path / "d.key"))


def _texts(path):
    return [s["texts"] for s in keynote_io.read_key(path)["slides"]]


def _directions(path):
    return {"".join(o.text): [(e.character_index, e.first) for e in o.table_para_bidi.entries]
            for _, name, o in kn._Deck(path).of_type("StorageArchive") if name.startswith("Index/Slide")}


@pytest.mark.parametrize("text,rtl", [("النمو 2026", True), ("2026 النمو", True), ("AI يغيّر العمل", True),
                                      ("Growth of النمو", False),
                                      ("Growth", False), ("2026", False), ("", False)])
def test_direction_follows_most_of_the_letters(text, rtl):
    assert kn.reads_rtl(text) is rtl


def test_only_arabic_paragraphs_turn(deck):
    before = _texts(deck)
    assert kn.prepare(deck)["rtl_paragraphs"] == 2
    got = _directions(deck)
    assert got["عرض تجريبي"] == [(0, 1)]
    assert got["مرحباً بكم في التحليل\rEnglish bullet"] == [(0, 1), (22, 0)]
    assert _texts(deck) == before
    assert not list(deck.parent.glob("*.tmp")) and not list(deck.parent.glob(".*.tmp"))


def test_untouched_parts_are_copied_byte_for_byte(deck):
    with zipfile.ZipFile(deck) as z:
        before = {n: z.read(n) for n in z.namelist()}
    kn.prepare(deck)
    with zipfile.ZipFile(deck) as z:
        after = {n: z.read(n) for n in z.namelist()}
    assert list(before) == list(after)
    changed = {n for n in before if before[n] != after[n]}
    assert changed and all("Slide" in n or "Stylesheet" in n for n in changed)


def test_left_aligned_styles_follow_the_direction_centred_ones_stay(deck):
    d = kn._Deck(deck)
    storage = next(o for _, _, o in d.of_type("StorageArchive") if "".join(o.text) == "عرض تجريبي")
    name, style = d.get(storage.table_para_style.entries[0].object)
    for value, want in ((0, 4), (2, 2)):  # left → natural; centred stays centred
        style.para_properties.alignment = value
        kn._follow_direction(d, storage)
        assert style.para_properties.alignment == want


def test_chart_colours_follow_the_kit(deck):
    kit = design.get_kit("majlis")
    assert kn.prepare(deck, kit)["chart_series_styles"] >= 6
    d = kn._Deck(deck)
    preset = next(p for _, _, p in d.of_type("ChartStylePreset"))
    want = kn.chart_palette(kit)
    for ref, hexcolor in zip(preset.series_styles, want):
        _, series = d.get(ref)
        c = next(v for f, v in series.ListFields() if f.name == "current").tschchartseriescolumnfill.color
        assert "#" + "".join(f"{round(v * 255):02X}" for v in (c.r, c.g, c.b)) == hexcolor


def test_every_kit_has_a_distinct_accent_series():
    for name in design.KITS:
        k = design.get_kit(name)
        p = kn.chart_palette(k)
        assert len(set(p)) == 6 and design.contrast(p[0], k["background"]) >= 3, name


def test_a_file_holding_a_chart_is_never_rewritten(tmp_path):
    d = Path(shutil.copy(FIXTURES / "chart.key", tmp_path / "c.key"))
    deck = kn._Deck(d)
    name = next(n for n in deck.files if deck.has_charts(n))
    deck.touched.add(name)
    before = d.read_bytes()
    with pytest.raises(kn.WriteVerificationError, match="chart"):
        deck.save()
    assert d.read_bytes() == before
