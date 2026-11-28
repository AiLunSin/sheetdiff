"""Core data structures for a loaded spreadsheet."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class Sheet:
    """A single table: a header row plus rectangular data rows."""

    name: str
    columns: List[str] = field(default_factory=list)
    rows: List[List[Any]] = field(default_factory=list)
    # (data_row_index, column_index) -> raw formula text, xlsx sources only
    formulas: Dict[Tuple[int, int], str] = field(default_factory=dict)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def col_count(self) -> int:
        return len(self.columns)

    def cell(self, row_index: int, col_index: int) -> Any:
        """Return the value, or None for out-of-range / ragged rows."""
        if row_index < 0 or row_index >= len(self.rows):
            return None
        row = self.rows[row_index]
        if col_index < 0 or col_index >= len(row):
            return None
        return row[col_index]


@dataclass
class Book:
    """A loaded workbook (or a single CSV file mapped to one sheet)."""

    path: str
    fmt: str
    sheets: List[Sheet] = field(default_factory=list)

    @property
    def sheet_names(self) -> List[str]:
        return [s.name for s in self.sheets]

    def sheet(self, name: str) -> Optional[Sheet]:
        for sheet in self.sheets:
            if sheet.name == name:
                return sheet
        return None
