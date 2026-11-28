# Changelog

## Unreleased

### Docs

- 十份文档（README 中英、CHANGELOG、CONTRIBUTING、`docs/` 六份）统一改了一遍文风：破折号当连词、
  加粗短语冒充小标题、三段式排比、复述整节内容的 FAQ 全部重写，同时删掉互相重复的段落，
  总量 137.8 KB → 125.5 KB。只动措辞与结构，参数、阈值、JSON 字段、命令未改。
- 修掉 `usage.md` FAQ 里过时的「无主键超过 40 万对直接跳过」：代码中早已改为
  `_SCORED_PAIR_CAP = 200_000` 次打分上限加 `_BRUTE_CELL_BUDGET = 60_000` 单元格代价预算。
- 上架 GitHub Marketplace：<https://github.com/marketplace/actions/sheetdiff>。核对表与操作步骤，
  以及「每个要出现在 Marketplace 的版本都得在 Release 上重新勾选」这条易忘规则，记在
  [docs/releasing.md](docs/releasing.md) §4.2。
- README 中英双版按同一骨架重排（徽章、定位、终端实拍、目录、正文、文档导航、开发、许可证），
  两版章节一一对应，方便中英对照。
- 新增「输出」对照表与「性能」实测表，数据取自 `bench/results.csv`（10 万行一对文件 44.4 s / 245 MB）。
- 六个 `docs/` 文档在 H1 下加一行导航，代码块补齐语言标注（`console` / `text` / `bash` /
  `toml` / `yaml` / `python`）。
- 修掉过期表述：`usage.md` 的版本说明、`releasing.md` §2.2 的示例版本（0.3.0 改为 0.5.0，
  并说明版本号只有 `_version.py` 一处）。
- `v0.4.0` 的 Release 说明改成手写正文（装法、破坏性改动、发布链路、质量、数字），替掉
  `--generate-notes` 生成的那一行。以后发版要么照这个结构手写，要么改 `release.yml` 从
  `CHANGELOG.md` 对应小节取正文。

### Changed

- 对外的两句文案改成动词开头的陈述句：仓库描述改为 `Diff Excel and CSV files by primary key.
  Row order and column renames are ignored.`，`action.yml` 的描述改为 `Diff Excel and CSV files
  by primary key, with exit codes for CI`。原文案是「Key-aligned ... are not changes」这种自造词
  加否定式口号，README 里已经讲清楚的事不必在标题栏再喊一遍。顺带给仓库补了 6 个 topics。
  Action 的新描述要等下一次 Release 才会出现在 Marketplace（它读的是 tag 上的 `action.yml`）。
- 清掉 0.4.0 之前遗留的 `pypi` / `testpypi` environment（含 `pypi` 的 required reviewers 规则）
  和 0.3.0 那次失败的 pypi 部署记录。发布链路早就不走 PyPI（见 [docs/releasing.md](docs/releasing.md) §6），
  留着只会让人以为还有一段 OIDC 发布配置。
- GitHub Actions 全部升到 Node 24 运行时：`checkout@v7`、`setup-python@v7`、
  `upload-artifact@v7`、`download-artifact@v8`。原来 pin 的 v4/v5 已被强制跑在 Node 24 上，
  每次 run 都挂一条 `Node.js 20 is deprecated` 告警，收紧之后会直接失败。
- `release.yml` 的 tag 触发器从 `v*` 收窄为 `v[0-9]+.[0-9]+.[0-9]+`。浮动 tag 不该触发发布，
  否则 verify 里「tag 与 `_version.py` 一致」那步必然失败。

### Fixed

- `dev` extras 删掉没人用的 `pytest`（测试全用标准库 `unittest`）。
- `docs/workstreams.md` 顶部补状态说明：Wave 0 分派原文里的「兼容 3.9」「17 个测试」
  「40 万对硬上限」都是当时现状，不再当作当前约束。

## 0.4.0 — 2026-11-28

### Breaking

- `requires-python` 从 `>=3.9` 抬到 `>=3.11`。3.9 已于 2025-10 结束支持，3.10 在 2026-10 结束，
  继续为它们付兼容成本不划算。连带影响：
  - 类型注解全面改用 PEP 585/604（`list[str]`、`dict[str, int]`、`X | None`），不再使用
    `typing.List` / `Optional`。`from __future__ import annotations` 仍保留，但不再承担兼容职责。
  - 配置解析直接用标准库 `tomllib`，删掉 `tomli` 兜底与 180 行手写 TOML 子集解析器
    （`sheetdiff/config.py` 从 560 行降到 305 行）。
  - CI 矩阵从 3.9/3.12/3.13 改为 3.11/3.12/3.13。

### Added

- `.pre-commit-config.yaml`：ruff（含自动修）、ruff-format、mypy 在提交时跑，完整单测在推送前跑。
- CI 新增 `quality` 作业：ruff check、ruff format --check、mypy、coverage（门槛 88%）。
- `tests/test_normalize.py`（19 例）：值归一化的类型、货币与百分号、日期精度、NaN/inf、大小写。
- `tests/test_api.py`（7 例）：库入口 `diff_files` 的完整参数面。

### Changed

- 不再分发到 PyPI。项目的分发单元是 GitHub Action 与可 git 安装的库，`action.yml` 本来就从
  `$GITHUB_ACTION_PATH` 装自己检出的源码，包索引在链路上是多余的。
  - `release.yml` 删掉 `publish-pypi` / `publish-testpypi`，只留 `verify`（版本、tag、测试、构建、冒烟）
    与 `github-release`（附 sdist + wheel）。没有 token、OIDC、environment 审批。
  - 安装方式统一为 `pip install "git+https://github.com/AiLunSin/sheetdiff@v0.4.0"`，
    README、README.en、docs/usage.md（含 GitLab CI 示例）同步。
  - `scripts/bootstrap-github.ps1` 不再建 `pypi` / `testpypi` environment，不再设审批人。
  - 取舍与恢复条件记在 [docs/releasing.md](docs/releasing.md) §6。

### Fixed

- `tests/test_engine.py` 里 `test_corrupt_xlsx_becomes_a_load_error` 定义了两次，后一个静默覆盖
  前一个，等于这个用例一直只跑了一份。
- `report.py` 的 `render_html` 里 `capped` 赋值后从未读取，生效的是传给 `_render_html` 的参数。
- `align.py` 的 `_blocked_match` 把一个集合和一个整数都叫 `distinct`，类型检查过不去；
  `diff.py` 复用了外层的 `base_sheet` / `target_sheet`，窄化后类型对不上。
- 三处 `CellOpts()` 作为默认参数就地构造，改为模块级 `DEFAULT_CELL_OPTS`。`CellOpts` 是 frozen
  dataclass，语义不变，只是不再看起来像笔误。

## 0.3.0 — 2026-11-28

引擎、命令行、报告、分发、文档五条线的收口版本。三项契约预留参数全部落地，
无主键配对的硬上限被替代，十万行表格第一次真正可用。

### Added

- `--md PATH`：Markdown 报告，面向 PR 评论。总览表加结构变更，每表前 50 条单元格变更；
  值里的 `|` 与换行会转义；批量模式下按 `01-items.md` 编号写目录。
- `--config PATH` 与 `.sheetdiff.toml`：把常用参数写进配置文件。优先级为
  「CLI 显式参数 > 命中的 `[[sheet]]` > 顶层标量 > 内置默认」，未知键直接报错。
  Python 3.9 无需 `tomli` 也能用（内置受限解析器兜底）。
- `--each BASE_DIR TARGET_DIR`：目录批量，两侧同名文件逐个比对；落单文件会被列出，退出码 `2`。
- `bench/`：1 万 / 5 万 / 10 万行的基准脚本与实测数据，`bench/run.py` 可在 CI 里跑。
- `docs/usage.md`、`docs/design.md`、`README.en.md`、`docs/releasing.md`，以及
  `docs/api-contract.md` 的定稿说明。

### Changed

- 无主键行对齐重写：删除 `_FUZZY_PAIR_BUDGET = 400_000` 硬上限，改为
  「精确签名 → 单列分桶 → 桶内打分 → 残差按代价预算」。10 万行 × 30 列、30% 行被改动时，
  13.4 s 内正确配对 29908/30000 行；旧实现在同样场景下 1 万行就已经算不出来。
- 加载内存：去掉「值/公式两次解析」与中间副本，10 万行 × 30 列单文件峰值从 341 MB 降到 97 MB，
  加载耗时从 40.3 s 降到 19.5 s。
- 有主键路径的重复键不再退化为二次方（`groups.pop(0)` 换成队头指针）。
- 版本号收敛到 `sheetdiff/_version.py` 单一来源，`pyproject.toml` 用 `dynamic` 读取。
- 打包改为 PEP 639（`license = "Apache-2.0"` 加 `license-files`），元数据 2.4。
- GitHub Action 内部固定用 `--fail-on any` 跑，再从 JSON 读 `structural`。因此
  `changed` / `structural` 两个输出在 `fail-on: none` 下也不会撒谎。
- HTML 报告加三级体积上限（单表 3000 条 / 300 行，全文 9000 / 1500，整页 2 MB），
  超限折叠进 `<details>` 并标注总数。

### Fixed

- 批量里一个损坏的 `.xlsx` 不再中断整批（`BadZipFile` 被包成 `LoadError`）。
- CSV 编码探测按 64 KB 截断解码，截在多字节字符中间会误判成 `gb18030`，改为增量解码。
- 表头带 BOM 时列名变成 `\ufeffID`。
- HTML 里每张表都用 `id="filter"`，只有第一张表的搜索框生效。
- `--key "表名:ID"` 表名写错时静默退化成无主键对齐，现在会告警（近似名还会提示「不完全一致」）。

## 0.2.0 — 2026-11-28

### Changed

- 包名与命令名 `xdiff` 改为 `sheetdiff`。PyPI 上 `xdiff` 已被 2017 年的同名 CLI 占用，
  `pip install xdiff` 会装到不相干的包。
- 项目定位从产品改为开源组件：库、CLI、GitHub Action，不设付费层。
  决策依据见 [docs/strategy.md](docs/strategy.md)。

### Added

- `sheetdiff.diff_files()`：库入口，不必 shell out 就能做完整比对。
- `action.yml`：GitHub Action 封装，输入走环境变量，输出 `changed`。
- `LICENSE`（Apache-2.0 全文）。
- CI：三平台 × Python 3.9/3.12/3.13 跑单测，外加一个 demo 端到端作业（断言退出码 0/1）。
- README 增加「与同类项目的关系」，列出功能重叠的 `diffxl`、`rowcompare`、`Excel2TextDiff` 等。

### Fixed

- HTML 页脚版本号原先硬编码为 `v0.1`，改为读取包版本。

## 0.1.0 — 2026-11-28

首个可用版本：

- 主键 / 复合键行对齐，行序变化不计为变更
- 列改名识别（表头相似度 + 值多重集重合度）
- 类型漂移检测（数字与文本互转）
- NFKC 归一化、空白折叠、数字容差
- 行 / 单元格 / 结构三级差异模型
- HTML（自包含）、JSON（带 `schema_version`）、XLSX 三种报告
- CLI 退出码 `0/1/2`，支持 `--fail-on any|structural|none`
- 17 个单元测试
