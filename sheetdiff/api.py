"""Library entry points.

The CLI is a thin wrapper over :func:`diff_files`; anything the command line can
do, an embedding application can do without shelling out::

    from sheetdiff import diff_files

    result = diff_files("v1.xlsx", "v2.xlsx", keys={"道具表": ["ID"]})
    if result.structural:
        raise SystemExit("配置表结构变了，需要人工确认")
    for cell in result.sheets[0].cells:
        print(cell.row_key, cell.column, cell.before, "->", cell.after)
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence

from .diff import DiffOptions, DiffResult, diff_books
from .loader import load_book
from .normalize import CellOpts


def diff_files(
    base: str,
    target: str,
    *,
    keys: Optional[Dict[str, List[str]]] = None,
    ignore_columns: Iterable[str] = (),
    ignore_sheets: Iterable[str] = (),
    tolerance: float = 1e-9,
    min_similarity: float = 0.6,
    case_sensitive: bool = True,
    strict_types: bool = False,
    include_formulas: bool = True,
    header_row: Optional[int] = None,
    max_rows: int = 0,
) -> DiffResult:
    """Compare two spreadsheet files and return a :class:`DiffResult`.

    ``keys`` maps a sheet name to its primary key columns; the special key
    ``"*"`` applies to every sheet. Without a key, rows are aligned by content.
    """
    options = DiffOptions(
        keys=dict(keys or {}),
        ignore_columns=list(ignore_columns),
        ignore_sheets=list(ignore_sheets),
        cell=CellOpts(
            case_sensitive=case_sensitive,
            tolerance=tolerance,
            strict_types=strict_types,
        ),
        min_similarity=min_similarity,
        include_formulas=include_formulas,
    )
    return diff_books(
        load_book(base, header_row=header_row, max_rows=max_rows),
        load_book(target, header_row=header_row, max_rows=max_rows),
        options,
    )
