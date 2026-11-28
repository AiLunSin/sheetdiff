# 接口契约（冻结）

[← 返回 README](../README.md) · 相关：[usage.md](usage.md) · [design.md](design.md)

> 这份文档是并行开发的**唯一真相**。多个会话同时改代码时，所有跨模块的调用都以此为准。
> 改契约需要单独走一次变更，不能在功能 PR 里顺手改。

版本：v1 · 冻结于 2026-11-28

---

## 1. 库 API

### 1.1 已冻结（不得修改签名）

```python
# sheetdiff/__init__.py
from sheetdiff import diff_files, diff_books, load_book
from sheetdiff import DiffResult, SheetDiff, DiffOptions, CellOpts
from sheetdiff import DiffError, LoadError
```

```python
def diff_files(
    base: str,
    target: str,
    *,
    keys: Optional[Dict[str, List[str]]] = None,   # {"道具表": ["ID"], "*": ["ID"]}
    ignore_columns: Iterable[str] = (),
    ignore_sheets: Iterable[str] = (),
    tolerance: float = 1e-9,
    min_similarity: float = 0.6,
    case_sensitive: bool = True,
    strict_types: bool = False,
    include_formulas: bool = True,
    header_row: Optional[int] = None,
    max_rows: int = 0,
) -> DiffResult
```

```python
def diff_books(base: Book, target: Book, options: Optional[DiffOptions] = None) -> DiffResult
def load_book(path: str, header_row: Optional[int] = None, max_rows: int = 0,
              sheet_name: Optional[str] = None) -> Book
```

**新增参数只能加在末尾且必须有默认值。** 不允许重命名、不允许改为位置参数。

### 1.2 0.3.0 已实现（WS-S2 提供，签名冻结）

```python
# sheetdiff/config.py，并由 sheetdiff 包导出 ConfigError
def load_config(path: Union[str, "os.PathLike[str]"]) -> Config: ...
def merge_options(config: Config, sheet_name: str,
                  base: Optional[DiffOptions] = None) -> DiffOptions: ...

@dataclass
class Config:
    defaults: Dict[str, Any]        # 顶层标量
    sheets: List[Dict[str, Any]]    # [[sheet]] 条目，含 name + 覆盖项

class ConfigError(ValueError): ...
```

> 注意：0.4 起 `requires-python` 是 **3.11**，所以注解用 PEP 585/604（`list[int]`、`str | None`）。
> 本节签名里的 `Optional[...]` / `List[...]` 是同一类型的旧写法，语义等价。

`merge_options` 的语义：`defaults` → 命中的 `[[sheet]]` 覆盖 → 显式 CLI 参数覆盖（CLI 优先级最高）。优先级实现放在 WS-P3（CLI 层），`merge_options` 只负责前两层。

### 1.3 结果模型（字段只增不减）

`DiffResult`：`base_path`、`target_path`、`sheets`、`generated_at`、`tolerance`；
属性 `changed`、`structural`；方法 `summary() -> dict`、`to_dict() -> dict`。

`SheetDiff`：`name`、`status`（`unchanged|modified|added|removed`）、`columns_added`、`columns_removed`、
`columns_renamed`（`List[Tuple[str, str]]`）、`columns_moved`、`rows_added`、`rows_removed`、
`rows_modified`、`rows_reordered`、`cells`、`duplicate_keys`、`type_drifts`、
`row_count_before`、`row_count_after`；属性 `structural`。

`CellDiff`：`row_key`、`column`、`before`、`after`、`kind`（`value|type|formula`）。

---

## 2. JSON 输出（`schema_version: 1`）

字段只能新增，不能改名或删除。破坏性变更必须把 `schema_version` 加一。

```jsonc
{
  "schema_version": 1,
  "generator": "sheetdiff",
  "generated_at": "2026-11-28T12:35:10+08:00",
  "base": "v1.xlsx",
  "target": "v2.xlsx",
  "changed": true,
  "structural": true,
  "summary": {
    "sheets": 2, "sheets_changed": 2,
    "columns_added": 1, "columns_removed": 1, "columns_renamed": 1,
    "rows_added": 4, "rows_removed": 2, "rows_modified": 16,
    "cells_changed": 16, "type_drifts": 1, "duplicate_keys": 0
  },
  "sheets": [{
    "name": "道具配置",
    "status": "modified",
    "row_count_before": 300, "row_count_after": 301,
    "columns_added": [], "columns_removed": [], "columns_renamed": [],
    "columns_moved": false,
    "rows_added": [], "rows_removed": [],
    "rows_modified": 14, "rows_reordered": false,
    "cells": [{"row": "15", "column": "攻击力", "before": 202, "after": "202", "kind": "type"}],
    "duplicate_keys": [], "type_drifts": [],
    "structural": true
  }]
}
```

---

## 3. CLI 参数表

### 3.1 已存在（不得改名、不得改语义）

`base` `target` `--key` `--ignore-column` `--ignore-sheet` `--tolerance` `--case-sensitive`
`--strict-types` `--min-similarity` `--header-row` `--max-rows` `--no-formulas`
`--html` `--json` `--xlsx` `--fail-on` `--quiet` `--version`

退出码：`0` 无差异 · `1` 按 `--fail-on` 判定有差异 · `2` 用法/读取/写报告错误。

### 3.2 0.3.0 已实现（原预留项）

| 参数 | 语义 |
| --- | --- |
| `--config PATH` | 读取 `.sheetdiff.toml`，CLI 显式参数优先 |
| `--md PATH` | 输出 Markdown 报告；与 `--html/--json/--xlsx` 同构：单对模式写文件，`--each` 模式按 `01-items.md` 编号写目录 |
| `--each BASE_DIR TARGET_DIR` | 目录批量：两侧同名文件逐个比对 |

`--each` 由预留的单参数 `--each DIR` 改为两个目录：配对天然需要两侧，单参数无法表达。已在 0.3.0 定稿。
`--html/--json/--xlsx/--md` 在 `--each` 下一律按输出目录解释，传文件路径报错（退出码 `2`）。

以上参数全部出现在 `--help` 里；新增参数必须先改本节再实现。

---

## 4. 配置文件 `.sheetdiff.toml`（0.3.0 已实现）

```toml
# 顶层标量 = 所有工作表的默认值
fail_on = "structural"
ignore_columns = ["更新时间", "导出人"]
tolerance = 1e-9

[[sheet]]
name = "道具表"
key = ["ID"]

[[sheet]]
name = "关卡表"
key = ["关卡ID"]
ignore_columns = ["备注"]
```

规则：
- 顶层允许键：`fail_on`、`ignore_columns`、`ignore_sheets`、`tolerance`、`min_similarity`、
  `case_sensitive`、`strict_types`、`include_formulas`。
- `[[sheet]]` 必须有 `name`，其余键与顶层同集合，外加 `key`。
- 未知键 → 抛 `ConfigError`（不静默忽略）。`ConfigError` 继承 `ValueError`。
- 缺失文件 → `ConfigError`；非法 TOML → `ConfigError`。

---

## 5. 变更流程

改契约 = 开一个独立 PR，标题以 `contract:` 开头，且必须同时更新本文档与受影响的测试。
功能 PR 里出现契约变更，一律退回。
