#!/usr/bin/env bash
# 视频批量下载器 - 一键安装并启动（Linux / macOS）
#   bash install.sh              自动补齐缺失的系统包与依赖，完成后自动启动 GUI
#   bash install.sh --no-launch  只安装不启动
set -e
cd "$(dirname "$0")"

NO_LAUNCH=0
[ "${1:-}" = "--no-launch" ] && NO_LAUNCH=1

say()  { printf '\n>>> %s\n' "$1"; }
ok()   { printf '    %s\n' "$1"; }
warn() { printf '    [提示] %s\n' "$1"; }

PYPI_MIRROR="https://pypi.tuna.tsinghua.edu.cn/simple"
PYPI_HOST="pypi.tuna.tsinghua.edu.cn"
ALIYUN_MIRROR="https://mirrors.aliyun.com/pypi/simple/"
ALIYUN_HOST="mirrors.aliyun.com"
NPM_MIRROR="https://registry.npmmirror.com"
PW_MIRROR="https://npmmirror.com/mirrors/playwright"

# ---------- 代理处理 ----------
PROXY_ACTIVE=0
if [ -n "${HTTPS_PROXY:-}${https_proxy:-}${HTTP_PROXY:-}${http_proxy:-}${ALL_PROXY:-}${all_proxy:-}" ]; then
  PROXY_ACTIVE=1
fi
disable_proxy_env() {
  unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
  unset npm_config_proxy npm_config_https_proxy NPM_CONFIG_PROXY NPM_CONFIG_HTTPS_PROXY 2>/dev/null || true
  export NO_PROXY='*' no_proxy='*'
  PROXY_ACTIVE=0
}
pip_try() {
  "$VPY" -m pip install "$@" --disable-pip-version-check --retries 1 --timeout 20 --no-input
}
install_pip() {
  # 用法: install_pip <标签> <pip install 参数...>
  local label="$1"; shift
  if [ "$PROXY_ACTIVE" = "1" ]; then
    if pip_try "$@"; then return 0; fi
    warn "通过代理下载失败，自动忽略代理改为直连并切换国内镜像重试..."
    disable_proxy_env
    if pip_try "$@" -i "$PYPI_MIRROR" --trusted-host "$PYPI_HOST"; then return 0; fi
    warn "$label：切换阿里云镜像重试..."
    if pip_try "$@" -i "$ALIYUN_MIRROR" --trusted-host "$ALIYUN_HOST"; then return 0; fi
    return 1
  fi
  if pip_try "$@"; then return 0; fi
  warn "$label：默认源失败，切换清华镜像重试..."
  if pip_try "$@" -i "$PYPI_MIRROR" --trusted-host "$PYPI_HOST"; then return 0; fi
  warn "$label：切换阿里云镜像重试..."
  if pip_try "$@" -i "$ALIYUN_MIRROR" --trusted-host "$ALIYUN_HOST"; then return 0; fi
  return 1
}

SUDO=""
if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then
  SUDO="sudo"
fi

detect_pm() {
  for pm in apt-get dnf yum pacman zypper brew; do
    if command -v "$pm" >/dev/null 2>&1; then echo "$pm"; return 0; fi
  done
  return 1
}

install_system_deps() {
  local pm
  pm="$(detect_pm || true)"
  if [ -z "$pm" ]; then
    warn "未找到系统包管理器，请手动安装 Python 3.10+、python3-venv、python3-tk、Node.js 18+"
    return 1
  fi
  case "$pm" in
    apt-get)
      say "使用 apt 安装缺失的系统依赖（Python / venv / tkinter / Node.js）..."
      $SUDO apt-get update -qq || true
      $SUDO DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-tk nodejs npm || true
      ;;
    dnf)
      say "使用 dnf 安装缺失的系统依赖..."
      $SUDO dnf install -y python3 python3-tkinter nodejs npm || true
      ;;
    yum)
      say "使用 yum 安装缺失的系统依赖..."
      $SUDO yum install -y python3 python3-tkinter nodejs npm || true
      ;;
    pacman)
      say "使用 pacman 安装缺失的系统依赖..."
      $SUDO pacman -Sy --noconfirm --needed python tk nodejs npm || true
      ;;
    zypper)
      say "使用 zypper 安装缺失的系统依赖..."
      $SUDO zypper --non-interactive install python3 python3-tk nodejs npm || true
      ;;
    brew)
      say "使用 Homebrew 安装 Python 与 Node.js..."
      brew install python node || true
      ;;
  esac
}

find_py() {
  local c
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then
      command -v "$c"
      return 0
    fi
  done
  return 1
}

py_has_tk() { "$1" -c 'import tkinter' >/dev/null 2>&1; }
py_has_venv() { "$1" -m venv --help >/dev/null 2>&1; }

find_node18() {
  command -v node >/dev/null 2>&1 || return 1
  local major
  major="$(node -p 'parseInt(process.versions.node)' 2>/dev/null || echo 0)"
  [ "${major:-0}" -ge 18 ] || return 1
  command -v node
}

echo "======================================================"
echo "  视频批量下载器 - 一键安装 (Linux / macOS)"
echo "  自动补齐 Python / venv / tkinter / Node.js 与全部依赖"
echo "======================================================"

# ---------- 1. 检查并补齐系统基础环境 ----------
say "检查系统基础环境"
NEED_SYS=0
PY="$(find_py || true)"
[ -z "$PY" ] && NEED_SYS=1
if [ -n "$PY" ] && ! py_has_tk "$PY"; then NEED_SYS=1; fi
if [ -n "$PY" ] && ! py_has_venv "$PY"; then NEED_SYS=1; fi
if ! find_node18 >/dev/null 2>&1; then NEED_SYS=1; fi

if [ "$NEED_SYS" = "1" ]; then
  say "检测到缺少或过旧的基础环境，正在自动补齐（可能需要按提示输入系统密码）..."
  install_system_deps || true
  PY="$(find_py || true)"
fi

if [ -z "$PY" ]; then
  echo "[失败] 未找到 Python 3.10+。请安装后重试：https://www.python.org/downloads/"
  echo "  Debian/Ubuntu: sudo apt install python3 python3-venv python3-tk"
  exit 1
fi
if ! py_has_tk "$PY"; then
  echo "[失败] $PY 缺少 tkinter（图形界面需要）。"
  echo "  Debian/Ubuntu: sudo apt install python3-tk"
  echo "  Fedora:        sudo dnf install python3-tkinter"
  echo "  macOS:         建议使用 python.org 官方 Python 或 brew install python-tk"
  exit 1
fi
ok "使用 Python: $($PY -c 'import sys; print(sys.executable)')"

NODE_BIN="$(find_node18 || true)"
if [ -n "$NODE_BIN" ]; then
  ok "使用 Node.js: $NODE_BIN"
else
  warn "未检测到 Node.js 18+，快手下载将不可用（抖音不受影响）：https://nodejs.org/"
fi

# ---------- 2. 虚拟环境 ----------
say "准备 Python 虚拟环境"
VENV="douyin-downloader/.venv"
if [ ! -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c "import sys" >/dev/null 2>&1; then
  if [ -d "$VENV" ]; then
    warn "现有虚拟环境不可用，正在重建..."
    rm -rf "$VENV"
  fi
  "$PY" -m venv "$VENV" || { echo "[失败] 创建虚拟环境失败，请确认已安装 python3-venv。"; exit 1; }
fi
VPY="$VENV/bin/python"
ok "虚拟环境就绪"

# ---------- 3. Python 依赖 ----------
say "安装 Python 依赖（首次可能需要几分钟）"
if [ "$PROXY_ACTIVE" = "1" ]; then
  warn "检测到代理环境变量；若代理不可用会自动忽略并改用直连 + 国内镜像。"
fi
"$VPY" -m pip install --upgrade pip --disable-pip-version-check --quiet --retries 0 --timeout 10 >/dev/null 2>&1 || true
REQ="douyin-downloader/requirements.txt"
if ! install_pip "Python 依赖" -r "$REQ"; then
  echo "[失败] Python 依赖安装失败：已自动尝试官方源、清华/阿里云镜像以及忽略代理直连，均未成功。"
  echo "       请检查网络连接；若开启了 VPN/代理/加速器，请关闭或更换节点后重试。"
  exit 1
fi
ok "Python 依赖安装完成"

# ---------- 4. Playwright Chromium ----------
say "安装扫码登录所需的 Chromium"
if ! install_pip "playwright 组件" "playwright>=1.40.0" >/dev/null 2>&1; then
  warn "playwright 组件安装失败，扫码登录可能不可用。"
fi
export PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=30000
CHROMIUM_OK=0
if "$VPY" -m playwright install chromium; then
  CHROMIUM_OK=1
else
  warn "默认源下载 Chromium 失败，切换国内镜像重试..."
  if PLAYWRIGHT_DOWNLOAD_HOST="$PW_MIRROR" "$VPY" -m playwright install chromium; then
    CHROMIUM_OK=1
  elif [ "$PROXY_ACTIVE" = "1" ]; then
    warn "通过代理下载失败，自动忽略代理改为直连重试..."
    disable_proxy_env
    if PLAYWRIGHT_DOWNLOAD_HOST="$PW_MIRROR" "$VPY" -m playwright install chromium; then
      CHROMIUM_OK=1
    fi
  fi
fi
if [ "$CHROMIUM_OK" = "1" ]; then
  ok "Chromium 就绪"
else
  warn "Chromium 安装失败，扫码登录可能不可用；稍后重新运行本脚本即可补装。"
fi

# ---------- 5. 快手驱动 ----------
say "安装快手驱动依赖"
NPM_OK=0
npm_try() { (cd ks-polydl && npm install --no-audit --no-fund --fetch-retries=1 --fetch-timeout=30000 "$@"); }
if [ -n "$NODE_BIN" ] && command -v npm >/dev/null 2>&1; then
  if npm_try; then
    NPM_OK=1
  else
    warn "默认 npm 源失败，切换国内镜像重试..."
    if npm_try --registry="$NPM_MIRROR"; then
      NPM_OK=1
    elif [ "$PROXY_ACTIVE" = "1" ]; then
      warn "通过代理下载失败，自动忽略代理改为直连重试..."
      disable_proxy_env
      if npm_try --registry="$NPM_MIRROR"; then
        NPM_OK=1
      fi
    fi
  fi
fi
if [ "$NPM_OK" = "1" ]; then
  ok "快手驱动依赖安装完成"
elif [ -n "$NODE_BIN" ]; then
  warn "快手驱动依赖安装失败，可稍后重试（不影响抖音下载）。"
fi

# ---------- 6. 默认配置 ----------
[ -f douyin-downloader/config.yml ] || cp douyin-downloader/config.example.yml douyin-downloader/config.yml
[ -f config/kuaishou.yaml ] || cp config/kuaishou.example.yaml config/kuaishou.yaml
ok "默认配置就绪"

# ---------- 结果汇总 ----------
echo ""
echo "==================== 安装结果 ===================="
if [ -x "$VPY" ]; then echo "  [ OK ]  Python 虚拟环境"; else echo "  [ -- ]  Python 虚拟环境"; fi
if "$VPY" -c "import aiohttp, yaml, rich" >/dev/null 2>&1; then echo "  [ OK ]  抖音下载依赖"; else echo "  [ -- ]  抖音下载依赖"; fi
if [ "$CHROMIUM_OK" = "1" ]; then echo "  [ OK ]  扫码登录 Chromium"; else echo "  [ -- ]  扫码登录 Chromium"; fi
if [ "$NPM_OK" = "1" ]; then echo "  [ OK ]  快手下载驱动"; else echo "  [ -- ]  快手下载驱动"; fi

if [ "$NO_LAUNCH" = "1" ]; then
  echo ""
  echo "安装完成！运行 bash run_gui.sh 启动图形界面。"
  exit 0
fi

if [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ] || [ "$(uname -s)" = "Darwin" ]; then
  echo ""
  echo "安装完成，正在启动图形界面..."
  exec "$VPY" video_gui.py
fi

echo ""
echo "安装完成！当前是纯命令行环境，请在桌面环境里运行 bash run_gui.sh 启动。"
