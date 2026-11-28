# 并行工作流划分

[← 返回 README](../README.md) · 相关：[api-contract.md](api-contract.md) · [design.md](design.md)

> 目标：5 个会话同时开发不互相覆盖，1 个会话收口。
> 硬规则只有一条：**一个文件同时只有一个人能改。** 所以先冻结接口（见 [api-contract.md](api-contract.md)），再按文件切任务。

## 状态（2026-11-28）

S1–S5、W2、W3 全部完成，已发布 **0.4.0**（tag `v0.4.0`，Release 页附 sdist + wheel）。
当前基线：`requires-python >= 3.11`、128 例单测、覆盖率 91%、ruff / mypy / pre-commit / CI `quality` 全绿。

**本文件保留 Wave 0 时的分派原文，不再随实现更新。** 下面卡片（尤其 §4）里出现的
「兼容 Python 3.9」「17 个测试」「超过 40 万对直接放弃」都是当时的现状描述，不是现在的约束——
照抄进新会话前先读代码与 [api-contract.md](api-contract.md)。

## 0. 为什么这么切

按「模块」切会撞车（`cli.py` 是所有人的入口），所以按**关注点**切，每个关注点独占一组文件：

| 关注点 | 谁动 | 为什么独立 |
| --- | --- | --- |
| 引擎内核（对齐/加载/性能） | S1 | 只碰 `align.py` `loader.py`，不碰 UI |
| 命令行与配置 | S2 | 独占 `cli.py`，是唯一入口，必须单人持有 |
| 报告渲染 | S3 | 只依赖 `DiffResult`，不知道 CLI 存在 |
| 分发（打包/Action/发布） | S4 | 只碰构建与 workflow 文件 |
| 文档 | S5 | 只读代码，写 `docs/` 与英文 README |

质量收敛（lint/类型/覆盖率）**不能并行**——它要改所有人的文件，必须放最后一波。

---

## 1. 分派表

| 会话 | 一句话目标 | 独占文件 | 前置 | 预估 |
| --- | --- | --- | --- | --- |
| **S1 引擎** | 10 万行可跑、无主键配对不再退化 | `align.py` `loader.py` `tests/test_engine.py` `bench/` | 无 | 4–6h |
| **S2 命令行** | `--config` / `--each` 上线 | `config.py` `batch.py` `cli.py` `tests/test_config.py` `tests/test_cli.py` | 契约 | 3–5h |
| **S3 报告** | Markdown 报告 + HTML 体积控制 | `report.py` `tests/test_report.py` | 契约 | 2–3h |
| **S4 分发** | 能发布、Action 能用 | `pyproject.toml` `action.yml` `.github/workflows/release.yml` `docs/releasing.md` | 无 | 2–3h |
| **S5 文档** | 英文 README + 使用/设计文档 | `README.en.md` `docs/usage.md` `docs/design.md` | 无 | 2–3h |
| **W2 收口** | 合并 + `--md` 接线 + 打 tag | 全部（串行） | S1–S5 | 1h |
| **W3 质量** | ruff/mypy/pre-commit/覆盖率 | 全部（串行） | W2 | 1–2h |

## 2. 所有权矩阵

`●` = 独占可改　`○` = 只读　`—` = 不涉及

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

> `tests/test_sheetdiff.py` 对所有人只读，是回归基线。**任何工作流都不许为了让测试变绿去改它**——
> 如果它红了，说明你的改动破坏了契约，停下来在结果里说明。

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

**Wave 0（先做，只做一次）**

```bash
cd C:\Users\11403\Desktop\xiangmu\xun
git init -b main          # 注意：外层主目录也有 .git，这里会建独立仓库，互不影响
git add -A
git commit -m "chore: baseline v0.2.0"
git tag v0.2.0
```

每个会话开工前 `git status` 必须干净，收工前必须跑通自己的验收命令。
每个会话用独立分支：`feat/engine`、`feat/cli`、`feat/report`、`chore/release`、`docs/en`。

---

## 4. 任务卡

每张卡片是**自包含**的，整段复制进新会话即可。新会话没有本次对话的上下文。

---

### S1 · 引擎内核

```text
【项目】C:\Users\11403\Desktop\xiangmu\xun 是一个 Python 包 sheetdiff：
按主键对齐比较两个 Excel/CSV，把差异分成「值/类型/结构」三类，输出 HTML/JSON/XLSX。
只依赖 openpyxl，兼容 Python 3.9+。测试：python -m unittest discover -s tests（17 个，必须保持全绿）。

【你的范围】引擎内核：行对齐算法与加载性能。

【独占文件】sheetdiff/align.py、sheetdiff/loader.py、tests/test_engine.py（新建）、bench/（新建）
【禁止修改】sheetdiff/cli.py、report.py、config.py、diff.py、api.py、pyproject.toml、README.md、
           tests/test_sheetdiff.py（这是回归基线，红了要报告，不许改）

【必读】docs/api-contract.md（接口契约，冻结）

【任务】
1. 建 bench/：生成 1 万 / 5 万 / 10 万行的道具配置表，分别测「有主键」「无主键」两条路径的
   耗时与 tracemalloc 峰值，输出 CSV + 一行摘要。基准脚本要能在 CI 里跑（行数可配）。
2. 无主键配对现在是 O(n·m)，超过 40 万对直接放弃（_FUZZY_PAIR_BUDGET）。改成先分桶
   （用长度/首列/高频值的签名做桶键），桶内再做模糊配对，让「改了几行」的常见场景
   降到接近 O(n·k)，并且不再需要硬上限。保留兜底：极端分布下仍退化为增/删，不得 OOM。
3. loader.py 支持大表流式读取：10 万行 × 30 列的峰值内存显著低于现在（目标 < 300MB），
   不要改变 Sheet 的数据模型（对齐需要随机访问）。
4. 用 tests/test_engine.py 补测试：分桶正确性、极端分布兜底、大表 max_rows 截断。
5. 如果发现必须改契约或别人的文件，停下来在结果里说明，不要动手。

【验收】
- python -m unittest discover -s tests 全绿
- python bench/run.py 能跑完并打印基线表
- 10 万行有主键路径 < 10s（本机 SSD，给出实测数字）

【交回】改了哪些文件、benchmark 前后对比、有没有碰契约
```

---

### S2 · 命令行与配置

```text
【项目】C:\Users\11403\Desktop\xiangmu\xun 是一个 Python 包 sheetdiff：
按主键对齐比较两个 Excel/CSV，输出 HTML/JSON/XLSX，退出码 0/1/2 可做 CI 门禁。
只依赖 openpyxl，兼容 Python 3.9+。测试：python -m unittest discover -s tests（17 个，必须保持全绿）。

【你的范围】配置文件解析 + 目录批量配对 + 命令行接线。

【独占文件】sheetdiff/config.py（新建）、sheetdiff/batch.py（新建）、sheetdiff/cli.py、
           tests/test_config.py（新建）、tests/test_cli.py（新建）
【禁止修改】align.py、loader.py、report.py、diff.py、api.py、pyproject.toml、README.md、
           tests/test_sheetdiff.py

【必读】docs/api-contract.md 的 §1.2 §3.2 §4（配置 schema 与 CLI 参数表已冻结）

【任务】
1. 实现 sheetdiff/config.py：load_config(path) -> Config、merge_options(config, sheet_name, base)。
   语义严格按契约 §4：顶层标量是默认值，[[sheet]] 按 name 覆盖，未知键抛 ConfigError（继承 ValueError），
   文件缺失/非法 TOML 也抛 ConfigError。ConfigError 要从 sheetdiff 包导出。
2. 实现 sheetdiff/batch.py：pair_files(src_dir, dst_dir, pattern="*.xlsx") -> List[Tuple[str, str]]，
   按文件名配对，返回 [(base, target)]，找不到配对的要能报告（不要静默跳过）。
3. cli.py 增加 --config PATH 和 --each DIR：
   - 优先级：CLI 显式参数 > [[sheet]] > 顶层默认值（契约 §1.2）
   - --each 时逐个配对比较，任一配对触发 fail-on 即退出 1；报告文件名带序号避免覆盖
   - 两个参数都要进 --help，且不要动已有参数的语义
4. 测试覆盖：配置优先级、未知键报错、批量配对缺文件、--each 退出码。
5. 不要实现 --md（那是 Wave 2 的接线）。不要改 report.py。

【验收】
- python -m unittest discover -s tests 全绿
- python -m sheetdiff --help 能看到 --config / --each
- 手写一个 .sheetdiff.toml 跑通：python -m sheetdiff a.xlsx b.xlsx --config .sheetdiff.toml

【交回】新增/修改文件、配置优先级实现方式、有没有偏离契约
```

---

### S3 · 报告层

```text
【项目】C:\Users\11403\Desktop\xiangmu\xun 是一个 Python 包 sheetdiff：
按主键对齐比较两个 Excel/CSV，输出报告。报告层只接受 DiffResult，不了解 CLI。

【你的范围】报告渲染：Markdown 输出 + HTML 体积控制。

【独占文件】sheetdiff/report.py、tests/test_report.py（新建）
【禁止修改】cli.py、align.py、loader.py、diff.py、api.py、config.py、pyproject.toml、README.md、
           tests/test_sheetdiff.py

【必读】docs/api-contract.md 的 §1.3 §2（结果模型与 JSON schema 冻结）

【任务】
1. 新增 write_markdown(result, path=None) -> str：
   - 面向 PR 评论：总览表（工作表/行/列/单元格）+ 「结构变更」列表 + 按工作表列出前 50 条单元格变更
   - 差异为空时输出一行「无差异」，不要输出空表头
   - 值里的 | 和换行必须转义，否则表格会塌
   - path 为 None 时只返回字符串
2. HTML 报告体积控制：单元格超过 3000 条时按工作表折叠（<details>），并把「截断提示」写进页面，
   不要让人以为没有更多差异。
3. 保持已有公开函数签名不变：render_html / write_html / write_json / write_xlsx / render_console。
4. tests/test_report.py：Markdown 生成、空差异、特殊字符转义、大表截断提示。

【验收】
- python -m unittest discover -s tests 全绿
- python -c 调用 write_markdown 对 examples/ 的两份表生成中文 Markdown，人工检查表格没塌

【交回】新增函数签名、Markdown 样例片段、有没有动契约
```

---

### S4 · 分发

```text
【项目】C:\Users\11403\Desktop\xiangmu\xun 是一个 Python 包 sheetdiff（Apache-2.0），
按主键对齐比较两个 Excel/CSV。目标是发布到 PyPI 并提供 GitHub Action。

【你的范围】打包与发布流水线。

【独占文件】pyproject.toml、action.yml、.github/workflows/release.yml（新建）、docs/releasing.md（新建）
【禁止修改】sheetdiff/ 下任何 .py、tests/、README.md、docs/ 下其他文件

【必读】docs/api-contract.md（只读，了解 CLI 参数）、README.md（只读）

【任务】
1. 新增 .github/workflows/release.yml：tag 触发，用 PyPI Trusted Publishing（OIDC，不用 token），
   构建 sdist + wheel，发布前校验 pyproject 版本号与 tag 一致，不一致直接失败。
2. pyproject.toml 补 project.urls（Source / Issues，先用占位并在 docs/releasing.md 里写明要替换）、
   补 classifiers 里缺失的项、确认 license 指向 LICENSE 文件。
3. action.yml 打磨：输入校验（base/target 不存在时给出清晰报错）、
   `uses:` 示例里的 <owner> 占位在 docs/releasing.md 说明如何替换。
4. docs/releasing.md：发布步骤、PyPI 信任发布怎么配、改名/撤销须知、Action 上架市场的前置条件。
5. 注意：你不能真的发布（没有 PyPI 权限）。验收做到「本地能构建成功 + workflow 语法正确」即可。

【验收】
- python -m pip wheel . --no-deps -w dist/ 成功（若环境缺 setuptools 就用 python -m build --sdist 并说明）
- release.yml 的 YAML 结构自查（缩进、无 tab、job/step 完整）
- pyproject 能被 tomllib 解析，且 [project] 必填字段齐全

【交回】新增文件、构建结果、发布前还需要人工做什么
```

---

### S5 · 文档

```text
【项目】C:\Users\11403\Desktop\xiangmu\xun 是一个 Python 包 sheetdiff（Apache-2.0）：
按主键对齐比较两个 Excel/CSV，行序变化和列改名都不算变更，输出 HTML/JSON/XLSX，
退出码 0/1/2 可做 CI 门禁。已有中文 README.md（只读，内容准确，不要重写）。

【你的范围】英文文档 + 使用手册 + 设计说明。

【独占文件】README.en.md（新建）、docs/usage.md（新建）、docs/design.md（新建）
【禁止修改】任何 .py、tests/、pyproject.toml、README.md、docs/strategy.md、docs/api-contract.md

【必读】README.md、docs/api-contract.md、sheetdiff/ 源码（只读）

【任务】
1. README.en.md：与中文 README 信息对等（定位、安装、用法、库用法、CI、与同类项目的关系、
   已知边界、License），不要机翻腔，按英文技术文档习惯重写。
2. docs/usage.md：完整参数表、退出码语义、三种报告的区别、CI 集成（GitHub Actions / GitLab CI）、
   常见问题（为什么行序变了不报、为什么全角字符不报、主键重复怎么办、超大表怎么办）。
   参数与语义以实际代码为准，不许凭印象写。
3. docs/design.md：列匹配三段式（精确名 → 名字+值相似 → 值多重集重合）、行对齐（主键/内容哈希/模糊配对）、
   判定分级（值/类型/结构）、为什么不用 LLM（确定性、可复现、零成本）、已知取舍。
   要有具体阈值数字，和代码一致。
4. 所有代码示例必须能复制运行（相对路径用 examples/ 下的真实文件）。

【验收】
- 文档里的命令逐条实际执行过（至少 CLI 部分）
- 文档中出现的参数名、退出码、文件名与代码一致（用 grep 对照，不要凭记忆）

【交回】新增文档清单、发现的不一致（如果文档与代码冲突，报告代码问题，不要改代码）
```

---

## 5. Wave 2（收口，单人）

- 依次合并 S1–S5，每合一个跑一次全量测试。
- `--md` 接线：`cli.py` 加 `--md`，调用 S3 的 `write_markdown`（契约 §3.2 已预留）。
- 更新 `README.md` 的功能清单与参数表（S2 新增的 `--config` / `--each`）。
- 跑 `examples/make_demo.py` 重新生成 `out/` 三份报告，人工看一眼 HTML。
- 打 tag `v0.3.0`，更新 `CHANGELOG.md`。

## 6. Wave 3（质量，单人）

- `ruff check sheetdiff tests --fix`、`ruff format --check`、`mypy sheetdiff`。
- 加 `.pre-commit-config.yaml`（ruff + mypy + unittest）。
- 补边界用例：空表、只有表头、单列、超长文本、NaN/inf、时区日期、合并单元格。
- 覆盖率报告（`coverage run -m unittest`），低于 80% 的文件列出来补测试。
- 这一波会改所有人的文件，所以必须最后跑。

## 7. 冲突规则

1. **改别人的文件 = 违约。** 需要跨文件改动时，停下来在结果里说明，由 W2 统一做。
2. **并发跑 `examples/make_demo.py` 会写同一个 `out/`。** 需要 demo 数据就复制到自己的目录再跑。
3. **测试用 `.tmp/` 下的独立子目录**（已按 uuid 隔离），不要写系统 temp（沙箱会拒）。
4. **契约变更**必须单独一个 `contract:` PR，同时改 [api-contract.md](api-contract.md)。
5. 每个会话开工先 `git status`，收工前提交到自己的分支。

## 8. 风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| S1 分桶算法把配对质量改坏 | 静默误判，最难查 | `tests/test_sheetdiff.py` 只读 + 新增测试必须包含「改动 1 行」与「整表重排」两个场景 |
| S2 与 S3 都想动 `cli.py` | 覆盖 | 所有权矩阵已明确：`cli.py` 只属 S2，`--md` 推迟到 W2 |
| S4 无法真发布 | 交付打折 | 验收降级为「能构建 + workflow 语法正确」，人工发布步骤写进 docs |
| 并行会话同时跑测试 | 争 CPU，基准失真 | S1 的 benchmark 在自己的会话里串行跑，不看绝对值的横向对比 |
