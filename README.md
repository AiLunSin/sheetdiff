# sheetdiff

**按主键对齐的表格差异引擎。** 行序变了、列改名了、数字被存成文本了——这些都不该算「数据变更」。

> Diff two spreadsheets by primary key. Reordered rows and renamed columns are not changes.
> Ships as a CLI, a library, and a GitHub Action.

```bash
sheetdiff v1.xlsx v2.xlsx --key "道具表:ID" --html diff.html --fail-on structural
```

```
sheetdiff  items_v1.xlsx → items_v2.xlsx
──────────────────────────────────────────────────────────────────
[有变更] 道具配置  行 +3 / -2 / ~14   列 +1 / -1 / ~1   单元格 14
    类型漂移 攻击力: number → text
[有变更] 关卡配置  行 +1 / -0 / ~2   列 +0 / -0 / ~0   单元格 2
──────────────────────────────────────────────────────────────────
合计: 2/2 个工作表有变更 · 单元格 16 · 行 +4/-2/~16
```

## 这个项目针对什么

**针对表格，不针对「表格文件」。** 同一个 `.xlsx` 在两次提交之间通常发生两件不同的事：

1. **数据变了**——改了价格、加了道具、删了行。这是业务变更。
2. **形态变了**——有人按名称排了个序、有人把「售价」改名成「价格」、有人把 `100` 存成了 `"100"`、有人从网页复制带进了全角字符。这**不是**业务变更，但所有按行列位置比的工具都会把它们报成满屏差异。

第三类更麻烦：**结构变了**——删了一列、加了必填列、主键重复了。这类变更往往需要在合并前拦住。

`sheetdiff` 把这三类分开判定，并且允许你按类别决定要不要阻断流水线。

## 安装

```bash
# 库里用 / 命令行走
pip install "git+https://github.com/AiLunSin/sheetdiff@v0.3.0"

# 改代码时
git clone https://github.com/AiLunSin/sheetdiff && cd sheetdiff && pip install -e .

python -m sheetdiff a.xlsx b.xlsx --key "Sheet1:ID"
```

需要 Python 3.11+。只依赖 `openpyxl`。支持 `.xlsx` / `.xlsm` / `.csv`。

> **不分发到 PyPI**，所以没有 `pip install sheetdiff`。理由与取舍写在
> [docs/releasing.md](docs/releasing.md) §6。CI 里更推荐直接用下面的 Action，它装的是该 tag 的源码，不需要网络装包。

## 用法

```bash
sheetdiff base.xlsx target.xlsx \
  --key "道具表:ID" \
  --key "关卡表:ID" \
  --ignore-column 更新时间 \
  --html diff.html --json diff.json --xlsx diff.xlsx --md diff.md \
  --fail-on structural
```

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
| `--config PATH` | 读 `.sheetdiff.toml`，见下节 |
| `--each BASE_DIR TARGET_DIR` | 目录批量：两侧同名文件逐个比对 |
| `--quiet` | 不打印终端摘要 |

退出码：`0` 无差异 · `1` 有差异 · `2` 用法或读取错误。

## 批量与配置

一次比一整个目录，并把规则写进配置文件：

```bash
sheetdiff --each config/v1 config/v2 --config .sheetdiff.toml \
  --html out/html --md out/md --fail-on structural
```

`--each` 按文件名配对，报告自动编号（`01-items.html`）避免互相覆盖；只出现在一侧的文件会被列出来并且退出码为 `2`——不会静默跳过。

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

优先级：CLI 显式参数 > 命中的 `[[sheet]]` > 顶层默认值 > 内置默认。配置里写错键名会直接报错，不会静默忽略。

## 作为库使用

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

`result.to_dict()` 是稳定结构（带 `schema_version`），可以直接落库或喂给下游。

## 在 CI 里当门禁

```yaml
- uses: AiLunSin/sheetdiff@main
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

`--fail-on structural` 只拦「增删列 / 增删行 / 列改名 / 类型漂移 / 主键重复」，纯数值改动不阻断发布。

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

列改名的判定用**值多重集重合度**（≥94% 且存储类型一致），而不是只看表头相似度——所以「售价」→「价格」这种字面毫不相干的改名也能识别，同时两个无关的布尔列不会因为取值都是「是/否」被误配。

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

`sheetdiff` 不声称独家能力。它押注的是三件工程细节：

1. **中文表格的噪声规则**做得比较彻底（全角、千分位、数字文本、空白），且有单测覆盖；
2. **判定分级**（值 / 类型 / 结构）直接暴露成退出码，而不只是报告里的一句话；
3. **引擎与 CLI 分离**，可当库嵌进已有流水线，而不是又一个要人点开的应用。

如果你只是偶尔手动比一次两类文件，桌面 GUI 工具更合适。

## 结构

```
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
action.yml      GitHub Action 封装
```

## 已知边界

- 只按「首行表头 + 矩形数据区」理解工作表；合并单元格按左上角取值。
- 无主键时靠内容分桶配对：列值几乎全不重复时效果接近主键，整表大改或分布极端时会退化为「增/删」而不是报成「全表修改」。建议显式给 `--key`。
- 不支持旧版 `.xls`，先另存为 `.xlsx`。
- 不做三方合并（three-way merge）。

## 开发

```bash
python -m unittest discover -s tests -v
python examples/make_demo.py
```

## License

Apache-2.0
