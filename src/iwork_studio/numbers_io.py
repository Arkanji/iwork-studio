"""iWork Studio — .numbers semantic reader/writer (Phase B).

Built on numbers-parser (pinned; see skill-pack/references/pins.txt).

GATE-1 is enforced as SEMANTIC byte-equality (content identical, file openable):
numbers-parser re-encodes IWA protobuf on save so strict zip byte-equality is
unachievable (verified). Do not re-litigate — pinned decision.

GATE-CHART: the writer REFUSES chart-container files until a probe proves them
(accepted scope cut — refusal is correct behaviour, not a gap).

All writes follow the AtomicSwap protocol:
  1. backup target (versioned, timestamped)
  2. write tmp file
  3. re-parse tmp (semantic check)
  4. byte-diff tmp vs source model
  5. os.replace(tmp, target)  (atomic)
  6. on ANY failure: rollback from backup, keep forensic artifacts
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import os
import tempfile
from pathlib import Path
from typing import Any

import warnings

# numbers-parser warns "unsupported version '26.4.0'" for files from newer Numbers
# releases it hasn't listed yet; they read fine and every write is verified anyway.
warnings.filterwarnings("ignore", message="unsupported version", category=RuntimeWarning)

from numbers_parser import Document  # noqa: E402
import numbers_parser.cell as _np_cell  # noqa: E402
from numbers_parser.constants import DECIMAL128_BIAS as _D128_BIAS  # noqa: E402
from numbers_parser.generated import TSTArchives_pb2 as _TSTArchives  # noqa: E402
from numbers_parser.model import NumbersModel  # noqa: E402
from iwork_studio.backups import backup_dir_for as _bdir_for  # noqa: E402


def _exact_pack_decimal128(value) -> bytearray:
    """numbers-parser's encoder goes through float division, so 12 is stored as
    12.000000000000002. Encode the shortest exact decimal instead (12 → 12)."""
    from decimal import Decimal

    d = Decimal(repr(float(value))) if isinstance(value, float) else Decimal(value)
    sign, digits, exp = d.as_tuple()
    mantissa = int("".join(map(str, digits))) if digits else 0
    e = exp + _D128_BIAS
    buffer = bytearray(16)
    buffer[15] |= e >> 7
    buffer[14] |= (e & 0x7F) << 1
    i = 0
    while mantissa:
        buffer[i] = mantissa & 0xFF
        mantissa >>= 8
        i += 1
    if sign:
        buffer[15] |= 0x80
    return buffer


def _exact_unpack_decimal128(buffer) -> float:
    """Same bit layout as numbers-parser's decoder, read at spreadsheet precision
    (15 significant digits, as Numbers and Excel show it): 3e-4 → 0.0003, and
    33.999999999999996 (left by older numbers-parser writes of 34) → 34."""
    from decimal import Decimal

    exp = (((buffer[15] & 0x7F) << 7) | (buffer[14] >> 1)) - _D128_BIAS
    mantissa = buffer[14] & 1
    for i in range(13, -1, -1):
        mantissa = mantissa * 256 + buffer[i]
    if buffer[15] & 0x80:
        mantissa = -mantissa
    return float(format(Decimal(mantissa).scaleb(exp), ".15g"))


def _quiet_sigfig(*args, **kwargs):
    """numbers-parser calls sigfig.round(..., warn=False), which runs a global
    warnings.filterwarnings("ignore") and later resetwarnings(): every warning filter
    in the process is wiped. Call it without `warn`, inside a scoped silence instead."""
    kwargs.pop("warn", None)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return _np_sigfig(*args, **kwargs)


_np_sigfig = _np_cell.sigfig
_np_cell.sigfig = _quiet_sigfig
_np_cell._pack_decimal128 = _exact_pack_decimal128
_np_cell._unpack_decimal128 = _exact_unpack_decimal128



def _all_row_heights(model, table_id: int) -> list[int]:
    """Every row's height in one pass. numbers-parser's row_height() rebuilds a map of all
    rows on each call, which made one save of a 3,000-row table spend 3 s here."""
    table = model.table_model(table_id)
    headers = model.get_object(table.base_data_store.rowHeaders.buckets[0].identifier,
                               _TSTArchives.HeaderStorageBucket).headers
    sizes = {h.index: h.size for h in headers}
    changed = model._row_heights.get(table_id, {})
    default = round(table.default_row_height)
    return [changed[r] if r in changed else (round(sizes[r]) if sizes.get(r) else default)
            for r in range(model.number_of_rows(table_id))]


def _quick_row_headers(self, table_id: int, data: list) -> None:
    had = self._row_heights.get(table_id)
    self._row_heights[table_id] = dict(enumerate(_all_row_heights(self, table_id)))
    try:
        _np_row_headers(self, table_id, data)
    finally:
        if had is None:
            del self._row_heights[table_id]
        else:
            self._row_heights[table_id] = had


_np_row_headers = NumbersModel.recalculate_row_headers
NumbersModel.recalculate_row_headers = _quick_row_headers

__all__ = [
    "read_numbers",
    "read_range",
    "edit_cell",
    "edit_cells",
    "rename",
    "CellRefError",
    "CellValueError",
    "ChartRefusalError",
    "WriteVerificationError",
]

BACKUP_SUFFIX = ".bak"


class CellRefError(ValueError):
    """Raised when a sheet/table/cell reference cannot be resolved."""


class CellValueError(ValueError):
    """The value, type or name asked for can't go into a Numbers file."""


class ChartRefusalError(PermissionError):
    """GATE-CHART: file contains a chart; the writer refuses chart-container
    files until a probe proves them (accepted scope cut)."""


class WriteVerificationError(RuntimeError):
    """Raised when a tmp write fails semantic verification — never swapped in."""


# ── GATE-CHART detection ──────────────────────────────────────────────────────

# IWA message-type IDs (TSPRegistryMapping) that appear ONLY when a document
# contains actual chart instances (verified by probe_chart_msg_types.py against
# Apple's bundled 21_Simple_Charts vs 21_BasicCategories templates, 2026-10-01):
#   5021 TSCH.ChartDrawableArchive
#   5023 TSCH.ChartNonStyleArchive
#   5025 TSCH.LegendNonStyleArchive
#   5027 TSCH.ChartAxisNonStyleArchive
#   5029 TSCH.ChartSeriesNonStyleArchive
# Chart STYLE preset archives (5020/5022/5024/5026/5028/5030) exist in every
# document (theme presets) and are NOT a chart signal. Charts in .numbers live
# inside IWA protobuf messages — there is no "ChartArchive" zip entry, so
# zip-name scanning alone cannot detect them.
CHART_INSTANCE_MESSAGE_TYPES = frozenset({5021, 5023, 5025, 5027, 5029})


def contains_charts(path: str | os.PathLike) -> bool:
    """Return True if the .numbers package holds chart instances.

    Detection walks the IWA segments of every .iwa entry and looks for
    chart-instance message types (see CHART_INSTANCE_MESSAGE_TYPES).
    Read-only on the raw zip; no parser model involved.
    """
    import zipfile

    from numbers_parser.iwafile import IWAFile

    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if not name.endswith(".iwa"):
                continue
            try:
                iwa = IWAFile.from_buffer(zf.read(name))
            except Exception:
                continue
            for chunk in iwa.chunks:
                for archive in chunk.archives:
                    for mi in archive.header.message_infos:
                        if mi.type in CHART_INSTANCE_MESSAGE_TYPES:
                            return True
    return False


# ── B1: semantic model ────────────────────────────────────────────────────────

_STYLE_FIELDS = (
    "font_name",
    "font_size",
    "bold",
    "italic",
    "strikethrough",
    "underline",
    "font_color",
    "bg_color",
    "text_wrap",
    "first_indent",
    "left_indent",
    "right_indent",
    "text_inset",
)


def _alignment_json(alignment: Any) -> dict | None:
    if alignment is None:
        return None
    horizontal = getattr(getattr(alignment, "horizontal", None), "name", None)
    vertical = getattr(getattr(alignment, "vertical", None), "name", None)
    return {"horizontal": horizontal, "vertical": vertical}


def _rgb_json(color: Any) -> Any:
    if color is None:
        return None
    return f"#{color.r:02x}{color.g:02x}{color.b:02x}" if hasattr(color, "r") else str(color)


class StyleCache:
    """cell.style reads a dozen properties per cell; cells that share style ids (and the same
    header/body/footer region, which sets the default) share one Style."""

    def __init__(self, table: Any):
        model = table._model.table_model(table._table_id)
        self.rows, self.cols = model.number_of_header_rows, model.number_of_header_columns
        self.footer = model.number_of_rows - model.number_of_footer_rows
        self.styles: dict = {}

    def __call__(self, cell: Any) -> Any:
        key = (cell._text_style_id, cell._cell_style_id, cell.row < self.rows, cell.col < self.cols,
               cell.row >= self.footer, type(cell).__name__ == "MergedCell")
        if key not in self.styles:
            self.styles[key] = cell.style
        return self.styles[key]


def _style_json(cell: Any, style: Any = None) -> dict | None:
    style = style or cell.style
    if style is None:
        return None
    out: dict = {}
    for field in _STYLE_FIELDS:
        value = getattr(style, field, None)
        if field in ("font_color", "bg_color"):
            value = _rgb_json(value)
        if value is not None:
            out[field] = value
    alignment = _alignment_json(getattr(style, "alignment", None))
    if alignment:
        out["alignment"] = alignment
    if getattr(style, "name", None):
        out["name"] = style.name
    return out or None


def _format_json(cell: Any) -> dict | None:
    """Observable format facts for a cell.

    numbers-parser exposes number formatting via `formatted_value`
    (there is no public `.format` attribute on cells); the cell class name is
    the semantic type (TextCell/NumberCell/...). We record what the model
    can honestly observe rather than inventing a format object.
    """
    info: dict = {"type": type(cell).__name__}
    try:
        formatted = cell.formatted_value
        if formatted is not None:
            info["formatted_value"] = str(formatted)
    except Exception:
        pass
    return info


def error_text(cell: Any) -> str | None:
    """What an error cell shows ("#DIV/0!" when the file says, else "error"); None if it isn't one."""
    if type(cell).__name__ != "ErrorCell":
        return None
    try:
        text = cell.formatted_value
    except Exception:  # noqa: BLE001
        text = None
    return text if text and text != "None" else "error"


def _cell_json(cell: Any, style: Any = None) -> dict:
    out: dict = {"ref": f"R{cell.row + 1}C{cell.col + 1}", "value": _jsonable(cell.value)}
    if cell.is_formula:
        out["formula"] = cell.formula
    if error_text(cell):
        out["error"] = error_text(cell)
    style = _style_json(cell, style)
    if style:
        out["style"] = style
    out["format"] = _format_json(cell)
    if cell.is_merged and cell.merge_range is not None:
        out["merged"] = {
            "rows": cell.merge_range.num_rows,
            "cols": cell.merge_range.num_cols,
        }
    return out


def read_numbers(path: str | os.PathLike) -> dict:
    """Read a .numbers file into the JSON semantic model.

    Model: {"file", "sheets": [{"name", "tables": [{"name", "num_rows",
    "num_cols", "cells": [cell...]}]}]} with each cell carrying
    ref/value/formula/style/format per the Phase-1 contract.
    """
    path = str(path)
    doc = Document(path)  # RuntimeWarning re unsupported version is benign
    sheets = []
    for i in range(len(doc.sheets)):
        sheet = doc.sheets[i]
        tables = []
        for j in range(len(sheet.tables)):
            table = sheet.tables[j]
            style = StyleCache(table)
            cells = [
                _cell_json(table.cell(r, c), style(table.cell(r, c)))
                for r in range(table.num_rows)
                for c in range(table.num_cols)
            ]
            tables.append(
                {
                    "name": table.name,
                    "num_rows": table.num_rows,
                    "num_cols": table.num_cols,
                    "cells": cells,
                }
            )
        sheets.append({"name": sheet.name, "tables": tables})
    return {
        "file": os.path.basename(path),
        "path": os.path.abspath(path),
        "sheets": sheets,
    }


def read_model_tuples(model: dict) -> list:
    """Flatten a semantic model to comparable tuples (sheet, table, ref,
    value, formula). Used for GATE-1 semantic byte-equality checks."""
    tuples = []
    for sheet in model["sheets"]:
        for table in sheet["tables"]:
            for cell in table["cells"]:
                tuples.append(
                    (
                        sheet["name"],
                        table["name"],
                        cell["ref"],
                        cell["value"],
                        cell.get("formula"),
                    )
                )
    return tuples


# ── B2: edit_cell (AtomicSwap protocol) ───────────────────────────────────────


def _resolve_cell(doc: Document, sheet: str | None, table: str | None):
    if len(doc.sheets) == 0:
        raise CellRefError("document has no sheets")
    if sheet is None:
        if len(doc.sheets) != 1:
            raise CellRefError(
                "document has multiple sheets; specify sheet name"
            )
        sh = doc.sheets[0]
    else:
        sh = None
        for i in range(len(doc.sheets)):
            if doc.sheets[i].name == sheet:
                sh = doc.sheets[i]
                break
        if sh is None:
            raise CellRefError(f"sheet {sheet!r} not found")
    if len(sh.tables) == 0:
        raise CellRefError(f"sheet {sh.name!r} has no tables")
    if table is None:
        if len(sh.tables) != 1:
            raise CellRefError(
                f"sheet {sh.name!r} has multiple tables; specify table name"
            )
        tb = sh.tables[0]
    else:
        tb = None
        for j in range(len(sh.tables)):
            if sh.tables[j].name == table:
                tb = sh.tables[j]
                break
        if tb is None:
            raise CellRefError(
                f"table {table!r} not found in sheet {sh.name!r}"
            )
    return sh, tb


def _parse_ref(ref: str) -> tuple[int, int]:
    """Parse a cell reference. Accepts 'R1C1' and Excel-style 'A1'.

    R1C1 form is ABSOLUTE (row first, then column): 'R3C1' = row 3, col 1.

    Returns 0-based (row, col).
    """
    ref = ref.strip().upper()
    m = re.fullmatch(r"R(\d+)C(\d+)", ref)
    if m:
        row, col = int(m.group(1)), int(m.group(2))
        if row < 1 or col < 1:
            raise CellRefError(f"references are 1-based: {ref!r}")
        return row - 1, col - 1
    m = re.fullmatch(r"([A-Z]+)(\d+)", ref)
    if m:
        col = 0
        for ch in m.group(1):
            col = col * 26 + (ord(ch) - ord("A") + 1)
        row = int(m.group(2))
        if row < 1 or col < 1:
            raise CellRefError(f"references are 1-based: {ref!r}")
        return row - 1, col - 1
    raise CellRefError(f"bad reference {ref!r} (use 'A1' or 'R1C1')")


def _versioned_backup(target: Path, backup_dir: Path) -> Path:
    """Step 1 of every write (shared: backups.make_backup — refuses a file open in the app)."""
    from iwork_studio import backups

    return backups.make_backup(target, backup_dir, keep=0)


def _semantic_key(model: dict) -> list:
    """Sheets/tables/dims/cell payload for GATE-1 semantic equality.

    Cell payload = value, formula, style, format (the full B1 contract),
    excluding 'ref' (position is the tuple key itself).
    """
    key = []
    for sheet in model["sheets"]:
        for table in sheet["tables"]:
            for cell in table["cells"]:
                payload = {
                    k: v for k, v in cell.items() if k not in ("ref",)
                }
                key.append((sheet["name"], table["name"], cell["ref"], json.dumps(payload, sort_keys=True, ensure_ascii=False)))
    return key


MAX_BATCH = 2000
CELL_TYPES = ("text", "number", "date", "duration", "checkbox", "rating")
_FORMAT_IDS = ("_num_format_id", "_currency_format_id", "_date_format_id", "_duration_format_id",
               "_text_format_id", "_bool_format_id")
_DURATION = re.compile(r"(-?)(\d+):([0-5]?\d)(?::([0-5]?\d(?:\.\d+)?))?")


def _typed(value: Any, kind: str | None, ref: str) -> Any:
    """The Python value to write for `value` read as `kind` (None = as it comes)."""
    if kind is not None and kind not in CELL_TYPES:
        raise CellValueError(f"{ref}: type {kind!r} is not one of {list(CELL_TYPES)}")
    if value is None:
        return None
    if kind is None:
        if isinstance(value, (str, bool, int, float, _dt.datetime, _dt.timedelta)):
            return value
        if isinstance(value, _dt.date):
            return _dt.datetime(value.year, value.month, value.day)
        raise CellValueError(f"{ref}: a cell holds text, a number, true/false, a date or a duration, "
                             f"not {type(value).__name__}")
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "text":
        return str(value)
    if kind == "number":
        try:
            return value if is_number else float(str(value))
        except ValueError:
            raise CellValueError(f"{ref}: {value!r} is not a plain number") from None
    if kind == "date":
        if isinstance(value, _dt.date):
            return _typed(value, None, ref)
        try:
            when = _dt.datetime.fromisoformat(str(value).strip())
        except ValueError:
            raise CellValueError(f'{ref}: {value!r} is not an ISO date (use "2026-10-12" or "2026-10-12T14:30")') from None
        if when.tzinfo is not None:
            raise CellValueError(f"{ref}: Numbers dates have no time zone; give the local date and time")
        return when
    if kind == "duration":
        if isinstance(value, _dt.timedelta):
            return value
        if is_number:
            return _dt.timedelta(seconds=value)
        m = _DURATION.fullmatch(str(value).strip())
        if not m:
            raise CellValueError(f'{ref}: {value!r} is not a duration (use "1:30:00", "1:30" for hours and minutes, or seconds)')
        span = _dt.timedelta(hours=int(m[2]), minutes=int(m[3]), seconds=float(m[4] or 0))
        return -span if m[1] else span
    if kind == "checkbox":
        if not isinstance(value, bool):
            raise CellValueError(f"{ref}: a checkbox is true or false, not {value!r}")
        return value
    if not is_number or value not in range(6):
        raise CellValueError(f"{ref}: a star rating is a whole number from 0 to 5, not {value!r}")
    return value


def _batch(cells: Any, tb: Any) -> list[tuple[int, int, Any, str | None]]:
    """{"B2": 10, "C3": {"value": "2026-10-12", "type": "date"}, "D2:D9": None} → [(row, col, value, kind)]."""
    if not isinstance(cells, dict) or not cells:
        raise CellValueError('cells must be {"B2": 10, "C3": "text", …}')
    out: dict = {}
    for ref, spec in cells.items():
        kind = None
        value = spec
        if isinstance(spec, dict):
            if "value" not in spec or set(spec) - {"value", "type"}:
                raise CellValueError(f'{ref}: use {{"value": …, "type": "{"|".join(CELL_TYPES)}"}}')
            value, kind = spec["value"], spec.get("type")
        value = _typed(value, kind, ref)
        first, _, last = str(ref).partition(":")
        r1, c1 = _parse_ref(first)
        r2, c2 = _parse_ref(last) if last else (r1, c1)
        r1, r2, c1, c2 = min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2)
        if last and value is not None:
            raise CellValueError(f"{ref}: a range can only be cleared (null); give each cell its own value")
        if r2 >= tb.num_rows or c2 >= tb.num_cols:
            raise CellRefError(f"ref {ref!r} out of range for table {tb.name!r} ({tb.num_rows}x{tb.num_cols})")
        if len(out) + (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_BATCH:
            raise CellValueError(f"more than {MAX_BATCH} cells in one call; split it into several")
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                if (r, c) in out:
                    raise CellValueError(f"{a1(r, c)} is given twice")
                if type(tb.cell(r, c)).__name__ == "MergedCell":
                    raise CellRefError(f"{a1(r, c)} is hidden inside a merged range; write to its top-left cell")
                out[(r, c)] = (value, kind)
    return [(r, c, value, kind) for (r, c), (value, kind) in out.items()]


def a1(row: int, col: int) -> str:
    letters = ""
    col += 1
    while col:
        col, rem = divmod(col - 1, 26)
        letters = chr(65 + rem) + letters
    return f"{letters}{row + 1}"


def _is_control(cell: Any, name: str) -> bool:
    """Is this cell shown as a checkbox / star rating?"""
    from numbers_parser.constants import FormatType

    fid = cell._bool_format_id if name == "CHECKBOX" else cell._num_format_id
    return (cell._control_id is not None and fid is not None
            and cell._model.table_format(cell._table_id, fid).format_type == getattr(FormatType, name))


def _write_cell(tb: Any, r: int, c: int, value: Any, kind: str | None) -> bool:
    """Write one cell, keeping how the old one was displayed when the kind of value is the
    same (table.write drops the number format). True if a menu or slider was lost."""
    old = tb.cell(r, c)
    tb.write(r, c, value)
    new = tb.cell(r, c)
    kept_control = False
    if type(new) is type(old) and value is not None:
        for fid in _FORMAT_IDS:
            setattr(new, fid, getattr(old, fid))
        new._type = old._type
        new._is_currency = getattr(old, "_is_currency", False)
        kept_control = _is_control(old, "CHECKBOX") or (_is_control(old, "RATING") and value in range(6))
        if kept_control:
            new._control_id = old._control_id
        elif _is_control(old, "RATING"):
            new._num_format_id = None
    if kind == "checkbox":
        tb.set_cell_formatting(r, c, "tickbox")
    elif kind == "rating":
        tb.set_cell_formatting(r, c, "rating")
    elif isinstance(value, _dt.datetime) and new._date_format_id is None:
        has_time = value.time() != _dt.time()
        tb.set_cell_formatting(r, c, "datetime", date_time_format="yyyy-MM-dd HH:mm" if has_time else "yyyy-MM-dd")
    return old._control_id is not None and not kept_control and kind not in ("checkbox", "rating")


def _swap_in(target: Path, doc: Any, verify) -> Any:
    """Save `doc` to a temp file beside `target`, run verify(temp path), then replace atomically."""
    fd, name = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.tmp", suffix=".numbers")
    os.close(fd)
    tmp = Path(name)
    try:
        doc.save(str(tmp))
        out = verify(tmp)
        os.replace(tmp, target)
        return out
    finally:
        tmp.unlink(missing_ok=True)


def _no_app_target(path: str | os.PathLike) -> Path:
    target = Path(path).resolve()
    if not target.exists():
        raise FileNotFoundError(target)
    if contains_charts(target):
        raise ChartRefusalError(
            f"GATE-CHART: {target.name} contains chart archives; "
            "the writer refuses chart-container files until a probe "
            "proves them (accepted scope cut)"
        )
    return target


def edit_cells(
    path: str | os.PathLike,
    cells: dict,
    *,
    sheet: str | None = None,
    table: str | None = None,
    backup_dir: str | os.PathLike | None = None,
    max_backups: int = 10,
) -> dict:
    """Write many cells of one table in one go: one backup, one save, one swap.

    cells = {"B2": 10, "C3": "text", "D4": {"value": "2026-10-12", "type": "date"}, "E2:E9": None}.
    None empties a cell (or a range). Every written cell is read back, and everything else in the
    file (values, formulas, styles, formats, borders, sizes, every other table) is compared with
    the original. One bad cell means nothing is written.
    """
    from iwork_studio.numbers_format import _doc_snap

    target = _no_app_target(path)
    doc = Document(str(target))
    sh, tb = _resolve_cell(doc, sheet, table)
    batch = _batch(cells, tb)
    key = (sh.name, tb.name)
    before = _doc_snap(Document(str(target)))
    lost = [a1(r, c) for r, c, value, kind in batch if _write_cell(tb, r, c, value, kind)]

    bdir = Path(backup_dir) if backup_dir else _bdir_for(target)
    backup_path = _versioned_backup(target, bdir)
    _prune_backups(bdir, max_backups)
    wanted = {(r, c): (value, kind) for r, c, value, kind in batch}
    read_back: dict = {}

    def verify(tmp: Path) -> dict:
        after_doc = Document(str(tmp))
        after = _doc_snap(after_doc)
        if set(after) != set(before):
            raise WriteVerificationError("sheets or tables changed; target untouched")
        for k in before:
            if k != key and after[k] != before[k]:
                raise WriteVerificationError(f"table {k[1]!r} on sheet {k[0]!r} changed too; target untouched")
        b, a = before[key], after[key]
        for part in ("shape", "widths", "heights", "headers", "merges"):
            if a[part] != b[part]:
                raise WriteVerificationError(f"table {part} changed; target untouched")
        got = _resolve_cell(after_doc, *key)[1]
        for rc, was in b["cells"].items():
            now = a["cells"][rc]
            if rc not in wanted:
                if now != was:
                    raise WriteVerificationError(f"{a1(*rc)} changed too; target untouched")
                continue
            value, kind = wanted[rc]
            cell = got.cell(*rc)
            if cell.is_formula or not _same_value(value, cell.value):
                raise WriteVerificationError(
                    f"{a1(*rc)} reads {cell.value!r} after the write, not {value!r}; target untouched")
            if (kind == "checkbox" and not _is_control(cell, "CHECKBOX")) or (
                    kind == "rating" and not _is_control(cell, "RATING")):
                raise WriteVerificationError(f"{a1(*rc)} did not become a {kind}; target untouched")
            if now["style"] != was["style"] or now["border"] != was["border"]:
                raise WriteVerificationError(f"{a1(*rc)} lost its style; target untouched")
            read_back[rc] = _jsonable(cell.value)
        return after

    after = _swap_in(target, doc, verify)
    old = before[key]["cells"]
    sheets_after: dict = {}
    for s, t in after:
        sheets_after.setdefault(s, []).append(t)
    out = {
        "ok": True,
        "file": str(target),
        "sheet": sh.name,
        "table": tb.name,
        "cells_written": len(batch),
        "cells": {a1(*rc): {"before": old[rc]["value"], "after": read_back[rc]} for rc in list(wanted)[:_SHOWN]},
        "backup": str(backup_path),
        "sheets": sheets_after,
    }
    if len(batch) > _SHOWN:
        out["cells_not_listed"] = len(batch) - _SHOWN
    replaced = [a1(*rc) for rc in wanted if old[rc]["formula"]]
    if replaced:
        out["formulas_replaced"] = replaced[:_SHOWN]
    if lost:
        out["controls_removed"] = lost[:_SHOWN]
    looks = [a1(r, c) for r, c, value, _ in batch if isinstance(value, str) and re.match(r"=\s*[\w('\"$+-]", value)]
    if looks:
        out["note"] = f"{', '.join(looks[:5])}: written as text. For a working formula use numbers_set_formula."
    return {**out, **recalc_note(sum(1 for t in after.values() for x in t["cells"].values() if x["formula"]))}


_SHOWN = 50


def edit_cell(
    path: str | os.PathLike,
    ref: str,
    value: Any,
    *,
    type: str | None = None,
    sheet: str | None = None,
    table: str | None = None,
    backup_dir: str | os.PathLike | None = None,
    max_backups: int = 10,
) -> dict:
    """Edit one cell (see edit_cells). type: text | number | date | duration | checkbox | rating.

    Refuses files with charts (ChartRefusalError). Returns the cell before and after.
    """
    row, col = _parse_ref(ref)
    spec = value if type is None else {"value": value, "type": type}
    out = edit_cells(path, {ref: spec}, sheet=sheet, table=table, backup_dir=backup_dir, max_backups=max_backups)
    cell = out.pop("cells")[a1(row, col)]
    out.pop("cells_written")
    where = {"sheet": out.pop("sheet"), "table": out.pop("table")}
    return {"ok": True, "file": out.pop("file"),
            "cell": {**where, "ref": f"R{row + 1}C{col + 1}", "row": row, "col": col, **cell}, **out}


def rename(path: str | os.PathLike, to: str, *, sheet: str | None = None, table: str | None = None,
           backup_dir: str | os.PathLike | None = None, max_backups: int = 10) -> dict:
    """Rename a table (when `table` is given) or a sheet. Formulas point at tables by id, so they
    follow the new name; the rename is refused if any formula would read differently otherwise."""
    from iwork_studio.numbers_format import _doc_snap

    new = str(to or "").strip()
    if not new or "::" in new or "\n" in new:
        raise CellValueError("the new name must be plain text, without '::' or line breaks")
    if sheet is None and table is None:
        raise CellValueError("say what to rename: sheet, or table (with its sheet when there are several)")
    target = _no_app_target(path)
    doc = Document(str(target))
    names = [s.name for s in doc.sheets]
    if table is None:
        if sheet not in names:
            raise CellRefError(f"sheet {sheet!r} not found; sheets: {names}")
        item, taken, old = doc.sheets[names.index(sheet)], names, sheet
    else:
        sh, item = _resolve_cell(doc, sheet, table)
        taken, old = [t.name for t in sh.tables], table
    if new == old:
        raise CellValueError(f"it is already called {new!r}")
    if new in taken:
        raise CellValueError(f"the name {new!r} is already used; pick another")

    before = _doc_snap(Document(str(target)))
    item.name = new
    owner = sheet if table is None else sh.name
    renamed = {k: ((new, k[1]) if table is None else (k[0], new))
               if k[0] == owner and table in (None, k[1]) else k for k in before}

    def same_formula(was: str | None, now: str | None) -> bool:
        if was == now:
            return True
        return bool(was and now) and _drop_name(was, old) == _drop_name(now, new)

    bdir = Path(backup_dir) if backup_dir else _bdir_for(target)
    backup = _versioned_backup(target, bdir)
    _prune_backups(bdir, max_backups)

    def verify(tmp: Path) -> int:
        after = _doc_snap(Document(str(tmp)))
        if list(after) != [renamed[k] for k in before]:
            raise WriteVerificationError("sheets or tables other than the renamed one changed; target untouched")
        follow = 0
        for k, was in before.items():
            now = after[renamed[k]]
            if {x: v for x, v in was.items() if x != "cells"} != {x: v for x, v in now.items() if x != "cells"}:
                raise WriteVerificationError(f"the layout of table {k[1]!r} changed; target untouched")
            for rc, cb in was["cells"].items():
                ca = now["cells"][rc]
                if not same_formula(cb["formula"], ca["formula"]):
                    raise WriteVerificationError(
                        f"the formula in {k[1]}::{a1(*rc)} would change from {cb['formula']!r} to {ca['formula']!r}; "
                        "target untouched. Rename it in Numbers instead")
                follow += cb["formula"] != ca["formula"]
                if {**ca, "formula": None} != {**cb, "formula": None}:
                    raise WriteVerificationError(f"{k[1]}::{a1(*rc)} changed; target untouched")
        return follow

    follow = _swap_in(target, doc, verify)
    out = {"ok": True, "file": str(target), "renamed": "sheet" if table is None else "table", "from": old, "to": new,
           "backup": str(backup)}
    return {**out, "formulas_following_the_new_name": follow} if follow else out


def _drop_name(formula: str, name: str) -> str:
    """The formula with every reference qualifier `name::` (quoted or not) made anonymous."""
    quoted = "'" + name.replace("'", "''") + "'"
    return formula.replace(quoted + "::", "\0::").replace(name + "::", "\0::")


def _same_value(want, got) -> bool:
    """Does the read-back cell hold what was asked for (same kind, same value)?"""
    if want is None:
        return got is None
    if isinstance(want, bool) or isinstance(got, bool):
        return isinstance(want, bool) and isinstance(got, bool) and want == got
    if isinstance(want, (int, float)):
        return isinstance(got, (int, float)) and abs(float(got) - float(want)) <= 1e-9 * max(1.0, abs(float(want)))
    if isinstance(want, str):
        return isinstance(got, str) and got == want
    if isinstance(want, _dt.timedelta):
        return isinstance(got, _dt.timedelta) and abs((got - want).total_seconds()) < 1e-3
    if hasattr(want, "isoformat") and hasattr(got, "isoformat"):
        return want.isoformat()[:19] == got.isoformat()[:19]
    return want == got


def _jsonable(v):
    if isinstance(v, _dt.timedelta):
        seconds = abs(v.total_seconds())
        hours, rest = divmod(seconds, 3600)
        minutes, secs = divmod(rest, 60)
        return f"{'-' if v < _dt.timedelta() else ''}{int(hours)}:{int(minutes):02d}:{secs:06.3f}".removesuffix(".000")
    return v.isoformat() if hasattr(v, "isoformat") else v


def count_formulas(path: str | os.PathLike) -> int:
    return sum(1 for s in Document(str(path)).sheets for t in s.tables
               for r in range(t.num_rows) for c in range(t.num_cols) if t.cell(r, c).is_formula)


def recalc_note(formulas: int) -> dict:
    """Numbers shows the stored result of a formula and doesn't recalculate when it
    opens a file changed without it. Flag files whose formulas may now be stale."""
    if not formulas:
        return {}
    return {"formulas_need_recalc": formulas,
            "next_step": "Formula results in this file still show their old values; Numbers doesn't recalculate "
                         "on open. Run numbers_recalculate (needs Numbers on a Mac) so totals reflect the change."}


# ── bounded reads: what an agent can take in one reply ───────────────────────

READ_CELLS = 2000
MAX_READ_BYTES = 200_000


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode())


def read_range(path: str | os.PathLike, *, sheet: str | None = None, table: str | None = None,
               rng: str | None = None, limit: int = READ_CELLS, details: bool = False) -> dict:
    """The file as rows of values, bounded to `limit` cells and about 200 KB.

    Each table: name, size, header_rows, and rows = {"1": [values…], …} starting at column
    `first_column`. Empty rows and trailing empty cells are left out. Formulas, errors and merges
    are listed by cell. A table that doesn't fit ends with next_range. details=True lists each
    non-empty cell with its style and format instead.
    """
    if rng is not None and table is None and sheet is None:
        with_tables = [(s.name, t.name) for s in Document(str(path)).sheets for t in s.tables]
        if len(with_tables) != 1:
            raise CellRefError(f"range needs a sheet and table; this file has {with_tables[:20]}")
    if limit < 1:
        raise CellRefError("limit must be at least 1")
    doc = Document(str(path))
    out: dict = {"file": os.path.basename(str(path)), "path": os.path.abspath(str(path)), "sheets": []}
    if sheet is not None or table is not None or rng is not None:
        if table is None and rng is None:
            _named = next((s for s in doc.sheets if s.name == sheet), None)
            if _named is None:
                raise CellRefError(f"sheet {sheet!r} not found; sheets: {[s.name for s in doc.sheets]}")
            wanted = [(_named, list(_named.tables))]
        else:
            sh, tb = _resolve_cell(doc, sheet, table)
            wanted = [(sh, [tb])]
    else:
        wanted = [(s, list(s.tables)) for s in doc.sheets]
    cells_left, bytes_left, cut = limit, MAX_READ_BYTES, False
    for sh, tables in wanted:
        entry: dict = {"name": sh.name, "tables": []}
        out["sheets"].append(entry)
        for tb in tables:
            info, used_cells, used_bytes = _read_table(tb, rng, cells_left, bytes_left, details)
            cells_left, bytes_left = cells_left - used_cells, bytes_left - used_bytes
            cut = cut or "next_range" in info
            entry["tables"].append(info)
    if cut:
        out["truncated"] = True
        out["next_step"] = ("Not everything fits in one reply. Read on with sheet, table and range = that table's "
                            "next_range, or ask only for the range you need.")
    return out


def _read_table(tb: Any, rng: str | None, cells_left: int, bytes_left: int, details: bool) -> tuple[dict, int, int]:
    r1, c1, r2, c2 = 0, 0, tb.num_rows - 1, tb.num_cols - 1
    if rng is not None:
        first, _, last = rng.replace(" ", "").partition(":")
        (ra, ca), (rb, cb) = _parse_ref(first), _parse_ref(last or first)
        r1, r2, c1, c2 = min(ra, rb), max(ra, rb), min(ca, cb), max(ca, cb)
        if r2 >= tb.num_rows or c2 >= tb.num_cols:
            raise CellRefError(f"range {rng!r} is outside {tb.name!r}, which is A1:{a1(tb.num_rows - 1, tb.num_cols - 1)}")
    info: dict = {"name": tb.name, "num_rows": tb.num_rows, "num_cols": tb.num_cols,
                  "header_rows": tb.num_header_rows, "header_columns": tb.num_header_cols}
    if c1:
        info["first_column"] = a1(0, c1)[:-1]
    style = StyleCache(tb) if details else None
    rows: dict = {}
    listed: list = []
    formulas: dict = {}
    errors: dict = {}
    used_cells, used_bytes, width = 0, _size(info), c2 - c1 + 1
    row = r1
    while row <= r2:
        values: list = []
        row_formulas, row_errors, row_cells = {}, {}, []
        for col in range(c1, c2 + 1):
            cell = tb.cell(row, col)
            values.append(_jsonable(cell.value))
            error = error_text(cell)
            if details:
                if cell.value not in (None, "") or cell.is_formula or error:
                    row_cells.append({**_cell_json(cell, style(cell)), "ref": a1(row, col)})
                continue
            if cell.is_formula:
                row_formulas[a1(row, col)] = "=" + str(cell.formula).lstrip("=")
            if error:
                row_errors[a1(row, col)] = error
        while values and values[-1] in (None, ""):
            values.pop()
        size = _size(row_cells) if details else (
            _size(values) + _size(row_formulas) + _size(row_errors) + 12 if values or row_formulas or row_errors else 0)
        # always return at least one row to a caller who asked for this table by itself
        started = row > r1 or (bytes_left < MAX_READ_BYTES)
        if started and (used_cells + width > cells_left or used_bytes + size > bytes_left):
            break
        used_cells, used_bytes = used_cells + width, used_bytes + size
        listed += row_cells
        if not details and (values or row_formulas or row_errors):
            rows[str(row + 1)] = values
        formulas.update(row_formulas)
        errors.update(row_errors)
        row += 1
    if details:
        info["cells"] = listed
    else:
        info["rows"] = rows
        info.update({k: v for k, v in (("formulas", formulas), ("errors", errors)) if v})
    merges = [str(m) for m in tb.merge_ranges]
    if merges:
        info["merged"] = merges[:200]
    if row <= r2:
        info["next_range"] = f"{a1(row, c1)}:{a1(r2, c2)}"
    return info, used_cells, used_bytes


def _prune_backups(backup_dir: Path, max_backups: int) -> None:
    from iwork_studio import backups

    backups.prune_dir(backup_dir, max_backups)
