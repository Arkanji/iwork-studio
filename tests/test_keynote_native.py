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


def _add_tables(deck, *tables):
    """Tables sharing the theme's first table style, as Keynote writes them (only the fields read here)."""
    from keynote_parser.codec import IWAArchiveSegment
    from keynote_parser.versions.v14_5.mapping import ID_NAME_MAP

    name = next(n for n in deck.files if n.startswith("Index/Slide-"))
    style_id = next(i for i, _, _ in deck.of_type("TableStyleArchive"))
    archives = deck.files[name].chunks[0].archives
    header_type = type(archives[0].header)

    def put(ident, kind, refs=()):
        header = header_type(identifier=ident)
        header.message_infos.add(type=kind, length=0).object_references.extend(refs)
        archives.append(IWAArchiveSegment(header, [ID_NAME_MAP[kind]()]))
        deck.objects[ident] = (name, archives[-1].objects[0])
        return archives[-1].objects[0]

    for n, texts in enumerate(tables):
        base = 9_000_000 + n * 10
        info, model, strings = put(base, 6000), put(base + 1, 6001, [style_id]), put(base + 2, 6005)
        info.tableModel.identifier = base + 1
        info.super.geometry.position.x = 72
        model.table_style.identifier = style_id
        model.number_of_columns, model.default_column_width = 3, 100
        model.base_data_store.stringTable.identifier = base + 2
        for t in texts:
            strings.entries.add().string = t
    return style_id


def _run_rtl(monkeypatch, path, *tables):
    deck = kn._Deck(path)
    style_id = _add_tables(deck, *tables)
    monkeypatch.setattr(kn, "_Deck", lambda p: deck)
    monkeypatch.setattr(deck, "save", lambda: None)
    count = kn.rtl_tables(path)
    out = []
    for n in range(len(tables)):
        model = deck.objects[9_000_000 + n * 10 + 1][1]
        used = model.table_style.identifier
        out.append((used == style_id, deck.objects[used][1].table_properties.writing_direction,
                    deck.objects[9_000_000 + n * 10][1].super.geometry.position.x))
    return count, out


def _rtl_value():
    from keynote_parser.versions.v14_5.mapping import NAME_CLASS_MAP
    f = NAME_CLASS_MAP["TST.TableStylePropertiesArchive"].DESCRIPTOR.fields_by_name["writing_direction"]
    return f.enum_type.values_by_name["kWritingDirectionRightToLeft"].number


def test_arabic_table_starts_from_the_right_and_stays_in_place(deck, monkeypatch):
    count, [(kept, direction, x)] = _run_rtl(monkeypatch, deck, ["المنطقة", "2026", "الشمال"])
    assert count == 1 and kept and direction == _rtl_value()
    assert x == 72 + 300  # Keynote draws it leftwards from x


def test_tables_sharing_a_style_only_the_arabic_one_turns(deck, monkeypatch):
    count, [english, arabic] = _run_rtl(monkeypatch, deck, ["Region", "North"], ["المنطقة", "الشمال"])
    assert count == 1
    assert english[0] and english[1] != _rtl_value() and english[2] == 72
    assert not arabic[0] and arabic[1] == _rtl_value()


def test_a_table_without_words_is_left_alone(deck, monkeypatch):
    count, [(kept, _, x)] = _run_rtl(monkeypatch, deck, [])
    assert count == 0 and kept and x == 72
