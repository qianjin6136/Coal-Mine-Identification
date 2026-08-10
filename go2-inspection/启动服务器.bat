@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo 正在启动服务器...

start "Go2 Inspection Server" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_server.ps1"

echo 等待服务器启动...
timeout /t 3 /nobreak >nul

echo 正在打开网页...
start "" "http://127.0.0.1:8000/ui"

exit