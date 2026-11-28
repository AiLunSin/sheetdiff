"""Batch mode: pair two directories file by file.

A batch exists because handoffs do not arrive as a single workbook: a build
ships ``config/items.xlsx`` *and* ``config/levels.xlsx``, and the reviewer wants
one run over both versions of the folder.

Pairing is by exact file name (``items.xlsx`` ↔ ``items.xlsx``). A file without
a counterpart is *reported*, never skipped: a silent skip turns "the new table
was never compared" into "the new table is fine".
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from fnmatch import fnmatch
from typing import List, Tuple

#: Suffixes :func:`sheetdiff.loader.load_book` can actually read.
SPREADSHEET_SUFFIXES = (".xlsx", ".xlsm", ".csv", ".tsv")

#: Spreadsheet formats that exist in the wild but that this tool refuses.
UNREADABLE_SUFFIXES = (".xls", ".xlsb", ".ods", ".numbers")


class BatchError(ValueError):
    """Raised when batch input cannot be paired at all."""


@dataclass
class BatchPlan:
    """What a batch run would compare, plus what it cannot."""

    pairs: List[Tuple[str, str]] = field(default_factory=list)
    unpaired_base: List[str] = field(default_factory=list)
    unpaired_target: List[str] = field(default_factory=list)
    #: Files that look like spreadsheets but cannot be read (.xls, .ods, ...).
    unreadable: List[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """Every file on either side found a counterpart."""
        return not self.unpaired_base and not self.unpaired_target

    @property
    def has_gaps(self) -> bool:
        return bool(self.unpaired_base or self.unpaired_target)


def plan_batch(src_dir: str, dst_dir: str, pattern: str = "*.xlsx") -> BatchPlan:
    """Pair ``src_dir`` and ``dst_dir`` by file name.

    ``pattern`` is a :mod:`fnmatch` pattern for candidate files; only suffixes
    in :data:`SPREADSHEET_SUFFIXES` are considered, so ``pattern="*"`` on a
    folder full of READMEs and .xls files still does the right thing.
    """
    base_dir = _require_dir(src_dir, "基准目录")
    target_dir = _require_dir(dst_dir, "目标目录")
    plan = BatchPlan()

    base_files = _candidates(base_dir, pattern, plan)
    target_files = _candidates(target_dir, pattern, plan)

    base_by_name = {os.path.basename(path): path for path in base_files}
    target_by_name = {os.path.basename(path): path for path in target_files}

    for name, base_path in base_by_name.items():
        target_path = target_by_name.get(name)
        if target_path is None:
            plan.unpaired_base.append(base_path)
        else:
            plan.pairs.append((base_path, target_path))
    for name, target_path in target_by_name.items():
        if name not in base_by_name:
            plan.unpaired_target.append(target_path)

    plan.pairs.sort(key=lambda pair: os.path.basename(pair[0]))
    plan.unpaired_base.sort()
    plan.unpaired_target.sort()
    return plan


def pair_files(src_dir: str, dst_dir: str, pattern: str = "*.xlsx") -> List[Tuple[str, str]]:
    """The ``(base, target)`` pairs of a batch, in file-name order.

    Use :func:`plan_batch` when you also need to know about files that had no
    counterpart -- this function returns the pairs only.
    """
    return plan_batch(src_dir, dst_dir, pattern).pairs


def report_filename(index: int, source: str, suffix: str, width: int = 2) -> str:
    """``report_filename(3, "a/items.xlsx", ".html")`` -> ``"03-items.html"``.

    The running number keeps a batch from overwriting its own reports, and comes
    first so the files sort in comparison order in a file manager.
    """
    stem = os.path.splitext(os.path.basename(source))[0] or "report"
    if not suffix.startswith("."):
        suffix = "." + suffix
    return f"{index:0{width}d}-{stem}{suffix}"


def _require_dir(path: str, label: str) -> str:
    if not os.path.exists(path):
        raise BatchError(f"{label}不存在: {path}")
    if not os.path.isdir(path):
        raise BatchError(f"{label}不是一个目录: {path}")
    return path


def _candidates(directory: str, pattern: str, plan: BatchPlan) -> List[str]:
    names = [name for name in os.listdir(directory) if _matches(name, pattern)]
    readable: List[str] = []
    for name in sorted(names):
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        suffix = os.path.splitext(path)[1].lower()
        if suffix in SPREADSHEET_SUFFIXES:
            readable.append(path)
        elif suffix in UNREADABLE_SUFFIXES:
            plan.unreadable.append(path)
    return readable


def _matches(name: str, pattern: str) -> bool:
    # "*" must not pick up dotfiles, mirroring how glob treats them.
    if name.startswith("."):
        return False
    return fnmatch(name.lower(), pattern.lower())
