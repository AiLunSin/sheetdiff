"""Benchmark the engine on 10k / 50k / 100k row config tables.

Two paths are measured for every size:

* ``key``   - rows aligned by primary key (the fast path users are told to use)
* ``nokey`` - no primary key, rows aligned by content (the fallback path)

For each path we report load time, diff time, ``tracemalloc`` peak and the size
of the result. Peak memory is measured in a second pass: ``tracemalloc`` slows
the interpreter down by 2-4x, so timing and memory must not share a run.

Usage::

    python bench/run.py                                  # CI default: 2k rows
    python bench/run.py --rows 1000,10000,50000,100000    # full baseline
    python bench/run.py --rows 100000 --format csv        # CSV only
    python bench/run.py --rows 100000 --no-mem             # timing only

Exit code is 0 as long as every case completed; this is a benchmark, not a
gate. ``--budget`` turns it into a gate for CI.
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gen  # noqa: E402  (sibling script, not a package)

from sheetdiff import DiffOptions, diff_books, load_book  # noqa: E402

CASE_KEY = "key"
CASE_NOKEY = "nokey"


def _options(case: str) -> DiffOptions:
    if case == CASE_KEY:
        # "*" rather than the sheet name: CSV sheets are named after the file.
        return DiffOptions(keys={"*": ["ID"]})
    return DiffOptions()


def _run_once(base: str, target: str, case: str) -> Tuple[float, float, Dict[str, int]]:
    """Timed pass without tracemalloc."""
    options = _options(case)
    start = time.perf_counter()
    base_book = load_book(base)
    target_book = load_book(target)
    loaded = time.perf_counter()
    result = diff_books(base_book, target_book, options)
    finished = time.perf_counter()
    counts = result.summary()
    return loaded - start, finished - loaded, counts


def _peak_mb(base: str, target: str, case: str) -> float:
    """Peak memory of load+diff in a dedicated pass."""
    gc.collect()
    tracemalloc.start()
    try:
        _run_once(base, target, case)
        peak = tracemalloc.get_traced_memory()[1] / 1e6
    finally:
        tracemalloc.stop()
    return peak


def _fmt(value: float, digits: int = 2) -> str:
    return ("%%.%df" % digits) % value


def _print_table(rows: Sequence[Dict[str, Any]]) -> None:
    header = ("行数", "列数", "格式", "路径", "加载s", "比对s", "峰值MB", "单元格", "增行", "删行", "改行")
    widths = (8, 4, 5, 6, 8, 8, 9, 8, 6, 6, 6)
    line = "  ".join(_pad(text, width) for text, width in zip(header, widths))
    print(line)
    print("-" * len(line))
    for row in rows:
        cells = [
            str(row["rows"]),
            str(row["cols"]),
            row["fmt"],
            row["case"],
            _fmt(row["load_s"]),
            _fmt(row["diff_s"]),
            _fmt(row["peak_mb"], 1),
            str(row["cells_changed"]),
            str(row["rows_added"]),
            str(row["rows_removed"]),
            str(row["rows_modified"]),
        ]
        print("  ".join(_pad(text, width) for text, width in zip(cells, widths)))


def _pad(text: str, width: int) -> str:
    """Pad to ``width`` display columns, counting CJK glyphs as two."""
    display = sum(2 if ord(char) > 0x2E80 else 1 for char in text)
    return text + " " * max(0, width - display)


def _write_csv(path: str, rows: Sequence[Dict[str, Any]]) -> str:
    import csv

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "rows",
        "cols",
        "fmt",
        "case",
        "load_s",
        "diff_s",
        "total_s",
        "peak_mb",
        "cells_changed",
        "rows_added",
        "rows_removed",
        "rows_modified",
    ]
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})
    return str(target)


def run(args: argparse.Namespace) -> int:
    sizes = [int(part) for part in str(args.rows).split(",") if part.strip()]
    cases = [CASE_KEY, CASE_NOKEY] if args.cases == "both" else [args.cases]
    formats = [part.strip() for part in args.format.split(",") if part.strip()]
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    collected: List[Dict[str, Any]] = []
    for size in sizes:
        for fmt in formats:
            base, target = gen.generate_pair(
                str(workdir),
                size,
                cols=args.cols,
                fmt=fmt,
                edit=args.edit,
                add=args.add,
                remove=args.remove,
                shuffle=args.shuffle,
            )
            for case in cases:
                load_s, diff_s, counts = _run_once(base, target, case)
                peak = 0.0 if args.no_mem else _peak_mb(base, target, case)
                row = {
                    "rows": size,
                    "cols": args.cols,
                    "fmt": fmt,
                    "case": case,
                    "load_s": round(load_s, 3),
                    "diff_s": round(diff_s, 3),
                    "total_s": round(load_s + diff_s, 3),
                    "peak_mb": round(peak, 1),
                    "cells_changed": counts["cells_changed"],
                    "rows_added": counts["rows_added"],
                    "rows_removed": counts["rows_removed"],
                    "rows_modified": counts["rows_modified"],
                }
                collected.append(row)
                print(
                    "%-6s %6d 行 %s: 加载 %.2fs / 比对 %.2fs / 峰值 %sMB / 改动单元格 %d"
                    % (
                        case,
                        size,
                        fmt,
                        load_s,
                        diff_s,
                        "-" if args.no_mem else _fmt(peak, 1),
                        counts["cells_changed"],
                    )
                )
            if not args.keep:
                for path in (base, target):
                    try:
                        os.remove(path)
                    except OSError:
                        pass

    print()
    _print_table(collected)
    csv_path = _write_csv(args.csv, collected)
    print("\nCSV: %s" % csv_path)

    if args.budget > 0:
        worst = max(collected, key=lambda item: item["total_s"])
        if worst["total_s"] > args.budget:
            print(
                "\n超出预算: %s %d 行耗时 %.2fs > %.2fs"
                % (worst["case"], worst["rows"], worst["total_s"], args.budget)
            )
            return 1
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="sheetdiff 引擎基准")
    parser.add_argument(
        "--rows",
        default="2000",
        help="行数，逗号分隔，如 1000,10000,50000,100000；CI 默认 2000",
    )
    parser.add_argument("--cols", type=int, default=30, help="列数，上限 30")
    parser.add_argument("--format", default="xlsx", help="xlsx / csv / 逗号分隔两者")
    parser.add_argument("--cases", default="both", choices=["both", CASE_KEY, CASE_NOKEY])
    parser.add_argument("--edit", type=float, default=0.02, help="被修改的单元格比例")
    parser.add_argument("--add", type=float, default=0.01)
    parser.add_argument("--remove", type=float, default=0.01)
    parser.add_argument("--shuffle", action="store_true", help="打乱目标表行序")
    parser.add_argument("--no-mem", action="store_true", help="跳过 tracemalloc 峰值测量（更快）")
    parser.add_argument("--keep", action="store_true", help="保留生成的表格文件")
    parser.add_argument("--workdir", default="bench/data")
    parser.add_argument("--csv", default="bench/results.csv")
    parser.add_argument("--budget", type=float, default=0.0, help="总耗时上限（秒），超过则退出码 1")
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
