"""Reading .xlsx / .csv into :class:`sheetdiff.types.Book`.

Only the first non-empty row is used as the header. Everything below it is
data. This is deliberate: the tool targets *config tables and data handoffs*,
which are conventionally single-header blocks, not free-form reports.

Loading a 100k x 30 workbook is the difference between "usable in CI" and "go
get coffee", so this module is written around three constraints:

* **One pass, one copy.** Rows are coerced and filtered while the parser is
  still streaming them; the intermediate ``list(list(...))`` the earlier
  version built doubled both peak memory and load time.
* **No second parse for formulas.** Formula text used to require opening the
  workbook a second time (``data_only=False``), which doubled load time on
  every file, including the overwhelming majority that contain no formulas at
  all. A cheap scan of the sheet XML for ``<f>`` decides whether the second
  pass is worth it.
* **Deduplicate repeated text.** Config tables repeat the same handful of
  values in every row; interning them keeps a 3M-cell workbook well under the
  300MB peak we budget for.

The :class:`Sheet` model is deliberately unchanged - row alignment needs random
access, so a generator-based API would just move the cost elsewhere.
"""

from __future__ import annotations

import codecs
import csv
import datetime as _dt
import io
import itertools
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from .normalize import is_blank
from .types import Book, Sheet

_PRIMITIVES = (str, int, float, bool, type(None), _dt.datetime, _dt.date, _dt.time)
_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16", "latin-1")

# Formulas are detected by scanning the raw sheet XML: ``<f>`` / ``<f ...>``.
# ``<formula1>`` (data validation) must not match, hence the explicit
# terminator class rather than a bare ``<f`` prefix test.
_FORMULA_TAG = re.compile(rb"<f[ >]")

# Stop growing the intern table past this many entries: past that point the
# table itself costs more than the duplicates it saves.
_INTERN_LIMIT = 200_000


class LoadError(ValueError):
    """Raised when a file cannot be interpreted as a table."""


def load_book(
    path: str,
    header_row: Optional[int] = None,
    max_rows: int = 0,
    sheet_name: Optional[str] = None,
) -> Book:
    """Load ``path`` into a :class:`Book`.

    header_row: 1-based row index of the header, default = first non-empty row.
    max_rows:   truncate each sheet after N data rows (0 = no limit).
    sheet_name: keep only this sheet (xlsx only).
    """
    file_path = Path(path)
    if not file_path.exists():
        raise LoadError(f"文件不存在: {path}")
    if not file_path.is_file():
        raise LoadError(f"不是一个文件: {path}")

    suffix = file_path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        book = _load_xlsx(file_path, header_row, max_rows)
    elif suffix in (".csv", ".tsv", ".txt"):
        book = _load_csv(file_path, header_row, max_rows)
    elif suffix == ".xls":
        raise LoadError(
            "不支持旧版 .xls。请先在 Excel/WPS 中另存为 .xlsx，"
            "或使用 `libreoffice --headless --convert-to xlsx` 转换。"
        )
    else:
        raise LoadError(f"不支持的文件类型: {suffix or '(无扩展名)'}，支持 .xlsx / .xlsm / .csv")

    if sheet_name:
        target = book.sheet(sheet_name)
        if target is None:
            raise LoadError(f"找不到工作表: {sheet_name} (可用: {book.sheet_names})")
        book.sheets = [target]
    return book


def _coerce(value: Any, intern: Optional[Dict[str, str]] = None) -> Any:
    if isinstance(value, str):
        if intern is None:
            return value
        cached = intern.get(value)
        if cached is not None:
            return cached
        if len(intern) < _INTERN_LIMIT:
            intern[value] = value
        return value
    if isinstance(value, _PRIMITIVES):
        return value
    return str(value)


def _coerce_row(values: Iterable[Any], intern: Optional[Dict[str, str]]) -> List[Any]:
    return [_coerce(value, intern) for value in values]


def _load_xlsx(path: Path, header_row: Optional[int], max_rows: int) -> Book:
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover
        raise LoadError("缺少依赖 openpyxl，请运行 `pip install openpyxl`") from exc

    values_wb = _open_workbook(openpyxl, path, data_only=True)
    formula_wb = None
    if _file_has_formulas(path):
        try:
            formula_wb = openpyxl.load_workbook(str(path), data_only=False, read_only=True)
        except Exception:  # noqa: BLE001 - formulas are a nice-to-have
            formula_wb = None

    sheets: List[Sheet] = []
    try:
        for ws in values_wb.worksheets:
            formula_rows: Optional[Iterator[Sequence[Any]]] = None
            if formula_wb is not None:
                try:
                    formula_rows = formula_wb[ws.title].iter_rows(values_only=True)
                except KeyError:
                    formula_rows = None
            sheets.append(
                _build_sheet(
                    ws.title,
                    ws.iter_rows(values_only=True),
                    formula_rows,
                    header_row,
                    max_rows,
                )
            )
    finally:
        values_wb.close()
        if formula_wb is not None:
            formula_wb.close()

    return Book(path=str(path), fmt="xlsx", sheets=sheets)


def _open_workbook(openpyxl: Any, path: Path, data_only: bool) -> Any:
    """Open a workbook, turning parser failures into :class:`LoadError`.

    A truncated download or a ``.txt`` renamed to ``.xlsx`` makes openpyxl
    raise ``BadZipFile`` / ``InvalidFileException``. Those are user-facing
    problems, not crashes: the CLI maps ``LoadError`` to exit code 2, and a
    batch run should skip the broken file instead of dumping a traceback.
    """
    try:
        return openpyxl.load_workbook(str(path), data_only=data_only, read_only=True)
    except LoadError:
        raise
    except Exception as exc:  # noqa: BLE001 - any parser failure is a load failure
        raise LoadError(
            f"读取失败: {path.name} 可能已损坏，或不是真正的 .xlsx（{type(exc).__name__}: {exc}）"
        ) from exc


def _file_has_formulas(path: Path) -> bool:
    """True when any worksheet XML contains a formula element.

    A full 100k-row workbook decompresses in well under a second, which is an
    order of magnitude cheaper than parsing it twice with openpyxl. Anything
    unreadable is treated as "may contain formulas": correctness first, the
    second pass is merely slow.
    """
    try:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if not (name.startswith("xl/worksheets/") and name.endswith(".xml")):
                    continue
                with archive.open(name) as handle:
                    carry = b""
                    while True:
                        chunk = handle.read(1 << 20)
                        if not chunk:
                            break
                        if _FORMULA_TAG.search(carry + chunk):
                            return True
                        carry = chunk[-8:]
    except (zipfile.BadZipFile, OSError, RuntimeError):
        return True
    return False


def _load_csv(path: Path, header_row: Optional[int], max_rows: int) -> Book:
    encoding = _detect_encoding(path)
    try:
        with path.open("r", encoding=encoding, newline="") as handle:
            head = handle.read(8192)
    except (UnicodeDecodeError, LookupError):  # pragma: no cover - defensive
        head = ""
    try:
        dialect = csv.Sniffer().sniff(head, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel

    rows = _iter_csv_rows(path, encoding, dialect)
    sheet = _build_sheet(path.stem, rows, None, header_row, max_rows)
    return Book(path=str(path), fmt="csv", sheets=[sheet])


def _iter_csv_rows(path: Path, encoding: str, dialect: Any) -> Iterator[List[Any]]:
    """Stream the file instead of materialising text + rows at once."""
    try:
        handle = path.open("r", encoding=encoding, newline="")
    except (LookupError, UnicodeError):  # pragma: no cover - defensive
        for row in _fallback_rows(path, dialect, encoding):
            yield row
        return

    with handle:
        try:
            for row in csv.reader(handle, dialect):
                yield [_parse_csv_cell(cell) for cell in row]
        except UnicodeDecodeError:
            # A byte sequence outside our sample; re-read leniently rather than
            # handing the user a decode traceback.
            for row in _fallback_rows(path, dialect, encoding):
                yield row


def _fallback_rows(path: Path, dialect: Any, encoding: str) -> List[List[Any]]:
    try:
        text = path.read_bytes().decode(encoding, errors="replace")
    except LookupError:  # pragma: no cover - defensive
        text = path.read_bytes().decode("utf-8", errors="replace")
    return [[_parse_csv_cell(cell) for cell in row] for row in csv.reader(io.StringIO(text), dialect)]


def _detect_encoding(path: Path) -> str:
    """Pick the first encoding that decodes the head of the file cleanly.

    Two details matter here. The sample is decoded with an *incremental*
    decoder: a 64KiB cut routinely lands in the middle of a multi-byte
    character, and a strict one-shot decode would then reject UTF-8 and fall
    through to GB18030, mangling the header. And byte-order marks are matched
    explicitly before the guessing starts, utf-32 ahead of utf-16 because its
    little-endian BOM starts with the utf-16 one.
    """
    sample = path.read_bytes()[:65536]
    for bom, encoding in (
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF32_LE, "utf-32"),
        (codecs.BOM_UTF32_BE, "utf-32"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if sample.startswith(bom):
            return encoding

    for encoding in _ENCODINGS:
        try:
            codecs.getincrementaldecoder(encoding)().decode(sample, final=False)
        except (UnicodeDecodeError, LookupError):
            continue
        return encoding
    return "utf-8"


def _parse_csv_cell(cell: Optional[str]) -> Any:
    if cell is None:
        return None
    text = cell.strip()
    if text == "":
        return None
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        return text[1:-1]
    return text


def _build_sheet(
    name: str,
    rows_iter: Iterable[Sequence[Any]],
    formula_rows: Optional[Iterable[Sequence[Any]]] = None,
    header_row: Optional[int] = None,
    max_rows: int = 0,
) -> Sheet:
    """Build a :class:`Sheet` from a row iterator, without a second copy.

    Mirrors the previous list-based builder exactly: first non-empty row is the
    header (unless ``header_row`` says otherwise), blank data rows are dropped
    but still counted for formula coordinates, and trailing blanks vanish
    because blank rows are never kept.
    """
    intern: Dict[str, str] = {}
    # header_row=0 and None both mean "first non-empty row".
    pinned = (header_row - 1) if header_row else None
    header: Optional[List[Any]] = None
    data: List[List[Any]] = []
    formulas: Dict[Tuple[int, int], str] = {}
    widest = 0
    saw_rows = False

    paired = (
        itertools.zip_longest(rows_iter, formula_rows, fillvalue=None)
        if formula_rows is not None
        else ((row, None) for row in rows_iter)
    )

    for position, (raw_row, raw_formula) in enumerate(paired):
        if raw_row is None:
            break
        saw_rows = True
        row = _coerce_row(raw_row, intern)
        if header is None:
            # Skip leading blank rows unless the caller pinned the header.
            if pinned is None and all(is_blank(value) for value in row):
                continue
            if pinned is not None and position != pinned:
                continue
            header = row
            widest = max(widest, len(row))
            continue

        widest = max(widest, len(row))
        if all(is_blank(value) for value in row):
            continue

        if raw_formula is not None:
            kept = len(data)
            for col, cell in enumerate(raw_formula):
                if isinstance(cell, str) and cell.startswith("="):
                    formulas[(kept, col)] = cell

        data.append(row)
        if max_rows and len(data) >= max_rows:
            break

    if header is None:
        if pinned is not None and saw_rows:
            raise LoadError(f"工作表 {name!r} 的表头行 {header_row} 超出范围")
        return Sheet(name=name)

    width = max(widest, len(header))
    if width and any(len(row) < width for row in data):
        for row in data:
            if len(row) < width:
                row.extend([None] * (width - len(row)))

    columns = _make_columns(header, width)
    if formulas:
        formulas = {key: text for key, text in formulas.items() if key[1] < width}
    return Sheet(name=name, columns=columns, rows=data, formulas=formulas)


def _make_columns(header: Sequence[Any], width: int) -> List[str]:
    columns: List[str] = []
    seen: dict = {}
    for index in range(width):
        value = header[index] if index < len(header) else None
        label = "" if is_blank(value) else str(value).strip()
        if not label:
            label = f"col{index + 1}"
        count = seen.get(label, 0) + 1
        seen[label] = count
        if count > 1:
            label = f"{label} #{count}"
        columns.append(label)
    return columns


