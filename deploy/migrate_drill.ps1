# ---------------------------------------------------------------------------
# Alembic 迁移演练脚本
#
# 作用：在一个**临时 SQLite 库**上完整走一遍 "upgrade head -> 结构校验 ->
#       downgrade base -> 清空校验"，确认迁移脚本双向可用，且不会污染
#       生产库 backend/data/auth.db。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File deploy\migrate_drill.ps1
#   powershell -ExecutionPolicy Bypass -File deploy\migrate_drill.ps1 -KeepArtifacts
#
# 退出码：0 = 演练通过；1 = 任一步骤失败（输出已定位到具体阶段）。
#
# 上线前要求：每次改动 models/ 或 migrations/ 后必须本地跑通本脚本。
# ---------------------------------------------------------------------------
[CmdletBinding()]
param(
    [string]$WorkDir = (Join-Path $env:TEMP 'popeco_migrate_drill'),
    [switch]$KeepArtifacts
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $repoRoot 'backend'
$dbFile = Join-Path $WorkDir 'drill.db'

# 期望存在的关键业务表（防止"迁移跑通但表缺失"的假阳性）
$requiredTables = @(
    'users', 'posts', 'comments', 'reports', 'jury_applications',
    'download_log', 'audit_logs', 'token_blacklist', 'system_configs'
)

function Fail([string]$message) {
    Write-Host "[FAIL] $message" -ForegroundColor Red
    exit 1
}

Write-Host '== Alembic 迁移演练开始 ==' -ForegroundColor Cyan
Write-Host "临时库: $dbFile"

# --- 前置检查 -------------------------------------------------------------
Push-Location $backendDir
python -m alembic --version | Out-Null
if ($LASTEXITCODE -ne 0) { Fail '当前环境不可用 alembic，请先 pip install -r requirements.lock' }
Pop-Location

if (-not (Test-Path $backendDir)) { Fail "未找到后端目录：$backendDir" }

New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null
if (Test-Path $dbFile) { Remove-Item $dbFile -Force }

$dbUrl = 'sqlite:///' + ($dbFile -replace '\\', '/')
$previousUrl = $env:ALEMBIC_DB_URL
$env:ALEMBIC_DB_URL = $dbUrl

# 结构校验器（独立 Python 文件，避免 PowerShell 传参吞引号）
$checkScript = Join-Path $backendDir 'scripts\migrate_check.py'

try {
    # --- 1) 升级到最新 ----------------------------------------------------
    Write-Host '[..] alembic upgrade head'
    Push-Location $backendDir
    python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { Fail 'upgrade head 失败（检查 migrations/versions 是否有冲突）' }
    Pop-Location

    Write-Host '[..] 校验升级后的表结构'
    $requiredArg = $requiredTables -join ','
    $upgraded = python $checkScript $dbFile 'upgraded' $requiredArg
    if ($LASTEXITCODE -ne 0) { Fail 'upgrade 后结构校验未通过' }
    $upgraded | ForEach-Object { Write-Host "     $_" }

    # --- 2) 回滚到基线 ----------------------------------------------------
    Write-Host '[..] alembic downgrade base'
    Push-Location $backendDir
    python -m alembic downgrade base
    if ($LASTEXITCODE -ne 0) { Fail 'downgrade base 失败（迁移脚本 downgrade 实现不完整）' }
    Pop-Location

    Write-Host '[..] 校验回滚后的库已清空'
    $downgraded = python $checkScript $dbFile 'downgraded' 'none'
    if ($LASTEXITCODE -ne 0) { Fail 'downgrade 后结构校验未通过' }
    $downgraded | ForEach-Object { Write-Host "     $_" }

    Write-Host '== 迁移演练通过 ==' -ForegroundColor Green
    $exitCode = 0
}
catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    $exitCode = 1
}
finally {
    if ($null -eq $previousUrl) {
        Remove-Item Env:\ALEMBIC_DB_URL -ErrorAction SilentlyContinue
    } else {
        $env:ALEMBIC_DB_URL = $previousUrl
    }
    if (-not $KeepArtifacts) {
        Remove-Item $dbFile -Force -ErrorAction SilentlyContinue
    } else {
        Write-Host "[..] 已保留演练库：$dbFile"
    }
}

exit $exitCode
