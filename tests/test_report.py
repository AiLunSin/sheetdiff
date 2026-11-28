"""Tests for the report layer: Markdown output and HTML size control.

Run with: python -m unittest discover -s tests
"""

from __future__ import annotations

import inspect
import os
import re
import shutil
import unittest
import uuid
from unittest import mock

from sheetdiff import report
from sheetdiff.diff import CellDiff, DiffResult, SheetDiff

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP_ROOT = os.path.join(_PROJECT_ROOT, ".tmp")


def sheet(
    name: str,
    cells=None,
    status: str = "modified",
    rows_added=None,
    rows_removed=None,
    rows_modified: int = 0,
    columns_added=None,
    columns_removed=None,
    columns_renamed=None,
    columns_moved: bool = False,
    rows_reordered: bool = False,
    type_drifts=None,
    duplicate_keys=None,
    row_count_before: int = 0,
    row_count_after: int = 0,
) -> SheetDiff:
    return SheetDiff(
        name=name,
        status=status,
        columns_added=list(columns_added or []),
        columns_removed=list(columns_removed or []),
        columns_renamed=list(columns_renamed or []),
        columns_moved=columns_moved,
        rows_added=list(rows_added or []),
        rows_removed=list(rows_removed or []),
        rows_modified=rows_modified,
        rows_reordered=rows_reordered,
        cells=list(cells or []),
        duplicate_keys=list(duplicate_keys or []),
        type_drifts=list(type_drifts or []),
        row_count_before=row_count_before,
        row_count_after=row_count_after,
    )


def result(*sheets: SheetDiff) -> DiffResult:
    return DiffResult(
        base_path="examples/items_v1.xlsx", target_path="examples/items_v2.xlsx", sheets=list(sheets)
    )


def many_cells(count: int, sheet_name: str = "道具表") -> list:
    return [
        CellDiff(
            row_key=str(index + 1),
            column="攻击力",
            before=index,
            after=index + 1,
            kind="value",
        )
        for index in range(count)
    ]


class MarkdownTests(unittest.TestCase):
    def test_overview_structure_and_cell_table(self):
        target = result(
            sheet(
                "道具表",
                cells=[
                    CellDiff(row_key="15", column="攻击力", before=202, after="202", kind="type"),
                    CellDiff(row_key="16", column="价格", before=10, after=12, kind="value"),
                ],
                rows_modified=2,
                columns_added=["新列"],
                columns_removed=["旧列"],
                columns_renamed=[("售价", "价格")],
                type_drifts=[("攻击力", "number", "text")],
                duplicate_keys=[("7", 3, 41)],
                row_count_before=300,
                row_count_after=301,
            ),
            sheet("关卡表", status="unchanged", row_count_before=12, row_count_after=12),
        )

        text = report.render_markdown(target)

        # Overview table carries 工作表/行/列/单元格.
        self.assertIn("| 工作表 | 状态 | 行 | 行变更 | 列变更 | 单元格 |", text)
        self.assertIn("| 道具表 | 有变更 | 300 → 301 | +0 / -0 / ~2 | +1 / -1 / ~1 | 2 |", text)
        self.assertIn("| 关卡表 | 无变更 | 12 → 12 | +0 / -0 / ~0 | +0 / -0 / ~0 | 0 |", text)

        # Totals and structural section.
        self.assertIn("**合计**：1/2 个工作表有变更", text)
        self.assertIn("### 结构变更", text)
        self.assertIn("新增列", text)
        self.assertIn("列改名", text)
        self.assertIn("类型漂移", text)
        self.assertIn("主键重复", text)

        # Per-sheet cell table for the changed sheet only.
        self.assertIn("### 道具表", text)
        self.assertNotIn("### 关卡表", text)
        self.assertIn("| 行 | 列 | 变更前 | 变更后 | 类型 |", text)
        self.assertIn("| 15 | 攻击力 | 202 | 202 | 值/类型 |", text)
        self.assertIn("| 16 | 价格 | 10 | 12 | 值 |", text)

    def test_empty_diff_has_no_empty_table_header(self):
        text = report.render_markdown(
            result(sheet("道具表", status="unchanged", row_count_before=3, row_count_after=3))
        )
        self.assertIn("**无差异**", text)
        self.assertNotIn("| 工作表 |", text)
        self.assertNotIn("| 行 | 列 |", text)
        self.assertNotIn("### 结构变更", text)

    def test_pipes_newlines_and_backslashes_are_escaped(self):
        text = report.render_markdown(
            result(
                sheet(
                    "道|具表",
                    cells=[
                        CellDiff(
                            row_key="1|2",
                            column="描述",
                            before="第一行\n第二行",
                            after="a|b\\c",
                            kind="value",
                        )
                    ],
                    rows_modified=1,
                    row_count_before=1,
                    row_count_after=1,
                )
            )
        )
        self.assertIn("道\\|具表", text)
        self.assertIn("| 1\\|2 | 描述 | 第一行<br>第二行 | a\\|b\\\\c | 值 |", text)
        # Every body row must still have exactly five cells: an unescaped pipe
        # would silently widen the row.
        for line in text.splitlines():
            if line.startswith("| 1"):
                self.assertEqual(len(re.findall(r"(?<!\\)\|", line)), 6)

    def test_none_becomes_placeholder(self):
        text = report.render_markdown(
            result(sheet("道具表", cells=[CellDiff(row_key="1", column="描述", before=None, after="x")]))
        )
        self.assertIn("（空）", text)

    def test_cell_limit_is_applied_per_sheet(self):
        text = report.render_markdown(result(sheet("道具表", cells=many_cells(120))))
        self.assertIn("仅显示前 50 条，共 120 条", text)
        self.assertEqual(
            len([line for line in text.splitlines() if line.startswith("| ") and "攻击力" in line]), 50
        )

    def test_write_markdown_with_path_writes_file(self):
        os.makedirs(_TMP_ROOT, exist_ok=True)
        directory = os.path.join(_TMP_ROOT, "md-" + uuid.uuid4().hex[:8])
        os.makedirs(directory, exist_ok=True)
        try:
            path = os.path.join(directory, "report.md")
            returned = report.write_markdown(result(sheet("道具表", cells=many_cells(1))), path)
            self.assertEqual(returned, path)
            with open(path, encoding="utf-8", newline="") as handle:
                content = handle.read()
            self.assertIn("## sheetdiff · 差异报告", content)
            self.assertNotIn("\r\n", content)
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_write_markdown_without_path_writes_nothing(self):
        before = set(os.listdir(_PROJECT_ROOT))
        text = report.write_markdown(result(sheet("道具表", status="unchanged")))
        self.assertIsInstance(text, str)
        self.assertIn("无差异", text)
        self.assertEqual(before, set(os.listdir(_PROJECT_ROOT)))


class HtmlSizeTests(unittest.TestCase):
    def test_large_sheet_is_collapsed_and_says_so(self):
        html = report.render_html(result(sheet("道具表", cells=many_cells(3200))))

        self.assertIn("<details><summary>展开单元格变更", html)
        # Truncation must be visible three ways: header pill, banner, footer.
        self.assertIn("单元格仅显示 3,000/3,200", html)
        self.assertIn("另有 200 条未显示", html)
        self.assertIn("单元格变更渲染 3,000 / 3,200 条", html)
        # Rows actually rendered are capped.
        self.assertEqual(html.count("<tr data-row>"), 3000)

    def test_total_budget_spans_sheets(self):
        with mock.patch.object(report, "_HTML_SIZE_CAP", 50_000_000):
            html = report.render_html(
                result(*(sheet(f"表{index}", cells=many_cells(3000, f"表{index}")) for index in range(4)))
            )
        rendered = html.count("<tr data-row>")
        self.assertLessEqual(rendered, report._HTML_CELLS_TOTAL)
        self.assertIn("单元格变更渲染 9,000 / 12,000 条", html)

    def test_exhausted_budget_reports_unrendered_sheet(self):
        # Three sheets of 3,000 cells use up the 9,000-cell document budget, so
        # the fourth must say it was not rendered instead of looking empty.
        with mock.patch.object(report, "_HTML_SIZE_CAP", 50_000_000):
            html = report.render_html(
                result(
                    sheet("甲", cells=many_cells(3000, "甲")),
                    sheet("乙", cells=many_cells(3000, "乙")),
                    sheet("丙", cells=many_cells(3000, "丙")),
                    sheet("丁", cells=many_cells(500, "丁")),
                )
            )
        self.assertIn("体积上限已用完，因此未在此页展开", html)
        self.assertIn("共 500 条单元格变更", html)
        self.assertIn("单元格仅显示 0/500", html)

    def test_oversized_document_is_rendered_again_with_tighter_budget(self):
        long_cells = [
            CellDiff(row_key=str(index), column="描述", before="长" * 120, after="短" * 120, kind="value")
            for index in range(2000)
        ]
        with mock.patch.object(report, "_HTML_SIZE_CAP", 120_000):
            html = report.render_html(result(sheet("道具表", cells=long_cells)))
        self.assertIn("已按体积上限自动缩减", html)
        self.assertLess(html.count("<tr data-row>"), 2000)

    def test_small_report_is_not_truncated(self):
        html = report.render_html(result(sheet("道具表", cells=many_cells(3))))
        self.assertNotIn("未在此页展开", html)
        self.assertNotIn("仅显示", html)
        self.assertIn("单元格变更全部渲染（3 条）", html)

    def test_rows_tables_still_rendered_with_budget(self):
        rows = [{"ID": index, "名称": f"道具{index}"} for index in range(400)]
        html = report.render_html(result(sheet("道具表", rows_added=rows)))
        self.assertIn("新增行 · 400 行", html)
        self.assertIn("仅显示前 300 行（共 400 行）", html)

    def test_each_sheet_gets_its_own_filter_box(self):
        html = report.render_html(
            result(sheet("甲", cells=many_cells(2, "甲")), sheet("乙", cells=many_cells(2, "乙")))
        )
        self.assertEqual(html.count('class="search"'), 2)
        self.assertNotIn('id="filter"', html)


class ContractTests(unittest.TestCase):
    def test_public_signatures_are_unchanged(self):
        # 注解的拼写随 3.11 地板变成 PEP 604（Optional[str] -> str | None），
        # 参数名、顺序、默认值不变；这几个字符串就是「签名没被别人动过」的钉子。
        self.assertEqual(
            str(inspect.signature(report.render_html)),
            "(result: 'DiffResult', title: 'str | None' = None) -> 'str'",
        )
        self.assertEqual(
            str(inspect.signature(report.write_html)),
            "(result: 'DiffResult', path: 'str', title: 'str | None' = None) -> 'str'",
        )
        for name in ("write_json", "write_xlsx"):
            params = list(inspect.signature(getattr(report, name)).parameters)
            self.assertEqual(params, ["result", "path"])
        console_params = list(inspect.signature(report.render_console).parameters)
        self.assertEqual(console_params, ["result", "color"])
        markdown_params = inspect.signature(report.write_markdown).parameters
        self.assertEqual(list(markdown_params), ["result", "path"])
        self.assertIsNone(markdown_params["path"].default)


if __name__ == "__main__":
    unittest.main()
