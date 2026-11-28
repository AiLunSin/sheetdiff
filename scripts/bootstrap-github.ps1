<#
.SYNOPSIS
    一次性把 GitHub 侧配好：建仓库、配 origin、推 main、建 pypi/testpypi 两个 Environment。

.DESCRIPTION
    需要先装好并登录 gh（winget install GitHub.cli; gh auth login），且网络能到 github.com。
    脚本做的事：
      1. 仓库不存在则建 public 仓库（同名 sheetdiff，OIDC 的 repo 字段靠它）
      2. origin 指向 https://github.com/<Owner>/<Repo>.git 并推 main
      3. 建 environment：pypi、testpypi
      4. 给 pypi 加 Required reviewers（就是你自己），tag 发布会停在审批
      5. 打印仍然只能在网页上做的两步（PyPI / TestPyPI pending publisher）

    -TestPyPI 会在推完后手动触发一次 release 工作流，只发 TestPyPI。

.EXAMPLE
    gh auth login
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap-github.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap-github.ps1 -TestPyPI
#>
[CmdletBinding()]
param(
    [string]$Owner = "AiLunSin",
    [string]$Repo = "sheetdiff",
    [switch]$TestPyPI
)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$slug = "$Owner/$Repo"
Push-Location $Root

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
    Step "检查 gh CLI"
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
        # winget 装完 PATH 只对新登录的会话生效，这里兜一下默认安装位置
        $fallback = Join-Path $env:ProgramFiles "GitHub CLI\gh.exe"
        if (Test-Path $fallback) {
            $env:Path = (Split-Path $fallback) + ";" + $env:Path
            Write-Host "在默认安装位置找到 gh：$fallback"
        }
    }
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
        Write-Host "本机没有 gh。装一个：winget install --id GitHub.cli" -ForegroundColor Yellow
        Write-Host "然后 gh auth login，再重跑本脚本。" -ForegroundColor Yellow
        Write-Host ""
        Write-Host "不想装 gh 的话，手工做这四步：" -ForegroundColor Yellow
        Write-Host "  1. 网页建 public 仓库 $slug（不要勾 README/LICENSE/gitignore）"
        Write-Host "  2. cd $Root; git push -u origin main"
        Write-Host "  3. Settings -> Environments 建 pypi、testpypi，pypi 勾 Required reviewers"
        Write-Host "  4. PyPI/TestPyPI 各加 pending publisher（见 docs/releasing.md §1.1-1.2）"
        Pop-Location
        exit 1
    }

    gh auth status | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail "gh 未登录：先跑 gh auth login（需要 repo + workflow 权限）" }

    Step "检查仓库 $slug"
    gh repo view $slug --json name 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "仓库不存在，创建 public 仓库 ..."
        gh repo create $slug --public --description "Key-aligned spreadsheet diff: reordered rows and renamed columns are not changes."
        if ($LASTEXITCODE -ne 0) { Fail "gh repo create 失败（名字被占？换 -Owner/-Repo）" }
    }
    else {
        Write-Host "仓库已存在，跳过创建"
    }

    Step "配置 origin"
    $remotes = @(git remote)
    $originUrl = "https://github.com/$slug.git"
    if ($remotes -contains "origin") {
        git remote set-url origin $originUrl
    }
    else {
        git remote add origin $originUrl
    }
    if ($LASTEXITCODE -ne 0) { Fail "配置 origin 失败" }
    Write-Host "origin = $originUrl"

    Step "推送 main"
    git push -u origin main
    if ($LASTEXITCODE -ne 0) {
        Fail "push 被拒。若远端已有 README 等提交，先 git pull --rebase origin main 再重跑。"
    }

    Step "创建 Environment：pypi / testpypi"
    foreach ($envName in @("pypi", "testpypi")) {
        gh api --method PUT "repos/$slug/environments/$envName" | Out-Null
        if ($LASTEXITCODE -ne 0) { Fail "创建 environment '$envName' 失败（需要仓库 admin 权限）" }
        Write-Host "  $envName 就绪"
    }

    Step "给 pypi 加 Required reviewer（你自己）"
    $userId = (gh api user --jq .id).Trim()
    if (-not $userId) { Fail "取不到 gh 用户 id" }
    $bodyFile = Join-Path $Root ".tmp\env-pypi.json"
    New-Item -ItemType Directory -Force (Split-Path $bodyFile) | Out-Null
    $json = '{"reviewers":[{"type":"User","id":' + $userId + '}]}'
    [System.IO.File]::WriteAllText($bodyFile, $json, (New-Object System.Text.UTF8Encoding($false)))

    gh api --method PUT "repos/$slug/environments/pypi" --input $bodyFile | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail "设置审批人失败" }
    Write-Host "  pypi 发布会等你的审批" -ForegroundColor Green

    if ($TestPyPI) {
        Step "触发 TestPyPI 演练（workflow_dispatch）"
        gh workflow run release.yml -f target=testpypi
        if ($LASTEXITCODE -ne 0) { Fail "触发工作流失败（release.yml 必须在默认分支上）" }
        Start-Sleep -Seconds 5
        $runId = (gh run list --workflow=release.yml --limit 1 --json databaseId --jq ".[0].databaseId").Trim()
        if ($runId) {
            Write-Host "run id: $runId（Ctrl+C 可停止跟踪）"
            gh run watch $runId
        }
        else {
            Write-Host "拿不到 run id，去 Actions 页面看：https://github.com/$slug/actions/workflows/release.yml"
        }
    }

    Write-Host ""
    Write-Host "GitHub 侧完成。还剩两步只能在网页上做：" -ForegroundColor Yellow
    Write-Host "  1. https://pypi.org/manage/account/publishing/ 加 pending publisher："
    Write-Host "     Project=sheetdiff  Owner=$Owner  Repository=$Repo  Workflow=release.yml  Environment=pypi"
    Write-Host "     Workflow 只写文件名，别写 .github/workflows/ 前缀。"
    Write-Host "  2. https://test.pypi.org/manage/account/publishing/ 同样一条，Environment=testpypi。"
    Write-Host ""
    Pop-Location
    exit 0
}
catch {
    Fail $_.Exception.Message
}
