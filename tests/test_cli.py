"""CLI tests: ``--config`` priority, ``--each`` batch runs, exit codes.

Run with: python -m unittest discover -s tests
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import unittest
import uuid

from openpyxl import Workbook

from sheetdiff import cli as cli_module
from sheetdiff.batch import pair_files, plan_batch, report_filename
from sheetdiff.cli import build_parser, main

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


class CliTestCase(unittest.TestCase):
    def setUp(self) -> None:
        os.makedirs(_TMP_ROOT, exist_ok=True)
        self.dir = os.path.join(_TMP_ROOT, "cli-" + uuid.uuid4().hex[:10])
        os.makedirs(self.dir, exist_ok=True)
        # 警告去重是进程级的，测试之间要清掉，否则第二个用例看不到警告。
        cli_module._WARNED.clear()

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, *parts: str) -> str:
        return os.path.join(self.dir, *parts)

    def book(self, name: str, sheets) -> str:
        path = self.path(name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return make_book(path, sheets)

    def config(self, text: str, name: str = ".sheetdiff.toml") -> str:
        path = self.path(name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def read_json(self, path: str):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)


class ConfigCliTests(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.base = self.book("a.xlsx", [("道具表", [["ID", "价格"], [1, 10]])])
        self.target = self.book("b.xlsx", [("道具表", [["ID", "价格"], [1, 20]])])

    def test_config_sets_the_exit_policy(self):
        config = self.config('fail_on = "none"\n')
        code, _, _ = self.run_cli([self.base, self.target, "--config", config, "--quiet"])
        self.assertEqual(code, 0)

        # 不读配置时同样的输入应当退出 1，否则上面那条断言没意义。
        code, _, _ = self.run_cli([self.base, self.target, "--quiet"])
        self.assertEqual(code, 1)

    def test_explicit_flag_beats_config(self):
        config = self.config('fail_on = "none"\n')
        code, _, _ = self.run_cli([self.base, self.target, "--config", config, "--fail-on", "any", "--quiet"])
        self.assertEqual(code, 1)

    def test_config_key_is_used(self):
        base = self.book("k1.xlsx", [("道具表", [["ID", "名称"], [1, "甲"], [2, "乙"]])])
        target = self.book("k2.xlsx", [("道具表", [["ID", "名称"], [2, "丙"], [1, "甲"]])])
        config = self.config('[[sheet]]\nname = "道具表"\nkey = ["ID"]\n')
        report = self.path("out.json")
        code, _, _ = self.run_cli([base, target, "--config", config, "--json", report, "--quiet"])
        self.assertEqual(code, 1)
        payload = self.read_json(report)
        sheet = payload["sheets"][0]
        self.assertEqual(sheet["rows_added"], [])
        self.assertEqual(sheet["rows_removed"], [])
        self.assertEqual(len(sheet["cells"]), 1)
        # 有主键时行标识是主键值；无主键时会退化成「第 N 行」。
        self.assertEqual(sheet["cells"][0]["row"], "2")

    def test_unknown_key_column_in_config_exits_2(self):
        config = self.config('[[sheet]]\nname = "道具表"\nkey = ["不存在的主键"]\n')
        code, _, err = self.run_cli([self.base, self.target, "--config", config, "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("不存在的主键", err)

    def test_explicit_key_beats_config_key(self):
        config = self.config('[[sheet]]\nname = "道具表"\nkey = ["不存在的主键"]\n')
        code, _, err = self.run_cli(
            [self.base, self.target, "--config", config, "--key", "道具表:ID", "--quiet"]
        )
        self.assertEqual(code, 1, err)

    def test_explicit_ignore_column_replaces_the_configured_list(self):
        base = self.book("i1.xlsx", [("道具表", [["ID", "更新时间", "备注"], [1, "2026-01-01", "甲"]])])
        target = self.book("i2.xlsx", [("道具表", [["ID", "更新时间", "备注"], [1, "2026-02-01", "乙"]])])
        config = self.config('ignore_columns = ["更新时间"]\n')

        report = self.path("config-only.json")
        self.run_cli([base, target, "--config", config, "--key", "道具表:ID", "--json", report, "--quiet"])
        self.assertEqual([cell["column"] for cell in self.read_json(report)["sheets"][0]["cells"]], ["备注"])

        report = self.path("cli-wins.json")
        self.run_cli(
            [
                base,
                target,
                "--config",
                config,
                "--key",
                "道具表:ID",
                "--ignore-column",
                "备注",
                "--json",
                report,
                "--quiet",
            ]
        )
        self.assertEqual(
            [cell["column"] for cell in self.read_json(report)["sheets"][0]["cells"]], ["更新时间"]
        )

    def test_config_typo_exits_2(self):
        config = self.config('ignore_column = ["更新时间"]\n')
        code, _, err = self.run_cli([self.base, self.target, "--config", config, "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("未知键", err)

    def test_missing_config_exits_2(self):
        code, _, err = self.run_cli([self.base, self.target, "--config", self.path("nope.toml"), "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("配置文件不存在", err)

    def test_sheet_name_near_miss_warns_instead_of_silently_dropping_the_key(self):
        base = self.book("n1.xlsx", [("道具表", [["ID", "名称"], [1, "甲"], [2, "乙"]])])
        target = self.book("n2.xlsx", [("道具表", [["ID", "名称"], [2, "丙"], [1, "甲"]])])
        config = self.config('[[sheet]]\nname = "道 具 表"\nkey = ["ID"]\n')
        code, _, err = self.run_cli([base, target, "--config", config, "--quiet"])
        self.assertEqual(code, 1)
        self.assertIn("不完全一致", err)

    def test_key_aimed_at_a_nonexistent_sheet_warns(self):
        # 主键不生效时会静默退化成按内容对齐，必须说出来（S5 文档 review 提的点）。
        code, _, err = self.run_cli([self.base, self.target, "--key", "道 具 表:ID", "--quiet"])
        self.assertEqual(code, 1)
        self.assertIn("不完全一致", err)

        code, _, err = self.run_cli([self.base, self.target, "--key", "不存在的表:ID", "--quiet"])
        self.assertEqual(code, 1)
        self.assertIn("找不到", err)

    def test_per_sheet_scalar_is_skipped_with_a_warning_on_multiple_sheets(self):
        base = self.book(
            "s1.xlsx",
            [("道具表", [["ID", "备注"], [1, "甲"]]), ("关卡表", [["ID"], [1]])],
        )
        target = self.book(
            "s2.xlsx",
            [("道具表", [["ID", "备注"], [1, "乙"]]), ("关卡表", [["ID"], [1]])],
        )
        config = self.config('[[sheet]]\nname = "道具表"\nignore_columns = ["备注"]\n')
        report = self.path("scalar.json")
        code, _, err = self.run_cli(
            [
                base,
                target,
                "--config",
                config,
                "--json",
                report,
                "--quiet",
                "--key",
                "道具表:ID",
                "--key",
                "关卡表:ID",
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("无法只对单个工作表生效", err)
        # 跳过而不是全局生效：备注 的变更仍然被报出来
        payload = self.read_json(report)
        self.assertEqual([cell["column"] for cell in payload["sheets"][0]["cells"]], ["备注"])

    def test_per_sheet_key_reaches_the_engine_on_a_multi_sheet_book(self):
        base = self.book(
            "m1.xlsx",
            [("道具表", [["ID", "价格"], [1, 1]]), ("关卡表", [["关卡ID", "名称"], [1, "甲"]])],
        )
        target = self.book(
            "m2.xlsx",
            [("道具表", [["ID", "价格"], [1, 2]]), ("关卡表", [["关卡ID", "名称"], [1, "乙"]])],
        )
        config = self.config(
            '[[sheet]]\nname = "道具表"\nkey = ["ID"]\n\n[[sheet]]\nname = "关卡表"\nkey = ["关卡ID"]\n'
        )
        report = self.path("multi.json")
        code, _, _ = self.run_cli([base, target, "--config", config, "--json", report, "--quiet"])
        self.assertEqual(code, 1)
        payload = self.read_json(report)
        self.assertEqual([cell["row"] for sheet in payload["sheets"] for cell in sheet["cells"]], ["1", "1"])


class HelpTests(CliTestCase):
    def test_help_mentions_every_report_flag(self):
        text = build_parser().format_help()
        self.assertIn("--config PATH", text)
        self.assertIn("--each BASE_DIR TARGET_DIR", text)
        # W2 已把契约 §3.2 预留的 --md 接线，所以它必须出现在 --help 里。
        self.assertIn("--md PATH", text)
        for flag in ("--html", "--json", "--xlsx", "--md"):
            self.assertIn(flag, text)


class MarkdownCliTests(CliTestCase):
    """``--md`` is wired in W2; S3 only shipped ``write_markdown``."""

    def setUp(self) -> None:
        super().setUp()
        self.base = self.book("a.xlsx", [("道具表", [["ID", "价格"], [1, 10], [2, 30]])])
        self.target = self.book("b.xlsx", [("道具表", [["ID", "价格"], [1, 20], [2, 30]])])

    def read(self, path: str) -> str:
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def test_md_writes_a_report_and_keeps_the_exit_code(self):
        report_md = self.path("out", "diff.md")
        code, out, _ = self.run_cli([self.base, self.target, "--key", "道具表:ID", "--md", report_md])
        self.assertEqual(code, 1)
        self.assertTrue(os.path.exists(report_md))
        text = self.read(report_md)
        self.assertTrue(text.startswith("## sheetdiff"))
        self.assertIn("道具表", text)
        self.assertIn("检测到差异", text)
        self.assertIn(report_md, out)  # 「报告:」一行要带上它

    def test_md_is_written_when_quiet(self):
        report_md = self.path("quiet.md")
        code, out, _ = self.run_cli(
            [self.base, self.target, "--key", "道具表:ID", "--md", report_md, "--quiet"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("检测到差异", self.read(report_md))

    def test_md_on_an_unchanged_pair_says_no_difference(self):
        same = self.book("same.xlsx", [("道具表", [["ID", "价格"], [1, 10], [2, 30]])])
        report_md = self.path("same.md")
        code, _, _ = self.run_cli([self.base, same, "--key", "道具表:ID", "--md", report_md])
        self.assertEqual(code, 0)
        text = self.read(report_md)
        self.assertIn("无差异", text)
        self.assertNotIn("| 工作表 |", text)  # 空差异不输出空表头

    def test_md_in_a_batch_numbers_the_files(self):
        base_dir = self.path("v1")
        target_dir = self.path("v2")
        os.makedirs(base_dir)
        os.makedirs(target_dir)
        make_book(os.path.join(base_dir, "items.xlsx"), [("道具表", [["ID"], [1]])])
        make_book(os.path.join(target_dir, "items.xlsx"), [("道具表", [["ID"], [2]])])
        make_book(os.path.join(base_dir, "levels.xlsx"), [("关卡表", [["ID"], [1]])])
        make_book(os.path.join(target_dir, "levels.xlsx"), [("关卡表", [["ID"], [1]])])
        md_dir = self.path("out", "md")

        code, _, _ = self.run_cli(["--each", base_dir, target_dir, "--md", md_dir, "--quiet"])
        self.assertEqual(code, 1)
        self.assertEqual(sorted(os.listdir(md_dir)), ["01-items.md", "02-levels.md"])
        self.assertIn("检测到差异", self.read(os.path.join(md_dir, "01-items.md")))
        self.assertIn("无差异", self.read(os.path.join(md_dir, "02-levels.md")))

    def test_md_in_a_batch_needs_a_directory(self):
        base_dir = self.path("v1")
        target_dir = self.path("v2")
        os.makedirs(base_dir)
        os.makedirs(target_dir)
        make_book(os.path.join(base_dir, "items.xlsx"), [("道具表", [["ID"], [1]])])
        make_book(os.path.join(target_dir, "items.xlsx"), [("道具表", [["ID"], [2]])])
        code, _, err = self.run_cli(["--each", base_dir, target_dir, "--md", self.path("diff.md"), "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("需要输出目录", err)


class BatchUnitTests(CliTestCase):
    def test_pair_files_pairs_by_name_and_reports_the_rest(self):
        v1 = self.path("v1")
        v2 = self.path("v2")
        os.makedirs(v1)
        os.makedirs(v2)
        for directory in (v1, v2):
            make_book(os.path.join(directory, "items.xlsx"), [("道具表", [["ID"], [1]])])
        make_book(os.path.join(v1, "only-base.xlsx"), [("道具表", [["ID"], [1]])])
        make_book(os.path.join(v2, "only-target.csv"), [("道具表", [["ID"], [1]])])
        with open(os.path.join(v1, "legacy.xls"), "wb") as handle:
            handle.write(b"not really xls")
        with open(os.path.join(v1, "README.md"), "w", encoding="utf-8") as handle:
            handle.write("not a table")

        plan = plan_batch(v1, v2, pattern="*")
        self.assertEqual([os.path.basename(pair[0]) for pair in plan.pairs], ["items.xlsx"])
        self.assertEqual([os.path.basename(path) for path in plan.unpaired_base], ["only-base.xlsx"])
        self.assertEqual([os.path.basename(path) for path in plan.unpaired_target], ["only-target.csv"])
        self.assertEqual([os.path.basename(path) for path in plan.unreadable], ["legacy.xls"])
        self.assertFalse(plan.complete)
        self.assertTrue(plan.has_gaps)

        self.assertEqual(pair_files(v1, v2, pattern="*"), plan.pairs)

    def test_pair_files_rejects_a_missing_directory(self):
        from sheetdiff.batch import BatchError

        with self.assertRaises(BatchError):
            pair_files(self.path("nope"), self.dir)

    def test_filter_by_default_pattern(self):
        v1 = self.path("p1")
        v2 = self.path("p2")
        os.makedirs(v1)
        os.makedirs(v2)
        for directory in (v1, v2):
            make_book(os.path.join(directory, "a.xlsx"), [("道具表", [["ID"], [1]])])
        with open(os.path.join(v1, "a.csv"), "w", encoding="utf-8") as handle:
            handle.write("ID\n1\n")
        with open(os.path.join(v2, "a.csv"), "w", encoding="utf-8") as handle:
            handle.write("ID\n1\n")
        self.assertEqual(len(pair_files(v1, v2)), 1)  # 默认只认 *.xlsx
        self.assertEqual(len(pair_files(v1, v2, pattern="*")), 2)

    def test_report_filename_is_numbered_and_sorted(self):
        self.assertEqual(report_filename(1, "a/items.xlsx", ".html"), "01-items.html")
        self.assertEqual(report_filename(12, "items_v1.xlsx", "json"), "12-items_v1.json")


class ErrorHandlingTests(CliTestCase):
    def broken_pair(self):
        v1 = self.path("b1")
        v2 = self.path("b2")
        os.makedirs(v1)
        os.makedirs(v2)
        for directory in (v1, v2):
            with open(os.path.join(directory, "broken.xlsx"), "wb") as handle:
                handle.write(b"not a zip")
        make_book(os.path.join(v1, "items.xlsx"), [("道具表", [["ID"], [1]])])
        make_book(os.path.join(v2, "items.xlsx"), [("道具表", [["ID"], [2]])])
        return v1, v2

    def test_corrupt_file_is_reported_not_raised(self):
        v1, v2 = self.broken_pair()
        code, _, err = self.run_cli([os.path.join(v1, "broken.xlsx"), os.path.join(v2, "broken.xlsx")])
        self.assertEqual(code, 2)
        self.assertIn("读取失败", err)
        self.assertNotIn("Traceback", err)

    def test_batch_survives_a_corrupt_file_and_still_compares_the_rest(self):
        v1, v2 = self.broken_pair()
        code, out, err = self.run_cli(["--each", v1, v2])
        self.assertEqual(code, 2)
        self.assertIn("读取失败", err)
        self.assertIn("[2/2] items.xlsx", out)  # 坏文件之后的配对仍然跑完了
        self.assertIn("1 组失败", out)


class BatchCliTests(CliTestCase):
    def make_dirs(self):
        v1 = self.path("v1")
        v2 = self.path("v2")
        os.makedirs(v1)
        os.makedirs(v2)
        make_book(os.path.join(v1, "items.xlsx"), [("道具表", [["ID", "价格"], [1, 10]])])
        make_book(os.path.join(v2, "items.xlsx"), [("道具表", [["ID", "价格"], [1, 20]])])
        make_book(os.path.join(v1, "levels.xlsx"), [("关卡表", [["ID", "名称"], [1, "甲"]])])
        make_book(os.path.join(v2, "levels.xlsx"), [("关卡表", [["ID", "名称"], [1, "甲"]])])
        return v1, v2

    def test_each_runs_both_pairs_and_numbers_the_reports(self):
        v1, v2 = self.make_dirs()
        html_dir = self.path("out", "html")
        code, out, _ = self.run_cli(["--each", v1, v2, "--html", html_dir, "--fail-on", "any"])
        self.assertEqual(code, 1)
        self.assertEqual(sorted(os.listdir(html_dir)), ["01-items.html", "02-levels.html"])
        self.assertIn("[1/2] items.xlsx", out)
        self.assertIn("有变更", out)
        self.assertIn("无变更", out)
        self.assertIn("2 组中 1 组有变更", out)

    def test_each_writes_json_and_xlsx_per_pair(self):
        v1, v2 = self.make_dirs()
        json_dir = self.path("out", "json")
        xlsx_dir = self.path("out", "xlsx")
        code, _, _ = self.run_cli(["--each", v1, v2, "--json", json_dir, "--xlsx", xlsx_dir, "--quiet"])
        self.assertEqual(code, 1)
        self.assertEqual(sorted(os.listdir(json_dir)), ["01-items.json", "02-levels.json"])
        self.assertEqual(sorted(os.listdir(xlsx_dir)), ["01-items.xlsx", "02-levels.xlsx"])
        payload = self.read_json(os.path.join(json_dir, "01-items.json"))
        self.assertTrue(payload["changed"])

    def test_each_respects_fail_on(self):
        v1, v2 = self.make_dirs()
        code, _, _ = self.run_cli(["--each", v1, v2, "--fail-on", "structural", "--quiet"])
        self.assertEqual(code, 0)  # 只有值变化，没有结构变化

    def test_each_uses_the_config_exit_policy(self):
        v1, v2 = self.make_dirs()
        config = self.config('fail_on = "none"\n')
        code, _, _ = self.run_cli(["--each", v1, v2, "--config", config, "--quiet"])
        self.assertEqual(code, 0)

    def test_each_reports_unpaired_files_and_exits_2(self):
        v1, v2 = self.make_dirs()
        make_book(os.path.join(v2, "新的表.xlsx"), [("道具表", [["ID"], [1]])])
        code, _, err = self.run_cli(["--each", v1, v2, "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("找不到同名配对", err)
        self.assertIn("新的表.xlsx", err)

    def test_each_needs_a_directory_for_reports(self):
        v1, v2 = self.make_dirs()
        code, _, err = self.run_cli(["--each", v1, v2, "--html", self.path("report.html"), "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("需要输出目录", err)

    def test_each_with_no_pairs_exits_2(self):
        empty = self.path("empty")
        empty2 = self.path("empty2")
        os.makedirs(empty)
        os.makedirs(empty2)
        code, _, err = self.run_cli(["--each", empty, empty2, "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("没有同名的可比较文件", err)

    def test_each_and_positional_files_are_mutually_exclusive(self):
        v1, v2 = self.make_dirs()
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main(["--each", v1, v2, "a.xlsx", "b.xlsx"])
        self.assertEqual(ctx.exception.code, 2)

    def test_each_requires_two_directories(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main(["--each", self.dir])
        self.assertEqual(ctx.exception.code, 2)

    def test_missing_positionals_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main([])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
