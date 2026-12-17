#!/usr/bin/env bash
# 启动图形界面（Linux / macOS）；未安装或环境不完整时自动执行一键安装
cd "$(dirname "$0")"
PY="douyin-downloader/.venv/bin/python"
if [ ! -x "$PY" ] \
   || ! "$PY" -c "import tkinter, yaml, aiohttp" >/dev/null 2>&1 \
   || [ ! -f "ks-polydl/node_modules/polydl/package.json" ]; then
  echo "检测到尚未安装或环境不完整，自动执行一键安装..."
  exec bash install.sh
fi
exec "$PY" video_gui.py
