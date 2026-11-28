<#
.SYNOPSIS
    一次性把 GitHub 侧配好：建仓库、配 origin、推 main。

.DESCRIPTION
    需要先装好并登录 gh（winget install GitHub.cli; gh auth login），且网络能到 github.com。
    脚本做的事：
      1. 仓库不存在则建 public 仓库（同名 sheetdiff）
      2. origin 指向 https://github.com/<Owner>/<Repo>.git 并推 main
      3. 打印发布方式（推 tag -> release 工作流 -> GitHub Release）

    本项目不分发到 PyPI，所以不需要 environment、审批人、pending publisher——
    这几步以前存在，现在都删了，见 docs/releasing.md §1.2。

.EXAMPLE
    gh auth login
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap-github.ps1
#>
[CmdletBinding()]
param(
    [string]$Owner = "AiLunSin",
    [string]$Repo = "sheetdiff"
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
        Write-Host "不想装 gh 的话，手工做这两步：" -ForegroundColor Yellow
        Write-Host "  1. 网页建 public 仓库 $slug（不要勾 README/LICENSE/gitignore）"
        Write-Host "  2. cd $Root; git remote add origin https://github.com/$slug.git; git push -u origin main"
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

    Write-Host ""
    Write-Host "GitHub 侧完成，不需要再做任何 PyPI 配置。" -ForegroundColor Green
    Write-Host "发版方式："
    Write-Host "  git tag -a v0.3.0 -m `"v0.3.0`" && git push origin v0.3.0"
    Write-Host "  然后去 https://github.com/$slug/actions 看 release 工作流。"
    Write-Host ""
    Write-Host "配置清单见 docs/releasing.md；第一次发版前建议先跑："
    Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1 -Tag v0.3.0"
    Write-Host ""
    Pop-Location
    exit 0
}
catch {
    Fail $_.Exception.Message
}
