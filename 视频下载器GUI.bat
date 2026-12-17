@echo off
setlocal
set "BASE=%~dp0"
set "PY=%BASE%douyin-downloader\.venv\Scripts\python.exe"
set "PYW=%BASE%douyin-downloader\.venv\Scripts\pythonw.exe"
set "POLYDL=%BASE%ks-polydl\node_modules\polydl\package.json"
if not exist "%PY%" goto bootstrap
if not exist "%PYW%" goto bootstrap
if not exist "%POLYDL%" goto bootstrap
"%PY%" -c "import yaml, aiohttp, playwright" >nul 2>&1
if errorlevel 1 goto bootstrap
start "" "%PYW%" "%BASE%video_gui.py"
exit /b 0
:bootstrap
echo First run or incomplete environment detected. Installing dependencies, please wait...
powershell -NoProfile -ExecutionPolicy Bypass -File "%BASE%install.ps1"
exit /b 0
