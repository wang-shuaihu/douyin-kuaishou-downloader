@echo off
set PYW="%~dp0douyin-downloader\.venv\Scripts\pythonw.exe"
if exist %PYW% (
  start "" %PYW% "%~dp0video_gui.py"
) else (
  start "" pythonw "%~dp0video_gui.py"
)
