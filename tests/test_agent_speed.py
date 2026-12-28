"""Batch cells, renames, bounded reads, honest formula errors, one call per slide."""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from numbers_parser import Document  # noqa: E402

from iwork_studio import app_ops, backups, preview  # noqa: E402
from iwork_studio import keynote_deck as kd, keynote_io, keynote_slides as ks, keynote_theme as kt  # noqa: E402
from iwork_studio import numbers_format as nf, numbers_io as nio, numbers_structure as ns  # noqa: E402

KEY_SRC = REPO / "tests" / "fixtures" / "arabic.key"


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _table(p, sheet=0, table=0):
    return Document(str(p)).sheets[sheet].tables[table]


def _backups(p):
    return backups.list_backups(p)


@pytest.fixture()
def book(tmp_path):
    p = tmp_path / "book.numbers"
    ns.create(p, [{"name": "Sales", "tables": [
        {"name": "Q1", "rows": [["City", "Amount", "When"], ["الرياض", 30, "x"], ["Jeddah", 10, None], ["Total", 40, None]]},
        {"name": "Q2", "rows": [["City", "Amount"], ["Abha", 5]]}]}, {"name": "Notes", "tables": [
            {"name": "N", "rows": [["a", "b"], ["c", 1]]}]}])
    return p


# ── many cells in one call ───────────────────────────────────────────────────

def test_edit_cells_every_kind_one_backup(book):
    out = nio.edit_cells(book, {
        "A2": "الدمام", "B2": 12.5, "C2": {"value": "2026-10-12", "type": "date"}, "C3": {"value": "1:30:00", "type": "duration"},
        "B3": {"value": True, "type": "checkbox"}, "B4": {"value": 4, "type": "rating"}, "A3:A4": None}, sheet="Sales", table="Q1")
    assert out["ok"] and out["cells_written"] == 8 and len(_backups(book)) == 1
    t = _table(book)
    assert [t.cell(r, 0).value for r in (1, 2, 3)] == ["الدمام", None, None]
    assert type(t.cell(2, 0)).__name__ == "EmptyCell"  # empty, not an empty string
    assert t.cell(1, 1).value == 12.5 and t.cell(1, 2).value == dt.datetime(2026, 10, 12)
    assert t.cell(1, 2).formatted_value == "2026-10-12"
    assert t.cell(2, 2).value == dt.timedelta(hours=1, minutes=30) and out["cells"]["C3"]["after"] == "1:30:00"
    assert t.cell(2, 1).value is True and t.cell(3, 1).value == 4
    assert out["cells"]["A2"] == {"before": "الرياض", "after": "الدمام"}
    json.dumps(out, ensure_ascii=False)
    json.dumps(nio.read_numbers(book), ensure_ascii=False)  # durations included


@pytest.mark.parametrize("cells", [
    {"B2": 1, "Z99": 2}, {"B2": 1, "nope": 2}, {}, {"B2": 1, "$B2": 2, "R2C2": 3}, {"B2": [1]}, {"B2:B3": 5},
    {"B2": {"value": 1, "type": "money"}}, {"B2": {"type": "date"}}, {"C2": {"value": "12/10/2026", "type": "date"}},
    {"C2": {"value": "2026-10-12T10:00+03:00", "type": "date"}}, {"C2": {"value": "soon", "type": "duration"}},
    {"B2": {"value": 6, "type": "rating"}}, {"B2": {"value": "yes", "type": "checkbox"}},
    {"B2": {"value": "ten", "type": "number"}}])
def test_edit_cells_one_bad_cell_writes_nothing(book, cells):
    before = _sha(book)
    with pytest.raises((nio.CellValueError, nio.CellRefError)):
        nio.edit_cells(book, cells, sheet="Sales", table="Q1")
    assert _sha(book) == before and _backups(book) == []


def test_edit_cells_size_limit(book):
    with pytest.raises(nio.CellValueError, match="split"):
        nio._batch({f"A{i}": 1 for i in range(1, nio.MAX_BATCH + 2)}, type("T", (), {
            "num_rows": 9999, "num_cols": 2, "name": "T", "cell": lambda self, r, c: None})())


def test_edit_cells_refuses_a_cell_hidden_by_a_merge(book):
    nio.edit_cell(book, "B3", None, sheet="Sales", table="Q1")
    nf.merge_cells(book, "A3:B3", sheet="Sales", table="Q1")
    with pytest.raises(nio.CellRefError, match="merged"):
        nio.edit_cells(book, {"B3": 1}, sheet="Sales", table="Q1")


def test_edit_keeps_number_format_and_style(book):
    nf.set_number_format(book, "B2:B3", "currency", currency_code="SAR", decimal_places=2, sheet="Sales", table="Q1")
    nf.set_cell_style(book, "B2", bold=True, fill_color="#FFEE00", sheet="Sales", table="Q1")
    was = _table(book).cell(1, 1)
    nio.edit_cells(book, {"B2": 99, "B3": 7}, sheet="Sales", table="Q1")
    now = _table(book).cell(1, 1)
    assert "99.00" in now.formatted_value and now.formatted_value[:3] == was.formatted_value[:3]
    assert now.style.bold and _table(book).cell(2, 1).formatted_value.endswith("7.00")


def test_checkbox_stays_a_checkbox(book):
    nio.edit_cell(book, "B2", True, type="checkbox", sheet="Sales", table="Q1")
    out = nio.edit_cell(book, "B2", False, sheet="Sales", table="Q1")
    cell = _table(book).cell(1, 1)
    assert cell.value is False and nio._is_control(cell, "CHECKBOX") and "controls_removed" not in out


@pytest.mark.parametrize("damage", ["other_value", "other_table", "written_value"])
def test_edit_cells_collateral_change_is_never_swapped_in(book, monkeypatch, damage):
    before, real = _sha(book), Document.save

    def bad(self, path, *a, **kw):
        t = self.sheets[0].tables[1 if damage == "other_table" else 0]
        t.write(1, 1, 777) if damage != "other_value" else t.write(2, 0, "oops")
        real(self, path, *a, **kw)

    monkeypatch.setattr(Document, "save", bad)
    with pytest.raises(nio.WriteVerificationError):
        nio.edit_cells(book, {"B2": 1, "B3": 2}, sheet="Sales", table="Q1")
    assert _sha(book) == before and [p.name for p in book.parent.iterdir()] == [book.name]


def test_edit_cells_dry_run_and_long_result(book):
    before = _sha(book)
    out = preview.dry_run(nio.edit_cells, book, {"B2": 1}, sheet="Sales", table="Q1")
    assert out["would_change"]["cells"][0]["after"] == 1 and _sha(book) == before
    assert "written as text" in nio.edit_cells(book, {"A2": "=SUM(B2)"}, sheet="Sales", table="Q1")["note"]


def test_chart_files_are_refused(chart_file):
    with pytest.raises(nio.ChartRefusalError):
        nio.edit_cells(chart_file, {"A1": 1})
    with pytest.raises(nio.ChartRefusalError):
        nio.rename(chart_file, "New", sheet="x")


# ── rename ───────────────────────────────────────────────────────────────────

def test_rename_sheet_and_table(book):
    old = nio.read_numbers(book)
    out = nio.rename(book, "الربع الأول", table="Q1", sheet="Sales")
    assert out["renamed"] == "table" and out["from"] == "Q1"
    assert nio.rename(book, "2026", sheet="Sales")["renamed"] == "sheet"
    new = nio.read_numbers(book)
    assert [(s["name"], [t["name"] for t in s["tables"]]) for s in new["sheets"]] == [
        ("2026", ["الربع الأول", "Q2"]), ("Notes", ["N"])]
    assert new["sheets"][0]["tables"][0]["cells"] == old["sheets"][0]["tables"][0]["cells"]


@pytest.mark.parametrize("to,where", [("Q2", {"sheet": "Sales", "table": "Q1"}), ("Notes", {"sheet": "Sales"}),
                                      ("", {"sheet": "Sales"}), ("a::b", {"sheet": "Sales"}), ("Sales", {"sheet": "Sales"}),
                                      ("X", {}), ("X", {"sheet": "nope"}), ("X", {"sheet": "Sales", "table": "nope"})])
def test_rename_refusals(book, to, where):
    before = _sha(book)
    with pytest.raises((nio.CellValueError, nio.CellRefError)):
        nio.rename(book, to, **where)
    assert _sha(book) == before and _backups(book) == []


def _with_formula(monkeypatch, first, then):
    real, calls = nf._doc_snap, {"n": 0}

    def fake(doc):
        calls["n"] += 1
        snap = real(doc)
        list(snap.values())[1]["cells"][(1, 1)]["formula"] = first if calls["n"] == 1 else then
        return snap

    monkeypatch.setattr(nf, "_doc_snap", fake)


def test_rename_follows_formulas(book, monkeypatch):
    _with_formula(monkeypatch, "SUM(Q1::B2:B3)", "SUM('North 1'::B2:B3)")
    assert nio.rename(book, "North 1", sheet="Sales", table="Q1")["formulas_following_the_new_name"] == 1


def test_rename_that_breaks_a_formula_is_refused(book, monkeypatch):
    _with_formula(monkeypatch, "SUM(Q1::B2:B3)", "SUM(#REF!)")
    before = _sha(book)
    with pytest.raises(nio.WriteVerificationError, match="would change"):
        nio.rename(book, "North", sheet="Sales", table="Q1")
    assert _sha(book) == before


# ── reads that fit ───────────────────────────────────────────────────────────

def test_read_range_is_compact(book):
    out = nio.read_range(book)
    q1 = out["sheets"][0]["tables"][0]
    assert q1["rows"] == {"1": ["City", "Amount", "When"], "2": ["الرياض", 30, "x"], "3": ["Jeddah", 10], "4": ["Total", 40]}
    assert "truncated" not in out and "formulas" not in q1
    part = nio.read_range(book, sheet="Sales", table="Q1", rng="B2:C3")["sheets"][0]["tables"][0]
    assert part["first_column"] == "B" and part["rows"] == {"2": [30, "x"], "3": [10]}
    full = nio.read_range(book, sheet="Sales", table="Q1", rng="B2", details=True)["sheets"][0]["tables"][0]
    assert full["cells"][0]["ref"] == "B2" and "format" in full["cells"][0]


def test_read_range_refusals(book):
    with pytest.raises(nio.CellRefError, match="A1:C4"):
        nio.read_range(book, sheet="Sales", table="Q1", rng="A1:Z9")
    with pytest.raises(nio.CellRefError):
        nio.read_range(book, rng="A1")  # several tables: which one?
    with pytest.raises(nio.CellRefError):
        nio.read_range(book, sheet="nope")


def test_read_range_pages_through_everything(book):
    seen, rng = {}, None
    for _ in range(10):
        out = nio.read_range(book, sheet="Sales", table="Q1", rng=rng, limit=3)
        t = out["sheets"][0]["tables"][0]
        seen.update(t["rows"])
        rng = t.get("next_range")
        if not rng:
            break
        assert out["truncated"]
    assert list(seen) == ["1", "2", "3", "4"] and seen["4"] == ["Total", 40]


def test_big_table_read_stays_under_200_kb(tmp_path):
    p = tmp_path / "big.numbers"
    ns.create(p, [{"name": "S", "tables": [{"name": "T", "rows": [["h"] * 8] + [["نص طويل " * 9] * 8] * 400}]}])
    out = nio.read_range(p, limit=10_000)
    assert out["truncated"] and 100_000 < nio._size(out) <= 210_000
    n = int(max(out["sheets"][0]["tables"][0]["rows"], key=int))
    assert out["sheets"][0]["tables"][0]["next_range"] == f"A{n + 1}:H401"


def test_row_heights_match_the_library(book):
    nf.set_dimensions(book, rows={"2": 44}, sheet="Sales", table="Q1")
    t = _table(book)
    assert nio._all_row_heights(t._model, t._table_id) == [t.row_height(r) for r in range(t.num_rows)]
    nio.edit_cell(book, "A2", "x", sheet="Sales", table="Q1")
    assert _table(book).row_height(1) == 44


def test_read_key_matches_the_yaml_route(tmp_path):
    from collections import Counter

    for name in ("arabic.key", "chart.key"):
        src = REPO / "tests" / "fixtures" / name
        tree = keynote_io.unpack_key(src, tmp_path / name[:-4])
        old = Counter((e["source"], e["text"]) for e in keynote_io.texts_of_tree(tree))
        model = keynote_io.read_key(src)
        assert Counter((s["source"], t) for s in model["slides"] for t in s["texts"]) == old
        assert model["contains_charts"] == keynote_io.contains_charts(src)
        assert keynote_io._scan(tree) == (keynote_io.texts_of_tree(tree), keynote_io.schema_hash(tree))


def _deck_model(n=5):
    return {"file": "d.key", "path": "/d.key", "contains_charts": False, "slides": [
        {"source": f"Index/Slide-{9 - i}.iwa.yaml", "slide": i, "layout": "Title", "hidden": i == 2, "notes": f"say {i}",
         "texts": [f"T{i}", "a\rb", "￼", f"say {i}"]} for i in range(1, n + 1)] + [{"source": "Index/x.iwa.yaml", "texts": ["layout"]}]}


def test_read_deck_in_order_and_paged(monkeypatch):
    monkeypatch.setattr(keynote_io, "read_key", lambda p: _deck_model())
    out = keynote_io.read_deck("d.key", limit=2)
    assert out["slides"] == [{"slide": 1, "layout": "Title", "texts": ["T1", "a\nb"], "notes": "say 1"},
                             {"slide": 2, "layout": "Title", "texts": ["T2", "a\nb"], "notes": "say 2", "hidden": True}]
    assert out["slide_count"] == 5 and out["next_range"] == "3:5"
    assert [s["slide"] for s in keynote_io.read_deck("d.key", slides="4:5")["slides"]] == [4, 5]
    for bad in ("0", "4:9", "5:2", "A1"):
        with pytest.raises(ValueError):
            keynote_io.read_deck("d.key", slides=bad)


# ── formulas that tell the truth ─────────────────────────────────────────────

@pytest.mark.parametrize("typed,stored,ok", [
    ("=B2*0,1", "B2×0.1", True), ("=ROUND(B2*0,15;2)", "ROUND(B2×0.15,2)", True), ("=SUM(B2;B4)", "SUM(B2,B4)", True),
    ("=ROUND(B2,2)", "ROUND(B2,2)", True), ('=IF(B2=1;"a;b";0,5)', 'IF(B2=1,"a;b",0.5)', True),
    ("=MAX(10,20)", "MAX(10.20)", False), ("=B2*0,1", "B2×0.2", False), ("=SUM(B2;B4)", "SUM(B2:B4)", False)])
def test_formula_separators(typed, stored, ok):
    assert app_ops._formula_matches(typed, stored) is ok


@pytest.fixture()
def app(book, monkeypatch):
    """Numbers stubbed: `state["after"]` changes what the file reads after the app's edit."""
    state = {"after": {}, "n": 0, "params": None}
    real = app_ops._values

    def values(doc):
        state["n"] += 1
        out = real(doc)
        out[("Sales", "Q1", 3, 1)] = (40, "SUM(B2:B3)")
        if state["n"] > 1:
            out.update({("Sales", "Q1", *rc): v for rc, v in state["after"].items()})
        return out

    def edit(kind, path, body, params):
        state["params"] = params
        return {"charts": [0, 0], "recalculated": 1}

    monkeypatch.setattr(app_ops, "_values", values)
    monkeypatch.setattr(app_ops, "_edit_in_app", edit)
    return state


ERR = app_ops._Error("#DIV/0!")


def test_formula_batch_reports_each_result_and_error(book, app):
    app["after"] = {(1, 2): (40.0, "SUM(B2:B3)"), (2, 2): (ERR, "B2÷0")}
    out = app_ops.set_formula(book, cells={"C2": "=SUM(B2:B3)", "C3": "=B2/0"}, sheet="Sales", table="Q1")
    assert app["params"]["formulas"] == [["C2", "=SUM(B2:B3)"], ["C3", "=B2/0"]]
    assert out["cells"]["C2"] == {"formula": "=SUM(B2:B3)", "result": 40.0}
    assert out["cells"]["C3"] == {"formula": "=B2/0", "result": None, "error": "#DIV/0!"}
    assert out["cells_in_error"] == ["C3"] and "note" in out and len(_backups(book)) == 1


def test_formula_error_single_and_dependents(book, app):
    app["after"] = {(1, 2): (ERR, "B2÷0"), (3, 1): (ERR, "SUM(B2:B3)")}
    out = app_ops.set_formula(book, "C2", "=B2/0", sheet="Sales", table="Q1")
    assert out["ref"] == "C2" and out["error"] == "#DIV/0!" and out["other_cells_now_in_error"] == {"Q1!B4": "#DIV/0!"}


def test_formula_errors_refused_when_asked(book, app):
    app["after"] = {(1, 2): (ERR, "B2÷0")}
    with pytest.raises(app_ops.FormulaErrorsError, match="C2 = #DIV/0!"):
        app_ops.set_formula(book, "C2", "=B2/0", sheet="Sales", table="Q1", allow_errors=False)


@pytest.mark.parametrize("kw", [{}, {"ref": "C2"}, {"ref": "C2", "formula": "=1", "cells": {"C3": "=1"}}, {"cells": {}},
                                {"cells": {"C2": "1"}}, {"cells": {"C2": "=1", "R2C3": "=2"}}])
def test_formula_bad_requests(book, app, kw):
    with pytest.raises(app_ops.AppOpError):
        app_ops.set_formula(book, sheet="Sales", table="Q1", **kw)
    assert app["params"] is None and _backups(book) == []


def test_recalculate_new_error_rolls_back_unless_allowed(book, app, monkeypatch):
    app["after"] = {(3, 1): (app_ops._Error("#REF!"), "SUM(B2:B3)")}
    before, restored = _sha(book), []
    real = app_ops._restore
    monkeypatch.setattr(app_ops, "_restore", lambda t, b: (restored.append(1), real(t, b)))
    with pytest.raises(app_ops.FormulaErrorsError, match=r"Q1!B4 = #REF!"):
        app_ops.recalculate(book)
    assert restored and _sha(book) == before
    app["n"] = 0
    assert app_ops.recalculate(book, allow_errors=True)["new_errors"] == {"Q1!B4": "#REF!"}


def test_sort_that_makes_an_error_rolls_back(book, app, monkeypatch):
    app["after"] = {(3, 1): (ERR, "SUM(B2:B3)")}
    monkeypatch.setattr(app_ops, "_cross_row_formulas", lambda tb: [])
    before = _sha(book)
    with pytest.raises(app_ops.FormulaErrorsError, match="sorting"):
        app_ops.sort_table(book, "A", sheet="Sales", table="Q1")
    assert _sha(book) == before


def test_error_cells_are_named_in_values_and_reads(book):
    from numbers_parser.cell import ErrorCell

    cell = ErrorCell(0, 0)
    assert nio.error_text(cell)
    assert nio.error_text(_table(book).cell(0, 0)) is None


# ── one call per slide ───────────────────────────────────────────────────────

def _slide(n, layout, title, body, notes=""):
    items = [{"index": i, "text": t, "font": "Helvetica", "size": s, "color": "#000000", "x": 5, "y": 50 * i, "area": 100}
             for i, (t, s) in enumerate([(title, 80), (body, 30)])]
    return {"slide": n, "layout": layout, "notes": notes, "items": items, "charts": 0, "tables": [],
            "title_box": {"text": title}, "body_box": {"text": body}}


DECK = {"theme": "Basic White", "layouts": ["Title", "Title & Bullets"],
        "slides": [_slide(1, "Title", "A", "a", "n1"), _slide(2, "Title & Bullets", "B", "b")]}


@pytest.fixture()
def deck(tmp_path, monkeypatch):
    d = tmp_path / "deck.key"
    d.write_bytes(KEY_SRC.read_bytes())
    state = {"after": None, "reads": 0, "calls": []}

    def read(path):
        state["reads"] += 1
        return copy.deepcopy(DECK if state["reads"] == 1 else state["after"])

    def applescript(target, body, args):
        state["calls"].append(args)
        target.write_bytes(b"app wrote this")

    monkeypatch.delenv("IWORK_STUDIO_DISABLE_SLIDE_OPS", raising=False)
    monkeypatch.setattr(kt, "read_style", read)
    monkeypatch.setattr(kt, "_applescript_op", applescript)
    monkeypatch.setattr(keynote_io, "read_key", lambda p: {})
    return d, state


def _after(new, at=1):
    out = copy.deepcopy(DECK)
    out["slides"].insert(at, new)
    return out


def test_add_slide_with_everything_is_one_cycle(deck):
    d, state = deck
    state["after"] = _after(_slide(2, "Title & Bullets", "الإيرادات", "نمو\rربح", "قل"))
    out = kd.add_slide(d, 1, title="الإيرادات", body=["نمو", "ربح"], notes="قل")
    assert out["slide"] == 2 and out["layout"] == "Title & Bullets" and out["slides_after"] == 3
    assert state["calls"] == [[1, "Title & Bullets", 1, "الإيرادات", 1, "نمو\nربح", 1, "قل"]]
    assert state["reads"] == 2 and len(_backups(d)) == 1


@pytest.mark.parametrize("new", [
    _slide(2, "Title", "T", "", "N"), _slide(2, "Title & Bullets", "wrong", "", "N"), _slide(2, "Title & Bullets", "T", "", "")])
def test_add_slide_mismatch_rolls_back(deck, new):
    d, state = deck
    before = _sha(d)
    state["after"] = _after(new)
    with pytest.raises(ks.SlideOpVerificationError):
        kd.add_slide(d, 1, title="T", notes="N")
    assert _sha(d) == before


@pytest.mark.parametrize("change", [{"notes": "lost"}, {"charts": 1}, {"tables": [{"rows": 1}]}, {"layout": "Title"}])
def test_add_slide_other_slide_changed_rolls_back(deck, change):
    d, state = deck
    before = _sha(d)
    state["after"] = _after(_slide(2, "Title & Bullets", "T", ""))
    state["after"]["slides"][2].update(change)
    with pytest.raises(ks.SlideOpVerificationError):
        kd.add_slide(d, 1, title="T")
    assert _sha(d) == before


def test_add_slide_bad_requests_make_no_backup(deck):
    d, state = deck
    with pytest.raises(kd.DeckError, match="Title & Bullets"):
        kd.add_slide(d, layout="Nope")
    state["reads"] = 0
    with pytest.raises(ks.SlideOpError):
        kd.add_slide(d, 9, title="T")
    assert state["calls"] == [] and _backups(d) == []


def test_add_blank_slide_keeps_the_plain_route(deck, monkeypatch):
    monkeypatch.setattr(ks, "add_slide", lambda p, after=None, **kw: {"plain": after})
    assert kd.add_slide(deck[0], 1) == {"plain": 1}


@pytest.mark.parametrize("order", [[3, 1, 2], [2, 1, 3], [5, 4, 3, 2, 1], [2, 3, 4, 1], [1, 3, 2, 5, 4]])
def test_moves_produce_the_order(order):
    deck = sorted(order)
    for a, b in ks._moves(order):
        assert a > b  # always towards the front, so "before slide b" is unambiguous
        deck.insert(b - 1, deck.pop(a - 1))
    assert deck == order


SLIDES = [{"skipped": False, "notes": "", "texts": [t], "charts": 0} for t in "ABC"]


def test_reorder_one_cycle_and_rollback(deck, monkeypatch):
    d, _ = deck
    calls, results = [], []
    monkeypatch.setattr(ks, "read_slides", lambda p: copy.deepcopy(results.pop(0)))
    monkeypatch.setattr(ks, "_apply", lambda t, op, p: (calls.append((op, p)), t.write_bytes(b"app")))
    before = _sha(d)
    results[:] = [SLIDES, [SLIDES[0], SLIDES[2], SLIDES[1]]]
    with pytest.raises(ks.SlideOpVerificationError):
        ks.move_slide(d, order=[3, 1, 2])
    assert _sha(d) == before
    results[:] = [SLIDES, [SLIDES[2], SLIDES[0], SLIDES[1]]]
    assert ks.move_slide(d, order=[3, 1, 2])["ok"] and calls[-1] == ("reorder", {"order": [3, 1, 2]})


@pytest.mark.parametrize("kw", [{"order": [1, 2]}, {"order": [1, 1, 2]}, {"order": [1, 2, 3]}, {"order": ["3", 1, 2]},
                                {"order": [3, 1, 2], "n": 1}, {}, {"n": 1}])
def test_reorder_refusals(deck, monkeypatch, kw):
    monkeypatch.setattr(ks, "read_slides", lambda p: copy.deepcopy(SLIDES))
    before = _sha(deck[0])
    with pytest.raises(ks.SlideOpError):
        ks.move_slide(deck[0], **kw)
    assert _sha(deck[0]) == before and _backups(deck[0]) == []
