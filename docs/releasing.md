# 发布与分发

> 这份文档写给**维护者**。它覆盖三件事：怎么发一个 PyPI 版本、怎么配一次性的信任发布、
> 以及 Action 上架 GitHub Marketplace 之前必须满足什么。
>
> 发布链路在 [`.github/workflows/release.yml`](../.github/workflows/release.yml) 里，全程 OIDC，
> 仓库里**不需要也不应该**存 PyPI token。

---

## 0. 发布链路长什么样

```
git tag -a v0.3.0 -m "v0.3.0"  &&  git push origin v0.3.0
        │
        ▼
verify ── 版本号 == tag？→ 单测 → 构建 sdist+wheel → twine check → 装 wheel 冒烟
        │
        ▼
publish-pypi（environment: pypi，OIDC）── 发布到 pypi.org/project/sheetdiff
        │
        ▼
github-release ── 建 Release，附上 sdist + wheel，生成发布说明
```

手动跑（`workflow_dispatch`）**不会**发正式 PyPI，只能选发 TestPyPI 或什么都不发——
用于首次验证信任发布配置。

---

## 1. 一次性配置

> 下面 §1.3（建 Environment、配审批）和「建仓库 + 推 main」可以用
> `powershell -ExecutionPolicy Bypass -File scripts\bootstrap-github.ps1` 代劳（需要 `gh` 且已登录）。
> §1.1、§1.2 的 pending publisher 只有网页界面，脚本跑完会打印字段清单。

### 1.1 PyPI 信任发布（Trusted Publishing）

不需要 API token。在 <https://pypi.org/manage/account/publishing/> 添加一个 **pending publisher**：

| 字段 | 值 |
| --- | --- |
| PyPI Project Name | `sheetdiff` |
| Owner | `AiLunSin` |
| Repository name | `sheetdiff` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

> `Workflow name` 只写文件名，不写 `.github/workflows/` 前缀——写错是最常见的失败原因。
> 项目还没在 PyPI 上存在时用 pending publisher；已经存在则到项目页 *Publishing* 里添加同样的条目。

### 1.2 TestPyPI

同理，在 <https://test.pypi.org/manage/account/publishing/> 加一条，`Environment name` 填 `testpypi`。
TestPyPI 是独立账号库，需要单独登录/注册。

### 1.3 GitHub Environments

仓库 *Settings → Environments* 建两个环境：`pypi`、`testpypi`。

建议给 `pypi` 加 **Required reviewers**（自己即可）。这样 tag 推上去后，发布会停在审批那一步，
留出「tag 打错了」的后悔时间。

### 1.4 GitHub 链接里的 owner

仓库链接已统一为 `AiLunSin`：`pyproject.toml` 里 5 条 URL，加上 `README.md`、
`README.en.md`、`docs/usage.md` 和本文件 §4.1 的 `uses:` 示例。

仓库转移或改名后，这些地方要一起改回来：

```bash
grep -rn "AiLunSin" --include="*.toml" --include="*.md" .
```

`action.yml` 里没有硬编码 owner，`uses:` 由使用者自己写。

---

## 2. 发一个版本

### 2.1 版本号只有一处

**唯一来源是 `sheetdiff/_version.py`。** `pyproject.toml` 用 `dynamic = ["version"]` 从这里读，
不会出现「pyproject 写 0.3.0、`sheetdiff --version` 还是 0.2.0」的漂移。

### 2.2 步骤

Windows 上可以用脚本一次做完「改版本 → 校验 → 提交 → 打 tag → 推送」：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Version 0.3.0 -DryRun   # 先演练
powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Version 0.3.0
```

`-DryRun` 跑完全套校验后会把版本号还原，不提交不打 tag。脚本要求 `CHANGELOG.md`
已写好 `## 0.3.0` 小节，否则直接中止——它不替你编发布说明。

手工等价步骤：

```bash
# 1. 改版本（两处：代码 + 变更日志）
#    sheetdiff/_version.py:  __version__ = "0.3.0"
#    CHANGELOG.md:           加一节 0.3.0

# 2. 本地先跑一遍，别把红的东西推上去
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
python -m build && python -m twine check --strict dist/*

# 3. 提交并打 tag（annotated tag，方便 release notes 用）
git add -A
git commit -m "chore: release v0.3.0"
git tag -a v0.3.0 -m "v0.3.0"
git push origin main --follow-tags

# 4. 去 Actions 看 release 工作流；pypi 环境若配了审批，点 Approve

# 5. 验收
pip index versions sheetdiff       # 或浏览器打开 pypi.org/project/sheetdiff
pip install --no-cache-dir sheetdiff==0.3.0 && sheetdiff --version
```

### 2.3 tag 与版本不一致会直接失败

`verify` 的第一步就把 `_version.py` 的版本号和 tag 比对，不一致立刻退出：

```
::error::tag 'v0.3.0' says '0.3.0' but sheetdiff/_version.py says '0.2.0'.
```

因为 PyPI **同一个版本号不能重发**，这一步是最后的安全阀。tag 允许带 `v` 前缀，也允许不带
（`v0.3.0` 与 `0.3.0` 都会比对 `0.3.0`）。

### 2.4 TestPyPI 演练

Actions → *release* → *Run workflow* → target 选 `testpypi`。

```bash
pip install --index-url https://test.pypi.org/simple/ \
            --extra-index-url https://pypi.org/simple/ sheetdiff
```

注意：**TestPyPI 同样不允许重发同一个版本号**。已经演练过一次 `0.3.0`，第二次请改用
`0.3.0rc1` 这类预发布号（发版时再改回正式号，或者直接用 rc 号发）。

---

## 3. 出事怎么办

| 情况 | 处理 |
| --- | --- |
| verify 失败（版本/tag/测试/构建） | 什么都没发出去。删 tag 重打：`git tag -d v0.3.0 && git push origin :refs/tags/v0.3.0`，修好后重打 |
| 发布到 PyPI 失败（权限/环境名错） | 修 PyPI 上的 pending publisher，然后 *Re-run failed jobs*。同一版本没成功上传就可以重试 |
| 已经发上去了，但发现是坏版本 | **不能覆盖、不能改文件**。① 发一个新补丁版本；② 万不得已用 `yank` 让新解析避开它 |
| 发布说明生成失败 | 不影响包本身，手动 `gh release create` 补即可 |

`yank` 不是删除：已 pin 到该版本的 `requirements.txt` 仍然能装到，只是新解析不会选中它。
PyPI 只允许在**刚发布且无其他项目依赖**的情况下申请删除文件，实际很少成功，别指望。

**项目名 `sheetdiff` 一旦首次发布就不能改。** 想换名只能发一个新项目并从旧项目首页引导过去。

---

## 4. Action 与 Marketplace

### 4.1 现在就能用（不用上架）

仓库是 public 的前提下，直接引用即可：

```yaml
- uses: AiLunSin/sheetdiff@v0.3.0   # 建议锁版本
  with:
    base: config/base.xlsx
    target: config/pr.xlsx
    key: |
      道具表:ID
      关卡表:ID
    ignore-column: 更新时间
    fail-on: structural
    html: out/diff.html
    json: out/diff.json
```

action 内部是 `pip install "$GITHUB_ACTION_PATH"`，装的就是**这个 tag 上的源码**，不存在
「action 与 PyPI 版本不一致」的问题。

输入输出速查：

| 输入 | 默认 | 说明 |
| --- | --- | --- |
| `base` / `target` | 必填 | 相对 workspace；不存在时第一步就报错并打印路径 |
| `key` | 空 | `道具表:ID`，多行写多条 |
| `ignore-column` / `ignore-sheet` | 空 | 多行写多条 |
| `tolerance` / `min-similarity` / `header-row` / `max-rows` | 空 | 留空＝用工具默认值 |
| `case-sensitive` / `strict-types` / `include-formulas` | `false` / `false` / `true` | 布尔字符串 |
| `fail-on` | `structural` | `any` / `structural` / `none` |
| `html` / `json` / `xlsx` | 见 action.yml | 空字符串＝不渲染该格式 |
| `python-version` | `3.12` | 跑工具的 Python |

| 输出 | 说明 |
| --- | --- |
| `changed` | 两份文件是否有差异。**`fail-on: none` 时也会如实给出**（内部先按 `any` 跑，再按策略决定是否失败） |
| `structural` | 是否发生了增删列/增删行/改名/类型漂移/主键重复 |
| `html` / `json` / `xlsx` | 实际渲染出来的报告路径 |

`json` 留空时，内部仍会写一份 JSON 到 `$RUNNER_TEMP`，仅用于判定 `structural`，不会当成产物输出。

### 4.2 上架 Marketplace 的前置条件

1. 仓库 **public**，根目录有 `action.yml`（已经满足）。
2. `name`、`description`、`branding`（`icon: grid`、`color: blue`）合法——Marketplace 只接受
   Feather 图标名。
3. 仓库有 `README.md`（已有），Marketplace 页面直接渲染它。
4. 账号开启 **2FA**（GitHub 强制要求，否则发布按钮不可用）。
5. 有 tag。**在已存在的 tag 上创建 Release，勾选 “Publish this Action to the GitHub Marketplace”**，
   选一个主分类（建议 *Utilities* 或 *Continuous integration*）。

### 4.3 tag 策略

- `v0.3.0`：不可变，正是这里被 marketplace 引用的版本。
- `v1`：**浮动大版本 tag**，每次 1.x 发布后移动过去，给不想跟小版本的人用：

```bash
git tag -f v1 v0.3.0 && git push origin -f v1
```

移动浮动 tag 只影响 `@v1` 的使用者，不影响已锁 `@v0.3.0` 的人。

> 破坏性改动（比如 CLI 参数改名、`--fail-on` 语义变化）必须换大版本 tag，不能让 `@v1` 悄悄变行为。

---

## 5. 本地复现 CI

`scripts\preflight.ps1` 把下面这些命令串成一条，产物写在 `.tmp\` 下，不碰 `dist\`：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1          # 只校验
powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1 -Tag v0.3.0   # 连 tag 一起比对
```

手工步骤如下。

没有 PyPI 权限也能把 verify 做的事全跑一遍：

```bash
python -m venv .tmp/rel && .tmp/rel/Scripts/activate    # Windows；Linux/macOS 用 bin/activate
python -m pip install --upgrade build twine
python -m pip install -e ".[dev]"

python -m unittest discover -s tests -v
python -m build
python -m twine check --strict dist/*

# 用干净环境装产物，确认 entry point 和退出码
python -m venv .tmp/rel/smoke
.tmp/rel/smoke/Scripts/python -m pip install dist/*.whl
.tmp/rel/smoke/Scripts/sheetdiff --version
.tmp/rel/smoke/Scripts/sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx --key "道具配置:ID"; echo "exit=$?"   # 期望 1
```

已实测（2026-11-28）：`python -m build` 产出 `sheetdiff-0.2.0.tar.gz` 与
`sheetdiff-0.2.0-py3-none-any.whl`，`twine check --strict` 两个包都 PASSED，
干净环境安装后 `sheetdiff --version` 输出 `sheetdiff 0.2.0`，差异场景退出码 1。

---

## 6. 打包相关的取舍

- **`license` 用 SPDX 表达式**（`license = "Apache-2.0"` + `license-files = ["LICENSE"]`）。
  PEP 639 下不能同时保留 `License :: OSI Approved :: ...` classifier，setuptools 会直接报错，
  所以 classifiers 里没有 License 那一行。
- **`requires = ["setuptools>=77"]`**：PEP 639 支持从这个版本开始。构建隔离会自动装，
  不影响使用者；`requires-python` 仍是 3.9。
- **不引入运行时依赖以外的包**：`openpyxl` 是唯一硬依赖，`dev` / `release` 是可选 extras。
- **sdist 里带 `tests/`**：发行包里能跑回归，代价是几十 KB。

---

## 7. 还需要人工做的事

- [x] 替换 `OWNER` 占位（见 §1.4）——已统一为 `AiLunSin`。
- [ ] PyPI / TestPyPI 各加一条 pending publisher（§1.1、§1.2）——**这一步只能在网页上做**。
- [ ] 建 `pypi`、`testpypi` 两个 Environment，并给 `pypi` 加审批（§1.3）——可用 `scripts/bootstrap-github.ps1`。
- [ ] 用 TestPyPI 演练一次（§2.4）。
- [ ] 首次正式发布后，把 tag `v1` 指过去（§4.3）。
- [ ] 决定要不要上架 Marketplace（§4.2），上架需要 2FA 和手动勾选。
