@echo off
chcp 65001 >nul
title 知芽
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo 正在启动知芽，请稍等几秒…
echo.

set OPEN_BROWSER=1
"%PY%" -m server.app

echo.
echo 服务已停止。
pause
