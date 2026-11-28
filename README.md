# sheetdiff

**按主键对齐的表格差异引擎。** 行序变了、列改名了、数字被存成文本了 —— 这些都不该算「数据变更」。

[![CI](https://github.com/AiLunSin/sheetdiff/actions/workflows/ci.yml/badge.svg)](https://github.com/AiLunSin/sheetdiff/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AiLunSin/sheetdiff?display_name=tag&sort=semver)](https://github.com/AiLunSin/sheetdiff/releases)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://github.com/AiLunSin/sheetdiff/blob/main/pyproject.toml)
[![License](https://img.shields.io/github/license/AiLunSin/sheetdiff)](LICENSE)
[![Marketplace](https://img.shields.io/badge/Marketplace-sheetdiff-0366d6?logo=github&logoColor=white)](https://github.com/marketplace/actions/sheetdiff)

```console
$ sheetdiff v1.xlsx v2.xlsx --key "道具表:ID" --html diff.html --fail-on structural
sheetdiff  items_v1.xlsx → items_v2.xlsx
──────────────────────────────────────────────────────────────────
[有变更] 道具配置  行 +3 / -2 / ~14   列 +1 / -1 / ~1   单元格 14
    类型漂移 攻击力: number → text
[有变更] 关卡配置  行 +1 / -0 / ~2   列 +0 / -0 / ~0   单元格 2
──────────────────────────────────────────────────────────────────
合计: 2/2 个工作表有变更 · 单元格 16 · 行 +4/-2/~16
```

同一份引擎有三种形态：命令行、Python 库、GitHub Action。退出码 `0/1/2` 可以直接当 CI 门禁。

**目录** · [为什么](#为什么需要它) · [安装](#安装) · [快速开始](#快速开始) · [判定规则](#判定规则) · [参数](#参数) · [输出](#输出) · [批量与配置](#批量与配置) · [作为库](#作为库) · [CI 门禁](#在-ci-里当门禁) · [性能](#性能) · [同类项目](#与同类项目的关系) · [边界](#已知边界) · [文档](#文档)

---

## 为什么需要它

**它比较的是表格，不是「表格文件」。** 同一个 `.xlsx` 在两次提交之间通常发生三件事，混在一起读就是满屏红色：

1. **数据变了** —— 改了价格、加了道具、删了行。这是业务变更，必须复核。
2. **形态变了** —— 有人按名称排了序、有人把「售价」改成「价格」、有人把 `100` 存成 `"100"`、有人从网页复制带进了全角字符。这**不是**业务变更，但所有按行列位置比的工具都会报成差异。
3. **结构变了** —— 删了一列、加了必填列、主键重复了。这类变更通常要在合并前拦住，而不是事后复核。

`sheetdiff` 把三类分开判定，并且允许你按类别决定要不要阻断流水线。

## 安装

```bash
# 锁版本安装（本项目不分发到 PyPI，没有 pip install sheetdiff）
pip install "git+https://github.com/AiLunSin/sheetdiff@v0.4.0"

# 或者从仓库开发
git clone https://github.com/AiLunSin/sheetdiff && cd sheetdiff && pip install -e .
```

需要 **Python 3.11+**，唯一运行时依赖是 `openpyxl`。输入支持 `.xlsx` / `.xlsm` / `.csv`（`.tsv` / `.txt` 按分隔符嗅探）。

> 为什么不做 PyPI：见 [docs/releasing.md](docs/releasing.md) §6。CI 里更推荐直接用 [Action](#在-ci-里当门禁)，它装的是该 tag 的源码，不需要包索引。

## 快速开始

```bash
# 1. 跑一遍自带示例（有差异，退出码 1）
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID"

# 2. 同时产出四种报告
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID" \
  --html out/report.html --json out/report.json \
  --xlsx out/report.xlsx --md out/report.md \
  --fail-on structural
```

退出码：`0` 无差异 · `1` 有差异 · `2` 用法或读取错误。

## 判定规则

| 现象 | 判定 |
| --- | --- |
| 行换位置 | 不报（按主键对齐） |
| 列改名，数据未变 | 报「列改名」，0 条单元格差异 |
| 全角 `１２３` / 尾随空格 / 不间断空格 | 不报（NFKC + 空白折叠） |
| `100` ↔ `"100"` | 报「类型漂移」，不算值变更 |
| 数字差异 ≤ `--tolerance` | 不报 |
| 公式变了但结果没变 | 报「公式变更」（`--no-formulas` 关闭） |
| 主键重复 | 单独标记，参与 `structural` |

列改名用**值多重集重合度**（≥94% 且存储类型一致）判定，不是只看表头相似度 —— 所以「售价」→「价格」这种字面毫不相干的改名也能识别，而两个取值都是「是/否」的无关布尔列不会误配。

## 参数

| 参数 | 说明 |
| --- | --- |
| `--key [SHEET:]COL[,COL]` | 主键，支持复合键，可重复。不带 `SHEET:` 时作用于所有工作表 |
| `--ignore-column COL` | 忽略列（更新时间、导出人这类） |
| `--ignore-sheet SHEET` | 忽略工作表 |
| `--tolerance 1e-9` | 数字比较容差 |
| `--case-sensitive` | 文本区分大小写（默认不区分） |
| `--strict-types` | 文本 `"1"` 与数字 `1` 视为不同 |
| `--min-similarity 0.6` | 无主键时的行配对阈值 |
| `--header-row N` | 表头在第几行（1 基），默认第一个非空行 |
| `--max-rows N` | 每个工作表最多读 N 行，0 为不限 |
| `--no-formulas` | 不比较公式文本 |
| `--html/--json/--xlsx/--md PATH` | 输出报告（Markdown 适合贴进 PR 评论） |
| `--fail-on any\|structural\|none` | 差异时的退出码策略 |
| `--config PATH` | 读 `.sheetdiff.toml`，见[批量与配置](#批量与配置) |
| `--each BASE_DIR TARGET_DIR` | 目录批量：两侧同名文件逐个比对 |
| `--quiet` | 不打印终端摘要 |

完整参数、报告字段与 CI 配方：[docs/usage.md](docs/usage.md)。

## 输出

| 格式 | 给谁看 | 完整性 |
| --- | --- | --- |
| 终端摘要 | 当场判断 | 每表一行 + 结构变更要点 |
| HTML | 人复核、存档 | 自包含单文件（内联 CSS/JS），超限自动折叠 |
| JSON | 脚本断言 | 完整，带 `schema_version` |
| XLSX | 业务方复核 | 五个工作表：概览 / 单元格变更 / 新增行 / 删除行 / 结构变更 |
| Markdown | PR 评论、issue | 截断：每表 50 条单元格、20 条结构变更，截断处标注总数 |

四种文件输出可以同时给；写文件失败（目录不可写、磁盘满）按错误处理，退出码 `2`。

## 批量与配置

一次比一整个目录，并把规则写进配置文件：

```bash
sheetdiff --each config/v1 config/v2 --config .sheetdiff.toml \
  --html out/html --md out/md --fail-on structural
```

`--each` 按文件名配对，报告自动编号（`01-items.html`）避免互相覆盖；只出现在一侧的文件会被列出来并且退出码为 `2` —— 不会静默跳过。

```toml
# .sheetdiff.toml —— 顶层是所有工作表的默认值
fail_on = "structural"
ignore_columns = ["更新时间", "导出人"]

[[sheet]]
name = "道具表"
key = ["ID"]

[[sheet]]
name = "关卡表"
key = ["关卡ID"]
```

优先级：CLI 显式参数 > 命中的 `[[sheet]]` > 顶层默认值 > 内置默认。写错键名直接报错（带拼写建议），不会静默忽略。

## 作为库

CLI 只是壳，引擎可以直接嵌进流水线：

```python
from sheetdiff import diff_files

result = diff_files("v1.xlsx", "v2.xlsx", keys={"道具表": ["ID"]})

if result.structural:
    raise SystemExit("配置表结构变了，需要人工确认")

for sheet in result.sheets:
    for cell in sheet.cells:
        print(sheet.name, cell.row_key, cell.column, cell.before, "->", cell.after)
```

`result.to_dict()` 是稳定结构（带 `schema_version`），可以直接落库或喂给下游。分层的 `match_columns` / `align_rows` / `diff_sheets` 也可以单独 import，见 [docs/design.md](docs/design.md)。

## 在 CI 里当门禁

```yaml
- uses: AiLunSin/sheetdiff@v0.4.0
  with:
    base: config/base.xlsx
    target: config/pr.xlsx
    key: |
      道具表:ID
      关卡表:ID
    ignore-column: 更新时间
    fail-on: structural
```

也可以直接用 CLI：

```yaml
- run: pip install -e .
- run: |
    sheetdiff config/base.xlsx config/pr.xlsx \
      --key "道具表:ID" --ignore-column 更新时间 \
      --html config-diff.html --fail-on structural
```

`--fail-on structural` 只拦「增删列 / 增删行 / 列改名 / 类型漂移 / 主键重复」，纯数值改动只进报告，不阻断发布。

## 性能

`bench/run.py` 生成 1 万 / 5 万 / 10 万行 × 30 列的道具配置表，两条对齐路径都测。实测（本机 SSD，`bench/results.csv`）：

| 规模 | `.xlsx` 一对文件 | 峰值内存 | `.csv` 一对文件 |
| --- | --- | --- | --- |
| 1 万行 | 4.8 s | 26 MB | — |
| 5 万行 | 23.3 s | 123 MB | — |
| 10 万行 | 44.4 s（加载 39.0 / 比对 5.4） | 245 MB | 9.8 s |

加载是瓶颈，比对本身是线性的：有主键 `O(n)`，无主键走「精确签名 → 单列分桶 → 桶内打分 → 残差按代价预算」，10 万行、30% 行被改过时能正确配对 29908/30000 行。内存约 **34 B/单元格**（300 万单元格单文件 ~97 MB），没有 pandas 依赖。

## 与同类项目的关系

这个功能域已经有成熟实现，功能重叠是事实，这里如实列出：

| 项目 | 形态 | 与本项目的关系 |
| --- | --- | --- |
| [Excel2TextDiff](https://github.com/focus-creative-games/Excel2TextDiff) | xlsx→文本交给 git diff | 文本级比对，不按主键；本项目按主键 |
| [diffxl](https://pypi.org/project/diffxl/) | Python CLI，UID 对齐 + HTML/XLSX 报告 | 功能高度重叠 |
| [rowcompare](https://www.npmjs.com/package/rowcompare) | npm，主键/复合键 + 退出码 | 功能高度重叠，JS 生态 |
| [datacompy](https://pypi.org/project/datacompy/) | pandas DataFrame 比对库 | 面向内存 DataFrame；本项目面向文件 + 中文噪声 |
| [daff](https://pypi.org/project/daff/) | 表格 diff 库 | 通用 diff 算法；本项目偏「配置表/交付」语义 |
| [xlCompare](https://xlcompare.com/) | 商业桌面工具，支持复合键 | 商业 GUI；本项目面向流水线 |
| [ExcelCompare](https://github.com/na-ka-na/ExcelCompare) | Java CLI，按位置比 | 按位置比对；已停更 |

不声称独家能力。押注的是三件工程细节：

1. **中文表格的噪声规则**做得比较彻底（全角、千分位、数字文本、空白），且有单测覆盖；
2. **判定分级**（值 / 类型 / 结构）直接暴露成退出码，而不只是报告里的一句话；
3. **引擎与 CLI 分离**，可当库嵌进已有流水线，而不是又一个要人点开的应用。

如果只是偶尔手动比一次两个文件，桌面 GUI 更合适。

## 项目结构

```text
sheetdiff/
  normalize.py  值归一化与比较规则（NFKC、容差、类型）
  loader.py     .xlsx / .csv -> Book/Sheet
  align.py      列匹配 + 行对齐
  diff.py       编排、结果模型、JSON 序列化
  report.py     HTML / JSON / XLSX / Markdown 渲染
  config.py     .sheetdiff.toml 解析与优先级合并
  batch.py      目录配对
  api.py        diff_files() 便捷入口
  cli.py        命令行与退出码
bench/          1 万 / 5 万 / 10 万行的基准脚本与实测数据
action.yml      GitHub Action 封装
```

## 已知边界

- 只按「首行表头 + 矩形数据区」理解工作表；合并单元格按左上角取值。
- 无主键时靠内容分桶配对：列值几乎全不重复时效果接近主键，整表大改或分布极端时会退化为「增/删」而不是「全表修改」。建议显式给 `--key`。
- `.csv` 的内容一律按文本比较，不做类型推断，`--tolerance` 对 CSV 不生效。
- 不支持旧版 `.xls`，先另存为 `.xlsx`。
- 不做三方合并（three-way merge）。

## 文档

| 文档 | 内容 | 读者 |
| --- | --- | --- |
| [docs/usage.md](docs/usage.md) | 参数全集、退出码、五种输出、JSON 字段、CI 配方、FAQ | 使用者 |
| [docs/design.md](docs/design.md) | 归一化规则、列匹配三段式、行对齐三条路径、复杂度与内存 | 改算法的人 |
| [docs/api-contract.md](docs/api-contract.md) | 冻结的库签名、JSON `schema_version`、CLI 参数语义 | 集成方 |
| [docs/releasing.md](docs/releasing.md) | 发布链路、tag 策略、出事怎么办、为什么不做 PyPI | 维护者 |
| [docs/strategy.md](docs/strategy.md) | 为什么它是开源项目而不是产品 | 想了解定位的人 |
| [docs/workstreams.md](docs/workstreams.md) | 并行开发的文件所有权与任务卡（历史记录） | 复盘的人 |

## 开发

```bash
python -m pip install -e ".[dev]"
pre-commit install --install-hooks        # 可选：提交时跑 ruff / mypy

ruff check . && ruff format --check . && mypy sheetdiff
python -m unittest discover -s tests -v   # 128 例
coverage run -m unittest discover -s tests && coverage report   # 门槛 88%
```

提交前请读 [CONTRIBUTING.md](CONTRIBUTING.md)。判定规则改动的注意事项在 [design.md](docs/design.md) §11。

## 许可证

Apache-2.0，见 [LICENSE](LICENSE)。
