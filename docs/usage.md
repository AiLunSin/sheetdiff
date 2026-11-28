# 使用手册

[← 返回 README](../README.md) · 相关：[design.md](design.md) · [api-contract.md](api-contract.md) · [releasing.md](releasing.md)

面向「天天要跑这个命令」的人：参数、退出码、报告选型、CI 接线、踩坑对照。

- 想知道**为什么**这么判定（阈值、算法、取舍）→ [design.md](design.md)
- 想知道**接口稳定性**（库 API、JSON schema 冻结了什么）→ [api-contract.md](api-contract.md)

本文所有命令都在仓库根目录执行，参数与版本以 `sheetdiff 0.4.0` 为准。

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

本项目**不分发到 PyPI**，`pip install sheetdiff` 会找不到包，装的时候要带上完整 URL 与 tag。
取舍理由见 [releasing.md](releasing.md) §6。

预期输出（就是 README 里那段，退出码 `1`）：

```text
sheetdiff  items_v1.xlsx → items_v2.xlsx
──────────────────────────────────────────────────────────────────
[有变更] 道具配置  行 +3 / -2 / ~14   列 +1 / -1 / ~1   单元格 14
    类型漂移 攻击力: number → text
[有变更] 关卡配置  行 +1 / -0 / ~2   列 +0 / -0 / ~0   单元格 2
──────────────────────────────────────────────────────────────────
合计: 2/2 个工作表有变更 · 单元格 16 · 行 +4/-2/~16
```

安装后也可以用短命令 `sheetdiff`（`pyproject.toml` 的 `[project.scripts]` 注册），与 `python -m sheetdiff` 完全等价。若 PATH 里已有同名程序，用 `python -m sheetdiff` 消除歧义。

要求 Python 3.11+（3.9/3.10 均已结束支持），唯一运行时依赖 `openpyxl>=3.1`。配置文件的 TOML 解析直接用标准库 `tomllib`，不再需要 `tomli`。

---

## 2. 参数表

### 2.1 位置参数

| 参数 | 说明 |
| --- | --- |
| `base` | 基准文件（旧的、已合入的、上一版发布的那份） |
| `target` | 目标文件（新的、待合入的那份） |

方向很重要：`rows_added` / `columns_added` 都是相对 `base` 说的「`target` 多出来的」，报告里的 `变更前 / 变更后` 也按这个方向。

两者是可选的（`nargs="?"`），但要跑单对比对必须同时给出；换用目录批量时由 `--each` 替代它们，两者不能混用：

```bash
sheetdiff a.xlsx b.xlsx            # 单对
sheetdiff --each v1/ v2/           # 目录批量（见 2.6）
```

### 2.2 主键与过滤

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--key [SHEET:]COL[,COL]` | 无 | 主键列，可重复；支持复合键（逗号分隔）；不带 `SHEET:` 时作用于所有工作表 |
| `--ignore-column COL` | 无 | 不计入差异的列，可重复（如更新时间、导出人、备注） |
| `--ignore-sheet SHEET` | 无 | 整个工作表不参与比对，可重复 |

`--ignore-column` / `--ignore-sheet` 与 `--key` 里的**列名**都按「归一名」匹配：NFKC 归一、去掉下划线与连字符等分隔符、折叠大小写。所以 `更新时间`、`更新时间 `、`Update_Time` 与 `update-time` 是同一个名字。唯一的例外是 `--key` 里的**表名**，它是精确匹配（见第 3 节）。

### 2.3 比较规则

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--tolerance N` | `1e-9` | 数字比较容差；也用于把数字四舍五入到容差量级再当哈希键 |
| `--case-sensitive` | 关（**不区分大小写**） | 打开后文本区分大小写 |
| `--strict-types` | 关 | 打开后文本 `"1"` 与数字 `1` 视为不同；类型漂移从「结构级」降为「单元格级」（见 9 节） |
| `--min-similarity F` | `0.6` | 无主键时行配对的相似度阈值，低于它不配对 |
| `--header-row N` | 首个非空行 | 表头所在行，1 基；对两个文件的**所有工作表**同时生效 |
| `--max-rows N` | `0`（不限） | 每个工作表最多读取 N 条数据行，读取阶段就截断 |
| `--no-formulas` | 关（比较公式） | 打开后只比值，不比较公式文本 |

两个容易踩的点：

- `--max-rows` 是**读入截断**，不是「只看前 N 行的差异」。截断掉的行在两侧都不存在，因此不会出现在增删统计里。
- `--header-row` 是全局的。如果两个文件的表头行号不同，先各自调整成一致再比，否则会把表头当数据。

### 2.4 输出与退出策略

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--html PATH` | 不输出 | HTML 报告，自包含（内联 CSS/JS），可直接当构建产物归档 |
| `--json PATH` | 不输出 | 机器可读结果，带 `schema_version` |
| `--xlsx PATH` | 不输出 | 差异工作簿，给业务方复核 |
| `--md PATH` | 不输出 | Markdown 报告，贴进 PR 评论 / issue 正文 |
| `--fail-on any\|structural\|none` | `any` | 决定退出码 |
| `--quiet`, `-q` | 关 | 不打印终端摘要（报告文件照常写） |
| `--version` | — | 打印版本 |

四个输出可以同时给，写文件失败（目录不可写、磁盘满）按错误处理，退出码 `2`。批量模式下它们都按**目录**解释（见 2.6）。

### 2.5 配置文件 `--config PATH`

把「这个项目该怎么比」写进仓库，而不是每次在命令行重敲一堆参数：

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

**优先级（高 → 低）**：命令行显式参数 > 命中的 `[[sheet]]` > 顶层标量 > 内置默认值。

- 顶层允许键：`fail_on`、`ignore_columns`、`ignore_sheets`、`tolerance`、`min_similarity`、`case_sensitive`、`strict_types`、`include_formulas`。
- `[[sheet]]` 必须有 `name`（工作表名，或 `"*"` 表示全部），其余键与顶层同一集合，外加 `key`。
- **未知键直接报错**，带拼写建议：`顶层出现未知键 'fail_onn'，是不是想写 'fail_on'？`。刻意不静默忽略——CI 里的一个拼写错误会一直放到「坏表通过了」才被发现。
- `key = []` 也是错误（它会静默退化成无主键对齐）；其它列表键允许写成 `[]`，用来清空顶层默认值。
- 只接受 UTF-8 编码；`[[sheet]]` 写成单表 `[sheet]` 会报错（单表只能表达一条覆盖，容易漏）。
- `fail_on` 只在**每次运行**生效一次：取顶层值；顶层没写时，才回退到第一个写了它的 `[[sheet]]`。

两条已知限制，运行时会在 stderr 明确告警（退出码不受影响）：

1. **多表工作簿里，`[[sheet]]` 的非 `key` 键不生效。** 引擎的比较选项是「整个工作簿一份」，无法按表切换 `ignore_columns` / `tolerance` 等。告警：*`[[sheet]] 'X' 的 ignore_columns 无法只对单个工作表生效（当前工作簿有 N 个工作表），该覆盖已跳过；key 不受影响`*。
2. **`[[sheet]]` 里写了文件里不存在的表名**时告警并忽略该条：*`配置里的 [[sheet]] 'X' 在这份文件里找不到（可用: …）`*。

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

- **按文件名精确配对**（`items.xlsx` ↔ `items.xlsx`），顺序按文件名排序，编号从 `01` 开始。
- 只考虑加载器能读的后缀（`.xlsx` / `.xlsm` / `.csv` / `.tsv`）；`.xls` / `.xlsb` / `.ods` / `.numbers` 会被列出并跳过。
- **`--html` / `--json` / `--xlsx` 在批量模式下是目录**，报告文件名自动加序号前缀：`01-items.html`、`02-levels.html`。传一个带扩展名的文件路径会直接报错。
- **找不到同名配对的文件不会被静默跳过**：stderr 列出「仅基准侧 / 仅目标侧」，并按错误处理（退出码 `2`）。
- 任一组读写失败 → 汇总继续跑完，最终退出码 `2`；没有失败但有一组触发 `--fail-on` → `1`；全部干净 → `0`。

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

- 不带 `SHEET:` 的写法会被展开成 `*`，即对所有工作表生效；同时给了 `"*"` 与具体表名时，具体表名的优先。
- 主键列在 **target** 上按归一名查找，找不到直接报错（退出码 `2`），并列出该表可用列；再通过列映射回溯到 base，所以**主键列本身被改名也能对上**。
- 复合键的输出形如 `P01 / 亚服`（` / ` 连接）。
- 空主键行不当作正常行参与分组，而是两侧各自收集后走内容配对。
- 同一个键在某一侧出现多次 → 记入 `duplicate_keys`，参与 `structural` 判定；多出来的那些行分别计入「新增行」/「删除行」。

> 已知尖角：`--key "道具配置X:ID"` 若表名写错且没给 `*`，**不会报错**，而是退化成「该表没有主键」的内容对齐。大表上这会表现为行增删暴增。表名建议从 `--html` 报告里直接复制。写在 `[[sheet]]` 里的表名写错则会告警（见 2.5）——这是两种写法目前唯一的行为差异。

---

## 4. 退出码

| 码 | 含义 | 典型原因 |
| --- | --- | --- |
| `0` | 无差异，或 `--fail-on none` | 两份一致 |
| `1` | 按 `--fail-on` 判定有差异 | `any`：任何差异；`structural`：仅结构级 |
| `2` | 用法 / 读取 / 配置 / 写报告错误 | 文件不存在、`.xls`、主键列不存在、`--key` 格式错、配置文件非法、目录不可写、批量时有文件没配对 |

批量模式下 `2` 的判定更宽：**只要有文件没找到同名配对、或有任一组读写失败，整批就退 `2`**（即使其它组都干净）。理由同上——「这张表没被比较」不能被当成「这张表没问题」。

`--fail-on` 的三档对应的判定集合：

| 值 | 触发退出码 1 的差异 |
| --- | --- |
| `any`（默认） | 任何差异，包括单个单元格的值变更 |
| `structural` | 增删列、列改名、列顺序调整、增删行、类型漂移、主键重复 |
| `none` | 永不因差异失败（仍会因错误退 `2`）——适合「先观察后收紧」的接入期 |

注意：**纯行序调整不算差异**，任何档位都不会因为它退出 `1`。

---

## 5. 五种输出怎么选

```bash
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID" \
  --html out/doc-demo.html --json out/doc-demo.json --xlsx out/doc-demo.xlsx --md out/doc-demo.md \
  --fail-on structural
```

| 输出 | 给谁看 | 完整性 | 特点 |
| --- | --- | --- | --- |
| 终端 | 本地跑的人 | 摘要（每表一行，类型漂移/主键重复各最多 5 条；批量模式每组一行） | 跳过无变更的表；有 TTY 时上色，`NO_COLOR=1` 关闭 |
| HTML | 评审、构建产物归档 | **截断**：单表 3000 条单元格 / 300 行，整份报告 9000 条 / 1500 行；整页超过 2 MB 会等比缩减预算重渲染 | 自包含单文件、支持按表搜索过滤、跟随系统深浅色、可打印；超限的部分折叠进 `<details>` 并标注总数 |
| JSON | 脚本、落库、二次加工 | 完整 | 字段稳定，带 `schema_version` |
| XLSX | 业务方复核、贴到群里 | 完整 | 5 个工作表：`概览` / `单元格变更` / `新增行` / `删除行` / `结构变更` |
| Markdown | PR 评论、issue、聊天工具 | 截断：每表前 50 条单元格变更，结构变更每表前 20 条 | 纯文本、无外部依赖；值里的竖线与换行会转义，表格不会塌；无差异时只输出一行「无差异」 |

选型建议：

- **CI 门禁**：`--json`（断言用）+ `--html`（人看）+ `--md`（自动贴到 PR 评论）。
- **给策划/运营复核**：`--xlsx`，他们能在 Excel 里自己筛。
- **只要一个「有没有变」**：`--quiet` + 退出码，别生成文件。

HTML 是「给人快速判断」的视图，不是完整清单。看到截断提示时，去 JSON / XLSX 拿全量。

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

- `cells[].kind`：`value`（值变了）/ `type`（存储类型变了）/ `formula`（公式文本变了）。
- `cells[].row` 是**展示用**的行标识：有主键时是主键值（复合键用 ` / ` 连接），无主键时是 `第 N 行`（1 基，含表头）。
- 单元格值在 JSON 里已序列化：日期走 ISO 8601，`NaN`/`Infinity` 转成字符串。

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

`diff_files` 的参数与同名 CLI 参数一一对应，唯一差别是**没有 `--fail-on`**：库只返回结果，判定交给调用方。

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

`DiffResult.to_dict()` 是**契约的一部分**：字段只增不减，改动需单独走契约变更（见 [api-contract.md](api-contract.md) §2）。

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
| `fail-on` | 否 | `structural` | 比 CLI 的默认值更保守，适合当门禁 |
| `html` | 否 | `sheetdiff-report.html` | 报告路径 |
| `json` | 否 | `sheetdiff-report.json` | 报告路径 |

输出：`changed`——**是否按 `fail-on` 判为有差异**（等价于 CLI 退出码是否为 `1`），不是「是否存在任何差异」。用默认的 `fail-on: structural` 时，只有值变更的文件也会得到 `changed=false`。想在后续步骤里拿「有没有任何改动」的判断，把 `fail-on` 设为 `any`。Action 会在 runner 上装 Python 3.12 并从自身目录 `pip install`，不需要你额外准备环境。

**注意**：Action 的 `fail-on` 默认 `structural`，CLI 默认 `any`。手工迁移脚本时别照搬。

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

GitLab 里非零退出码同样会失败任务；`when: always` 保证门禁拦下时报告仍然可下载。

### 8.4 通用脚本 / 其他 CI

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

**务必把 `2` 和 `1` 分开处理**：把「读不到文件」当成「内容有变更」会掩盖真实故障。

---

## 9. 常见问题

**Q：我把行顺序打乱了，为什么报告说没有差异？**

这是设计目标。有主键时按主键对齐，顺序变化不进入 `changed`；只有在两侧行集合完全一致时才会额外打上 `rows_reordered` 标记（终端不显示，HTML 里是一个灰色 chip）。没有主键时，整行内容哈希相同也能配对，所以纯排序同样不报。

**Q：全角 `１２３`、尾随空格、不间断空格，为什么不算变更？**

这些在归一化阶段就被抹平了：NFKC 折叠全角、`\u00a0`/`\u200b`/`\ufeff` 清理、连续空白折叠成一个空格。原则是「只有含义变了才算变」。全角与半角混排在中文字体里肉眼几乎不可辨，报出来只会制造噪声。

**Q：`100` 变成 `"100"` 了，报告说「类型漂移」但单元格差异是 0，要处理吗？**

要，但不是当值变更处理。值相同、存储类型不同，是下游最容易炸的一类问题（排序错、求和丢、导出 JSON 变成字符串）。它进 `type_drifts` 且计入 `structural`，`--fail-on structural` 会拦下来。

`--strict-types` 会把这类差异**改成**普通单元格差异（`cells[].kind = "type"`，`type_drifts` 变空、`structural` 变 `false`）。也就是说：想让它在单元格清单里逐条出现、只被 `any` 拦，就开这个开关；想让它当结构问题拦，就别开。

**Q：主键重复了怎么办？**

先在数据侧修。工具会把重复键列进 `duplicate_keys`（键, base 次数, target 次数），并计入 `structural`，终端最多显示 5 条。重复键不会被静默配对成「改了哪一行」——这种情况下任何自动配对都可能配错，规则宁可少说。

**Q：表很大（十万行以上）会不会卡死？**

有主键时是线性分组，十万行是秒级；真正危险的是**无主键 + 大量行不匹配**：模糊配对是候选对的全量打分，超过 40 万对会直接跳过，把这些行报成增/删（不会 OOM，也不会挂住）。所以大表请显式给 `--key`。

**Q：为什么我给了 `--key`，报告还是出现了大量「新增/删除行」？**

三种常见原因：表名写错（见第 3 节的尖角）、主键列两侧对不上（base 侧该列被整列删掉）、或者主键值本身大面积改了（例如 ID 从 `P01` 换成了 `1001`，那确实是「全删全增」）。

**Q：CSV 里 `100` 和 `100.0000001` 用容差能吞掉吗？**

不能。CSV 单元格一律按文本比较，没有类型推断，所以 `--tolerance` 对 CSV 不生效。需要按数字比就把数据存成 `.xlsx`。

**Q：支持合并单元格吗？**

按左上角取值，其余位置视为空。多级表头（两行表头）目前不支持：`--header-row` 只认一行。

**Q：为什么 HTML 里的单元格条数比 JSON 少？**

HTML 是审阅视图，有三级体积上限：单表 3000 条单元格 / 300 行，整份报告 9000 条 / 1500 行，整页超过 2 MB 时按比例缩减预算重渲染一次并在页面上标注。超限部分折叠在 `<details>` 里，摘要上写着「显示前 N 条 / 共 M 条」。JSON / XLSX 是全量，需要完整清单时以它们为准。

**Q：库的 `case_sensitive` 默认值和 CLI 不一致？**

是。`diff_files()` 的默认值按契约冻结为 `True`（严格优先，库调用者应显式声明），而 CLI 的 `--case-sensitive` 是开关，不开就是 `False`（宽松优先，减少噪声）。迁移脚本时请显式传参，不要依赖默认值。

**Q：`--config` 里的设置和命令行参数冲突了听谁的？**

命令行赢。完整优先级是「命令行显式参数 > 命中的 `[[sheet]]` > 顶层标量 > 内置默认」。注意「显式」的判定是**你有没有敲这个参数**，不是「值是否等于默认值」——所以故意敲 `--tolerance 1e-9` 也会覆盖配置里的 `0.001`。

一个例外值得记住：`--key ID`（不带表名，即 `*`）会**整体替换**配置里所有 `[[sheet]]` 的 `key`，因为它的语义是「到处都用 ID」。只写具体表名时，则按表名逐条覆盖。

**Q：多表工作簿里，`[[sheet]]` 的 `ignore_columns` 为什么不生效？**

引擎的比较选项是「一个工作簿一份」，无法按表切换 `ignore_columns` / `tolerance` / `case_sensitive` 之类。CLI 会明确告警并跳过该覆盖，`key` 不受影响（`key` 天然是按表存的）。要实现「只忽略某张表的某列」，目前只能拆成两次调用，或用 `--ignore-column` 全局忽略。

**Q：批量模式下报告为什么叫 `01-items.html`？**

序号前缀保证一批报告不会互相覆盖，按名称排序即按比较顺序。序号宽度 2，超过 99 组自动加宽。

**Q：能把结论贴到 PR 评论里吗？**

可以，用 `--md` 生成一份面向评论区的 Markdown：总览表 + 结构变更清单 + 每表前 50 条单元格变更。

```bash
sheetdiff base.xlsx pr.xlsx --key "道具配置:ID" --md diff.md --fail-on structural || true
gh pr comment "$PR" --body-file diff.md
```

内容会截断（每表 50 条单元格、结构变更每表 20 条），完整清单仍以 `--json` / `--xlsx` 为准；截断处会写明「仅显示前 N 条」。想让 PR 评论带全量，请让脚本读 JSON 自行渲染。

---

## 10. 报错信息对照

| 终端信息 | 退出码 | 处理 |
| --- | --- | --- |
| `文件不存在: xxx.xlsx` | 2 | 路径错了；CI 里注意工作目录 |
| `不支持旧版 .xls。请先在 Excel/WPS 中另存为 .xlsx…` | 2 | 转格式，或用 `libreoffice --headless --convert-to xlsx` |
| `不支持的文件类型: .xlsb` | 2 | 只支持 `.xlsx` / `.xlsm` / `.csv`（另含 `.tsv` / `.txt`） |
| `工作表 'X': 找不到主键列 'Y'。可用列: …` | 2 | 列名或表名写错；照着「可用列」列表改 |
| `工作表 'X': 主键列 'Y' 在基准文件中不存在` | 2 | base 侧缺这一列，通常是该列被整列删了 |
| `--key 格式错误: ':'，应形如 '道具表:ID' 或 'ID'` | 2 | 冒号后没写列名 |
| `工作表 'X' 的表头行 N 超出范围` | 2 | `--header-row` 比实际行数大 |
| `写报告失败: …` | 2 | 输出目录不可写或磁盘满 |
| `缺少依赖 openpyxl…` | 2 | `pip install openpyxl` |
| `配置文件不存在 / 是一个目录 / 读取配置文件失败` | 2 | 路径给错；`--config` 要文件，不是目录 |
| `顶层出现未知键 'fail_onn'，是不是想写 'fail_on'？` | 2 | 拼写错误；报错里已给出允许键全集 |
| `[[sheet]] 必须写成数组表，即 [[sheet]]` | 2 | 用了 `[sheet]` 单表写法 |
| `第 N 个 [[sheet]] 缺少 name` | 2 | 每个 `[[sheet]]` 都要有 `name` |
| `的 key 不能为空` | 2 | `key = []` 会静默退化，直接被拒 |
| `不是合法的 TOML` / `配置文件需要 UTF-8 编码` | 2 | 修格式或转编码；报错里带 `tomllib` 给出的行列号 |
| `--each 与位置参数 base / target 不能同时使用` | 2 | 二选一 |
| `需要 base 与 target 两个文件，或使用 --each BASE_DIR TARGET_DIR` | 2 | 啥都没给 |
| `基准目录不存在 / 不是一个目录` | 2 | `--each` 的两个参数必须是目录 |
| `没有同名的可比较文件（.xlsx / .xlsm / .csv）` | 2 | 两边没有交集，检查是不是传错目录 |
| `N 个文件找不到同名配对，未参与比较` | 2 | 按提示补文件或改名；这是刻意的硬失败 |
| `批量模式下 --html 需要输出目录（例如 --html out）而不是文件` | 2 | 批量模式的四个输出参数（`--html` / `--json` / `--xlsx` / `--md`）都是目录；报错里会带上你敲的那个参数名 |

所有错误与告警都走 stderr，`stdout` 只有摘要和报告路径 —— 重定向 `stdout` 不会污染错误信息。

---

## 11. 兼容性与版本

- **Python 3.11+**。类型注解用 PEP 585/604（`list[int]`、`X | None`），TOML 用标准库 `tomllib`。
- **运行时依赖只有 `openpyxl`**，不引入 pandas。
- **JSON `schema_version: 1`**：字段只增不减；破坏性变更会加一。
- **库 API 已冻结**：新增参数只能加在末尾且必须有默认值（见 [api-contract.md](api-contract.md) §1）。
- **退出码语义不变**：`0/1/2` 是契约，不随版本变化。

0.3.0 相对 0.2.0 的新增（均在本文覆盖）：`--config`（`.sheetdiff.toml`，见 2.5）、`--each`（目录批量，见 2.6）、`--md`（Markdown 报告，见 2.4 与 5）。已有参数的语义与退出码未变。

0.4.0 相对 0.3.0 是**破坏性**的，只有一件事：`requires-python` 从 3.9 抬到 **3.11**
（3.9 已于 2025-10、3.10 在 2026-10 结束支持），连带删除 `tomli` 兜底解析器。
命令行参数、输出格式、JSON `schema_version`、退出码全部未变 —— 在 3.11+ 上从 0.3.0 升级不需要改任何脚本。
