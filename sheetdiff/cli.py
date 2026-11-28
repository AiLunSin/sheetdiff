"""Command line entry point.

Exit codes are part of the contract, so the tool can gate a pipeline:
    0  no difference (or --fail-on none)
    1  difference found
    2  usage / IO / configuration error

Two ways to aim it at files:

``sheetdiff base.xlsx target.xlsx``
    one pair, reports are files.
``sheetdiff --each v1/ v2/``
    every same-named file in the two directories, reports go into directories
    as ``01-items.html`` so a batch cannot overwrite itself.

``--html`` / ``--json`` / ``--xlsx`` / ``--md`` behave identically: a file path
for one pair, a directory for a batch. Markdown is the shape a pull-request
comment wants, so it is the one report most likely to be piped elsewhere.

Configuration priority, highest first: explicit flags > ``[[sheet]]`` > top
level scalars (``--config``) > built-in defaults.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Set

from ._version import __version__
from .batch import BatchError, BatchPlan, plan_batch, report_filename
from .config import (
    WILDCARD_SHEET,
    Config,
    ConfigError,
    fail_on_from_config,
    load_config,
    merge_options,
)
from .diff import DiffError, DiffOptions, DiffResult, diff_books
from .loader import LoadError, load_book
from .normalize import CellOpts, normalize_name
from .report import render_console, write_html, write_json, write_markdown, write_xlsx

#: Batch looks at everything the loader can read, and reports the rest.
_BATCH_PATTERN = "*"

#: Warnings already printed, so a batch of 20 files does not repeat them 20 times.
_WARNED: Set[str] = set()


def _parse_keys(specs: Sequence[str]) -> Dict[str, List[str]]:
    keys: Dict[str, List[str]] = {}
    for spec in specs:
        text = spec.strip()
        if not text:
            continue
        if ":" in text:
            sheet, columns_text = text.split(":", 1)
            sheet = sheet.strip()
        else:
            sheet, columns_text = "*", text
        columns = [column.strip() for column in columns_text.split(",") if column.strip()]
        if not columns:
            raise DiffError(f"--key 格式错误: {spec!r}，应形如 '道具表:ID' 或 'ID'")
        keys.setdefault(sheet, []).extend(columns)
    return keys


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Every option that also exists in ``.sheetdiff.toml`` is declared with
    ``default=argparse.SUPPRESS``. That makes "did the user type it?" an exact
    question (``hasattr``) instead of a guess based on comparing against the
    default, which would misfire when someone types the default value on
    purpose. Untyped options fall back to :func:`_cli_base_options`.
    """
    parser = argparse.ArgumentParser(
        prog="sheetdiff",
        description="按主键对齐的表格差异引擎：把 Excel/CSV 的版本差异变成可审阅的报告和可用的退出码。",
        epilog=(
            "示例: sheetdiff v1.xlsx v2.xlsx --key 道具表:ID --html report.html --fail-on any"
            "  |  批量: sheetdiff --each v1/ v2/ --html out/html --fail-on structural"
        ),
    )
    parser.add_argument("base", nargs="?", help="基准文件 (.xlsx / .xlsm / .csv)")
    parser.add_argument("target", nargs="?", help="目标文件 (.xlsx / .xlsm / .csv)")
    parser.add_argument(
        "--key",
        action="append",
        default=argparse.SUPPRESS,
        metavar="[SHEET:]COL[,COL]",
        help="主键列；可重复。不带 SHEET: 时应用到所有工作表。",
    )
    parser.add_argument(
        "--ignore-column",
        action="append",
        default=argparse.SUPPRESS,
        metavar="COL",
        help="忽略的列（如更新时间）",
    )
    parser.add_argument(
        "--ignore-sheet",
        action="append",
        default=argparse.SUPPRESS,
        metavar="SHEET",
        help="忽略的工作表",
    )
    parser.add_argument(
        "--tolerance", type=float, default=argparse.SUPPRESS, help="数字比较容差，默认 1e-9"
    )
    parser.add_argument(
        "--case-sensitive",
        action="store_true",
        default=argparse.SUPPRESS,
        help="文本区分大小写（默认不区分）",
    )
    parser.add_argument(
        "--strict-types",
        action="store_true",
        default=argparse.SUPPRESS,
        help="文本 \"1\" 与数字 1 视为不同",
    )
    parser.add_argument(
        "--min-similarity",
        type=float,
        default=argparse.SUPPRESS,
        help="无主键时的行配对阈值，默认 0.6",
    )
    parser.add_argument("--header-row", type=int, default=None, help="表头所在行（1 基），默认第一个非空行")
    parser.add_argument("--max-rows", type=int, default=0, help="每个工作表最多读取的数据行数，0 为不限")
    parser.add_argument(
        "--no-formulas", action="store_true", default=argparse.SUPPRESS, help="不比较公式文本"
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="读取 .sheetdiff.toml 配置；CLI 显式参数优先于配置",
    )
    parser.add_argument(
        "--each",
        nargs=2,
        metavar=("BASE_DIR", "TARGET_DIR"),
        help="目录批量：两侧同名文件逐个比对；此时 --html/--json/--xlsx/--md 视为输出目录",
    )
    parser.add_argument("--html", metavar="PATH", help="输出 HTML 报告")
    parser.add_argument("--json", metavar="PATH", help="输出机器可读 JSON")
    parser.add_argument("--xlsx", metavar="PATH", help="输出 Excel 差异工作簿")
    parser.add_argument(
        "--md",
        metavar="PATH",
        help="输出 Markdown 报告（适合贴进 PR 评论 / issue）",
    )
    parser.add_argument(
        "--fail-on",
        choices=["any", "structural", "none"],
        default=argparse.SUPPRESS,
        help="差异时的退出码策略",
    )
    parser.add_argument("--quiet", "-q", action="store_true", help="不打印终端摘要")
    parser.add_argument("--version", action="version", version=f"sheetdiff {__version__}")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")

    if args.each and (args.base or args.target):
        parser.error("--each 与位置参数 base / target 不能同时使用")
    if not args.each and not (args.base and args.target):
        parser.error("需要 base 与 target 两个文件，或使用 --each BASE_DIR TARGET_DIR")

    try:
        config = load_config(args.config) if args.config else None
        explicit = _explicit_options(args)
        fail_on = explicit.get("fail_on") or fail_on_from_config(config) or "any"
        if args.each:
            return _run_batch(args, config, explicit, fail_on, color)
        assert args.base is not None and args.target is not None  # checked above
        return _run_single(args.base, args.target, args, config, explicit, fail_on, color)
    except (LoadError, DiffError, ConfigError, BatchError) as exc:
        print(f"sheetdiff: {exc}", file=sys.stderr)
        return 2


# --------------------------------------------------------------------------- #
# Options
# --------------------------------------------------------------------------- #


def _explicit_options(args: argparse.Namespace) -> Dict[str, Any]:
    """What the user actually typed, keyed like :class:`DiffOptions` fields.

    ``argparse.SUPPRESS`` defaults make this exact: no guessing "did the value
    differ from the default".
    """
    values: Dict[str, Any] = {}
    if hasattr(args, "key"):
        values["keys"] = _parse_keys(args.key)
    if hasattr(args, "ignore_column"):
        values["ignore_columns"] = list(args.ignore_column)
    if hasattr(args, "ignore_sheet"):
        values["ignore_sheets"] = list(args.ignore_sheet)
    if hasattr(args, "tolerance"):
        values["tolerance"] = args.tolerance
    if hasattr(args, "case_sensitive"):
        values["case_sensitive"] = True
    if hasattr(args, "strict_types"):
        values["strict_types"] = True
    if hasattr(args, "min_similarity"):
        values["min_similarity"] = args.min_similarity
    if hasattr(args, "no_formulas"):
        values["include_formulas"] = False
    if hasattr(args, "fail_on"):
        values["fail_on"] = args.fail_on
    return values


def _cli_base_options() -> DiffOptions:
    """The built-in defaults, identical to what the flags alone produce."""
    return DiffOptions(
        keys={},
        ignore_columns=[],
        ignore_sheets=[],
        cell=CellOpts(case_sensitive=False, collapse_ws=True, tolerance=1e-9, strict_types=False),
        min_similarity=0.6,
        include_formulas=True,
    )


def _build_options(
    config: Optional[Config], sheet_names: Sequence[str], explicit: Dict[str, Any]
) -> DiffOptions:
    """defaults → ``[[sheet]]`` → explicit flags, in that order."""
    options = _cli_base_options()
    if config is not None:
        if len(sheet_names) == 1:
            # One table per file: every per-sheet value is unambiguous.
            options = merge_options(config, sheet_names[0], options)
        else:
            options = merge_options(config, WILDCARD_SHEET, options)
            _apply_sheet_keys(options, config)
            _warn_ignored_sheet_scalars(config, sheet_names)
        _warn_sheet_names(
            [entry["name"] for entry in config.sheets], sheet_names, "配置里的 [[sheet]]"
        )
    _apply_explicit(options, explicit)

    typed_keys = explicit.get("keys") or {}
    if typed_keys:
        _warn_sheet_names(
            [name for name in typed_keys if name != WILDCARD_SHEET], sheet_names, "--key"
        )
    return options


def _apply_sheet_keys(options: DiffOptions, config: Config) -> None:
    """Per-sheet keys are the one override the engine can honour workbook-wide."""
    for entry in config.sheets:
        name = entry["name"]
        if name == WILDCARD_SHEET or "key" not in entry:
            continue
        options.keys[name] = list(entry["key"])


def _apply_explicit(options: DiffOptions, explicit: Dict[str, Any]) -> None:
    cell = options.cell
    if any(key in explicit for key in ("tolerance", "case_sensitive", "strict_types")):
        options.cell = CellOpts(
            case_sensitive=bool(explicit.get("case_sensitive", cell.case_sensitive)),
            collapse_ws=cell.collapse_ws,
            tolerance=float(explicit.get("tolerance", cell.tolerance)),
            strict_types=bool(explicit.get("strict_types", cell.strict_types)),
        )
    if "min_similarity" in explicit:
        options.min_similarity = float(explicit["min_similarity"])
    if "include_formulas" in explicit:
        options.include_formulas = bool(explicit["include_formulas"])
    if "ignore_columns" in explicit:
        options.ignore_columns = list(explicit["ignore_columns"])
    if "ignore_sheets" in explicit:
        options.ignore_sheets = list(explicit["ignore_sheets"])
    if "keys" in explicit:
        _apply_explicit_keys(options, explicit["keys"])


def _apply_explicit_keys(options: DiffOptions, keys: Dict[str, List[str]]) -> None:
    if not keys:
        return
    if WILDCARD_SHEET in keys:
        # `--key ID` reads as "use ID everywhere", so it also displaces the
        # per-sheet keys a config file may declare.
        options.keys = {name: list(columns) for name, columns in keys.items()}
        return
    for name, columns in keys.items():
        options.keys[name] = list(columns)


def _warn_once(key: str, message: str) -> None:
    if key in _WARNED:
        return
    _WARNED.add(key)
    print(f"sheetdiff: 警告: {message}", file=sys.stderr)


def _warn_sheet_names(names: Sequence[str], sheet_names: Sequence[str], origin: str) -> None:
    """Sheet names must match exactly, because the engine looks keys up by name.

    A key aimed at a sheet that does not exist is not an error anywhere in the
    pipeline -- it just never applies, and the sheet quietly falls back to
    content alignment. Near misses (case, full-width characters, spaces) are the
    dangerous case: the config or the flag looks right and the primary key is
    silently unused. Say so.
    """
    exact = set(sheet_names)
    close_by_name = {normalize_name(name): name for name in sheet_names}
    for name in names:
        if name == WILDCARD_SHEET or name in exact:
            continue
        close = close_by_name.get(normalize_name(name))
        if close is not None:
            _warn_once(
                f"name-mismatch:{origin}:{name}",
                f"{origin} {name!r} 与工作表 {close!r} 不完全一致"
                "（大小写 / 全角 / 空格），主键不会生效，改成完全一致即可",
            )
            continue
        _warn_once(
            f"unknown-sheet:{origin}:{name}",
            f"{origin} {name!r} 在这份文件里找不到"
            f"（可用: {', '.join(sheet_names) or '空'}），该条主键不生效",
        )


def _warn_ignored_sheet_scalars(config: Config, sheet_names: Sequence[str]) -> None:
    """The engine applies options per workbook, so per-sheet scalars cannot work.

    Same rule as per-sheet keys would need per-sheet options, which is an
    engine change (``diff.py``). Skipping them and saying so beats applying a
    value to the wrong sheet, which would quietly hide changes.
    """
    if len(sheet_names) <= 1:
        return
    for entry in config.sheets:
        name = entry["name"]
        if name == WILDCARD_SHEET:
            continue
        ignored = sorted(key for key in entry if key not in ("name", "key"))
        if not ignored:
            continue
        _warn_once(
            f"sheet-scalar:{name}:{','.join(ignored)}",
            f"[[sheet]] {name!r} 的 {', '.join(ignored)} 无法只对单个工作表生效"
            f"（当前工作簿有 {len(sheet_names)} 个工作表），该覆盖已跳过；key 不受影响",
        )


# --------------------------------------------------------------------------- #
# Running
# --------------------------------------------------------------------------- #


def _compare(
    base_path: str, target_path: str, args: argparse.Namespace, config: Optional[Config],
    explicit: Dict[str, Any],
) -> DiffResult:
    try:
        base = load_book(base_path, header_row=args.header_row, max_rows=args.max_rows)
        target = load_book(target_path, header_row=args.header_row, max_rows=args.max_rows)
    except (LoadError, DiffError):
        raise
    except Exception as exc:  # noqa: BLE001 - 第三方解析器的异常类型不可枚举
        # openpyxl 对损坏的 .xlsx 抛 BadZipFile，zipfile 直接漏到调用方。CLI 的边界
        # 应该给出「读不了这个文件」而不是一段 traceback，否则批量模式会整批中止。
        raise LoadError(
            f"读取失败: {base_path} / {target_path}: {type(exc).__name__}: {exc}"
        ) from exc
    options = _build_options(config, target.sheet_names, explicit)
    return diff_books(base, target, options)


def _write_reports(
    result: DiffResult,
    html: Optional[str],
    json_path: Optional[str],
    xlsx: Optional[str],
    md: Optional[str] = None,
) -> List[str]:
    written: List[str] = []
    if html:
        written.append(write_html(result, html))
    if json_path:
        written.append(write_json(result, json_path))
    if xlsx:
        written.append(write_xlsx(result, xlsx))
    if md:
        written.append(write_markdown(result, md))
    return written


def _run_single(
    base_path: str,
    target_path: str,
    args: argparse.Namespace,
    config: Optional[Config],
    explicit: Dict[str, Any],
    fail_on: str,
    color: bool,
) -> int:
    result = _compare(base_path, target_path, args, config, explicit)

    if not args.quiet:
        print(render_console(result, color=color))

    try:
        written = _write_reports(result, args.html, args.json, args.xlsx, args.md)
    except OSError as exc:
        print(f"sheetdiff: 写报告失败: {exc}", file=sys.stderr)
        return 2

    if written and not args.quiet:
        print("报告: " + "  ".join(written))

    return _exit_code(result, fail_on)


def _run_batch(
    args: argparse.Namespace,
    config: Optional[Config],
    explicit: Dict[str, Any],
    fail_on: str,
    color: bool,
) -> int:
    src_dir, target_dir = args.each
    html_dir = _batch_output_dir(args.html, "--html")
    json_dir = _batch_output_dir(args.json, "--json")
    xlsx_dir = _batch_output_dir(args.xlsx, "--xlsx")
    md_dir = _batch_output_dir(args.md, "--md")

    plan = plan_batch(src_dir, target_dir, pattern=_BATCH_PATTERN)
    if not plan.pairs:
        raise BatchError(f"{src_dir} 与 {target_dir} 里没有同名的可比较文件（.xlsx / .xlsm / .csv）")

    total = len(plan.pairs)
    if not args.quiet:
        print(_paint("sheetdiff", "1", color) + f" --each  {src_dir} → {target_dir}")
        print("─" * 66)

    failures = 0
    changed_pairs = 0
    failing_pairs = 0
    for index, (base_path, target_path) in enumerate(plan.pairs, start=1):
        name = os.path.basename(base_path)
        try:
            result = _compare(base_path, target_path, args, config, explicit)
        except (LoadError, DiffError) as exc:
            failures += 1
            print(f"sheetdiff: [{index}/{total}] {name}: {exc}", file=sys.stderr)
            continue

        try:
            _write_reports(
                result,
                _batch_report(html_dir, index, base_path, ".html"),
                _batch_report(json_dir, index, base_path, ".json"),
                _batch_report(xlsx_dir, index, base_path, ".xlsx"),
                _batch_report(md_dir, index, base_path, ".md"),
            )
        except OSError as exc:
            failures += 1
            print(f"sheetdiff: [{index}/{total}] {name}: 写报告失败: {exc}", file=sys.stderr)

        if result.changed:
            changed_pairs += 1
        if _exit_code(result, fail_on) == 1:
            failing_pairs += 1
        if not args.quiet:
            print(_pair_line(index, total, name, result))

    if not args.quiet:
        print("─" * 66)
        summary = [f"{total} 组中 {changed_pairs} 组有变更"]
        if failing_pairs:
            summary.append(f"{failing_pairs} 组触发 --fail-on {fail_on}")
        if failures:
            summary.append(f"{failures} 组失败")
        print(" · ".join(summary))

    if plan.has_gaps:
        _report_gaps(plan)
    if plan.unreadable:
        _warn_once(
            "unreadable:" + ",".join(plan.unreadable),
            f"跳过 {len(plan.unreadable)} 个无法读取的表格（先用 Excel 另存为 .xlsx）: "
            + ", ".join(os.path.basename(path) for path in plan.unreadable),
        )

    if plan.has_gaps or failures:
        return 2
    return 1 if failing_pairs else 0


def _batch_output_dir(raw: Optional[str], option: str) -> Optional[str]:
    if raw is None:
        return None
    if raw.endswith(("/", "\\")) or os.path.isdir(raw) or not os.path.splitext(raw)[1]:
        return raw
    raise BatchError(f"批量模式下 {option} 需要输出目录（例如 {option} out）而不是文件: {raw!r}")


def _batch_report(directory: Optional[str], index: int, source: str, suffix: str) -> Optional[str]:
    if not directory:
        return None
    return os.path.join(directory, report_filename(index, source, suffix))


def _report_gaps(plan: BatchPlan) -> None:
    missing = len(plan.unpaired_base) + len(plan.unpaired_target)
    print(f"sheetdiff: {missing} 个文件找不到同名配对，未参与比较", file=sys.stderr)
    for path in plan.unpaired_base:
        print(f"  仅基准侧: {path}", file=sys.stderr)
    for path in plan.unpaired_target:
        print(f"  仅目标侧: {path}", file=sys.stderr)


def _pair_line(index: int, total: int, name: str, result: DiffResult) -> str:
    prefix = f"[{index}/{total}] {name}"
    if not result.changed:
        return f"{prefix}  无变更"
    summary = result.summary()
    parts = [
        f"单元格 {summary['cells_changed']}",
        f"行 +{summary['rows_added']}/-{summary['rows_removed']}/~{summary['rows_modified']}",
        f"列 +{summary['columns_added']}/-{summary['columns_removed']}",
    ]
    if result.structural:
        parts.append("结构变更")
    return f"{prefix}  有变更 · " + " · ".join(parts)


def _exit_code(result: DiffResult, fail_on: str) -> int:
    if fail_on == "none":
        return 0
    if fail_on == "structural":
        return 1 if result.structural else 0
    return 1 if result.changed else 0


def _paint(text: str, code: str, color: bool) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if color else text


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
