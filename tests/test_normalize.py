"""Unit tests for the value rules: kinds, numbers, dates, comparison.

These are the rules every other layer trusts, so they get direct tests rather
than only being exercised through the diff pipeline.

Run with: python -m unittest discover -s tests
"""

from __future__ import annotations

import datetime as dt
import unittest

from sheetdiff.normalize import (
    CellOpts,
    as_number,
    cell_key,
    compare_cells,
    kind_of,
    normalize_name,
    similarity,
)


class KindTests(unittest.TestCase):
    def test_kinds_of_the_six_shapes(self):
        self.assertEqual(kind_of(None), "blank")
        self.assertEqual(kind_of("   "), "blank")
        self.assertEqual(kind_of(True), "bool")
        self.assertEqual(kind_of(dt.datetime(2026, 5, 1)), "date")
        self.assertEqual(kind_of(dt.date(2026, 5, 1)), "date")
        self.assertEqual(kind_of(dt.time(12, 30)), "date")
        self.assertEqual(kind_of(3), "number")
        self.assertEqual(kind_of(3.5), "number")
        self.assertEqual(kind_of("3"), "text")
        # 既不是文本也不是数字的东西，不能让猜类型崩掉
        self.assertEqual(kind_of(b"\x00\x01"), "other")
        self.assertEqual(kind_of(object()), "other")


class NumberTests(unittest.TestCase):
    def test_booleans_are_not_numbers(self):
        # True 与 1 在 Python 里相等，在配置表里不是同一件事
        self.assertIsNone(as_number(True))
        self.assertIsNone(as_number(None))
        self.assertEqual(as_number(3), 3.0)

    def test_currency_and_percent_noise(self):
        self.assertEqual(as_number("¥1,200"), 1200.0)
        self.assertEqual(as_number("￥88"), 88.0)
        self.assertEqual(as_number("$9.5"), 9.5)
        self.assertEqual(as_number("15%"), 0.15)
        self.assertIsNone(as_number("%"))
        # 不间断空格与全角空格当千分位是清掉，普通空格不算（"1 000" 有歧义）
        self.assertEqual(as_number("1\u00a0000"), 1000.0)
        self.assertEqual(as_number("1\u3000000"), 1000.0)
        self.assertIsNone(as_number("1 000"))

    def test_non_numbers_stay_none(self):
        self.assertIsNone(as_number("abc"))
        self.assertIsNone(as_number("1.2.3"))

    def test_nan_and_infinity(self):
        equal, reason = compare_cells(float("nan"), float("nan"))
        self.assertTrue(equal)
        self.assertEqual(reason, "value")
        self.assertFalse(compare_cells(float("nan"), 1.0)[0])
        self.assertTrue(compare_cells(float("inf"), float("inf"))[0])
        self.assertFalse(compare_cells(float("inf"), float("-inf"))[0])


class DateTests(unittest.TestCase):
    def test_datetimes_compare_to_the_second(self):
        a = dt.datetime(2026, 5, 1, 12, 30, 0, 111)
        b = dt.datetime(2026, 5, 1, 12, 30, 0, 999)
        self.assertTrue(compare_cells(a, b)[0])
        self.assertFalse(compare_cells(a, dt.datetime(2026, 5, 1, 12, 30, 1))[0])

    def test_date_and_time_keys(self):
        self.assertEqual(cell_key(dt.date(2026, 5, 1)), ("date", "2026-05-01"))
        self.assertEqual(cell_key(dt.time(12, 30)), ("date", "12:30:00"))


class CompareTests(unittest.TestCase):
    def test_blank_against_a_value(self):
        self.assertEqual(compare_cells(None, None), (True, ""))
        self.assertEqual(compare_cells(None, 0), (False, "value"))

    def test_bool_against_bool(self):
        self.assertEqual(compare_cells(True, True), (True, "value"))
        self.assertEqual(compare_cells(True, False), (False, "value"))

    def test_type_drift_is_reported_as_type_not_value(self):
        equal, reason = compare_cells(100, "100")
        self.assertTrue(equal)
        self.assertEqual(reason, "type")
        # 严格模式下同一个对比要判成不相等
        strict = CellOpts(strict_types=True)
        self.assertEqual(compare_cells(100, "100", strict), (False, "type"))

    def test_text_is_compared_after_normalisation(self):
        self.assertTrue(compare_cells("１２３", "123")[0])
        self.assertTrue(compare_cells(" a  b ", "a b")[0])
        self.assertFalse(compare_cells("a", "b")[0])
        # 裸 CellOpts 默认区分大小写（库侧严格优先），CLI 才会把默认翻成宽松
        self.assertFalse(compare_cells("A", "a")[0])
        self.assertTrue(compare_cells("A", "a", CellOpts(case_sensitive=False))[0])

    def test_similarity_floor_and_ceiling(self):
        self.assertEqual(similarity(1, 1), 1.0)
        self.assertEqual(similarity("ab", "ab"), 1.0)
        self.assertEqual(similarity(None, "abc"), 0.0)
        partial = similarity("道具·生命药水", "道具·魔法药水")
        self.assertTrue(0.0 < partial < 1.0)


class NameTests(unittest.TestCase):
    def test_column_identity_is_width_and_case_insensitive(self):
        self.assertEqual(normalize_name("Item_ID"), normalize_name("item id"))
        self.assertEqual(normalize_name("Item-ID"), "itemid")
        self.assertEqual(normalize_name("更新时间"), "更新时间")
        self.assertEqual(normalize_name("ＡＢＣ"), "abc")


if __name__ == "__main__":
    unittest.main()
