"""Core data structures for a loaded spreadsheet."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Sheet:
    """A single table: a header row plus rectangular data rows."""

    name: str
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    # (data_row_index, column_index) -> raw formula text, xlsx sources only
    formulas: dict[tuple[int, int], str] = field(default_factory=dict)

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
    sheets: list[Sheet] = field(default_factory=list)

    @property
    def sheet_names(self) -> list[str]:
        return [s.name for s in self.sheets]

    def sheet(self, name: str) -> Sheet | None:
        for sheet in self.sheets:
            if sheet.name == name:
                return sheet
        return None
