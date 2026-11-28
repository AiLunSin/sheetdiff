# 发布与分发

[← 返回 README](../README.md) · 相关：[usage.md](usage.md) · [strategy.md](strategy.md)

写给维护者：怎么发一个版本、发出去的东西从哪拿、Action 怎么在 GitHub Marketplace 上架
（已上架，见 §4.2）。

本项目不分发到 PyPI。发布链路只有 [`release.yml`](../.github/workflows/release.yml)：
推 tag，校验与构建，建 GitHub Release 并附 sdist 与 wheel。没有 token、没有 OIDC、
没有需要人工审批的 environment。理由见 §6。

---

## 0. 发布链路长什么样

```text
git tag -a v0.4.0 -m "v0.4.0"  &&  git push origin v0.4.0
        │
        ▼
verify ── 版本号 == tag？→ 单测 → 构建 sdist+wheel → twine check → 装 wheel 冒烟
        │
        ▼
github-release ── 建 Release，附上 sdist + wheel，生成发布说明
```

`workflow_dispatch` 手动跑只执行 `verify`（校验与构建），不建 Release。发布必须由 tag 触发，
免得有人手点一下就凭空多出一个版本页。

发出去之后有两条路拿到它，都不经过包索引：

```yaml
- uses: AiLunSin/sheetdiff@v0.4.0        # GitHub Action
```

```bash
pip install "git+https://github.com/AiLunSin/sheetdiff@v0.4.0"
```

---

## 1. 一次性配置

### 1.1 GitHub 链接里的 owner

仓库链接已统一为 `AiLunSin`：`pyproject.toml` 里 5 条 URL，加上 `README.md`、`README.en.md`、
`docs/usage.md` 和本文件 §4.1 的 `uses:` 示例。仓库转移或改名后，这些地方要一起改回来：

```bash
grep -rn "AiLunSin" --include="*.toml" --include="*.md" .
```

`action.yml` 里没有硬编码 owner，`uses:` 由使用者自己写。

### 1.2 不需要配的东西

以下是明确不用做的事，省得接手的人去翻历史：

- 不用注册 PyPI / TestPyPI 账号，不用配 pending publisher。
- 不用在 Settings → Environments 里建 `pypi` / `testpypi`，也不用配审批人。
- 仓库里不放任何 PyPI API token。

哪天要恢复 PyPI 分发，需要补的就是这三样，外加把 `release.yml` 里的 publish 作业加回来。

---

## 2. 发一个版本

### 2.1 版本号只有一处

唯一来源是 `sheetdiff/_version.py`。`pyproject.toml` 用 `dynamic = ["version"]` 从这里读，
不会出现「pyproject 写 0.4.0、`sheetdiff --version` 还是 0.3.0」的漂移。

版本号仍然重要：`@v0.4.0` 这种引用靠 tag 定位，而 `verify` 会强制 tag 与 `_version.py` 严格一致。

### 2.2 步骤

Windows 上可以用脚本一次做完「改版本、校验、提交、打 tag、推送」：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Version 0.5.0 -DryRun   # 先演练
powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Version 0.5.0
```

`-DryRun` 跑完全套校验后会把版本号还原，不提交不打 tag。脚本要求 `CHANGELOG.md` 已写好
`## 0.5.0` 小节，否则直接中止，它不替你编发布说明。

手工等价步骤：

```bash
# 1. 改版本（一处：单一来源）
#    sheetdiff/_version.py:  __version__ = "0.5.0"
#    CHANGELOG.md:           加一节 0.5.0（release.ps1 会检查它在不在）

# 2. 本地先跑一遍，别把红的东西推上去
python -m unittest discover -s tests -v
powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1 -Tag v0.5.0

# 3. 提交并打 tag（annotated tag，release notes 会用到它的注释）
git add -A
git commit -m "chore: release v0.5.0"
git tag -a v0.5.0 -m "v0.5.0"
git push origin main --follow-tags

# 4. 去 Actions 看 release 工作流：verify 通过后，Release 页会自动建好

# 5. 验收（不用等索引同步，装完就能跑）
pip install "git+https://github.com/AiLunSin/sheetdiff@v0.5.0"
sheetdiff --version                      # sheetdiff 0.5.0
```

### 2.3 tag 与版本不一致会直接失败

`verify` 的第一步就把 `_version.py` 的版本号和 tag 比对，不一致立刻退出：

```text
::error::tag 'v0.4.0' says '0.4.0' but sheetdiff/_version.py says '0.3.0'.
```

tag 允许带 `v` 前缀，也允许不带（`v0.4.0` 与 `0.4.0` 都折算成 `0.4.0`）。

### 2.4 版本号什么时候必须往上走

没有 PyPI 之后，同一个版本号「重发」在技术上允许（删 tag 重打即可），但不要这么做：
已经有人写过 `uses: AiLunSin/sheetdiff@v0.4.0` 的话，tag 一旦移动，他们下次跑 CI 就会静默
换掉行为。规则很简单：

| 情况 | 处理 |
| --- | --- |
| tag 打错了，还没人用（发布不到几分钟，Release 页可以删） | 删 tag 重打，同一个版本号 |
| 已经有人引用，或已经出现在别人的 PR 里 | 发新补丁版本，不动老 tag |
| 只是文档或 CI 改动，不影响行为 | 不用发版，推 main 即可 |

---

## 3. 出事怎么办

| 情况 | 处理 |
| --- | --- |
| verify 失败（版本、tag、测试、构建） | 什么都没发出去。删 tag 重打：`git tag -d v0.4.0 && git push origin :refs/tags/v0.4.0`，修好再重打 |
| Release 作业失败（权限或 API 报错） | 产物已在 verify 的 artifact 里。`Create release` 步骤只用 1 秒就以 exit 1 结束，通常是 gh 拿不到仓库上下文（该 job 只下载 artifact、没 checkout，目录里没有 `.git`），`release.yml` 里必须给 `GH_REPO`。修完删 tag 重打，也可以手动补：`GH_REPO=owner/repo gh release create v0.4.0 dist/* --generate-notes` |
| Release 页建出来了但内容不对 | `gh release edit v0.4.0` 改说明，或删了重建。tag 不受影响 |
| 包本身有 bug | 发新补丁版本。不要重打已发布的 tag（见 §2.4） |
| 引用方装了坏版本 | 让他们改 `@v0.4.1`。这里与 PyPI 的 yank 不同，旧 tag 不会自动失效，所以补丁版本要尽快发 |

放弃 PyPI 换来的最大好处就在这里：没有「已发布包撤不回来」这一类事故，出错只影响 GitHub
上的 Release 页和 tag，都能改。

---

## 4. Action 与 Marketplace

### 4.1 用法

仓库是 public 的前提下直接引用即可：

```yaml
- uses: AiLunSin/sheetdiff@v0.4.0   # 建议锁版本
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

action 内部是 `pip install "$GITHUB_ACTION_PATH"`，装的就是这个 tag 上的源码。所以 Action
与 sdist / wheel 永远是同一份代码，不存在「action 版本和发行包版本不一致」的问题。这也是
不需要 PyPI 的技术前提。

输入输出速查：

| 输入 | 默认 | 说明 |
| --- | --- | --- |
| `base` / `target` | 必填 | 相对 workspace；不存在时第一步就报错并打印路径 |
| `key` | 空 | `道具表:ID`，多行写多条 |
| `ignore-column` / `ignore-sheet` | 空 | 多行写多条 |
| `tolerance` / `min-similarity` / `header-row` / `max-rows` | 空 | 留空即用工具默认值 |
| `case-sensitive` / `strict-types` / `include-formulas` | `false` / `false` / `true` | 布尔字符串 |
| `fail-on` | `structural` | `any` / `structural` / `none` |
| `html` / `json` / `xlsx` | 见 action.yml | 空字符串即不渲染该格式 |
| `python-version` | `3.12` | 跑工具的 Python |

| 输出 | 说明 |
| --- | --- |
| `changed` | 两份文件是否有差异。`fail-on: none` 时也会给出（内部先按 `any` 跑，再按策略决定是否失败） |
| `structural` | 是否发生增删列、增删行、改名、类型漂移、主键重复 |
| `html` / `json` / `xlsx` | 实际渲染出来的报告路径 |

`json` 留空时，内部仍会写一份 JSON 到 `$RUNNER_TEMP`，只用于判定 `structural`，不当产物输出。

### 4.2 Marketplace 上架

已于 2026-11-28 上架：<https://github.com/marketplace/actions/sheetdiff>。这一步只能人工点，
勾选框在 Release 的网页表单里，REST API 和 gh 都没有对应字段。

当时核过的前置条件，以后复查照这张表走：

| 条件 | 结果 |
| --- | --- |
| public 仓库、根目录单一 `action.yml` | ✓ |
| `name: sheetdiff` 在 Marketplace 搜索 0 结果（不与已有 action、用户、分类重名） | ✓ |
| `description` 63 字符（上限 125），`branding` 是 Feather 的 `grid` / `blue` | ✓ |
| 有 tag 与 Release（`v0.4.0`，附 sdist 与 wheel） | ✓ |
| 账号 2FA、首次发布接受 Marketplace Developer Agreement | 已满足，否则复选框是灰的 |

实际操作：

1. 打开 <https://github.com/AiLunSin/sheetdiff/releases>，编辑 `v0.4.0`。这个 Release 是
   `release.yml` 用 `gh release create` 建的，编辑页里同样有 “Release Action” 区块，不需要
   删掉重建。
2. 勾 “Publish this Action to the GitHub Marketplace”，选 Primary 与 category，点
   Update release。tag 和已上传的产物都不动，`published_at` 也不会变。
3. 验收：Marketplace 页面能打开，Release 页出现 Marketplace 标识。

两个容易忘的点：

- 每个要出现在 Marketplace 的版本，都得在这个 Release 上再勾一次。不勾的新 Release 只是
  普通 Release，Marketplace 页面继续停在旧版本。
- 想摘下来：同一个编辑页取消复选框，再点 Update release，不需要删仓库或删 tag。

上架看的是 Release，不是 PyPI 包，所以放弃 PyPI 不影响上架。

### 4.3 tag 策略

- `v0.4.0`：不可变，正是 Marketplace 引用的版本。
- `v1`：浮动大版本 tag，每次 1.x 发布后移动过去，给不想跟小版本的人用：

```bash
git tag -f v1 v0.4.0 && git push origin -f v1
```

移动浮动 tag 只影响 `@v1` 的使用者，不影响已锁 `@v0.4.0` 的人。

注意 workflow 是从 tag 指向的那个提交里读的，不是从 `main` 读的。如果那个提交的
`on.push.tags` 还是旧的 `v*`，推 `v1` 会触发一次 release，并停在 verify 的「tag 与
`_version.py` 一致」检查（`tag 'v1'` 对 `0.4.0`）。这时不会建 Release 页，这是护栏而不是
故障，浮动 tag 本来就不该产出 Release。0.4.0 之后的提交已把触发器收窄成
`v[0-9]+.[0-9]+.[0-9]+`，从这些提交建或移动浮动 tag 不会再跑流水线。

破坏性改动（CLI 参数改名、`--fail-on` 语义变化）必须换大版本 tag，不能让 `@v1` 悄悄变行为。

---

## 5. 本地复现 CI

`scripts\preflight.ps1` 把下面这些命令串成一条，产物写在 `.tmp\` 下，不碰 `dist\`：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1          # 只校验
powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1 -Tag v0.4.0   # 连 tag 一起比对
```

手工步骤：

```bash
python -m venv .tmp/rel && .tmp/rel/Scripts/activate    # Windows；Linux/macOS 用 bin/activate
python -m pip install --upgrade build twine
python -m pip install -e .

python -m unittest discover -s tests -v
python -m build
python -m twine check --strict dist/*

# 用干净环境装产物，确认 entry point 和退出码
python -m venv .tmp/rel/smoke
.tmp/rel/smoke/Scripts/python -m pip install dist/*.whl
.tmp/rel/smoke/Scripts/sheetdiff --version
.tmp/rel/smoke/Scripts/sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx --key "道具配置:ID"; echo "exit=$?"   # 期望 1
```

已实测（2026-11-28，0.3.0）：`python -m build` 产出 `sheetdiff-0.3.0.tar.gz` 与
`sheetdiff-0.3.0-py3-none-any.whl`，`twine check --strict` 两个包都 PASSED，干净环境安装后
`sheetdiff --version` 输出 `sheetdiff 0.3.0`，差异场景退出码 1、相同文件 0。

`twine check` 留在这里的意义变了：不再是为上传 PyPI 做准备，而是校验 METADATA 本身是否
合法（README 渲染、license 字段、`requires-python` 拼写错误都靠它抓）。

---

## 6. 为什么不分发到 PyPI

这是明确的取舍，不是没来得及做。

根据：这个项目的分发单元是 GitHub Action 和可 git 安装的库，不是一个要 `pip install` 的包。
`action.yml` 本来就从 `$GITHUB_ACTION_PATH` 装自己检出的源码，PyPI 在链路上是多余的。

代价：装包要写完整 URL，不能 `pip install sheetdiff`；没有 PyPI 的周下载量与首页搜索这类
曝光，发现路径只剩 GitHub；装包要能访问 GitHub，内网 CI 可能得 vendor 或镜像 `dist/*.whl`；
`sheetdiff` 这个名字在 PyPI 上仍然空着。

换来的是：没有 token、OIDC、pending publisher 与 environment 审批，发布链路少了一整段只在
首次发布才暴露问题的配置；发错了能改，tag 与 Release 都可删可重建，而 PyPI 上同名版本号
永久占用；`uses: ...@v0.4.0` 与 `git+...@v0.4.0` 指向同一份代码，依赖方少一层间接。

恢复条件：如果出现「必须 `pip install sheetdiff` 才能被使用」的真实需求（比如下游工具链
只接受包名），按 §1.2 列的三件事补回来即可，代码侧唯一要改的是 `release.yml`。

### 6.1 打包相关的取舍（仍然适用）

- `license` 用 SPDX 表达式（`license = "Apache-2.0"` 加 `license-files = ["LICENSE"]`）。
  PEP 639 下不能同时保留 `License :: OSI Approved :: ...` classifier，setuptools 会直接报错，
  所以 classifiers 里没有 License 那一行。
- `requires = ["setuptools>=77"]`：PEP 639 支持从这个版本开始。构建隔离会自动装，不影响
  使用者；`requires-python` 是 3.11（3.9 与 3.10 均已结束支持）。
- 不引入运行时依赖以外的包：`openpyxl` 是唯一硬依赖，`dev` / `release` 是可选 extras。
- sdist 里带 `tests/`：发行包里能跑回归，代价是几十 KB。

---

## 7. 还需要人工做的事

- [x] 替换 `OWNER` 占位（见 §1.1），已统一为 `AiLunSin`。
- [x] 决定分发方式。2026-11-28 定：不走 PyPI，见 §6。
- [x] 首次正式发布后把 tag `v1` 指过去（§4.3），已指向 `v0.4.0`。
- [x] 上架 Marketplace，2026-11-28 完成，见 §4.2。
- [x] 清掉遗留的 `pypi` / `testpypi` environment（含 `pypi` 上的 required reviewers 规则），
      以及 0.3.0 那次失败的 pypi 部署记录。现在仓库里 environments、deployments、secrets、
      variables 都是空的。
- [ ] 如果哪天出现「必须走包索引」的需求，按 §1.2 补 PyPI 配置并恢复 `release.yml` 的 publish 作业。
