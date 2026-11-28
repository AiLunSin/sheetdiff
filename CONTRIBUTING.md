# Contributing

欢迎 issue 和 PR。这个项目的范围有意收窄，提 PR 前请先看下面的「不做什么」。

## 开发环境

```bash
git clone <repo>
cd sheetdiff
python -m pip install -e ".[dev]"
pre-commit install --install-hooks      # 可选但推荐
python -m unittest discover -s tests -v
```

只依赖 `openpyxl`，测试不依赖网络。`[dev]` 会装上 ruff / mypy / coverage（测试用标准库 `unittest`，不需要 pytest）。

## 提交前自检

装了 pre-commit 的话，提交时自动跑 ruff 与 mypy、推送前跑单测；不装就手动：

```bash
ruff check sheetdiff tests
ruff format --check sheetdiff tests
mypy sheetdiff
python -m unittest discover -s tests -v
coverage run -m unittest discover -s tests && coverage report   # 门槛 88%
```

再跑一遍端到端，确认报告本身没坏：

```bash
python examples/make_demo.py
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID" --html out/report.html --md out/report.md
```

最后那条命令的退出码应当是 `1`（有差异）。

## PR 约定

- **修 bug 的 PR 请附一个会失败的测试。** 判定规则是这个项目的全部价值，靠测试钉住。
- 新增判定规则（比如新的噪声归一化）请说明它解决哪一类真实误报，最好附上原始数据片段。
- 保持 `openpyxl` 之外零运行时依赖。不要引入 pandas。
- 保持 Python 3.11 兼容（`requires-python` 就是 3.11；类型注解直接用 `list[int]` / `X | None`）。

## 不做什么

以下方向已被明确拒绝，相关 PR 不会合并：

- **GUI / 桌面应用**：商业桌面工具做得更好，本项目面向流水线。
- **三方合并（three-way merge）**：`sheetmeld` 已覆盖。
- **商业版 / License 校验 / 付费墙**。
- **`.xls` 解析**：请让用户另存为 `.xlsx`。
- **LLM 调用**：本项目的卖点是确定性、可复现、零成本。

## 报告问题

请附上：

1. `sheetdiff --version`
2. 最小复现命令
3. 两份表的**结构**（列名 + 类型 + 几行脱敏数据），不是完整业务数据

如果差异判定有误，请说明「期望判定」与「实际判定」。
