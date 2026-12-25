@echo off
REM =====================================================================
REM  人口与经济数据分析平台 · 一键启动脚本
REM  双击此文件即可运行：启动后端 + 暴露到公网
REM  全部使用 CMD 原生语法 + 独立 helper .py 脚本
REM  彻底避免 PowerShell 编码、UTF-8 BOM、执行策略闪退问题
REM =====================================================================
setlocal
chcp 936 >nul
title 人口与经济数据分析平台 · 一键启动

REM ---------- 配置区（按需修改）----------
set "PROJECT_DIR=%~dp0"
set "BACKEND_DIR=%PROJECT_DIR%backend"
set "HELPER_DIR=%BACKEND_DIR%\scripts\dev"
set "LOG_DIR=%BACKEND_DIR%\logs"
set "PORT=8000"
set "PYTHON=python"
set "CLOUDFLARED=C:\Program Files (x86)\cloudflared\cloudflared.exe"
set "PUBLIC_URL_FILE=%LOG_DIR%\__public_url.txt"
set "BACKEND_PID_FILE=%LOG_DIR%\__backend.pid"
set "CF_PID_FILE=%LOG_DIR%\__cf.pid"
REM helper 脚本
set "HLP_START=%HELPER_DIR%\_helper_backend_start.py"
set "HLP_WAIT=%HELPER_DIR%\_helper_wait_backend.py"
set "HLP_URL=%HELPER_DIR%\_helper_extract_cfurl.py"
set "HLP_CLIP=%HELPER_DIR%\_helper_copy_to_clip.py"
REM ----------------------------------------

REM 切到项目根
cd /d "%PROJECT_DIR%"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

REM ===== 工具函数：打印装饰横幅 =====
call :Banner "人口与经济数据分析平台 - 一键启动"

echo.
echo [1/5] 检查依赖环境...

REM ---- 检查 Python ----
"%PYTHON%" --version >nul 2>nul
if errorlevel 1 (
    echo   [X] 找不到 Python，请先安装 Python 3 并加入 PATH
    goto :ErrorEnd
)
for /f "tokens=* usebackq" %%V in (`"%PYTHON%" --version 2^>^&1`) do echo   [OK] Python: %%V

REM ---- 检查 uvicorn ----
"%PYTHON%" -c "import uvicorn" >nul 2>nul
if errorlevel 1 (
    echo   [X] 缺少 uvicorn，请运行：pip install uvicorn fastapi pandas sqlalchemy
    goto :ErrorEnd
)
for /f "tokens=* usebackq" %%V in (`"%PYTHON%" -c "import uvicorn;print(uvicorn.__version__)" 2^>^&1`) do echo   [OK] uvicorn: %%V

REM ---- 检查 cloudflared ----
if not exist "%CLOUDFLARED%" (
    where cloudflared >nul 2>nul
    if errorlevel 1 (
        echo   [X] 找不到 cloudflared.exe
        echo       安装命令: winget install --id Cloudflare.cloudflared --source winget
        goto :ErrorEnd
    )
    for /f "tokens=* usebackq" %%F in (`where cloudflared`) do set "CLOUDFLARED=%%F"
)
for /f "tokens=* usebackq" %%V in (`"%CLOUDFLARED%" --version 2^>^&1`) do echo   [OK] cloudflared: %%V

REM ---- 检查 helper 脚本 ----
set "HLP_CF=%HELPER_DIR%\_helper_cf_start.py"
set "HLP_WAITURL=%HELPER_DIR%\_helper_wait_cfurl.py"
for %%F in ("%HLP_START%" "%HLP_WAIT%" "%HLP_URL%" "%HLP_CF%" "%HLP_WAITURL%") do (
    if not exist %%F (
        echo   [X] 缺失 helper 脚本: %%~nxF
        goto :ErrorEnd
    )
)
echo   [OK] helper 脚本齐全

call :Banner "步骤 2/5  端口检查"

REM ---- 检查端口是否被占用 ----
set PORT_IN_USE=0
for /f "tokens=5" %%A in ('netstat -ano 2^>nul ^| findstr /R /C:":%PORT% .*LISTENING" 2^>nul') do (
    if not "%%A"=="" (
        set PORT_IN_USE=1
        echo   [!] 端口 %PORT% 已被占用 ^(PID %%A^)，跳过后端启动
        goto :SkipBackendStart
    )
)

call :Banner "步骤 3/5  启动后端服务 (端口 %PORT%)"
echo   日志目录: %LOG_DIR%

REM ---- 清理旧日志 ----
if exist "%LOG_DIR%\cloudflared.log"    del /q "%LOG_DIR%\cloudflared.log"
if exist "%LOG_DIR%\backend-out.log"   del /q "%LOG_DIR%\backend-out.log"
if exist "%LOG_DIR%\backend-err.log"   del /q "%LOG_DIR%\backend-err.log"
if exist "%PUBLIC_URL_FILE%"           del /q "%PUBLIC_URL_FILE%"

REM ---- 启动后端进程 ----
"%PYTHON%" "%HLP_START%" "%BACKEND_DIR%" "%LOG_DIR%" "%PORT%" > "%BACKEND_PID_FILE%"
if errorlevel 1 (
    echo   [X] 启动后端失败，查看 backend-err.log
    goto :ErrorEnd
)
set /p BACKEND_PID=<"%BACKEND_PID_FILE%"
echo   后端已启动 ^(PID %BACKEND_PID%^)

REM ---- 等待后端就绪 ----
echo   等待后端就绪:
"%PYTHON%" "%HLP_WAIT%" "http://127.0.0.1:%PORT%/" 40
if errorlevel 1 (
    echo.
    echo   [X] 后端 40 秒未就绪，请查看:
    echo       %LOG_DIR%\backend-out.log
    echo       %LOG_DIR%\backend-err.log
    echo.
    echo   ======== backend-err.log 最后 30 行 ========
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content '%LOG_DIR%\backend-err.log' -Tail 30 -ErrorAction SilentlyContinue" 2>nul
    goto :ErrorEnd
)
echo.
echo   [OK] 后端就绪!
echo       本地访问: http://127.0.0.1:%PORT%/
echo       局域网:   http://192.168.1.8:%PORT%/

:SkipBackendStart

call :Banner "步骤 4/5  启动 cloudflared 公网隧道"

REM ---- 启动 cloudflared（用 helper 避免 start/min 与 2> 冲突报错）----
echo   启动 cloudflared (日志 cloudflared.log)...
if exist "%LOG_DIR%\cloudflared.log" del /q "%LOG_DIR%\cloudflared.log"
REM 用 python helper 启动，把 stdout/stderr 统一写成日志，这样就没有 cmd 级别的输入重定向冲突了
"%PYTHON%" "%HELPER_DIR%\_helper_cf_start.py" "%CLOUDFLARED%" "%PORT%" "%LOG_DIR%\cloudflared.log" > "%CF_PID_FILE%"

REM ---- 获取 cloudflared PID ----
set CF_PID=
timeout /t 3 /nobreak >nul
for /f "tokens=2 delims==" %%P in ('wmic process where "name='cloudflared.exe'" get ProcessId /value 2^>nul ^| findstr "=" 2^>nul') do (
    set CF_PID=%%P
    echo %%P > "%CF_PID_FILE%"
    echo   cloudflared 已启动 ^(PID %%P^)
)
if not defined CF_PID echo   cloudflared 已启动，等待分配 URL...

REM ---- 等待 trycloudflare.com URL（bat 轮询，用 for /f 直接读 helper stdout）----
echo   等待公网 URL 分配:
set WAITED=0
set PUBLIC_URL=
:FindURL
set "FOUND=0"
for /f "delims=" %%U in ('"%PYTHON%" "%HLP_URL%" "%LOG_DIR%\cloudflared.log" 2^>nul') do (
    if not defined PUBLIC_URL (
        set "PUBLIC_URL=%%U"
        set "FOUND=1"
    )
)
if %FOUND%==0 (
    set /a WAITED+=1
    if %WAITED% geq 90 (
        echo.
        echo   [X] 90 秒内未获取到公网 URL
        echo       请查看日志: %LOG_DIR%\cloudflared.log
        goto :ErrorEnd
    )
    <nul set /p "=."
    ping 127.0.0.1 -n 1 -w 900 >nul
    goto :FindURL
)
echo.
echo   [OK] 公网 URL 已获取!
echo       %PUBLIC_URL%
echo %PUBLIC_URL% > "%PUBLIC_URL_FILE%"

call :Banner "启动成功!"
echo.
echo     本地访问:  http://127.0.0.1:%PORT%/
echo     局域网:    http://192.168.1.8:%PORT%/
echo.
echo     公网访问:  %PUBLIC_URL%
echo.
echo     把上面的 [公网访问] URL 发给外网人即可访问!
echo     ^(每次启动 URL 都会不同，是临时的^)
echo.

REM 保存 URL + 复制到剪贴板
echo   [1] URL 已保存到: %PUBLIC_URL_FILE%
echo %PUBLIC_URL%> "%PUBLIC_URL_FILE%"
type "%PUBLIC_URL_FILE%" | clip
echo   [2] URL 已复制到剪贴板

REM 自动打开浏览器
timeout /t 2 /nobreak >nul
echo   [3] 即将打开浏览器...
start "" "%PUBLIC_URL%"

REM ===== 主菜单 =====
:Menu
echo.
call :Banner "服务运行中 - 输入数字操作 - 按 X 停止退出"
echo    [1] 重新打开公网浏览器
echo    [2] 打开本地浏览器
echo    [3] 复制公网 URL 到剪贴板
echo    [4] 显示当前公网 URL
echo    [5] 查看后端日志 ^(后 20 行^)
echo    [6] 查看 cloudflared 日志 ^(后 20 行^)
echo    [7] 重启 cloudflared ^(换一个新的公网 URL^)
echo    [X] 停止所有服务并退出
echo.
set CHOICE=
set /p "CHOICE=请选择: "
if "%CHOICE%"=="" goto :Menu
if /i "%CHOICE%"=="1" ( start "" "%PUBLIC_URL%" & goto Menu )
if /i "%CHOICE%"=="2" ( start "" "http://127.0.0.1:%PORT%/" & goto Menu )
if /i "%CHOICE%"=="3" ( type "%PUBLIC_URL_FILE%" | clip & echo   [OK] 已复制到剪贴板 & goto Menu )
if /i "%CHOICE%"=="4" ( echo   当前公网 URL: %PUBLIC_URL% & goto Menu )
if /i "%CHOICE%"=="5" (
    echo.
    echo   ====== backend-out.log 最后 20 行 ======
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content '%LOG_DIR%\backend-out.log' -Tail 20 -ErrorAction SilentlyContinue" 2>nul
    echo   ====== backend-err.log 最后 20 行 ======
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content '%LOG_DIR%\backend-err.log' -Tail 20 -ErrorAction SilentlyContinue" 2>nul
    goto Menu
)
if /i "%CHOICE%"=="6" (
    echo.
    echo   ====== cloudflared.log 最后 20 行 ======
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content '%LOG_DIR%\cloudflared.log' -Tail 20 -ErrorAction SilentlyContinue" 2>nul
    goto Menu
)
if /i "%CHOICE%"=="7" goto :RestartCF
if /i "%CHOICE%"=="X" goto :NormalEnd
goto Menu

REM ===== 重启 cloudflared =====
:RestartCF
echo.
echo   正在停止 cloudflared...
taskkill /F /IM cloudflared.exe /T >nul 2>nul
timeout /t 2 /nobreak >nul
if exist "%LOG_DIR%\cloudflared.log" del /q "%LOG_DIR%\cloudflared.log"
echo   启动新的 cloudflared 进程...
"%PYTHON%" "%HELPER_DIR%\_helper_cf_start.py" "%CLOUDFLARED%" "%PORT%" "%LOG_DIR%\cloudflared.log" > "%CF_PID_FILE%"
timeout /t 3 /nobreak >nul
echo   等待新的公网 URL...
set WAITED=0
set PUBLIC_URL=
:NewURL
set "FOUND=0"
for /f "delims=" %%U in ('"%PYTHON%" "%HLP_URL%" "%LOG_DIR%\cloudflared.log" 2^>nul') do (
    if not defined PUBLIC_URL (
        set "PUBLIC_URL=%%U"
        set "FOUND=1"
    )
)
if %FOUND%==0 (
    set /a WAITED+=1
    if %WAITED% geq 90 ( echo. & echo   超时未获取到 URL，请查看 cloudflared.log & goto :Menu )
    <nul set /p "=."
    ping 127.0.0.1 -n 1 -w 900 >nul
    goto :NewURL
)
echo.
echo   新的公网 URL: %PUBLIC_URL%
echo %PUBLIC_URL% > "%PUBLIC_URL_FILE%"
type "%PUBLIC_URL_FILE%" | clip
echo   已复制到剪贴板
goto :Menu

REM ===== 工具函数：打印横幅 =====
:Banner
echo.
echo ======================================================================
echo   %~1
echo ======================================================================
exit /b

REM ===== 正常退出 =====
:NormalEnd
call :Banner "正在停止所有服务..."

REM 杀 cloudflared
if exist "%CF_PID_FILE%" (
    for /f "usebackq" %%P in ("%CF_PID_FILE%") do (
        taskkill /F /PID %%P /T >nul 2>nul
    )
)
taskkill /F /IM cloudflared.exe /T >nul 2>nul
echo   [OK] cloudflared 已停止

REM 杀后端 (按 PID 文件)
if exist "%BACKEND_PID_FILE%" (
    for /f "usebackq" %%P in ("%BACKEND_PID_FILE%") do (
        taskkill /F /PID %%P /T >nul 2>nul
    )
)
REM 保险：uvicorn reload 会产生子进程，用 wmic 全清
wmic process where "name='python.exe' and (commandline like '%%uvicorn%%' or commandline like '%%app.main%%')" delete >nul 2>nul
echo   [OK] 后端服务已停止

REM 清理 PID 文件
if exist "%BACKEND_PID_FILE%" del /q "%BACKEND_PID_FILE%"
if exist "%CF_PID_FILE%" del /q "%CF_PID_FILE%"

echo.
echo [OK] 所有服务已停止，再见!
echo.
pause
exit /b 0

REM ===== 错误退出：无论对错都 pause，绝对不闪退 =====
:ErrorEnd
echo.
echo ======================================================================
echo  [错误] 启动失败，请查看上方提示
echo ======================================================================
echo.
echo  常见问题：
echo    1. 后端启动失败？打开  %LOG_DIR%\backend-err.log  看错误
echo    2. 拿不到公网 URL？打开  %LOG_DIR%\cloudflared.log  看日志
echo    3. 缺少依赖？脚本顶部会打印具体缺什么，按提示安装即可
echo    4. 双击就闪退？右键 -> 以管理员身份运行
echo    5. 仍有问题？截一张完整窗口图，找人帮看
echo.
REM 关键：无条件 pause，双击用户一定能看到错误信息
pause
exit /b 1
