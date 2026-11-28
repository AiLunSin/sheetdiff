# 使用手册

[← 返回 README](../README.md) · 相关：[design.md](design.md) · [api-contract.md](api-contract.md) · [releasing.md](releasing.md)

写给天天要跑这个命令的人：参数、退出码、报告选型、CI 接线、踩坑对照。判定为什么这么做
（阈值、算法、取舍）见 [design.md](design.md)；接口稳定性（库 API、JSON schema 冻结了什么）
见 [api-contract.md](api-contract.md)。

本文命令都在仓库根目录执行，参数与版本以 `sheetdiff 0.4.0` 为准。

---

## 1. 安装与第一条命令

```bash
# 用已发布的版本（锁 tag）
python -m pip install "git+https://github.com/AiLunSin/sheetdiff@v0.4.0"

# 或者在仓库里开发
python -m pip install -e .

python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID"
```

本项目不分发到 PyPI，`pip install sheetdiff` 找不到包，安装要带完整 URL 与 tag。取舍理由见
[releasing.md](releasing.md) §6。

预期输出就是 README 开头那段终端实拍，退出码 `1`。

安装后也能用短命令 `sheetdiff`（`pyproject.toml` 的 `[project.scripts]` 注册），与
`python -m sheetdiff` 等价。若 PATH 里已有同名程序，用后者消除歧义。

要求 Python 3.11+（3.9 和 3.10 均已结束支持），唯一运行时依赖 `openpyxl>=3.1`。配置文件用
标准库 `tomllib` 解析，不需要 `tomli`。

---

## 2. 参数表

### 2.1 位置参数

| 参数 | 说明 |
| --- | --- |
| `base` | 基准文件（旧的、已合入的、上一版发布的那份） |
| `target` | 目标文件（新的、待合入的那份） |

方向很重要。`rows_added` / `columns_added` 都是相对 `base` 说的「`target` 多出来的」，
报告里的「变更前 / 变更后」也按这个方向。

两者可选（`nargs="?"`），但跑单对比对必须同时给出。用目录批量时由 `--each` 替代，不能混用：

```bash
sheetdiff a.xlsx b.xlsx            # 单对
sheetdiff --each v1/ v2/           # 目录批量（见 2.6）
```

### 2.2 主键与过滤

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--key [SHEET:]COL[,COL]` | 无 | 主键列，可重复；支持复合键（逗号分隔）；不带 `SHEET:` 时作用于所有工作表 |
| `--ignore-column COL` | 无 | 不计入差异的列，可重复（更新时间、导出人、备注） |
| `--ignore-sheet SHEET` | 无 | 整个工作表不参与比对，可重复 |

`--ignore-column` / `--ignore-sheet` 与 `--key` 里的列名都按归一名匹配：NFKC 归一、去掉
下划线与连字符等分隔符、折叠大小写。所以 `更新时间`、`更新时间 `、`Update_Time` 与
`update-time` 是同一个名字。唯一例外是 `--key` 里的表名，它是精确匹配（见第 3 节）。

### 2.3 比较规则

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--tolerance N` | `1e-9` | 数字比较容差；也用于把数字舍入到容差量级再当哈希键 |
| `--case-sensitive` | 关（不区分大小写） | 打开后文本区分大小写 |
| `--strict-types` | 关 | 打开后文本 `"1"` 与数字 `1` 视为不同；类型漂移从结构级降为单元格级（见第 9 节） |
| `--min-similarity F` | `0.6` | 无主键时行配对的相似度阈值，低于它不配对 |
| `--header-row N` | 首个非空行 | 表头所在行，1 基；对两个文件的所有工作表同时生效 |
| `--max-rows N` | `0`（不限） | 每个工作表最多读取 N 条数据行，读取阶段就截断 |
| `--no-formulas` | 关（比较公式） | 打开后只比值，不比较公式文本 |

两个容易踩的点：

- `--max-rows` 是读入截断，不是「只看前 N 行的差异」。截掉的行两侧都不存在，不会出现在增删统计里。
- `--header-row` 是全局的。两个文件表头行号不同时，先各自调整成一致再比，否则会把表头当数据。

### 2.4 输出与退出策略

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--html PATH` | 不输出 | HTML 报告，自包含（内联 CSS/JS），可直接当构建产物归档 |
| `--json PATH` | 不输出 | 机器可读结果，带 `schema_version` |
| `--xlsx PATH` | 不输出 | 差异工作簿，给业务方复核 |
| `--md PATH` | 不输出 | Markdown 报告，贴进 PR 评论或 issue 正文 |
| `--fail-on any\|structural\|none` | `any` | 决定退出码 |
| `--quiet`，`-q` | 关 | 不打印终端摘要（报告文件照常写） |
| `--version` | — | 打印版本 |

四个输出可以同时给。写文件失败（目录不可写、磁盘满）按错误处理，退出码 `2`。批量模式下
它们都按目录解释（见 2.6）。

### 2.5 配置文件 `--config PATH`

把「这个项目该怎么比」写进仓库，不用每次在命令行重敲一堆参数：

```toml
# .sheetdiff.toml
fail_on = "structural"
ignore_columns = ["更新时间", "导出人"]
tolerance = 1e-9

[[sheet]]
name = "道具配置"
key = ["ID"]

[[sheet]]
name = "关卡配置"
key = ["ID"]
ignore_columns = ["备注"]        # 注意：多表工作簿里这一条会被跳过，见下文
```

```bash
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx --config .sheetdiff.toml
```

优先级从高到低：命令行显式参数、命中的 `[[sheet]]`、顶层标量、内置默认。

键名集合与约束（`name` 必填，工作表名或 `"*"` 表示全部；未知键报错并给拼写建议；`key = []`
非法；只接受 UTF-8；`[sheet]` 单表写法报错）见 [api-contract.md](api-contract.md) §4。
`fail_on` 每次运行只生效一次：取顶层值，顶层没写时回退到第一个写了它的 `[[sheet]]`。

两条已知限制，运行时会在 stderr 告警（不影响退出码）：

1. 多表工作簿里，`[[sheet]]` 的非 `key` 键不生效。引擎的比较选项是「整个工作簿一份」，
   无法按表切换 `ignore_columns` / `tolerance` 等。告警：`[[sheet]] 'X' 的 ignore_columns
   无法只对单个工作表生效（当前工作簿有 N 个工作表），该覆盖已跳过；key 不受影响`。
2. `[[sheet]]` 里写了文件里不存在的表名，告警并忽略该条：`配置里的 [[sheet]] 'X'
   在这份文件里找不到（可用: …）`。

### 2.6 批量模式 `--each BASE_DIR TARGET_DIR`

交付物通常是一个目录而不是一个工作簿：

```bash
python -m sheetdiff --each v1/ v2/ --config .sheetdiff.toml --html out/batch --json out/batch
```

```text
sheetdiff --each  v1 → v2
──────────────────────────────────────────────────────────────────
[1/2] items.xlsx  有变更 · 单元格 16 · 行 +4/-2/~16 · 列 +1/-1 · 结构变更
[2/2] levels.xlsx  无变更
──────────────────────────────────────────────────────────────────
2 组中 1 组有变更 · 1 组触发 --fail-on structural
```

规则：

- 按文件名精确配对（`items.xlsx` 对 `items.xlsx`），顺序按文件名排序，编号从 `01` 开始。
- 只考虑加载器能读的后缀（`.xlsx` / `.xlsm` / `.csv` / `.tsv`）。`.xls` / `.xlsb` / `.ods` /
  `.numbers` 会被列出并跳过。
- `--html` / `--json` / `--xlsx` 在批量模式下是目录，报告文件名自动加序号前缀：
  `01-items.html`、`02-levels.html`。传带扩展名的文件路径会直接报错。
- 找不到同名配对的文件不会被静默跳过：stderr 列出「仅基准侧 / 仅目标侧」，按错误处理（退出码 `2`）。
- 任一组读写失败，汇总继续跑完，最终退出码 `2`；没有失败但有一组触发 `--fail-on` 则 `1`；
  全部干净则 `0`。

---

## 3. 主键怎么写

```bash
# 单表、单列
--key "道具配置:ID"

# 多表各用各的键
--key "道具配置:ID" --key "关卡配置:关卡ID"

# 复合键：ID 不唯一时用「ID + 区服」定位一行
--key "道具配置:ID,区服"

# 不带表名 = 所有工作表都用 ID
--key ID
```

规则：

- 不带 `SHEET:` 的写法展开成 `*`，对所有工作表生效。同时给了 `"*"` 与具体表名时，具体表名优先。
- 主键列在 target 上按归一名查找，找不到直接报错（退出码 `2`），并列出该表可用列；再通过
  列映射回溯到 base，所以主键列本身被改名也能对上。
- 复合键的输出形如 `P01 / 亚服`，用 ` / ` 连接。
- 空主键行不参与分组，两侧各自收集后走内容配对。
- 同一个键在某一侧出现多次，记入 `duplicate_keys`，参与 `structural`；多出来的行分别计入
  新增行和删除行。

已知尖角：`--key "道具配置X:ID"` 若表名写错且没给 `*`，不会报错，而是退化成「该表没有主键」
的内容对齐，大表上表现为行增删暴增。表名建议从 `--html` 报告里直接复制。写在 `[[sheet]]`
里的表名写错则会告警（见 2.5），这是两种写法目前唯一的行为差异。

---

## 4. 退出码

| 码 | 含义 | 典型原因 |
| --- | --- | --- |
| `0` | 无差异，或 `--fail-on none` | 两份一致 |
| `1` | 按 `--fail-on` 判定有差异 | `any`：任何差异；`structural`：仅结构级 |
| `2` | 用法、读取、配置、写报告错误 | 文件不存在、`.xls`、主键列不存在、`--key` 格式错、配置文件非法、目录不可写、批量时有文件没配对 |

批量模式下 `2` 的判定更宽：只要有文件没找到同名配对，或有任一组读写失败，整批就退 `2`，
即使其它组都干净。理由是「这张表没被比较」不能当成「这张表没问题」。

`--fail-on` 三档对应的判定集合：

| 值 | 触发退出码 1 的差异 |
| --- | --- |
| `any`（默认） | 任何差异，包括单个单元格的值变更 |
| `structural` | 增删列、列改名、列顺序调整、增删行、类型漂移、主键重复 |
| `none` | 永不因差异失败（仍会因错误退 `2`），适合先观察后收紧的接入期 |

纯行序调整不算差异，任何档位都不会因为它退出 `1`。

---

## 5. 五种输出怎么选

```bash
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID" \
  --html out/doc-demo.html --json out/doc-demo.json --xlsx out/doc-demo.xlsx --md out/doc-demo.md \
  --fail-on structural
```

| 输出 | 用途 | 完整性 | 特点 |
| --- | --- | --- | --- |
| 终端 | 本地跑的人 | 摘要：每表一行，类型漂移与主键重复各最多 5 条 | 跳过无变更的表；TTY 下上色，`NO_COLOR=1` 关闭 |
| HTML | 评审、构建产物归档 | 截断：单表 3000 条 / 300 行，整份 9000 / 1500，整页 2 MB 后按比例缩减 | 自包含、按表搜索、跟随深浅色、可打印，超限折叠进 `<details>` |
| JSON | 脚本、落库、二次加工 | 完整 | 字段稳定，带 `schema_version` |
| XLSX | 业务方复核 | 完整 | 5 个工作表：概览 / 单元格变更 / 新增行 / 删除行 / 结构变更 |
| Markdown | PR 评论、issue | 截断：每表 50 条单元格、20 条结构变更 | 纯文本；竖线与换行转义；无差异时只输出一行 |

选型：

- CI 门禁：`--json` 断言，`--html` 给人看，`--md` 自动贴到 PR 评论。
- 给策划或运营复核：`--xlsx`，他们能在 Excel 里自己筛。
- 只要一个「有没有变」：`--quiet` 加退出码，别生成文件。

HTML 是给人快速判断的视图，不是完整清单。看到截断提示时，去 JSON 或 XLSX 拿全量。

---

## 6. JSON 字段速查

```jsonc
{
  "schema_version": 1,              // 破坏性变更才会 +1
  "generator": "sheetdiff",
  "generated_at": "2026-11-28T13:00:12+08:00",   // 带时区
  "base": "examples/items_v1.xlsx",
  "target": "examples/items_v2.xlsx",
  "changed": true,                  // 任意工作表有差异
  "structural": true,               // 任意工作表有结构级差异
  "summary": {                      // 全表汇总，可直接打点
    "sheets": 2, "sheets_changed": 2,
    "columns_added": 1, "columns_removed": 1, "columns_renamed": 1,
    "rows_added": 4, "rows_removed": 2, "rows_modified": 16,
    "cells_changed": 16, "type_drifts": 1, "duplicate_keys": 0
  },
  "sheets": [{
    "name": "道具配置",
    "status": "modified",           // unchanged | modified | added | removed
    "row_count_before": 300, "row_count_after": 301,
    "columns_added": ["稀有度"], "columns_removed": ["排序"],
    "columns_renamed": [["售价", "价格"]],
    "columns_moved": false,
    "rows_added": [{ "ID": 301, "名称": "…" }],   // 整行字典
    "rows_removed": [],
    "rows_modified": 14,            // 有单元格变化的行数
    "rows_reordered": false,
    "cells": [{ "row": "16", "column": "攻击力", "before": 126, "after": "127", "kind": "type" }],
    "duplicate_keys": [],           // [key, base 中出现次数, target 中出现次数]
    "type_drifts": [["攻击力", "number", "text"]],
    "structural": true
  }]
}
```

- `cells[].kind`：`value`（值变了）、`type`（存储类型变了）、`formula`（公式文本变了）。
- `cells[].row` 是展示用的行标识：有主键时是主键值（复合键用 ` / ` 连接），无主键时是
  `第 N 行`（1 基，含表头）。
- 单元格值在 JSON 里已序列化：日期走 ISO 8601，`NaN` / `Infinity` 转成字符串。

---

## 7. 库用法

### 7.1 一行入口

```python
from sheetdiff import diff_files

result = diff_files(
    "examples/items_v1.xlsx",
    "examples/items_v2.xlsx",
    keys={"道具配置": ["ID"], "关卡配置": ["ID"]},
    ignore_columns=["更新时间"],
    tolerance=1e-9,
    case_sensitive=False,       # 注意：库默认 True，CLI 默认 False
)
print(result.summary())
```

`diff_files` 的参数与同名 CLI 参数一一对应，唯一差别是没有 `--fail-on`：库只返回结果，
判定交给调用方。

### 7.2 分层调用

需要复用已加载的数据（同一份基准比对多个目标）时：

```python
from sheetdiff import load_book, diff_books, DiffOptions, CellOpts

base = load_book("examples/items_v1.xlsx", header_row=None, max_rows=0)
options = DiffOptions(
    keys={"*": ["ID"]},
    ignore_columns=["更新时间"],
    cell=CellOpts(case_sensitive=False, tolerance=1e-9),
    min_similarity=0.6,
    include_formulas=True,
)
result = diff_books(base, load_book("examples/items_v2.xlsx"), options)
```

### 7.3 结果对象

```python
result.changed      # 是否有差异
result.structural   # 是否有结构级差异
result.summary()    # dict，与 JSON 的 summary 相同
result.to_dict()    # 完整 JSON 结构（可直接 json.dump）
result.sheets[0].cells[0].row_key  # 行标识
```

`DiffResult.to_dict()` 是契约的一部分：字段只增不减，改动需单独走契约变更
（见 [api-contract.md](api-contract.md) §2）。

---

## 8. CI 集成

### 8.1 GitHub Actions（用现成 Action）

```yaml
name: config-diff
on: pull_request
jobs:
  diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: AiLunSin/sheetdiff@main
        id: sd
        with:
          base: config/base.xlsx
          target: config/pr.xlsx
          key: |
            道具表:ID
            关卡表:ID
          ignore-column: |
            更新时间
          fail-on: structural
          html: config-diff.html
          json: config-diff.json
      - if: always()
        uses: actions/upload-artifact@v4
        with:
          name: sheetdiff-report
          path: |
            config-diff.html
            config-diff.json
```

| 输入 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `base` | 是 | — | 基准文件 |
| `target` | 是 | — | 目标文件 |
| `key` | 否 | 空 | 每行一个 `--key` 值 |
| `ignore-column` | 否 | 空 | 每行一个列名 |
| `fail-on` | 否 | `structural` | 比 CLI 默认值更保守，适合当门禁 |
| `html` | 否 | `sheetdiff-report.html` | 报告路径 |
| `json` | 否 | `sheetdiff-report.json` | 报告路径 |

输出 `changed` 表示「按 `fail-on` 是否判为有差异」，等价于 CLI 退出码是否为 `1`，不是
「是否存在任何差异」。用默认的 `fail-on: structural` 时，只有值变更的文件也会得到
`changed=false`。想在后续步骤里判断有没有任何改动，把 `fail-on` 设为 `any`。Action 会在
runner 上装 Python 3.12 并从自身目录 `pip install`，不需要额外准备环境。

注意 Action 的 `fail-on` 默认 `structural`，CLI 默认 `any`，手工迁移脚本时别照搬。

### 8.2 GitHub Actions（直接用 CLI）

不想引入 Action 时：

```yaml
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
  with:
    python-version: "3.12"
- run: python -m pip install openpyxl
- run: |
    python -m sheetdiff config/base.xlsx config/pr.xlsx \
      --key "道具表:ID" --ignore-column 更新时间 \
      --html config-diff.html --json config-diff.json \
      --fail-on structural
```

`run` 步骤默认就是 `set -e`，退出码 `1` 直接让 job 红，不需要额外判断。

参数多了就搬进 `.sheetdiff.toml`（见 2.5），CI 里只剩一行：

```yaml
- run: python -m sheetdiff config/base.xlsx config/pr.xlsx --config .sheetdiff.toml --json config-diff.json
```

整个目录一起比时换 `--each`：

```yaml
- run: python -m sheetdiff --each config/base/ config/pr/ --config .sheetdiff.toml --html diff-out
```

### 8.3 GitLab CI

```yaml
config-diff:
  image: python:3.12-slim
  script:
    - python -m pip install "git+https://github.com/AiLunSin/sheetdiff@v0.4.0"
    - python -m sheetdiff config/base.xlsx config/pr.xlsx
        --key "道具表:ID" --fail-on structural
        --html artifacts/config-diff.html --json artifacts/config-diff.json
  artifacts:
    when: always
    paths:
      - artifacts/
```

GitLab 里非零退出码同样会失败任务，`when: always` 保证门禁拦下时报告仍可下载。

### 8.4 通用脚本或其他 CI

只依赖标准退出码，任何 CI 都能接：

```bash
python -m sheetdiff base.xlsx target.xlsx --key "道具表:ID" --json result.json --quiet
code=$?
case $code in
  0) echo "无差异" ;;
  1) echo "有差异，见 result.json"; exit 1 ;;
  *) echo "工具或输入出错，不要当成『有差异』处理"; exit 2 ;;
esac
```

务必把 `2` 和 `1` 分开处理。把「读不到文件」当成「内容有变更」会掩盖真实故障。

---

## 9. 常见问题

**Q：行顺序打乱了，为什么说没有差异？**

有主键时按主键对齐，顺序变化不进 `changed`。只有两侧行集合完全一致时，才额外打
`rows_reordered` 标记（终端不显示，HTML 里是灰色 chip）。没有主键时整行哈希相同也能配对，
所以纯排序同样不报。

**Q：全角 `１２３`、尾随空格、不间断空格为什么不算变更？**

归一化阶段抹平了：NFKC 折叠全角，`\u00a0` / `\u200b` / `\ufeff` 清掉，连续空白折成一个空格。
原则是只有含义变了才算变。全角半角在中文字体里肉眼几乎不可辨，报出来只是噪声。

**Q：`100` 变成 `"100"`，报告说类型漂移但单元格差异是 0，要处理吗？**

要，只是别当值变更。值相同、存储类型不同，下游最容易炸（排序错、求和丢、导出 JSON 变成
字符串）。它进 `type_drifts` 并计入 `structural`，`--fail-on structural` 会拦。

`--strict-types` 会把它改成普通单元格差异（`cells[].kind = "type"`，`type_drifts` 变空、
`structural` 变 `false`）。想让它逐条出现在清单里、只被 `any` 拦就开；想让它当结构问题拦就别开。

**Q：主键重复了怎么办？**

先在数据侧修。工具把重复键列进 `duplicate_keys`（键、base 次数、target 次数），计入
`structural`，终端最多显示 5 条。不做静默配对，因为重复键下任何自动配对都可能配错。

**Q：十万行以上会不会卡死？**

有主键是线性分组，十万行秒级。危险的是无主键加大量行不匹配：剩余行两两配对的代价按「对数 ×
列数」计，超过 60 000 单元格就停止并报成增删，另有单表 200 000 次打分上限。两种兜底都只是
降级，不会 OOM。大表请显式给 `--key`。

**Q：给了 `--key`，为什么还有大量新增或删除行？**

三种常见原因：表名写错（见第 3 节的尖角）；主键列两侧对不上（base 侧被整列删掉）；主键值
大面积改了（ID 从 `P01` 换成 `1001`，那确实是全删全增）。

**Q：容差能吞掉 CSV 里的 `100` 与 `100.0000001` 吗？**

不能。CSV 一律按文本比，没有类型推断，`--tolerance` 对 CSV 不生效。要比数字就存成 `.xlsx`。

**Q：支持合并单元格和多级表头吗？**

合并单元格按左上角取值，其余位置视为空。多级表头（两行表头）不支持，`--header-row` 只认一行。

**Q：为什么 HTML 的单元格条数比 JSON 少？**

HTML 是审阅视图，有三层体积上限（单表 3000 条 / 300 行，整份 9000 / 1500，整页 2 MB），
超限折叠进 `<details>` 并写明「显示前 N 条 / 共 M 条」。JSON 与 XLSX 是全量。

**Q：库的 `case_sensitive` 默认值和 CLI 不一致？**

是。`diff_files()` 按契约冻结为 `True`（严格优先，调用方显式声明），CLI 的 `--case-sensitive`
不开就是 `False`（宽松优先，少噪声）。迁移脚本时显式传参，别依赖默认值。

**Q：`--config` 和命令行参数冲突了听谁的？**

命令行。优先级是「显式参数 > `[[sheet]]` > 顶层标量 > 内置默认」，判定「显式」看有没有敲
这个参数，不看值是否等于默认值，所以故意敲 `--tolerance 1e-9` 也会覆盖配置里的 `0.001`。

两个例外值得记：`--key ID`（不带表名，即 `*`）会整体替换所有 `[[sheet]]` 的 `key`；
`[[sheet]]` 里的 `ignore_columns` / `tolerance` 在多表工作簿上不生效，因为引擎选项是一个
工作簿一份，CLI 会告警并跳过（见 2.5）。

**Q：批量报告为什么叫 `01-items.html`？**

序号前缀防覆盖，按名称排序即按比较顺序，宽度 2，超过 99 组自动加宽。

**Q：能把结论贴到 PR 评论里吗？**

用 `--md` 生成面向评论区的 Markdown：

```bash
sheetdiff base.xlsx pr.xlsx --key "道具配置:ID" --md diff.md --fail-on structural || true
gh pr comment "$PR" --body-file diff.md
```

内容会截断（每表 50 条单元格、20 条结构变更），完整清单以 `--json` 或 `--xlsx` 为准。

---

## 10. 报错信息对照

| 终端信息 | 退出码 | 处理 |
| --- | --- | --- |
| `文件不存在: xxx.xlsx` | 2 | 路径错了，CI 里注意工作目录 |
| `不支持旧版 .xls。请先在 Excel/WPS 中另存为 .xlsx…` | 2 | 转格式，或用 `libreoffice --headless --convert-to xlsx` |
| `不支持的文件类型: .xlsb` | 2 | 只支持 `.xlsx` / `.xlsm` / `.csv`（另含 `.tsv` / `.txt`） |
| `工作表 'X': 找不到主键列 'Y'。可用列: …` | 2 | 列名或表名写错，照着「可用列」列表改 |
| `工作表 'X': 主键列 'Y' 在基准文件中不存在` | 2 | base 侧缺这一列，通常是该列被整列删了 |
| `--key 格式错误: ':'，应形如 '道具表:ID' 或 'ID'` | 2 | 冒号后没写列名 |
| `工作表 'X' 的表头行 N 超出范围` | 2 | `--header-row` 比实际行数大 |
| `写报告失败: …` | 2 | 输出目录不可写或磁盘满 |
| `缺少依赖 openpyxl…` | 2 | `pip install openpyxl` |
| `配置文件不存在 / 是一个目录 / 读取配置文件失败` | 2 | 路径给错，`--config` 要文件不要目录 |
| `顶层出现未知键 'fail_onn'，是不是想写 'fail_on'？` | 2 | 拼写错误，报错里已给出允许键全集 |
| `[[sheet]] 必须写成数组表，即 [[sheet]]` | 2 | 用了 `[sheet]` 单表写法 |
| `第 N 个 [[sheet]] 缺少 name` | 2 | 每个 `[[sheet]]` 都要有 `name` |
| `的 key 不能为空` | 2 | `key = []` 会静默退化，直接被拒 |
| `不是合法的 TOML` / `配置文件需要 UTF-8 编码` | 2 | 修格式或转编码，报错里带 `tomllib` 给出的行列号 |
| `--each 与位置参数 base / target 不能同时使用` | 2 | 二选一 |
| `需要 base 与 target 两个文件，或使用 --each BASE_DIR TARGET_DIR` | 2 | 什么都没给 |
| `基准目录不存在 / 不是一个目录` | 2 | `--each` 的两个参数必须是目录 |
| `没有同名的可比较文件（.xlsx / .xlsm / .csv）` | 2 | 两边没有交集，检查目录是否传错 |
| `N 个文件找不到同名配对，未参与比较` | 2 | 按提示补文件或改名，这是有意的硬失败 |
| `批量模式下 --html 需要输出目录（例如 --html out）而不是文件` | 2 | 批量模式的四个输出参数都是目录；报错会带上你敲的那个参数名 |

所有错误与告警都走 stderr，stdout 只有摘要和报告路径。重定向 stdout 不会污染错误信息。

---

## 11. 兼容性与版本

Python 3.11+，类型注解用 PEP 585/604，TOML 用标准库 `tomllib`。运行时依赖只有 `openpyxl`。
JSON `schema_version` 为 1，字段只增不减；库 API 与退出码 `0/1/2` 都已冻结
（见 [api-contract.md](api-contract.md)）。

0.3.0 相对 0.2.0 新增 `--config`（见 2.5）、`--each`（见 2.6）、`--md`（见 2.4 与第 5 节），
已有参数语义未变。0.4.0 只有一件破坏性改动：`requires-python` 从 3.9 抬到 3.11（3.9 已于
2025-10、3.10 在 2026-10 结束支持），连带删掉 `tomli` 兜底解析器；命令行、输出格式、
`schema_version`、退出码全部未变，在 3.11+ 上升级不用改脚本。
