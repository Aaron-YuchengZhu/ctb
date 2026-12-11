@echo off
chcp 65001 >nul
title CTB 批处理运行器
cd /d "%~dp0..\.."

rem --- 1. 检测 Python（python 优先，其次 py 启动器）---
set "PY="
where python >nul 2>&1
if not errorlevel 1 set "PY=python"
if not defined PY (
    where py >nul 2>&1
    if not errorlevel 1 set "PY=py"
)
if not defined PY (
    echo 未找到 Python，请先安装 Python 3.11+ 并加入 PATH。
    echo 安装后请重新双击本文件。
    pause
    exit /b 3
)

rem --- 2. 检查依赖（失败只给中文提示，不回显 Python 的 traceback）---
"%PY%" -c "import openpyxl, yaml" >nul 2>&1
if errorlevel 1 (
    echo 缺少依赖，请在项目目录执行 pip install -r requirements.txt
    echo 安装后请重新双击本文件。
    pause
    exit /b 4
)

rem --- 3. 从 config.yaml 读取业务参数 ---
rem _read_config.py 输出若干 SET 行；写进临时 bat 再 call，
rem 避免 for /f 里带引号的命令在中文/空格路径下取不到输出。
set "CFG_BAT=%TEMP%\ctb_cfg_%RANDOM%%RANDOM%.bat"
"%PY%" "interfaces\manual\_read_config.py" "interfaces\manual\config.yaml" > "%CFG_BAT%" 2>nul
if errorlevel 1 (
    echo 配置读取失败，请检查 interfaces\manual\config.yaml 是否完整、依赖是否装好。
    if exist "%CFG_BAT%" del "%CFG_BAT%" >nul 2>&1
    pause
    exit /b 3
)
call "%CFG_BAT%"
if exist "%CFG_BAT%" del "%CFG_BAT%" >nul 2>&1

if not defined CTB_PATH (
    echo 配置读取失败，请检查 interfaces\manual\config.yaml 是否填写了 ctb_path。
    pause
    exit /b 3
)
if "%INPUT_PATH%"=="" (
    echo config.yaml 中 input_path 为空，请先填写要货计划路径。
    pause
    exit /b 3
)

rem --- 4. 调用 CLI；period 为空时整个参数省略，让程序自行推导 ---
echo 开始处理，请稍候...
if defined PERIOD (
    "%PY%" -m interfaces.cli --ctb "%CTB_PATH%" --input "%INPUT_PATH%" --period "%PERIOD%"
) else (
    "%PY%" -m interfaces.cli --ctb "%CTB_PATH%" --input "%INPUT_PATH%"
)
set "RC=%ERRORLEVEL%"

rem --- 5. 提示报告位置并停留窗口；退出码与 CLI 一致 ---
echo.
echo 处理结束，退出码: %RC%
echo 报告目录: output\reports\（本次具体目录见上方“报告目录”一行）
echo.
pause
exit /b %RC%
