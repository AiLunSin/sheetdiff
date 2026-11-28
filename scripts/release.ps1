<#
.SYNOPSIS
    发一个正式版本：改版本号 → 本地全套校验 → 提交 → annotated tag → 推送。

.DESCRIPTION
    版本号唯一来源是 sheetdiff\_version.py，脚本只改这一处；
    CHANGELOG.md 需要你先手工写好对应小节（脚本会检查，缺了就中止，不替你编内容）。

    前置：工作区干净（CHANGELOG.md 的改动除外）、当前在 main、远端有推送权限。
    校验直接复用 scripts\preflight.ps1（含 tag 与版本号一致性检查）。

.EXAMPLE
    # 先演练：改版本、跑全套校验，然后还原，不提交不打 tag
    powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Version 0.3.0 -DryRun

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Version 0.3.0

.EXAMPLE
    # 只提交和打 tag，自己择时 push
    powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Version 0.3.0 -SkipPush
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Version,

    # 演练：跑完校验后把 sheetdiff\_version.py 还原，不提交、不打 tag
    [switch]$DryRun,

    # 只提交 + 打 tag，不推送
    [switch]$SkipPush
)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$Version = $Version.Trim().TrimStart("v")
$tag = "v$Version"
$versionPath = Join-Path $Root "sheetdiff\_version.py"
$changelogPath = Join-Path $Root "CHANGELOG.md"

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

if ($Version -notmatch '^\d+\.\d+\.\d+([-.][0-9A-Za-z.]+)?$') {
    Fail "版本号 '$Version' 不像 PEP 440 版本（示例：0.3.0 / 0.3.0rc1）"
}

try {
    # ------------------------------------------------------------------ 前置检查
    Step "前置检查"
    $branch = (git rev-parse --abbrev-ref HEAD).Trim()
    if ($branch -ne "main") { Fail "当前分支是 '$branch'，请在 main 上发版" }

    $dirty = @(git status --porcelain)
    $blocking = @($dirty | Where-Object { $_ -notmatch '^\s*M\s+CHANGELOG\.md$' })
    if ($blocking.Count -gt 0) {
        $blocking | ForEach-Object { Write-Host "  $_" }
        Fail "工作区有未提交改动（只允许 CHANGELOG.md）。先提交或 stash 再发版。"
    }

    if (-not (Test-Path $versionPath)) { Fail "找不到 sheetdiff\_version.py" }

    $originalText = Get-Content -Raw -Encoding UTF8 $versionPath
    if ($originalText -notmatch '(?m)^__version__\s*=\s*"([^"]+)"') {
        Fail "sheetdiff\_version.py 里没有 __version__ 赋值"
    }
    $current = $Matches[1]
    if ($current -eq $Version) { Fail "版本号已经是 $Version，先决定这次要发什么号" }
    Write-Host "版本：$current -> $Version"

    git rev-parse --verify --quiet "refs/tags/$tag" | Out-Null
    if ($LASTEXITCODE -eq 0) { Fail "本地已存在 tag $tag，不能重复发版" }

    Step "检查 CHANGELOG.md"
    $heading = '##\s+' + [regex]::Escape($Version) + '(\s|$|[—–-])'
    $hit = Select-String -Path $changelogPath -Pattern $heading
    if (-not $hit) {
        Fail "CHANGELOG.md 里没有 '## $Version' 小节。先补一节（含日期和变更点）再跑本脚本。"
    }
    Write-Host "找到 CHANGELOG 小节（第 $($hit[0].LineNumber) 行）" -ForegroundColor Green

    # ------------------------------------------------------------------ 改版本号
    Step "写入版本号"
    $newText = [regex]::Replace($originalText, '(?m)^__version__\s*=\s*"[^"]+"', '__version__ = "' + $Version + '"')
    [System.IO.File]::WriteAllText($versionPath, $newText, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "sheetdiff\_version.py -> $Version"

    # ------------------------------------------------------------------ 校验
    Step "运行 preflight（单测 + 构建 + 冒烟 + tag 一致性）"
    & (Join-Path $PSScriptRoot "preflight.ps1") -Tag $tag
    if ($LASTEXITCODE -ne 0) {
        [System.IO.File]::WriteAllText($versionPath, $originalText, (New-Object System.Text.UTF8Encoding($false)))
        Fail "preflight 未通过，已还原版本号；没有提交、没有打 tag。"
    }

    if ($DryRun) {
        [System.IO.File]::WriteAllText($versionPath, $originalText, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host ""
        Write-Host "DryRun 结束：已还原 sheetdiff\_version.py（仍为 $current），未提交、未打 tag。" -ForegroundColor Green
        Pop-Location
        exit 0
    }

    # ------------------------------------------------------------------ 提交与 tag
    Step "提交并打 annotated tag"
    git add $changelogPath $versionPath
    if ($LASTEXITCODE -ne 0) { Fail "git add 失败" }
    git commit -m "chore: release $tag"
    if ($LASTEXITCODE -ne 0) { Fail "git commit 失败" }
    git tag -a $tag -m $tag
    if ($LASTEXITCODE -ne 0) { Fail "git tag 失败（可能已存在同名 tag）" }

    $summary = (git log --oneline -1).Trim()
    Write-Host "commit: $summary"
    Write-Host "tag: $tag"

    # ------------------------------------------------------------------ 推送
    if ($SkipPush) {
        Write-Host ""
        Write-Host "已按 -SkipPush 停下。确认无误后手工执行：" -ForegroundColor Yellow
        Write-Host "  git push origin main"
        Write-Host "  git push origin $tag"
        Pop-Location
        exit 0
    }

    Step "推送 main 与 tag"
    git push origin main
    if ($LASTEXITCODE -ne 0) { Fail "push main 失败；提交和 tag 都还在本地，修好后重跑 git push" }
    git push origin $tag
    if ($LASTEXITCODE -ne 0) { Fail "push tag 失败；重跑 git push origin $tag 即可" }

    $remote = (git remote get-url origin).Trim()
    if ($remote -match 'github\.com[:/]+([^/]+)/([^/.]+)') {
        $slug = $Matches[1] + "/" + $Matches[2]
        Write-Host ""
        Write-Host "已推送。接下来的自动流程：" -ForegroundColor Green
        Write-Host "  1. Actions -> release：verify（版本/tag/测试/构建/冒烟）"
        Write-Host "     https://github.com/$slug/actions/workflows/release.yml"
        Write-Host "  2. 通过后自动建 GitHub Release，附 sdist + wheel（不发 PyPI）"
        Write-Host "  3. 验收：pip install `"git+https://github.com/$slug@$tag`" 然后 sheetdiff --version"
    }
    else {
        Write-Host "已推送，去 Actions 看 release 工作流。" -ForegroundColor Green
    }

    Pop-Location
    exit 0
}
catch {
    Fail $_.Exception.Message
}
