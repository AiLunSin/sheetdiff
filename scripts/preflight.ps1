<#
.SYNOPSIS
    本地复现 release.yml 的 verify 作业，发布前先在自己的机器上把关。

.DESCRIPTION
    依次做：版本号一致性（可选比对 tag）→ 单测 → 构建 sdist/wheel → twine check
    → 干净 venv 装 wheel 冒烟（--version、真实差异退出 1、相同文件退出 0）
    → 扫描残留的 OWNER 占位。

    所有中间产物都写在 .tmp\ 下，不碰 dist\ 和 out\。
    需要联网：首次会建 .tmp\preflight-tools 并装 build/twine，
    冒烟 venv 装 openpyxl；之后复用。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1 -Tag v0.3.0
#>
[CmdletBinding()]
param(
    # 可选：传入 tag（v0.3.0 或 0.3.0），校验 sheetdiff/_version.py 是否与之严格一致
    [string]$Tag = ""
)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root

$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

function Fail([string]$Message) {
    Write-Host ""
    Write-Host "FAIL: $Message" -ForegroundColor Red
    Pop-Location
    exit 1
}

function Step([string]$Name) {
    Write-Host ""
    Write-Host "==> $Name" -ForegroundColor Cyan
}

try {
    # ---------------------------------------------------------------- 1. 版本号
    Step "读取版本号"
    $versionPath = Join-Path $Root "sheetdiff\_version.py"
    if (-not (Test-Path $versionPath)) { Fail "找不到 sheetdiff\_version.py" }

    $versionText = Get-Content -Raw -Encoding UTF8 $versionPath
    if ($versionText -notmatch '(?m)^__version__\s*=\s*"([^"]+)"') {
        Fail "sheetdiff\_version.py 里没有 __version__ 赋值"
    }
    $version = $Matches[1]
    Write-Host "package version: $version"

    if ($Tag -ne "") {
        $expected = $Tag.TrimStart("v")
        if ($version -ne $expected) {
            Fail "tag '$Tag' 期望 '$expected'，但 sheetdiff\_version.py 是 '$version'。先改版本号再打 tag（这是故意的安全阀）。"
        }
        Write-Host "tag '$Tag' 与包版本一致" -ForegroundColor Green
    }

    # ---------------------------------------------------------------- 2. 单测
    Step "单元测试"
    & python -m unittest discover -s tests
    if ($LASTEXITCODE -ne 0) { Fail "单元测试未通过（exit $LASTEXITCODE）" }

    # ---------------------------------------------------------------- 3. 构建
    Step "准备构建工具"
    & python -c "import build, twine" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "安装 build / twine 到当前解释器（与 CI 一致）..."
        & python -m pip install --quiet --disable-pip-version-check --no-input --timeout 30 build twine
        if ($LASTEXITCODE -ne 0) { Fail "安装 build/twine 失败（检查网络或 pip 源）" }
    }

    Step "构建 sdist + wheel"
    $distDir = Join-Path $Root ".tmp\dist-preflight"
    if (Test-Path $distDir) { Remove-Item -Recurse -Force $distDir }
    New-Item -ItemType Directory -Force $distDir | Out-Null
    & python -m build --outdir $distDir
    if ($LASTEXITCODE -ne 0) { Fail "python -m build 失败" }

    $artifacts = Get-ChildItem $distDir -File | ForEach-Object { $_.FullName }
    if (-not $artifacts) { Fail "构建后 dist 里没有产物" }
    Write-Host ($artifacts | ForEach-Object { "  " + (Split-Path -Leaf $_) })

    Step "twine check --strict"
    & python -m twine check --strict $artifacts
    if ($LASTEXITCODE -ne 0) { Fail "twine check 未通过" }

    # ---------------------------------------------------------------- 4. 冒烟
    Step "准备冒烟依赖（离线 wheelhouse）"
    # 冒烟 venv 里的 pip 一律离线装：只验产物本身，不重新解析网络索引，
    # 既快又不会被本机 pip 取 index 时的卡顿拖住。
    $wheelhouse = Join-Path $Root ".tmp\wheelhouse"
    if (Test-Path $wheelhouse) { Remove-Item -Recurse -Force $wheelhouse }
    New-Item -ItemType Directory -Force $wheelhouse | Out-Null
    & python -m pip download --quiet --disable-pip-version-check --no-input --only-binary :all: --dest $wheelhouse openpyxl
    if ($LASTEXITCODE -ne 0) { Fail "下载 openpyxl wheel 失败（需要一次联网）" }
    Write-Host "wheelhouse: $(Get-ChildItem $wheelhouse -File | ForEach-Object { $_.Name })"

    Step "干净 venv 装 wheel 冒烟"
    $smokeDir = Join-Path $Root ".tmp\preflight-smoke"
    if (Test-Path $smokeDir) { Remove-Item -Recurse -Force $smokeDir }
    & python -m venv $smokeDir
    if ($LASTEXITCODE -ne 0) { Fail "创建冒烟 venv 失败" }

    $smokePy = Join-Path $smokeDir "Scripts\python.exe"
    $wheel = Get-ChildItem $distDir -Filter *.whl | Select-Object -First 1
    if (-not $wheel) { Fail "没有 wheel 可装" }

    & $smokePy -m pip install --quiet --disable-pip-version-check --no-input --no-index --find-links $wheelhouse $wheel.FullName
    if ($LASTEXITCODE -ne 0) { Fail "wheel 安装失败" }

    $installed = (& $smokePy -c "import importlib.metadata as m; print(m.version('sheetdiff'))").Trim()
    if ($installed -ne $version) {
        Fail "装出来的元数据是 '$installed'，源码是 '$version'"
    }
    Write-Host "importlib.metadata: $installed" -ForegroundColor Green

    $cli = Join-Path $smokeDir "Scripts\sheetdiff.exe"
    & $cli --version
    if ($LASTEXITCODE -ne 0) { Fail "sheetdiff --version 退出码 $LASTEXITCODE" }

    & $cli examples\items_v1.xlsx examples\items_v2.xlsx --key "道具配置:ID" --fail-on any --quiet
    $code = $LASTEXITCODE
    if ($code -ne 1) { Fail "期望真实差异退出码 1，实际 $code" }

    & $cli examples\items_v2.xlsx examples\items_v2.xlsx --key "道具配置:ID" --fail-on any --quiet
    if ($LASTEXITCODE -ne 0) { Fail "期望相同文件退出码 0，实际 $LASTEXITCODE" }
    Write-Host "退出码 1 / 0 均符合预期" -ForegroundColor Green

    # ---------------------------------------------------------------- 5. 占位残留
    Step "扫描 OWNER 占位"
    $scanFiles = @(
        (Join-Path $Root "pyproject.toml"),
        (Join-Path $Root "README.md"),
        (Join-Path $Root "README.en.md")
    ) + (Get-ChildItem (Join-Path $Root "docs") -Filter *.md | ForEach-Object { $_.FullName })

    $hits = Select-String -Path $scanFiles -Pattern 'github\.com/OWNER|OWNER/sheetdiff|<owner>/sheetdiff'
    if ($hits) {
        $hits | ForEach-Object { Write-Host ("  " + $_.Path + ":" + $_.LineNumber) -ForegroundColor Yellow }
        Fail "还有 OWNER / <owner> 占位没替换（见 docs/releasing.md §1.4）"
    }
    Write-Host "无残留" -ForegroundColor Green

    Write-Host ""
    Write-Host "PREFLIGHT OK — 版本 $version 可以打 tag 了" -ForegroundColor Green
    Pop-Location
    exit 0
}
catch {
    Fail $_.Exception.Message
}
