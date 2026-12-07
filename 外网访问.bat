@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 外网访问 - 作业批改系统
echo.
echo   正在准备外网访问，请稍候…
echo.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" tools\tunnel.py
) else (
  python tools\tunnel.py
)
echo.
pause
