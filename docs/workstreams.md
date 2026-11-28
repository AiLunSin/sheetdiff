# 并行工作流划分

[← 返回 README](../README.md) · 相关：[api-contract.md](api-contract.md) · [design.md](design.md)

目标：5 个会话同时开发不互相覆盖，1 个会话收口。硬规则只有一条，一个文件同时只有一个人能改。
所以先冻结接口（见 [api-contract.md](api-contract.md)），再按文件切任务。

## 状态（2026-11-28）

S1–S5、W2、W3 全部完成，已发布 0.4.0（tag `v0.4.0`，Release 页附 sdist 与 wheel）。
当前基线：`requires-python >= 3.11`、128 例单测、覆盖率 91%、ruff / mypy / pre-commit /
CI `quality` 全绿。

本文件是 Wave 0 分派原文的历史记录，不随实现更新。卡片里的「兼容 3.9」「17 个测试」
「40 万对硬上限」都是当时状态，照抄进新会话前先读代码与 [api-contract.md](api-contract.md)。

## 0. 为什么这么切

按模块切会撞车（`cli.py` 是所有人的入口），所以按关注点切，每个关注点独占一组文件：

| 关注点 | 谁动 | 为什么独立 |
| --- | --- | --- |
| 引擎内核（对齐、加载、性能） | S1 | 只碰 `align.py` 与 `loader.py`，不碰 UI |
| 命令行与配置 | S2 | 独占 `cli.py`，是唯一入口，必须单人持有 |
| 报告渲染 | S3 | 只依赖 `DiffResult`，不知道 CLI 存在 |
| 分发（打包、Action、发布） | S4 | 只碰构建与 workflow 文件 |
| 文档 | S5 | 只读代码，写 `docs/` 与英文 README |

质量收敛（lint、类型、覆盖率）不能并行，它要改所有人的文件，必须放最后一波。

---

## 1. 分派表

| 会话 | 一句话目标 | 独占文件 | 前置 | 预估 |
| --- | --- | --- | --- | --- |
| S1 引擎 | 10 万行可跑、无主键配对不再退化 | `align.py` `loader.py` `tests/test_engine.py` `bench/` | 无 | 4–6h |
| S2 命令行 | `--config` / `--each` 上线 | `config.py` `batch.py` `cli.py` `tests/test_config.py` `tests/test_cli.py` | 契约 | 3–5h |
| S3 报告 | Markdown 报告加 HTML 体积控制 | `report.py` `tests/test_report.py` | 契约 | 2–3h |
| S4 分发 | 能发布、Action 能用 | `pyproject.toml` `action.yml` `.github/workflows/release.yml` `docs/releasing.md` | 无 | 2–3h |
| S5 文档 | 英文 README 加使用、设计文档 | `README.en.md` `docs/usage.md` `docs/design.md` | 无 | 2–3h |
| W2 收口 | 合并、`--md` 接线、打 tag | 全部（串行） | S1–S5 | 1h |
| W3 质量 | ruff / mypy / pre-commit / 覆盖率 | 全部（串行） | W2 | 1–2h |

## 2. 所有权矩阵

`●` 独占可改，`○` 只读，`—` 不涉及。

| 文件 | S1 | S2 | S3 | S4 | S5 |
| --- | --- | --- | --- | --- | --- |
| `sheetdiff/align.py` | ● | ○ | ○ | ○ | ○ |
| `sheetdiff/loader.py` | ● | ○ | ○ | ○ | ○ |
| `sheetdiff/config.py` | — | ● | — | — | — |
| `sheetdiff/batch.py` | — | ● | — | — | — |
| `sheetdiff/cli.py` | ○ | ● | ○ | ○ | ○ |
| `sheetdiff/report.py` | ○ | ○ | ● | ○ | ○ |
| `sheetdiff/diff.py` | ○ | ○ | ○ | ○ | ○ |
| `sheetdiff/api.py` | ○ | ○ | ○ | ○ | ○ |
| `tests/test_sheetdiff.py` | ○ | ○ | ○ | ○ | ○ |
| `pyproject.toml` | ○ | ○ | ○ | ● | ○ |
| `action.yml` | — | — | — | ● | — |
| `README.md` | ○ | ○ | ○ | ○ | ○ |
| `README.en.md` | — | — | — | — | ● |
| `docs/usage.md` `docs/design.md` | — | — | — | — | ● |
| `docs/strategy.md` `docs/api-contract.md` `docs/workstreams.md` | ○ | ○ | ○ | ○ | ○ |

`tests/test_sheetdiff.py` 对所有人只读，是回归基线。不许为了让测试变绿去改它，它红了说明
改动破坏了契约。

## 3. 执行顺序

```text
Wave 0  基线锁定（5 分钟，阻塞）
   │
   ├────────┬────────┬────────┬────────┐
   ▼        ▼        ▼        ▼        ▼
  S1       S2       S3       S4       S5      ← 五会话并行
   └────────┴────────┴────────┴────────┘
                    ▼
Wave 2  收口：合并 + --md 接线 + 全量测试 + tag v0.3.0
                    ▼
Wave 3  质量收敛：ruff / mypy / pre-commit / 覆盖率
```

Wave 0 只做一次：

```bash
cd C:\Users\11403\Desktop\xiangmu\xun
git init -b main          # 外层主目录也有 .git，这里会建独立仓库，互不影响
git add -A
git commit -m "chore: baseline v0.2.0"
git tag v0.2.0
```

开工前 `git status` 必须干净，收工前跑通自己的验收命令。分支：`feat/engine`、`feat/cli`、
`feat/report`、`chore/release`、`docs/en`。

---

## 4. 任务卡

下面是 Wave 0 的分派原文，已归档。

### S1 · 引擎

```text
项目：C:\Users\11403\Desktop\xiangmu\xun，Python 包 sheetdiff，按主键对齐比较 Excel/CSV，
差异分为值/类型/结构三类。只依赖 openpyxl。

范围：行对齐算法与加载性能。
独占：align.py、loader.py、tests/test_engine.py（新建）、bench/（新建）
禁改：cli.py、report.py、config.py、diff.py、api.py、pyproject.toml、README.md、
      tests/test_sheetdiff.py（回归基线，红了要报告，不许改）
必读：docs/api-contract.md

任务：
1. 建 bench/：生成 1 万 / 5 万 / 10 万行表，测「有主键」「无主键」两条路径的耗时与
   tracemalloc 峰值，输出 CSV 加一行摘要，行数可配，能在 CI 里跑。
2. 无主键配对现在超过 40 万对直接放弃（_FUZZY_PAIR_BUDGET）。改成先分桶（用长度、首列、
   高频值的签名做桶键），桶内再模糊配对，让「改了几行」降到接近 O(n·k)，不再需要硬上限。
   保留兜底：极端分布下退化为增删，不得 OOM。
3. loader.py 支持流式读取：10 万行 × 30 列峰值内存目标 < 300MB，不改 Sheet 模型。
4. 补测试：分桶正确性、极端分布兜底、大表 max_rows 截断。
5. 若发现必须改契约或别人的文件，停下来在结果里说明。

验收：单测全绿；bench/run.py 能跑完并打印基线表；10 万行有主键 < 10s（本机 SSD，附实测）。
交回：改了哪些文件、benchmark 前后对比、有没有碰契约。
```

### S2 · 命令行与配置

```text
项目：同上。范围：配置解析、目录批量配对、命令行接线。
独占：config.py（新建）、batch.py（新建）、cli.py、tests/test_config.py、tests/test_cli.py（新建）
禁改：align.py、loader.py、report.py、diff.py、api.py、pyproject.toml、README.md、
      tests/test_sheetdiff.py
必读：docs/api-contract.md §1.2 §3.2 §4

任务：
1. config.py：load_config(path) -> Config、merge_options(config, sheet_name, base)。语义按契约 §4：
   顶层标量是默认值，[[sheet]] 按 name 覆盖，未知键抛 ConfigError（继承 ValueError），
   文件缺失或非法 TOML 也抛 ConfigError，且 ConfigError 要从包导出。
2. batch.py：pair_files(src, dst, pattern="*.xlsx") -> List[Tuple[str, str]]，按文件名配对，
   缺配对要能报告，不静默跳过。
3. cli.py 加 --config PATH 与 --each DIR。优先级 CLI > [[sheet]] > 顶层；--each 时逐对比较，
   任一对触发 fail-on 即退 1，报告名带序号防覆盖；两个参数都要进 --help，不动已有语义。
4. 测试覆盖配置优先级、未知键报错、批量缺文件、--each 退出码。
5. 不要实现 --md（属 Wave 2），不要改 report.py。

验收：单测全绿；--help 能看到两个新参数；手写 .sheetdiff.toml 跑通。
交回：新增或修改文件、优先级实现方式、有没有偏离契约。
```

### S3 · 报告层

```text
项目：同上。报告层只接受 DiffResult，不了解 CLI。
范围：Markdown 输出与 HTML 体积控制。
独占：report.py、tests/test_report.py（新建）
禁改：cli.py、align.py、loader.py、diff.py、api.py、config.py、pyproject.toml、README.md、
      tests/test_sheetdiff.py
必读：docs/api-contract.md §1.3 §2

任务：
1. 新增 write_markdown(result, path=None) -> str：总览表加结构变更列表，按表列前 50 条单元格
   变更；空差异只输出一行「无差异」；值里的 | 与换行要转义；path 为 None 只返回字符串。
2. HTML 体积控制：单元格超过 3000 条时按表折叠进 <details>，把截断提示写进页面。
3. 保持已有签名不变：render_html / write_html / write_json / write_xlsx / render_console。
4. tests/test_report.py：生成、空差异、特殊字符转义、大表截断提示。

验收：单测全绿；对 examples/ 生成中文 Markdown，人工确认表格没塌。
交回：新增函数签名、样例片段、有没有动契约。
```

### S4 · 分发

```text
项目：同上，Apache-2.0。范围：打包与发布流水线。
独占：pyproject.toml、action.yml、.github/workflows/release.yml（新建）、docs/releasing.md（新建）
禁改：sheetdiff/ 下任何 .py、tests/、README.md、docs/ 下其他文件
必读：docs/api-contract.md、README.md（均只读）

任务：
1. release.yml：tag 触发，构建 sdist 与 wheel，发布前校验版本号与 tag 一致，不一致直接失败。
2. pyproject.toml 补 project.urls（先用占位并在 releasing.md 写明要替换）、补 classifiers、
   确认 license 指向 LICENSE。
3. action.yml 打磨：base/target 不存在时给清晰报错；uses: 示例里的 <owner> 占位在
   releasing.md 说明如何替换。
4. docs/releasing.md：发布步骤、分发方式、改名与撤销须知、Action 上架前置条件。
5. 你不能真的发布，验收做到「本地能构建加 workflow 语法正确」。

验收：pip wheel 或 build --sdist 成功；release.yml 结构自查；pyproject 能被 tomllib 解析。
交回：新增文件、构建结果、发布前还需人工做什么。
```

### S5 · 文档

```text
项目：同上。已有中文 README.md，只读，内容准确，不要重写。
范围：英文文档、使用手册、设计说明。
独占：README.en.md（新建）、docs/usage.md（新建）、docs/design.md（新建）
禁改：任何 .py、tests/、pyproject.toml、README.md、docs/strategy.md、docs/api-contract.md
必读：README.md、docs/api-contract.md、源码

任务：
1. README.en.md：与中文版信息对等，不要机翻腔，按英文技术文档习惯写。
2. usage.md：参数表、退出码、报告区别、CI 集成（GitHub Actions 与 GitLab CI）、常见问题。
   以实际代码为准，不许凭印象写。
3. design.md：列匹配三段式、行对齐三条路径、判定分级、为什么不用 LLM、已知取舍。
   阈值数字必须与代码一致。
4. 代码示例必须能复制运行，路径用 examples/ 下的真实文件。

验收：CLI 命令逐条跑过；参数名、退出码、文件名与代码一致（用 grep 对照）。
交回：文档清单、发现的不一致（文档与代码冲突时报告代码问题，不要改代码）。
```

---

## 5. Wave 2（收口，单人）

- 依次合并 S1–S5，每合一个跑一次全量测试。
- `--md` 接线：`cli.py` 加 `--md`，调用 S3 的 `write_markdown`（契约 §3.2 已预留）。
- 更新 `README.md` 的功能清单与参数表（S2 新增的 `--config` / `--each`）。
- 跑 `examples/make_demo.py` 重新生成 `out/` 报告，人工看一眼 HTML。
- 打 tag `v0.3.0`，更新 `CHANGELOG.md`。

## 6. Wave 3（质量，单人）

- `ruff check sheetdiff tests --fix`、`ruff format --check`、`mypy sheetdiff`。
- 加 `.pre-commit-config.yaml`（ruff、mypy、unittest）。
- 补边界用例：空表、只有表头、单列、超长文本、NaN/inf、时区日期、合并单元格。
- 覆盖率报告，低于 80% 的文件列出来补测试。
- 这一波会改所有人的文件，必须最后跑。

## 7. 冲突规则

1. 改别人的文件等于违约。需要跨文件改动时停下来说明，由 W2 统一做。
2. 并发跑 `examples/make_demo.py` 会写同一个 `out/`，要 demo 数据就复制到自己的目录。
3. 测试用 `.tmp/` 下的独立子目录（已按 uuid 隔离），不要写系统 temp（沙箱会拒）。
4. 契约变更单独一个 `contract:` PR，同时改 [api-contract.md](api-contract.md)。
5. 开工先 `git status`，收工前提交到自己的分支。

## 8. 风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| S1 分桶算法把配对质量改坏 | 静默误判，最难查 | `tests/test_sheetdiff.py` 只读；新增测试必须含「改动 1 行」与「整表重排」两个场景 |
| S2 与 S3 都想动 `cli.py` | 覆盖 | 所有权矩阵已明确：`cli.py` 只属 S2，`--md` 推迟到 W2 |
| S4 无法真发布 | 交付打折 | 验收降级为「能构建加 workflow 语法正确」，人工步骤写进 docs |
| 并行会话同时跑测试 | 争 CPU，基准失真 | S1 的 benchmark 在自己会话里串行跑，不看绝对值横向对比 |
