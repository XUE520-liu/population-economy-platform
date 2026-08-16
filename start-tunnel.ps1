# -*- coding: utf-8 -*-
<#
.SYNOPSIS
    一键启动人口经济平台后端 + cloudflared 公网隧道
.DESCRIPTION
    1. 启动 FastAPI 后端 (uvicorn, 0.0.0.0:8000)
    2. 等待后端就绪
    3. 启动 cloudflared quick tunnel，暴露到 *.trycloudflare.com
    4. 自动解析并显示公网 URL
    5. 交互菜单：打开浏览器 / 查看日志 / 重启隧道 / 退出
    6. 退出时优雅关闭两个进程
.NOTES
    双击 start-tunnel.bat 即可运行，或在 PowerShell 中直接执行本脚本。
#>

# ===================================================================== #
# 配置区（按需修改）
# ===================================================================== #
$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir  = Join-Path $ScriptDir "backend"
$PythonExe   = "python"                                  # 系统已装 Python 3.12
$Cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
$BackendPort = 8000
$LogDir      = Join-Path $BackendDir "logs"

# ===================================================================== #
# 工具函数
# ===================================================================== #
function Write-Title($text) {
    $line = "=" * 70
    Write-Host ""
    Write-Host $line -ForegroundColor Cyan
    Write-Host $text -ForegroundColor White
    Write-Host $line -ForegroundColor Cyan
}
function Write-Ok($text)   { Write-Host "[OK]   $text" -ForegroundColor Green }
function Write-Info($text) { Write-Host "[INFO] $text" -ForegroundColor Cyan }
function Write-Warn($text) { Write-Host "[WARN] $text" -ForegroundColor Yellow }
function Write-Err($text)  { Write-Host "[ERR]  $text" -ForegroundColor Red }

function Test-PortInUse($port) {
    try {
        $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
        return $null -ne $c
    } catch { return $false }
}

function Stop-ProcessTree($proc, $name) {
    if ($null -eq $proc -or $proc.HasExited) { return }
    try {
        # 先杀子进程（uvicorn reload 模式会 spawn 子进程）
        Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $proc.Id } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        Write-Info "$name 已停止 (PID $($proc.Id))"
    } catch {
        Write-Warn "停止 $name 失败: $_"
    }
}

# ===================================================================== #
# 全局进程句柄（在 finally 中清理）
# ===================================================================== #
$script:backendProc = $null
$script:cfProc      = $null

function Stop-All {
    Write-Title "正在停止所有服务..."
    Stop-ProcessTree $script:cfProc      "cloudflared"
    Stop-ProcessTree $script:backendProc "uvicorn 后端"
    Write-Ok "所有服务已停止，再见！"
}

# ===================================================================== #
# 主流程
# ===================================================================== #
try {
    # ----------------------------------------------------------------- #
    # 1. 前置检查
    # ----------------------------------------------------------------- #
    Write-Title "人口与经济数据分析平台 · 一键启动"

    Write-Info "检查依赖..."
    # Python
    try { $pyVer = & $PythonExe --version 2>&1 } catch {
        Write-Err "Python 未安装或不在 PATH"
        exit 1
    }
    Write-Ok "Python: $pyVer"

    # uvicorn
    $uvCheck = & $PythonExe -c "import uvicorn; print(uvicorn.__version__)" 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Err "uvicorn 未安装，请运行: pip install uvicorn fastapi"
        exit 1
    }
    Write-Ok "uvicorn: $uvCheck"

    # cloudflared
    if (-not (Test-Path $Cloudflared)) {
        Write-Err "cloudflared 未找到: $Cloudflared"
        Write-Host "  安装方法: winget install --id Cloudflare.cloudflared --source winget" -ForegroundColor Yellow
        exit 1
    }
    $cfVer = & $Cloudflared --version 2>&1
    Write-Ok "cloudflared: $cfVer"

    # 日志目录
    if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }
    $backendLog = Join-Path $LogDir "backend.log"
    $backendErr = Join-Path $LogDir "backend-err.log"
    $cfLog      = Join-Path $LogDir "cloudflared.log"
    $cfErr      = Join-Path $LogDir "cloudflared-err.log"

    # ----------------------------------------------------------------- #
    # 2. 启动后端
    # ----------------------------------------------------------------- #
    Write-Title "步骤 1/2  启动后端服务 (端口 $BackendPort)"

    if (Test-PortInUse $BackendPort) {
        Write-Warn "端口 $BackendPort 已被占用，假设是已运行的后端，跳过启动"
        Write-Info "如需重启后端，请先手动停止占用端口的进程"
    } else {
        Write-Info "启动 uvicorn (后台运行，日志: $backendLog)..."
        # --reload 仅开发用，对外服务用 --workers 1 更稳；保留 --reload 以兼容热加载
        $args = @("-m","uvicorn","app.main:app","--host","0.0.0.0","--port","$BackendPort","--reload")
        $script:backendProc = Start-Process -FilePath $PythonExe `
            -ArgumentList $args `
            -WorkingDirectory $BackendDir `
            -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $backendLog `
            -RedirectStandardError  $backendErr
        Write-Ok "后端进程已启动 (PID $($script:backendProc.Id))"

        # 等待后端就绪（最多 30 秒）
        Write-Info "等待后端就绪..."
        $ready = $false
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Milliseconds 800
            if ($script:backendProc.HasExited) {
                Write-Err "后端进程意外退出！请查看日志: $backendErr"
                Get-Content $backendErr -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
                exit 1
            }
            try {
                $r = Invoke-WebRequest "http://127.0.0.1:$BackendPort/" -TimeoutSec 2 -UseBasicParsing
                if ($r.StatusCode -eq 200) { $ready = $true; break }
            } catch { }
            Write-Host "." -NoNewline -ForegroundColor Cyan
        }
        Write-Host ""
        if (-not $ready) {
            Write-Err "后端 30 秒内未就绪，请检查日志: $backendErr"
            exit 1
        }
        Write-Ok "后端就绪! 本地访问: http://127.0.0.1:$BackendPort/"
    }

    # ----------------------------------------------------------------- #
    # 3. 启动 cloudflared 隧道
    # ----------------------------------------------------------------- #
    Write-Title "步骤 2/2  启动 cloudflared 公网隧道"

    Write-Info "启动 cloudflared (日志: $cfLog)..."
    $cfArgs = @("tunnel","--url","http://localhost:$BackendPort","--no-autoupdate")
    $script:cfProc = Start-Process -FilePath $Cloudflared `
        -ArgumentList $cfArgs `
        -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $cfLog `
        -RedirectStandardError  $cfErr
    Write-Ok "cloudflared 进程已启动 (PID $($script:cfProc.Id))"

    # cloudflared 的 INF 日志输出到 stderr，所以读 $cfErr
    Write-Info "等待公网 URL 分配..."
    $publicUrl = $null
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 800
        if ($script:cfProc.HasExited) {
            Write-Err "cloudflared 进程意外退出！"
            Get-Content $cfErr -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
            exit 1
        }
        # 在两个日志文件中查找 trycloudflare.com URL
        foreach ($f in @($cfErr, $cfLog)) {
            if (-not (Test-Path $f)) { continue }
            $content = Get-Content $f -Raw -ErrorAction SilentlyContinue
            if ($content -match "https://[a-z0-9-]+\.trycloudflare\.com") {
                $publicUrl = $matches[0]
                break
            }
        }
        if ($publicUrl) { break }
        Write-Host "." -NoNewline -ForegroundColor Cyan
    }
    Write-Host ""

    if (-not $publicUrl) {
        Write-Err "30 秒内未获取到公网 URL"
        Write-Host "  请查看日志: $cfErr" -ForegroundColor Yellow
        exit 1
    }

    # ----------------------------------------------------------------- #
    # 4. 显示成功信息
    # ----------------------------------------------------------------- #
    Write-Title "启动成功"
    Write-Host ""
    Write-Host "  本地访问: " -NoNewline -ForegroundColor Cyan
    Write-Host "http://127.0.0.1:$BackendPort/" -ForegroundColor White
    Write-Host "  局域网:   " -NoNewline -ForegroundColor Cyan
    Write-Host "http://192.168.1.8:$BackendPort/" -ForegroundColor White
    Write-Host ""
    Write-Host "  公网访问: " -NoNewline -ForegroundColor Green
    Write-Host $publicUrl -ForegroundColor White -BackgroundColor DarkGreen
    Write-Host ""
    Write-Host "  把上面的 [公网访问] URL 发给外网人即可访问你的平台" -ForegroundColor Yellow
    Write-Host "  (URL 每次启动都会变，是临时的)" -ForegroundColor DarkGray
    Write-Host ""

    # 自动打开浏览器（可选）
    try {
        Write-Info "3 秒后自动打开浏览器，或按 Ctrl+C 跳过..."
        Start-Sleep -Seconds 3
        Start-Process $publicUrl
        Write-Ok "浏览器已打开"
    } catch { }

    # ----------------------------------------------------------------- #
    # 5. 交互菜单
    # ----------------------------------------------------------------- #
    while ($true) {
        Write-Title "服务运行中  (后端 PID: $($script:backendProc.Id)  |  cloudflared PID: $($script:cfProc.Id))"
        Write-Host "  [1] 重新打开公网浏览器" -ForegroundColor White
        Write-Host "  [2] 打开本地浏览器"    -ForegroundColor White
        Write-Host "  [3] 查看后端日志"      -ForegroundColor White
        Write-Host "  [4] 查看 cloudflared 日志" -ForegroundColor White
        Write-Host "  [5] 重启 cloudflared 隧道 (换新 URL)" -ForegroundColor White
        Write-Host "  [6] 复制公网 URL 到剪贴板" -ForegroundColor White
        Write-Host "  [Q] 退出并停止所有服务" -ForegroundColor Yellow
        Write-Host ""
        $choice = Read-Host "请选择"
        switch ($choice.ToUpper()) {
            "1" { Start-Process $publicUrl; Write-Ok "已打开 $publicUrl" }
            "2" { Start-Process "http://127.0.0.1:$BackendPort/"; Write-Ok "已打开本地" }
            "3" {
                Write-Host "--- 后端日志 (最后 30 行) ---" -ForegroundColor Cyan
                Get-Content $backendLog -Tail 30 -ErrorAction SilentlyContinue
                Get-Content $backendErr -Tail 30 -ErrorAction SilentlyContinue
                Write-Host "--- 完整日志: $backendLog ---" -ForegroundColor DarkGray
            }
            "4" {
                Write-Host "--- cloudflared 日志 (最后 30 行) ---" -ForegroundColor Cyan
                Get-Content $cfErr -Tail 30 -ErrorAction SilentlyContinue
                Get-Content $cfLog -Tail 30 -ErrorAction SilentlyContinue
                Write-Host "--- 完整日志: $cfErr ---" -ForegroundColor DarkGray
            }
            "5" {
                Write-Info "重启 cloudflared..."
                Stop-ProcessTree $script:cfProc "cloudflared"
                $script:cfProc = Start-Process -FilePath $Cloudflared `
                    -ArgumentList $cfArgs -PassThru -WindowStyle Hidden `
                    -RedirectStandardOutput $cfLog -RedirectStandardError $cfErr
                Write-Info "等待新公网 URL..."
                $newUrl = $null
                for ($i = 0; $i -lt 30; $i++) {
                    Start-Sleep -Milliseconds 800
                    foreach ($f in @($cfErr, $cfLog)) {
                        if (-not (Test-Path $f)) { continue }
                        $content = Get-Content $f -Raw -ErrorAction SilentlyContinue
                        if ($content -match "https://[a-z0-9-]+\.trycloudflare\.com") {
                            $newUrl = $matches[0]; break
                        }
                    }
                    if ($newUrl) { break }
                    Write-Host "." -NoNewline -ForegroundColor Cyan
                }
                Write-Host ""
                if ($newUrl) {
                    $publicUrl = $newUrl
                    Write-Host ""
                    Write-Host "  新公网 URL: " -NoNewline -ForegroundColor Green
                    Write-Host $publicUrl -ForegroundColor White -BackgroundColor DarkGreen
                    Write-Host ""
                } else {
                    Write-Err "未能获取新 URL，请查看日志: $cfErr"
                }
            }
            "6" {
                Set-Clipboard -Value $publicUrl
                Write-Ok "已复制到剪贴板: $publicUrl"
            }
            "Q" { break }
            default { Write-Warn "无效选项" }
        }
    }
}
finally {
    Stop-All
}
