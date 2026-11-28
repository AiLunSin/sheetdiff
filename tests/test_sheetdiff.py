"""Unit tests for the diff engine. Run with: python -m unittest discover -s tests"""

from __future__ import annotations

import os
import shutil
import unittest
import uuid

from openpyxl import Workbook

from sheetdiff import DiffOptions, diff_books, load_book
from sheetdiff.cli import main
from sheetdiff.normalize import CellOpts


def make_book(path: str, sheets) -> str:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets:
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    workbook.save(path)
    return path


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP_ROOT = os.path.join(_PROJECT_ROOT, ".tmp")


class DiffTestCase(unittest.TestCase):
    def setUp(self) -> None:
        os.makedirs(_TMP_ROOT, exist_ok=True)
        # Keep scratch files inside the project: sandboxes routinely deny
        # writes to the OS temp directory. os.makedirs is used instead of
        # tempfile.mkdtemp because the latter creates a 0700 directory, which
        # some Windows sandbox ACLs refuse to write into.
        self.dir = os.path.join(_TMP_ROOT, "case-" + uuid.uuid4().hex[:10])
        os.makedirs(self.dir, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, name: str) -> str:
        return os.path.join(self.dir, name)

    def run_diff(self, base_rows, target_rows, key=None, opts=None):
        base = make_book(self.path("a.xlsx"), [("Sheet1", base_rows)])
        target = make_book(self.path("b.xlsx"), [("Sheet1", target_rows)])
        options = opts or DiffOptions()
        if key:
            options.keys["Sheet1"] = key
        return diff_books(load_book(base), load_book(target), options)


class NormalisationTests(DiffTestCase):
    def test_fullwidth_and_trailing_space_are_not_diffs(self):
        result = self.run_diff(
            [["ID", "名称", "描述"], [1, "ＡＢＣ　药水", "攻击+１０"]],
            [["ID", "名称", "描述"], [1, "ABC 药水", "攻击+10"]],
            key=["ID"],
        )
        sheet = result.sheets[0]
        self.assertEqual(sheet.cells, [])
        self.assertEqual(sheet.type_drifts, [])
        self.assertFalse(result.changed)

    def test_numeric_tolerance(self):
        rows_a = [["ID", "值"], [1, 1.0]]
        rows_b = [["ID", "值"], [1, 1.0 + 5e-10]]
        loose = self.run_diff(rows_a, rows_b, key=["ID"])
        self.assertFalse(loose.changed)

        strict_opts = DiffOptions(keys={"Sheet1": ["ID"]}, cell=CellOpts(tolerance=1e-12))
        strict = self.run_diff(rows_a, rows_b, opts=strict_opts)
        self.assertTrue(strict.changed)

    def test_text_number_type_drift_is_reported_not_as_value_change(self):
        result = self.run_diff([["ID", "攻击"], [1, 202]], [["ID", "攻击"], [1, "202"]], key=["ID"])
        sheet = result.sheets[0]
        self.assertEqual(sheet.cells, [])
        self.assertEqual(sheet.type_drifts, [("攻击", "number", "text")])

    def test_strict_types_turns_drift_into_a_cell_change(self):
        opts = DiffOptions(keys={"Sheet1": ["ID"]}, cell=CellOpts(strict_types=True))
        result = self.run_diff([["ID", "攻击"], [1, 202]], [["ID", "攻击"], [1, "202"]], opts=opts)
        self.assertEqual(len(result.sheets[0].cells), 1)


class AlignmentTests(DiffTestCase):
    def test_key_alignment_ignores_row_reordering(self):
        result = self.run_diff(
            [["ID", "名称"], [1, "甲"], [2, "乙"], [3, "丙"]],
            [["ID", "名称"], [3, "丙"], [1, "甲"], [2, "乙"]],
            key=["ID"],
        )
        sheet = result.sheets[0]
        self.assertEqual(sheet.cells, [])
        self.assertEqual(sheet.rows_added, [])
        self.assertEqual(sheet.rows_removed, [])
        self.assertEqual(sheet.rows_modified, 0)
        self.assertTrue(sheet.rows_reordered)

    def test_added_and_removed_rows(self):
        result = self.run_diff(
            [["ID", "名称"], [1, "甲"], [2, "乙"]],
            [["ID", "名称"], [1, "甲"], [3, "丙"]],
            key=["ID"],
        )
        sheet = result.sheets[0]
        self.assertEqual([row["ID"] for row in sheet.rows_added], [3])
        self.assertEqual([row["ID"] for row in sheet.rows_removed], [2])

    def test_content_alignment_without_key(self):
        result = self.run_diff(
            [["名称", "值"], ["甲", 1], ["乙", 2], ["丙", 3]],
            [["名称", "值"], ["丙", 3], ["乙", 2], ["丁", 4]],
        )
        sheet = result.sheets[0]
        self.assertEqual([row["名称"] for row in sheet.rows_added], ["丁"])
        self.assertEqual([row["名称"] for row in sheet.rows_removed], ["甲"])
        self.assertEqual(sheet.cells, [])

    def test_fuzzy_pairing_when_a_cell_in_the_first_column_changes(self):
        rows_a = [
            ["ID", "名称", "类型", "品质", "描述"],
            [1, "红色药水", "消耗品", "普通", "恢复 100 点生命值"],
        ]
        rows_b = [
            ["ID", "名称", "类型", "品质", "描述"],
            [2, "红色药水", "消耗品", "普通", "恢复 120 点生命值"],
        ]
        result = self.run_diff(rows_a, rows_b)
        sheet = result.sheets[0]
        self.assertEqual(sheet.rows_added, [])
        self.assertEqual(sheet.rows_removed, [])
        self.assertEqual(len(sheet.cells), 2)  # ID and 描述

    def test_duplicate_keys_are_flagged(self):
        result = self.run_diff(
            [["ID", "名称"], [1, "甲"], [1, "乙"]],
            [["ID", "名称"], [1, "甲"], [1, "乙"]],
            key=["ID"],
        )
        sheet = result.sheets[0]
        self.assertTrue(sheet.duplicate_keys)
        self.assertEqual(sheet.duplicate_keys[0][1], 2)


class StructureTests(DiffTestCase):
    def test_rename_detected_when_only_the_header_changes(self):
        values = [[index, f"名称{index}"] for index in range(1, 40)]
        result = self.run_diff(
            [["ID", "标题"]] + values,
            [["ID", "名称"]] + values,
            key=["ID"],
        )
        sheet = result.sheets[0]
        self.assertEqual(sheet.columns_renamed, [("标题", "名称")])
        self.assertEqual(sheet.columns_added, [])
        self.assertEqual(sheet.columns_removed, [])
        self.assertEqual(sheet.cells, [])

    def test_added_and_removed_columns(self):
        result = self.run_diff(
            [["ID", "名称", "旧列"], [1, "甲", "x"], [2, "乙", "y"]],
            [["ID", "名称", "新列"], [1, "甲", "p"], [2, "乙", "q"]],
            key=["ID"],
        )
        sheet = result.sheets[0]
        self.assertEqual(sheet.columns_added, ["新列"])
        self.assertEqual(sheet.columns_removed, ["旧列"])

    def test_renamed_and_moved_columns_do_not_create_cell_noise(self):
        result = self.run_diff(
            [["ID", "价格", "名称"], [1, 10, "甲"], [2, 20, "乙"]],
            [["ID", "名称", "售价"], [1, "甲", 10], [2, "乙", 20]],
            key=["ID"],
        )
        sheet = result.sheets[0]
        self.assertEqual(sheet.cells, [])
        self.assertEqual(sheet.columns_renamed, [("价格", "售价")])
        self.assertTrue(sheet.columns_moved)

    def test_ignored_column_is_invisible(self):
        opts = DiffOptions(keys={"Sheet1": ["ID"]}, ignore_columns=["更新时间"])
        result = self.run_diff(
            [["ID", "更新时间"], [1, "2026-01-01"]],
            [["ID", "更新时间"], [1, "2026-02-01"]],
            opts=opts,
        )
        self.assertFalse(result.changed)


class OutputTests(DiffTestCase):
    def test_cli_exit_codes(self):
        base = make_book(self.path("a.xlsx"), [("道具表", [["ID", "价格"], [1, 10]])])
        target = make_book(self.path("b.xlsx"), [("道具表", [["ID", "价格"], [1, 20]])])

        self.assertEqual(main([base, target, "--key", "道具表:ID", "--quiet"]), 1)
        self.assertEqual(main([base, base, "--key", "道具表:ID", "--quiet"]), 0)
        self.assertEqual(main([base, target, "--key", "道具表:ID", "--quiet", "--fail-on", "structural"]), 0)
        self.assertEqual(main([base, target, "--key", "道具表:ID", "--quiet", "--fail-on", "none"]), 0)

    def test_cli_writes_all_report_formats(self):
        base = make_book(self.path("a.xlsx"), [("道具表", [["ID", "价格"], [1, 10]])])
        target = make_book(self.path("b.xlsx"), [("道具表", [["ID", "价格"], [1, 20]])])
        html_path = self.path("report.html")
        json_path = self.path("report.json")
        xlsx_path = self.path("report.xlsx")
        code = main(
            [
                base,
                target,
                "--key",
                "道具表:ID",
                "--quiet",
                "--html",
                html_path,
                "--json",
                json_path,
                "--xlsx",
                xlsx_path,
            ]
        )
        self.assertEqual(code, 1)
        for path in (html_path, json_path, xlsx_path):
            self.assertTrue(os.path.getsize(path) > 0)
        with open(html_path, encoding="utf-8") as handle:
            self.assertIn("单元格变更", handle.read())

    def test_missing_file_exits_with_2(self):
        self.assertEqual(main([self.path("nope.xlsx"), self.path("nope.xlsx")]), 2)

    def test_csv_input(self):
        base = self.path("a.csv")
        target = self.path("b.csv")
        with open(base, "w", encoding="utf-8") as handle:
            handle.write("ID,名称,价格\n1,甲,10\n2,乙,20\n")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("ID,名称,价格\n1,甲,10\n2,乙,25\n")
        result = diff_books(load_book(base), load_book(target), DiffOptions(keys={"a": ["ID"]}))
        sheet = result.sheets[0]
        self.assertEqual(len(sheet.cells), 1)
        self.assertEqual(sheet.cells[0].after, "25")


if __name__ == "__main__":
    unittest.main()
