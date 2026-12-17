#!/usr/bin/env bash
# 启动图形界面（Linux / macOS）
cd "$(dirname "$0")"
PY="douyin-downloader/.venv/bin/python"
if [ -x "$PY" ] && "$PY" -c "import tkinter" 2>/dev/null; then
  exec "$PY" video_gui.py
fi
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "import tkinter" 2>/dev/null; then
    exec "$c" video_gui.py
  fi
done
echo "找不到带 tkinter 的 Python。请先运行 bash install.sh，或安装 python3-tk。"
echo "  Debian/Ubuntu: sudo apt install python3-tk"
exit 1
