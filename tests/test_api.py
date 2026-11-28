"""Tests for the library entry point ``diff_files``.

The CLI is tested separately; this covers the path an embedding application
takes, which the CLI never exercises (it builds ``DiffOptions`` itself).

Run with: python -m unittest discover -s tests
"""

from __future__ import annotations

import os
import shutil
import unittest
import uuid

from openpyxl import Workbook

from sheetdiff import diff_files

_TMP_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".tmp")


def make_book(path: str, sheets) -> str:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets:
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    workbook.save(path)
    return path


class DiffFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        os.makedirs(_TMP_ROOT, exist_ok=True)
        self.dir = os.path.join(_TMP_ROOT, "api-" + uuid.uuid4().hex[:10])
        os.makedirs(self.dir, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, name: str) -> str:
        return os.path.join(self.dir, name)

    def test_keys_pair_rows_so_a_reorder_is_not_a_change(self):
        base = make_book(self.path("a.xlsx"), [("道具表", [["ID", "价格"], [1, 10], [2, 20]])])
        target = make_book(self.path("b.xlsx"), [("道具表", [["ID", "价格"], [2, 20], [1, 10]])])
        result = diff_files(base, target, keys={"道具表": ["ID"]})
        self.assertFalse(result.changed)
        self.assertFalse(result.structural)

    def test_without_keys_the_same_reorder_pairs_by_content(self):
        base = make_book(self.path("a.xlsx"), [("道具表", [["ID", "价格"], [1, 10], [2, 20]])])
        target = make_book(self.path("b.xlsx"), [("道具表", [["ID", "价格"], [2, 20], [1, 10]])])
        result = diff_files(base, target)
        self.assertFalse(result.changed)
        self.assertTrue(result.sheets[0].rows_reordered)

    def test_every_option_reaches_the_engine(self):
        base = make_book(
            self.path("a.xlsx"),
            [("道具表", [["ID", "更新时间", "备注"], [1, "2026-01-01", "甲"]])],
        )
        target = make_book(
            self.path("b.xlsx"),
            [("道具表", [["ID", "更新时间", "备注"], [1, "2026-02-01", "甲 "]])],
        )
        self.assertFalse(diff_files(base, target, ignore_columns=["更新时间"]).changed)
        self.assertTrue(diff_files(base, target).changed)

        # 忽略整张表
        self.assertFalse(diff_files(base, target, ignore_sheets=["道具表"]).changed)

        # 字符串 key 的星号写法作用于所有工作表
        self.assertFalse(diff_files(base, target, keys={"*": ["ID"]}, ignore_columns=["更新时间"]).changed)

    def test_structural_and_tolerance_options(self):
        base = make_book(self.path("a.xlsx"), [("T", [["ID", "值"], [1, 1.0]])])
        changed = make_book(self.path("b.xlsx"), [("T", [["ID", "值"], [1, 1.5]])])
        self.assertTrue(diff_files(base, changed, tolerance=1.0).changed is False)
        self.assertTrue(diff_files(base, changed, tolerance=1e-9).changed)

        added_column = make_book(self.path("c.xlsx"), [("T", [["ID", "值", "新列"], [1, 1.0, "x"]])])
        self.assertTrue(diff_files(base, added_column).structural)

    def test_header_row_and_max_rows(self):
        # 表头在第 2 行；第一行是给人看的标题
        base = make_book(self.path("a.xlsx"), [("T", [["说明"], ["ID", "值"], [1, 1.0], [2, 2.0]])])
        target = make_book(self.path("b.xlsx"), [("T", [["说明"], ["ID", "值"], [1, 1.0], [2, 9.0]])])
        self.assertTrue(diff_files(base, target, header_row=2, keys={"T": ["ID"]}).changed)

        # max_rows 在读取阶段截断：只读到第 1 条数据，差异在第 2 条，因此没有差异
        self.assertFalse(diff_files(base, target, header_row=2, keys={"T": ["ID"]}, max_rows=1).changed)

    def test_case_sensitivity_defaults_to_strict_for_the_library(self):
        base = make_book(self.path("a.xlsx"), [("T", [["ID", "名"], [1, "ABC"]])])
        target = make_book(self.path("b.xlsx"), [("T", [["ID", "名"], [1, "abc"]])])
        # 库侧默认区分大小写（与 CLI 相反），这是契约冻结的行为
        self.assertTrue(diff_files(base, target).changed)
        self.assertFalse(diff_files(base, target, case_sensitive=False).changed)


if __name__ == "__main__":
    unittest.main()
