@echo off
chcp 65001 >nul
REM =====================================================================
REM  一键启动后端 + cloudflared 公网隧道
REM  双击此文件即可运行
REM =====================================================================
title 人口与经济数据分析平台 · 一键启动

REM 切换到脚本所在目录（项目根目录）
cd /d "%~dp0"

REM 以管理员身份运行 PowerShell 脚本（保留执行策略）
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-tunnel.ps1"

REM 如果 PowerShell 退出，暂停显示错误（双击场景下不会闪退）
if %ERRORLEVEL% neq 0 (
    echo.
    echo [错误] 脚本异常退出，错误码: %ERRORLEVEL%
    pause
)
