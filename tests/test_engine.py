"""Engine regression tests: blocked row alignment and streaming loads.

``tests/test_sheetdiff.py`` stays the frozen behavioural baseline. This file
covers what the engine rewrite added:

* blocking must find the row pairs the old O(n*m) search found, above the size
  where the old budget gave up;
* the fallback must stay bounded on unrelated tables - report additions and
  removals, never hang;
* the loader must keep the old sheet shape (header, blank rows, ragged rows,
  formula coordinates, ``max_rows``) while streaming.
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
import time
import unittest
import uuid

from openpyxl import Workbook

from sheetdiff import DiffOptions, diff_books, load_book
from sheetdiff.align import align_rows, match_columns
from sheetdiff.loader import LoadError, _file_has_formulas
from sheetdiff.normalize import CellOpts
from sheetdiff.types import Sheet

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP_ROOT = os.path.join(_PROJECT_ROOT, ".tmp")


def make_book(path: str, sheets) -> str:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets:
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    workbook.save(path)
    return path


def write_csv(path: str, header, rows) -> str:
    import csv

    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def sheet_from(columns, rows) -> Sheet:
    return Sheet(name="t", columns=list(columns), rows=[list(row) for row in rows])


class EngineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        os.makedirs(_TMP_ROOT, exist_ok=True)
        self.dir = os.path.join(_TMP_ROOT, "engine-" + uuid.uuid4().hex[:10])
        os.makedirs(self.dir, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, name: str) -> str:
        return os.path.join(self.dir, name)


class BlockingTests(EngineTestCase):
    """The no-key path must pair rows that changed, at any table size."""

    def _table(self, rows: int):
        header = ["ID", "名称", "类型", "品质", "描述", "售价"]
        data = [[index + 1, "道具%05d" % (index + 1), ["消耗品", "装备", "材料"][index % 3],
                 ["普通", "精良"][index % 2], "描述%d" % (index % 500), index % 900] for index in range(rows)]
        return header, data

    def _diff(self, base_rows, target_rows, key=None):
        base = make_book(self.path("a.xlsx"), [("道具表", base_rows)])
        target = make_book(self.path("b.xlsx"), [("道具表", target_rows)])
        options = DiffOptions()
        if key:
            options.keys["道具表"] = key
        return diff_books(load_book(base), load_book(target), options).sheets[0]

    def test_every_row_edited_still_pairs_without_a_key(self):
        """1200 rows, one cell changed in each: the old budget aborted here."""
        header, data = self._table(1200)
        target = [list(row) for row in data]
        for row in target:
            row[5] = row[5] + 1

        sheet = self._diff([header] + data, [header] + target)
        self.assertEqual(sheet.rows_added, [])
        self.assertEqual(sheet.rows_removed, [])
        self.assertEqual(sheet.rows_modified, 1200)
        self.assertEqual(len(sheet.cells), 1200)

    def test_blocking_works_when_the_edited_column_is_the_only_unique_one(self):
        """名称 is the sole discriminative column and every value changed."""
        header, data = self._table(400)
        target = [list(row) for row in data]
        for row in target:
            row[1] = row[1] + "改"
            row[4] = "全新描述"

        sheet = self._diff([header] + data, [header] + target)
        self.assertEqual(sheet.rows_added, [])
        self.assertEqual(sheet.rows_removed, [])
        self.assertEqual(sheet.rows_modified, 400)

    def test_rows_added_and_removed_are_not_paired_with_each_other(self):
        """Two unrelated blocks of rows must stay additions/removals."""
        header, data = self._table(200)
        kept = data[:100]
        dropped = data[100:]
        fresh = [
            [9000 + index, "新道具%05d" % index, "时装", "传说", "完全不同的描述文本%d" % index, 5000 + index]
            for index in range(100)
        ]
        sheet = self._diff([header] + kept + dropped, [header] + kept + fresh)
        self.assertEqual(len(sheet.rows_removed), 100)
        self.assertEqual(len(sheet.rows_added), 100)
        self.assertEqual(sheet.rows_modified, 0)
        self.assertEqual(sheet.cells, [])

    def test_fallback_is_bounded_on_two_unrelated_tables(self):
        """A 10^4 cross-product must degrade to add/remove, not spin."""
        header, data = self._table(300)
        left = [[index, "左%d" % index, "类型字", "品质字", "左边描述%d" % index, index] for index in range(300)]
        right = [[index, "右%d" % index, "另一种类型", "另一种品质", "右边描述%d" % index, index] for index in range(300)]
        started = time.perf_counter()
        sheet = self._diff([header] + left, [header] + right)
        elapsed = time.perf_counter() - started
        self.assertEqual(len(sheet.rows_added), 300)
        self.assertEqual(len(sheet.rows_removed), 300)
        # Generous: this is a hang detector, not a benchmark.
        self.assertLess(elapsed, 30.0)

    def test_reordered_table_without_key_is_only_a_reorder(self):
        header, data = self._table(300)
        sheet = self._diff([header] + data, [header] + list(reversed(data)))
        self.assertEqual(sheet.cells, [])
        self.assertEqual(sheet.rows_added, [])
        self.assertEqual(sheet.rows_removed, [])
        self.assertTrue(sheet.rows_reordered)

    def test_min_similarity_still_gates_pairs(self):
        header = ["名称", "值"]
        base = [header, ["甲", "AAA"], ["乙", "BBB"]]
        target = [header, ["丙", "CCC"], ["丁", "DDD"]]
        base_book = make_book(self.path("a.xlsx"), [("S", base)])
        target_book = make_book(self.path("b.xlsx"), [("S", target)])
        strict = diff_books(load_book(base_book), load_book(target_book), DiffOptions(min_similarity=0.95))
        self.assertEqual(len(strict.sheets[0].rows_added), 2)
        self.assertEqual(len(strict.sheets[0].rows_removed), 2)

    def test_blank_key_rows_fall_back_to_content(self):
        header = ["ID", "名称", "值"]
        base = [header, [None, "甲", 1], [None, "乙", 2]]
        target = [header, [None, "甲", 1], [None, "乙", 3]]
        sheet = self._diff(base, target, key=["ID"])
        self.assertEqual(len(sheet.rows_added), 0)
        self.assertEqual(len(sheet.rows_removed), 0)
        self.assertEqual(len(sheet.cells), 1)

    def test_duplicate_keys_do_not_degrade_to_quadratic(self):
        """A key column that is the same value everywhere used to be O(n^2)."""
        header = ["ID", "名称"]
        rows = [[1, "名%05d" % index] for index in range(8000)]
        base_book = make_book(self.path("a.xlsx"), [("T", [header] + rows)])
        target_book = make_book(self.path("b.xlsx"), [("T", [header] + rows)])
        started = time.perf_counter()
        sheet = diff_books(
            load_book(base_book), load_book(target_book), DiffOptions(keys={"T": ["ID"]})
        ).sheets[0]
        elapsed = time.perf_counter() - started
        self.assertEqual(sheet.rows_modified, 0)
        self.assertEqual(sheet.duplicate_keys, [("1", 8000, 8000)])
        self.assertLess(elapsed, 20.0)


class AlignmentUnitTests(EngineTestCase):
    """Direct hits on align_rows, without going through file IO."""

    def test_single_changed_cell_fuzzy_pairs_without_key(self):
        base = sheet_from(["A", "B", "C"], [["x1", "y1", "z1"], ["x2", "y2", "z2"]])
        target = sheet_from(["A", "B", "C"], [["x1", "y1", "z1"], ["x2", "y2-changed", "z2"]])
        mapping = match_columns(base, target)
        alignment = align_rows(base, target, mapping.pairs)
        self.assertEqual(len(alignment.pairs), 2)
        self.assertEqual(alignment.added, [])
        self.assertEqual(alignment.removed, [])

    def test_alignment_is_deterministic(self):
        base = sheet_from(["A", "B"], [["a", 1], ["a", 2], ["b", 3], ["c", 4]])
        target = sheet_from(["A", "B"], [["c", 4], ["b", 3], ["a", 2], ["a", 1]])
        mapping = match_columns(base, target)
        first = align_rows(base, target, mapping.pairs)
        second = align_rows(base, target, mapping.pairs)
        self.assertEqual(first.pairs, second.pairs)
        self.assertEqual(first.added, second.added)
        self.assertEqual(first.removed, second.removed)


class LoaderTests(EngineTestCase):
    def test_blank_rows_do_not_shift_formula_coordinates(self):
        path = self.path("formulas.xlsx")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "S"
        sheet.append(["ID", "值", "合计"])
        sheet.append([1, 10, "=B2*2"])
        sheet.append([None, None, None])
        sheet.append([2, 20, "=B4*2"])
        workbook.save(path)

        loaded = load_book(path).sheets[0]
        self.assertEqual([row[0] for row in loaded.rows], [1, 2])
        self.assertEqual(loaded.formulas[(0, 2)], "=B2*2")
        self.assertEqual(loaded.formulas[(1, 2)], "=B4*2")
        self.assertTrue(_file_has_formulas(path))

    def test_formula_probe_is_false_for_a_plain_workbook(self):
        path = make_book(self.path("plain.xlsx"), [("S", [["A"], [1]])])
        self.assertFalse(_file_has_formulas(path))

    def test_ragged_and_trailing_blank_rows(self):
        path = make_book(
            self.path("ragged.xlsx"),
            [("S", [["A", "B", "C"], [1, 2], [3, 4, 5], [None, None, None]])],
        )
        loaded = load_book(path).sheets[0]
        self.assertEqual(loaded.columns, ["A", "B", "C"])
        self.assertEqual(len(loaded.rows), 2)
        self.assertEqual(loaded.rows[0], [1, 2, None])

    def test_leading_blank_rows_before_the_header(self):
        path = make_book(self.path("lead.xlsx"), [("S", [[None], ["A", "B"], [1, 2]])])
        loaded = load_book(path).sheets[0]
        self.assertEqual(loaded.columns, ["A", "B"])
        self.assertEqual(loaded.rows, [[1, 2]])

    def test_explicit_header_row_and_out_of_range(self):
        path = make_book(self.path("hdr.xlsx"), [("S", [["说明"], ["A", "B"], [1, 2]])])
        loaded = load_book(path, header_row=2).sheets[0]
        self.assertEqual(loaded.columns, ["A", "B"])
        with self.assertRaises(LoadError):
            load_book(path, header_row=9)

    def test_max_rows_truncates_csv_and_xlsx(self):
        csv_path = write_csv(self.path("big.csv"), ["ID", "值"], [[i, i * 2] for i in range(500)])
        truncated = load_book(csv_path, max_rows=10).sheets[0]
        self.assertEqual(len(truncated.rows), 10)
        self.assertEqual(truncated.rows[-1], ["9", "18"])

        xlsx_path = make_book(self.path("big.xlsx"), [("S", [["ID", "值"]] + [[i, i] for i in range(300)])])
        self.assertEqual(len(load_book(xlsx_path, max_rows=25).sheets[0].rows), 25)

    def test_csv_encoding_variants_keep_the_header_clean(self):
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            path = self.path("enc-%s.csv" % encoding)
            with open(path, "w", encoding=encoding, newline="") as handle:
                handle.write("ID,名称\r\n1,药水\r\n")
            loaded = load_book(path).sheets[0]
            self.assertEqual(loaded.columns, ["ID", "名称"], encoding)
            self.assertEqual(loaded.rows, [["1", "药水"]], encoding)

    def test_repeated_values_are_deduplicated_not_altered(self):
        path = self.path("repeat.xlsx")
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["类型"])
        for _ in range(500):
            sheet.append(["消耗品"])
        workbook.save(path)
        loaded = load_book(path).sheets[0]
        self.assertEqual(len(loaded.rows), 500)
        self.assertTrue(all(row[0] == "消耗品" for row in loaded.rows))
        # Interned: every row references the same string object.
        self.assertEqual(len({id(row[0]) for row in loaded.rows}), 1)

    def test_dates_survive_the_load(self):
        path = self.path("dates.xlsx")
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["ID", "时间"])
        sheet.append([1, dt.datetime(2026, 5, 1, 12, 30, 0)])
        workbook.save(path)
        loaded = load_book(path).sheets[0]
        self.assertEqual(loaded.rows[0][1], dt.datetime(2026, 5, 1, 12, 30, 0))

    def test_corrupt_xlsx_becomes_a_load_error(self):
        broken = self.path("broken.xlsx")
        with open(broken, "wb") as handle:
            handle.write(b"not a zip at all")
        with self.assertRaises(LoadError):
            load_book(broken)

    def test_corrupt_xlsx_becomes_a_load_error(self):
        broken = self.path("broken.xlsx")
        with open(broken, "wb") as handle:
            handle.write(b"not a zip at all")
        with self.assertRaises(LoadError):
            load_book(broken)

    def test_empty_sheet_and_header_only_sheet(self):
        empty = make_book(self.path("empty.xlsx"), [("S", [])])
        self.assertEqual(load_book(empty).sheets[0].columns, [])
        header_only = make_book(self.path("headonly.xlsx"), [("S", [["A", "B"]])])
        sheet = load_book(header_only).sheets[0]
        self.assertEqual(sheet.columns, ["A", "B"])
        self.assertEqual(sheet.rows, [])


class CellOptionsTests(EngineTestCase):
    def test_strict_types_are_respected_when_blocking(self):
        header = ["ID", "值"]
        base = make_book(self.path("a.xlsx"), [("S", [header, [1, 3], [2, 4]])])
        target = make_book(self.path("b.xlsx"), [("S", [header, [1, "3"], [2, "4"]])])
        loose = diff_books(load_book(base), load_book(target), DiffOptions()).sheets[0]
        self.assertEqual(loose.cells, [])
        self.assertEqual(len(loose.type_drifts), 2)

        strict = diff_books(
            load_book(base), load_book(target), DiffOptions(cell=CellOpts(strict_types=True))
        ).sheets[0]
        self.assertEqual(len(strict.cells), 2)


if __name__ == "__main__":
    unittest.main()
