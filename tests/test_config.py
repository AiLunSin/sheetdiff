"""Tests for ``.sheetdiff.toml`` parsing and option merging.

Run with: python -m unittest discover -s tests
"""

from __future__ import annotations

import os
import shutil
import unittest
import uuid

from sheetdiff import ConfigError
from sheetdiff.config import (
    Config,
    _loads,
    fail_on_from_config,
    load_config,
    merge_options,
    validate,
)
from sheetdiff.diff import DiffOptions
from sheetdiff.normalize import CellOpts

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP_ROOT = os.path.join(_PROJECT_ROOT, ".tmp")


class ConfigTestCase(unittest.TestCase):
    def setUp(self) -> None:
        os.makedirs(_TMP_ROOT, exist_ok=True)
        self.dir = os.path.join(_TMP_ROOT, "cfg-" + uuid.uuid4().hex[:10])
        os.makedirs(self.dir, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, text: str, name: str = ".sheetdiff.toml") -> str:
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path


class LoadTests(ConfigTestCase):
    def test_defaults_and_sheets(self):
        path = self.write(
            """
# 顶层标量 = 所有工作表的默认值
fail_on = "structural"
ignore_columns = ["更新时间", "导出人"]
tolerance = 1e-6
case_sensitive = true

[[sheet]]
name = "道具表"
key = ["ID"]

[[sheet]]
name = "关卡表"
key = ["关卡ID"]
ignore_columns = ["备注"]
"""
        )
        config = load_config(path)
        self.assertEqual(
            config.defaults,
            {
                "fail_on": "structural",
                "ignore_columns": ["更新时间", "导出人"],
                "tolerance": 1e-6,
                "case_sensitive": True,
            },
        )
        self.assertEqual([entry["name"] for entry in config.sheets], ["道具表", "关卡表"])
        self.assertEqual(config.sheets[1]["key"], ["关卡ID"])
        self.assertEqual(config.sheets[1]["ignore_columns"], ["备注"])
        self.assertEqual(config.sheet_names(), ["道具表", "关卡表"])

    def test_quoted_sheet_name_and_single_column_key(self):
        path = self.write(
            """
[[sheet]]
name = "道 具 表"
key = "ID"
"""
        )
        config = load_config(path)
        self.assertEqual(config.sheets[0]["name"], "道 具 表")
        self.assertEqual(config.sheets[0]["key"], ["ID"])

    def test_single_table_sheet_is_rejected(self):
        path = self.write(
            """
[sheet]
name = "道具表"
key = ["ID"]
"""
        )
        with self.assertRaises(ConfigError) as ctx:
            load_config(path)
        self.assertIn("[[sheet]]", str(ctx.exception))

    def test_unknown_top_level_key_names_the_key_and_suggests(self):
        path = self.write('ignore_column = ["更新时间"]\n')
        with self.assertRaises(ConfigError) as ctx:
            load_config(path)
        message = str(ctx.exception)
        self.assertIn("ignore_column", message)
        self.assertIn("ignore_columns", message)  # 拼写建议

    def test_unknown_sheet_key_is_rejected(self):
        path = self.write(
            """
[[sheet]]
name = "道具表"
keys = ["ID"]
"""
        )
        with self.assertRaises(ConfigError) as ctx:
            load_config(path)
        self.assertIn("keys", str(ctx.exception))

    def test_missing_file(self):
        with self.assertRaises(ConfigError):
            load_config(os.path.join(self.dir, "nope.toml"))

    def test_directory_instead_of_file(self):
        with self.assertRaises(ConfigError):
            load_config(self.dir)

    def test_invalid_toml(self):
        path = self.write("tolerance = \n")
        with self.assertRaises(ConfigError):
            load_config(path)

    def test_sheet_without_name(self):
        path = self.write('[[sheet]]\nkey = ["ID"]\n')
        with self.assertRaises(ConfigError) as ctx:
            load_config(path)
        self.assertIn("name", str(ctx.exception))

    def test_wrong_value_types(self):
        cases = {
            "tolerance": 'tolerance = "1e-9"\n',
            "case_sensitive": "case_sensitive = 1\n",
            "fail_on": 'fail_on = "sometimes"\n',
            "min_similarity": "min_similarity = 1.5\n",
            "ignore_columns": "ignore_columns = 3\n",
            "negative tolerance": "tolerance = -1\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                path = self.write(text, name=label.replace(" ", "-") + ".toml")
                with self.assertRaises(ConfigError):
                    load_config(path)

    def test_empty_key_is_rejected_but_empty_ignore_list_is_not(self):
        path = self.write('[[sheet]]\nname = "道具表"\nkey = []\n')
        with self.assertRaises(ConfigError):
            load_config(path)

        path = self.write("ignore_columns = []\n", name="empty-list.toml")
        self.assertEqual(load_config(path).defaults["ignore_columns"], [])

    def test_config_error_is_a_value_error_and_exported(self):
        self.assertTrue(issubclass(ConfigError, ValueError))
        import sheetdiff

        self.assertIs(sheetdiff.ConfigError, ConfigError)


class MergeTests(ConfigTestCase):
    def config(self) -> Config:
        return Config(
            defaults={"ignore_columns": ["更新时间"], "tolerance": 1e-6, "min_similarity": 0.9},
            sheets=[
                {"name": "道具表", "key": ["ID"], "tolerance": 1e-3},
                {"name": "*", "key": ["CODE"], "ignore_sheets": ["草稿"]},
            ],
        )

    def test_defaults_apply_when_sheet_has_no_entry(self):
        options = merge_options(self.config(), "关卡表")
        self.assertEqual(options.ignore_columns, ["更新时间"])
        self.assertEqual(options.cell.tolerance, 1e-6)
        self.assertEqual(options.min_similarity, 0.9)
        # 通配条目的 key 落在被请求的工作表名下：这份 options 对该表是正确的
        self.assertEqual(options.keys, {"关卡表": ["CODE"]})
        self.assertEqual(options.ignore_sheets, ["草稿"])

    def test_sheet_entry_beats_defaults(self):
        options = merge_options(self.config(), "道具表")
        self.assertEqual(options.cell.tolerance, 1e-3)  # 工作表覆盖顶层
        self.assertEqual(options.keys, {"道具表": ["ID"]})  # 精确条目压过通配

    def test_exact_entry_is_applied_after_the_wildcard(self):
        config = Config(
            defaults={},
            sheets=[
                {"name": "*", "key": ["CODE"]},
                {"name": "道具表", "key": ["ID"]},
            ],
        )
        self.assertEqual(merge_options(config, "道具表").keys, {"道具表": ["ID"]})
        self.assertEqual(merge_options(config, "关卡表").keys, {"关卡表": ["CODE"]})

    def test_base_is_copied_not_mutated(self):
        base = DiffOptions(
            keys={"道具表": ["原始"]},
            ignore_columns=["原有"],
            cell=CellOpts(case_sensitive=True, tolerance=1e-9),
        )
        options = merge_options(self.config(), "道具表", base)
        self.assertEqual(base.keys, {"道具表": ["原始"]})
        self.assertEqual(base.ignore_columns, ["原有"])
        self.assertEqual(base.cell.tolerance, 1e-9)
        self.assertEqual(options.cell.tolerance, 1e-3)
        self.assertTrue(options.cell.case_sensitive)  # 配置没写 -> 沿用 base

    def test_empty_config_keeps_base_as_is(self):
        base = DiffOptions(keys={"道具表": ["ID"]}, min_similarity=0.4)
        options = merge_options(Config(), "道具表", base)
        self.assertEqual(options.keys, {"道具表": ["ID"]})
        self.assertEqual(options.min_similarity, 0.4)

    def test_fail_on_prefers_top_level(self):
        config = Config(defaults={"fail_on": "none"}, sheets=[{"name": "道具表", "fail_on": "any"}])
        self.assertEqual(fail_on_from_config(config), "none")
        self.assertIsNone(fail_on_from_config(None))
        self.assertIsNone(fail_on_from_config(Config()))
        self.assertEqual(
            fail_on_from_config(Config(sheets=[{"name": "道具表", "fail_on": "structural"}])),
            "structural",
        )


class TomlParsingTests(ConfigTestCase):
    """The documented schema must parse through the real ``tomllib`` path."""

    TEXT = """# comment
fail_on = "structural"   # trailing comment
tolerance = 1e-9
min_similarity = 0.6
case_sensitive = false
ignore_columns = [
    "更新时间",
    "导出人",
]
ignore_sheets = ["草稿", ]

[[sheet]]
name = "道具表"
key = ["ID", "子ID"]
include_formulas = true
"""

    def test_documented_schema_parses(self):
        parsed = _loads(self.TEXT, "<inline>")
        self.assertEqual(parsed["fail_on"], "structural")
        self.assertEqual(parsed["tolerance"], 1e-9)
        self.assertEqual(parsed["min_similarity"], 0.6)
        self.assertIs(parsed["case_sensitive"], False)
        self.assertEqual(parsed["ignore_columns"], ["更新时间", "导出人"])
        self.assertEqual(parsed["ignore_sheets"], ["草稿"])
        self.assertEqual(parsed["sheet"][0]["name"], "道具表")
        self.assertEqual(parsed["sheet"][0]["key"], ["ID", "子ID"])
        self.assertIs(parsed["sheet"][0]["include_formulas"], True)

    def test_invalid_toml_is_a_config_error(self):
        with self.assertRaises(ConfigError) as ctx:
            _loads("a = 1\na = 2\n", "<inline>")  # 重复键
        self.assertIn("不是合法的 TOML", str(ctx.exception))

    def test_inline_text_and_file_agree(self):
        path = self.write(self.TEXT)
        from_text = merge_options(validate(_loads(self.TEXT, "<inline>"), "<inline>"), "道具表")
        from_disk = merge_options(load_config(path), "道具表")
        self.assertEqual(from_text.keys, from_disk.keys)
        self.assertEqual(from_text.ignore_columns, from_disk.ignore_columns)
        self.assertEqual(from_text.cell.tolerance, from_disk.cell.tolerance)
        self.assertEqual(from_text.include_formulas, from_disk.include_formulas)


if __name__ == "__main__":
    unittest.main()
