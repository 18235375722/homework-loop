@echo off
chcp 65001 >nul
title 作业批改系统
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo 正在启动作业批改系统，请稍等几秒…
echo.

set OPEN_BROWSER=1
"%PY%" -m server.app

echo.
echo 服务已停止。
pause
