#!/usr/bin/env bash
# 视频批量下载器 - 依赖安装（Linux / macOS）
# 用法:  bash install.sh
set -e
cd "$(dirname "$0")"

echo "====== 视频批量下载器 - 依赖安装 (Linux/macOS) ======"

PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; assert sys.version_info>=(3,10)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "未找到 Python 3.10+。请先安装 Python 3.10 或更高版本。"
  exit 1
fi
echo "使用 Python: $($PY -c 'import sys; print(sys.executable)')"

VENV="douyin-downloader/.venv"
if [ ! -x "$VENV/bin/python" ]; then
  echo "正在创建虚拟环境..."
  "$PY" -m venv "$VENV" || { echo "创建虚拟环境失败，可能需要安装 python3-venv。"; exit 1; }
fi
VPY="$VENV/bin/python"

echo "正在安装抖音下载器依赖..."
"$VPY" -m pip install --upgrade pip
"$VPY" -m pip install -r douyin-downloader/requirements.txt || { echo "依赖安装失败，请检查网络。"; exit 1; }

echo "正在安装扫码登录所需的浏览器组件..."
"$VPY" -m pip install "playwright>=1.40.0"
"$VPY" -m playwright install chromium || echo "浏览器组件安装失败，可稍后手动执行: playwright install chromium"

echo "正在尝试安装 tkinter（GUI 依赖）..."
if ! "$VPY" -c "import tkinter" 2>/dev/null; then
  echo "当前 Python 缺少 tkinter。"
  echo "  Debian/Ubuntu: sudo apt install python3-tk"
  echo "  Fedora:        sudo dnf install python3-tkinter"
  echo "  macOS:         建议使用 python.org 官方 Python"
fi

if command -v node >/dev/null 2>&1; then
  MAJOR=$(node -p "parseInt(process.versions.node)")
  if [ "$MAJOR" -lt 18 ]; then
    echo "检测到 Node.js 版本过低（$MAJOR），快手下载需要 18+。"
  else
    echo "正在安装快手驱动依赖..."
    (cd ks-polydl && npm install) || echo "快手依赖安装失败，可稍后重试。"
  fi
else
  echo "未检测到 Node.js，快手下载需要 Node.js 18+：https://nodejs.org/"
fi

[ -f douyin-downloader/config.yml ] || cp douyin-downloader/config.example.yml douyin-downloader/config.yml
[ -f config/kuaishou.yaml ] || cp config/kuaishou.example.yaml config/kuaishou.yaml

echo ""
echo "安装完成！运行 ./run_gui.sh 启动。"
