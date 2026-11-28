"""Diff orchestration: column mapping -> row alignment -> cell comparison."""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .align import ColumnMap, align_rows, match_columns
from .normalize import CellOpts, compare_cells, kind_of, normalize_name
from .types import Book, Sheet

KIND_LABELS = {
    "blank": "空",
    "bool": "布尔",
    "date": "日期",
    "number": "数字",
    "text": "文本",
    "other": "其他",
}


class DiffError(ValueError):
    """Raised for user-facing configuration problems (e.g. unknown key column)."""


def jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return str(value)
        return value
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    return str(value)


def _row_dict(sheet: Sheet, index: int) -> dict[str, Any]:
    row = sheet.rows[index]
    return {
        column: jsonable(row[position] if position < len(row) else None)
        for position, column in enumerate(sheet.columns)
    }


@dataclass
class CellDiff:
    row_key: str
    column: str
    before: Any
    after: Any
    kind: str = "value"  # value | type | formula

    def to_dict(self) -> dict[str, Any]:
        return {
            "row": self.row_key,
            "column": self.column,
            "before": self.before,
            "after": self.after,
            "kind": self.kind,
        }


@dataclass
class SheetDiff:
    name: str
    status: str = "unchanged"  # unchanged | modified | added | removed
    columns_added: list[str] = field(default_factory=list)
    columns_removed: list[str] = field(default_factory=list)
    columns_renamed: list[tuple[str, str]] = field(default_factory=list)
    columns_moved: bool = False
    rows_added: list[dict[str, Any]] = field(default_factory=list)
    rows_removed: list[dict[str, Any]] = field(default_factory=list)
    rows_modified: int = 0
    rows_reordered: bool = False
    cells: list[CellDiff] = field(default_factory=list)
    duplicate_keys: list[tuple[str, int, int]] = field(default_factory=list)
    type_drifts: list[tuple[str, str, str]] = field(default_factory=list)
    row_count_before: int = 0
    row_count_after: int = 0

    @property
    def structural(self) -> bool:
        return bool(
            self.columns_added
            or self.columns_removed
            or self.columns_renamed
            or self.columns_moved
            or self.rows_added
            or self.rows_removed
            or self.type_drifts
            or self.duplicate_keys
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "row_count_before": self.row_count_before,
            "row_count_after": self.row_count_after,
            "columns_added": self.columns_added,
            "columns_removed": self.columns_removed,
            "columns_renamed": [list(pair) for pair in self.columns_renamed],
            "columns_moved": self.columns_moved,
            "rows_added": self.rows_added,
            "rows_removed": self.rows_removed,
            "rows_modified": self.rows_modified,
            "rows_reordered": self.rows_reordered,
            "cells": [cell.to_dict() for cell in self.cells],
            "duplicate_keys": [list(item) for item in self.duplicate_keys],
            "type_drifts": [list(item) for item in self.type_drifts],
            "structural": self.structural,
        }


@dataclass
class DiffOptions:
    keys: dict[str, list[str]] = field(default_factory=dict)
    ignore_columns: list[str] = field(default_factory=list)
    ignore_sheets: list[str] = field(default_factory=list)
    cell: CellOpts = field(default_factory=CellOpts)
    min_similarity: float = 0.6
    include_formulas: bool = True


@dataclass
class DiffResult:
    base_path: str
    target_path: str
    sheets: list[SheetDiff] = field(default_factory=list)
    generated_at: dt.datetime = field(default_factory=lambda: dt.datetime.now().astimezone())
    tolerance: float = 1e-9

    @property
    def changed(self) -> bool:
        return any(sheet.status != "unchanged" for sheet in self.sheets)

    @property
    def structural(self) -> bool:
        return any(sheet.structural for sheet in self.sheets)

    def summary(self) -> dict[str, int]:
        return {
            "sheets": len(self.sheets),
            "sheets_changed": sum(1 for s in self.sheets if s.status != "unchanged"),
            "columns_added": sum(len(s.columns_added) for s in self.sheets),
            "columns_removed": sum(len(s.columns_removed) for s in self.sheets),
            "columns_renamed": sum(len(s.columns_renamed) for s in self.sheets),
            "rows_added": sum(len(s.rows_added) for s in self.sheets),
            "rows_removed": sum(len(s.rows_removed) for s in self.sheets),
            "rows_modified": sum(s.rows_modified for s in self.sheets),
            "cells_changed": sum(len(s.cells) for s in self.sheets),
            "type_drifts": sum(len(s.type_drifts) for s in self.sheets),
            "duplicate_keys": sum(len(s.duplicate_keys) for s in self.sheets),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "generator": "sheetdiff",
            "generated_at": self.generated_at.isoformat(timespec="seconds"),
            "base": self.base_path,
            "target": self.target_path,
            "changed": self.changed,
            "structural": self.structural,
            "summary": self.summary(),
            "sheets": [sheet.to_dict() for sheet in self.sheets],
        }


def diff_books(base: Book, target: Book, options: DiffOptions | None = None) -> DiffResult:
    options = options or DiffOptions()
    result = DiffResult(base_path=base.path, target_path=target.path, tolerance=options.cell.tolerance)

    ignored_sheets = {normalize_name(name) for name in options.ignore_sheets}

    # Two single-table files (typical for CSV, or a workbook whose sheet was
    # renamed) are compared even when the sheet names differ: otherwise a CSV
    # pair would degrade into "one sheet removed, one sheet added".
    if len(base.sheets) == 1 and len(target.sheets) == 1:
        base_sheet, target_sheet = base.sheets[0], target.sheets[0]
        if normalize_name(base_sheet.name) not in ignored_sheets:
            return DiffResult(
                base_path=base.path,
                target_path=target.path,
                sheets=[diff_sheets(base_sheet, target_sheet, options)],
                generated_at=result.generated_at,
                tolerance=options.cell.tolerance,
            )

    ordered_names: list[str] = []
    for name in base.sheet_names + target.sheet_names:
        if name not in ordered_names:
            ordered_names.append(name)

    for name in ordered_names:
        if normalize_name(name) in ignored_sheets:
            continue
        # 名字来自 sheet_names，至少一侧存在；用独立变量名，免得和上面
        # 「两边都只有一张表」分支里的 Sheet 绑定混成一谈。
        base_hit = base.sheet(name)
        target_hit = target.sheet(name)
        if base_hit is not None and target_hit is not None:
            result.sheets.append(diff_sheets(base_hit, target_hit, options))
        elif target_hit is not None:
            result.sheets.append(_single_sheet(target_hit, "added"))
        elif base_hit is not None:
            result.sheets.append(_single_sheet(base_hit, "removed"))
    return result


def _single_sheet(sheet: Sheet, status: str) -> SheetDiff:
    diff = SheetDiff(name=sheet.name, status=status)
    rows = [_row_dict(sheet, index) for index in range(len(sheet.rows))]
    if status == "added":
        diff.columns_added = list(sheet.columns)
        diff.rows_added = rows
        diff.row_count_after = len(sheet.rows)
    else:
        diff.columns_removed = list(sheet.columns)
        diff.rows_removed = rows
        diff.row_count_before = len(sheet.rows)
    return diff


def _find_column(columns: Sequence[str], name: str) -> int | None:
    for index, column in enumerate(columns):
        if column == name:
            return index
    wanted = normalize_name(name)
    for index, column in enumerate(columns):
        if normalize_name(column) == wanted:
            return index
    return None


def _resolve_keys(
    base: Sheet, target: Sheet, mapping: ColumnMap, options: DiffOptions
) -> list[tuple[int, int]]:
    requested = options.keys.get(target.name) or options.keys.get("*") or []
    key_pairs: list[tuple[int, int]] = []
    for name in requested:
        new_index = _find_column(target.columns, name)
        if new_index is None:
            raise DiffError(
                f"工作表 {target.name!r}: 找不到主键列 {name!r}。"
                f"可用列: {', '.join(target.columns) or '(空)'}"
            )
        old_index = mapping.new_to_old.get(new_index)
        if old_index is None:
            raise DiffError(f"工作表 {target.name!r}: 主键列 {name!r} 在基准文件中不存在")
        key_pairs.append((old_index, new_index))
    return key_pairs


def diff_sheets(base: Sheet, target: Sheet, options: DiffOptions) -> SheetDiff:
    diff = SheetDiff(name=target.name)
    diff.row_count_before = len(base.rows)
    diff.row_count_after = len(target.rows)

    mapping = match_columns(base, target, options.cell)
    ignored = {normalize_name(column) for column in options.ignore_columns}

    def ignored_name(column: str) -> bool:
        return normalize_name(column) in ignored

    diff.columns_removed = [base.columns[i] for i in mapping.removed if not ignored_name(base.columns[i])]
    diff.columns_added = [target.columns[i] for i in mapping.added if not ignored_name(target.columns[i])]
    diff.columns_renamed = [
        (base.columns[old], target.columns[new])
        for old, new in mapping.renamed
        if not (ignored_name(base.columns[old]) or ignored_name(target.columns[new]))
    ]
    diff.columns_moved = mapping.reordered

    pairs = [
        (old, new)
        for old, new in mapping.pairs
        if not (ignored_name(base.columns[old]) or ignored_name(target.columns[new]))
    ]
    key_pairs = _resolve_keys(base, target, mapping, options)
    key_target_indices = [new for _, new in key_pairs]

    alignment = align_rows(base, target, pairs, key_pairs, options.cell, options.min_similarity)
    diff.duplicate_keys = alignment.duplicate_keys
    diff.rows_removed = [_row_dict(base, index) for index in alignment.removed]
    diff.rows_added = [_row_dict(target, index) for index in alignment.added]
    diff.rows_reordered = alignment.reordered

    modified_pairs = 0
    for old_row, new_row, _ in alignment.pairs:
        row_changed = False
        if key_target_indices:
            row_key = " / ".join(
                "" if target.cell(new_row, index) is None else str(target.cell(new_row, index))
                for index in key_target_indices
            )
        else:
            row_key = f"第 {new_row + 2} 行"

        for old_column, new_column in pairs:
            before = base.cell(old_row, old_column)
            after = target.cell(new_row, new_column)
            equal, reason = compare_cells(before, after, options.cell)
            column_name = target.columns[new_column]

            if not equal:
                diff.cells.append(
                    CellDiff(
                        row_key=row_key,
                        column=column_name,
                        before=jsonable(before),
                        after=jsonable(after),
                        kind=reason or "value",
                    )
                )
                row_changed = True
            elif reason == "type":
                diff.type_drifts.append((column_name, kind_of(before), kind_of(after)))

            if options.include_formulas:
                formula_before = base.formulas.get((old_row, old_column))
                formula_after = target.formulas.get((new_row, new_column))
                if formula_before and formula_after and formula_before != formula_after:
                    diff.cells.append(
                        CellDiff(
                            row_key=row_key,
                            column=column_name,
                            before=formula_before,
                            after=formula_after,
                            kind="formula",
                        )
                    )
                    row_changed = True

        if row_changed:
            modified_pairs += 1

    diff.rows_modified = modified_pairs
    changed = bool(
        diff.columns_added
        or diff.columns_removed
        or diff.columns_renamed
        or diff.columns_moved
        or diff.rows_added
        or diff.rows_removed
        or diff.cells
        or diff.type_drifts
        or diff.duplicate_keys
    )
    diff.status = "modified" if changed else "unchanged"
    return diff
