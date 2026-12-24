# =============================================================================
#  数据备份脚本（P0-6）
#  备份对象：SQLite 业务库（auth.db / access_log.db）、用户上传、模型缓存
#  策略：每日执行，保留 30 天；使用 sqlite3 Online Backup API 保证一致性
#  用法：powershell -ExecutionPolicy Bypass -File deploy\backup.ps1
# =============================================================================
param(
    [string]$ProjectRoot = "d:\trea_hh\population_economy_platform",
    [string]$BackupRoot  = "d:\backup\popeco",
    [int]$RetentionDays  = 30
)

$ErrorActionPreference = "Stop"
$dataDir = Join-Path $ProjectRoot "backend\data"
$stamp   = Get-Date -Format "yyyyMMdd_HHmmss"
$dest    = Join-Path $BackupRoot $stamp

New-Item -ItemType Directory -Force -Path $dest | Out-Null
Write-Host "[backup] target: $dest"

# --- SQLite 一致性备份 -------------------------------------------------------
$dbs = @("auth.db", "access_log.db")
foreach ($db in $dbs) {
    $src = Join-Path $dataDir $db
    if (-not (Test-Path $src)) { Write-Host "[backup] skip missing $db"; continue }
    $out = Join-Path $dest $db
    python -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" "$src" "$out"
    if ($LASTEXITCODE -ne 0) { throw "backup failed: $db" }
    # 完整性校验
    python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); r=c.execute('PRAGMA integrity_check').fetchone()[0]; c.close(); sys.exit(0 if r=='ok' else 1)" "$out"
    if ($LASTEXITCODE -ne 0) { throw "integrity check failed: $db" }
    Write-Host "[backup] ok $db"
}

# --- 用户上传（社区图片）-----------------------------------------------------
$uploads = Join-Path $ProjectRoot "backend\uploads"
if (Test-Path $uploads) {
    Copy-Item $uploads (Join-Path $dest "uploads") -Recurse -Force
    Write-Host "[backup] ok uploads"
}

# --- 模型缓存（可重建，但备份可缩短恢复时间）--------------------------------
$models = Join-Path $ProjectRoot "backend\model_cache"
if (Test-Path $models) {
    Copy-Item $models (Join-Path $dest "model_cache") -Recurse -Force
    Write-Host "[backup] ok model_cache"
}

# --- 保留策略 ---------------------------------------------------------------
Get-ChildItem $BackupRoot -Directory |
    Where-Object { $_.CreationTime -lt (Get-Date).AddDays(-$RetentionDays) } |
    ForEach-Object {
        Remove-Item $_.FullName -Recurse -Force
        Write-Host "[backup] pruned $($_.Name)"
    }

Write-Host "[backup] done"
