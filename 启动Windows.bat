@echo off
chcp 65001 >nul
setlocal

set "SCRIPT_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%scripts\start_windows.ps1"

if errorlevel 1 (
  echo.
  echo 启动失败。请把上面的错误信息截图发给开发者排查。
  echo.
  pause
)
