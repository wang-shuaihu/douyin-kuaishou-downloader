# -*- coding: utf-8 -*-
"""视频批量下载器 - 跨平台图形界面配置中心

统一管理抖音 / 快手两个下载器的：下载地址(路径) 与 作品链接(URL)。
- 抖音：douyin-downloader（Python，MIT）
- 快手：ks-polydl（Node.js + polydl，MIT）
本文件只负责改配置 + 一键启动 + 实时日志，不改动下载器本身。

跨平台说明：自动识别 Windows / Linux / macOS 的 Python 解释器与命令行窗口参数；
路径内部统一用正斜杠存储，显示时按当前系统转换。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

IS_WIN = os.name == "nt"

BASE = Path(__file__).resolve().parent
DY_DIR = BASE / "douyin-downloader"
DY_CFG = DY_DIR / "config.yml"
DY_CFG_EXAMPLE = DY_DIR / "config.example.yml"
DY_RUN = DY_DIR / "run.py"

# 下载器日志（GUI 实时显示）
KS_LOG = BASE / "ks_download.log"
DY_LOG = BASE / "dy_download.log"
# 扫码登录子进程日志（无命令行窗口，输出重定向到这里）
KS_LOGIN_LOG = BASE / "ks_login.log"
DY_LOGIN_LOG = BASE / "dy_login.log"

# 快手配置与扫码登录脚本已从 GPL 的 KS-Downloader 中独立出来（本项目自有代码）
CFG_DIR = BASE / "config"
KS_CFG = CFG_DIR / "kuaishou.yaml"
KS_CFG_EXAMPLE = CFG_DIR / "kuaishou.example.yaml"
TOOLS_DIR = BASE / "tools"
KS_LOGIN_FETCHER = TOOLS_DIR / "ks_cookie_fetcher.py"

# 抖音登录态可能落在两个位置，都检查一下
DY_COOKIES = [
    DY_DIR / "config" / "cookies.json",
    DY_DIR / ".cookies.json",
]

# 快手批量下载驱动（polydl）
KS_POLYDL_DIR = BASE / "ks-polydl"
KS_NODE_SCRIPT = KS_POLYDL_DIR / "ks_download.js"
KS_POLYDL_INSTALLED = KS_POLYDL_DIR / "node_modules" / "polydl"

URLS_DB = BASE / "gui_urls.json"


# ---------- 环境自适应 ----------
def _venv_python():
    """项目虚拟环境里的 Python（兼容 Windows / Linux / macOS）。"""
    candidates = [
        DY_DIR / ".venv" / "Scripts" / "python.exe",  # Windows
        DY_DIR / ".venv" / "bin" / "python",          # Linux / macOS
        DY_DIR / ".venv" / "bin" / "python3",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def resolve_python(console=False):
    """找可用 Python：项目 venv > 当前解释器 > PATH。console=True 时尽量返回非 pythonw。"""
    found = _venv_python()
    if not found and sys.executable and Path(sys.executable).exists():
        found = sys.executable
    if not found:
        found = shutil.which("python3") or shutil.which("python")
    if not found:
        return None
    if console and IS_WIN:
        p = Path(found)
        if p.name.lower() == "pythonw.exe":
            alt = p.with_name("python.exe")
            if alt.exists():
                return str(alt)
    return found


def resolve_node():
    """找 Node.js：PATH 优先，再试 Windows 常见安装路径。"""
    n = shutil.which("node")
    if n:
        return n
    if IS_WIN:
        for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            if not base:
                continue
            c = Path(base) / "nodejs" / "node.exe"
            if c.exists():
                return str(c)
    return None


def console_flags():
    """扫码登录需要可见终端；非 Windows 继承当前终端即可。"""
    return getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if IS_WIN else 0


def no_window_flags():
    """后台静默下载不弹黑窗；非 Windows 无此参数。"""
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0


def _fix_dy_post_limit():
    """修复旧版示例配置遗留的 number.post: 1 —— 它会让主页批量只下载 1 个作品。

    仅当 number 段为「post: 1 且其余模式均为 0」（旧示例原样）时改成 0（不限制）；
    手动改成其它数值的配置不受影响。
    """
    try:
        if not DY_CFG.exists():
            return
        text = DY_CFG.read_text(encoding="utf-8")
        m = re.search(r"(?m)^number:[ \t]*\r?\n((?:[ \t]+\w+:.*\r?\n?)+)", text)
        if not m:
            return
        block = m.group(1)
        vals = dict(re.findall(r"(?m)^[ \t]+(\w+):[ \t]*(\d+)", block))
        if vals.get("post") != "1" or any(v != "0" for k, v in vals.items() if k != "post"):
            return
        new_block = re.sub(r"(?m)^([ \t]+post:[ \t]*)1([ \t]*(?:#.*)?)$", r"\g<1>0\g<2>", block, count=1)
        if new_block != block:
            DY_CFG.write_text(text[:m.start(1)] + new_block + text[m.end(1):], encoding="utf-8")
    except Exception:
        pass


def ensure_configs():
    """首次运行（如刚 clone）从示例配置生成可用配置，避免找不到文件。"""
    try:
        if not DY_CFG.exists() and DY_CFG_EXAMPLE.exists():
            shutil.copyfile(DY_CFG_EXAMPLE, DY_CFG)
    except Exception:
        pass
    _fix_dy_post_limit()
    try:
        if not KS_CFG.exists() and KS_CFG_EXAMPLE.exists():
            shutil.copyfile(KS_CFG_EXAMPLE, KS_CFG)
    except Exception:
        pass
    # 非 Windows：示例里的 D:/快手 默认路径在 Linux/macOS 无效，改为用户目录下的 ~/快手
    try:
        if not IS_WIN and KS_CFG.exists():
            t = KS_CFG.read_text(encoding="utf-8-sig")
            if re.search(r"(?m)^download_root:\s*'[A-Za-z]:/", t):
                base_dir = str(Path.home()).replace("\\", "/").rstrip("/")
                root = base_dir + "/快手"
                work = base_dir + "/"
                t = re.sub(r"(?m)^download_root:.*$", "download_root: '%s'" % root, t, count=1)
                t = re.sub(r"(?m)^work_path:.*$", "work_path: %s" % work, t, count=1)
                t = re.sub(r"(?m)^folder_name:.*$", "folder_name: 快手", t, count=1)
                KS_CFG.write_text(t, encoding="utf-8-sig")
    except Exception:
        pass


def env_report():
    """返回环境自检结果，供设置页显示。"""
    py = resolve_python()
    node = resolve_node()
    items = [
        ("Python", "OK" if py else "缺失，请先运行安装脚本"),
        ("抖音下载器", "OK" if DY_RUN.exists() else "缺失"),
        ("快手 Node.js", "OK" if node else "缺失或未加入 PATH"),
        ("快手驱动 polydl", "OK" if KS_POLYDL_INSTALLED.exists() else "缺失，请先运行安装脚本"),
    ]
    return " ｜ ".join("%s:%s" % (k, v) for k, v in items)


# ---------- 路径处理（跨平台） ----------
def norm_path(p):
    """统一为正斜杠作为内部存储格式，并合并重复斜杠。"""
    p = str(p or "").strip().strip('"').strip("'")
    p = p.replace("\\", "/")
    # 展开 ~ 为用户目录（必须转成正斜杠，否则 Windows 下会混入反斜杠）
    if p == "~":
        p = Path.home().as_posix()
    elif p.startswith("~/"):
        p = Path.home().as_posix() + p[1:]
    # 合并重复斜杠；保留 UNC 开头的 //
    prefix = "//" if p.startswith("//") else ""
    body = p[2:] if prefix else p
    body = re.sub(r"/{2,}", "/", body)
    p = prefix + body
    # 去掉末尾斜杠，但保留根 "/"
    while len(p) > 1 and p.endswith("/"):
        p = p[:-1]
    return p


def disp_path(p):
    """内部正斜杠 -> 当前系统显示风格。"""
    if not p:
        return p
    p = str(p).replace("\\", "/")
    return p if os.sep == "/" else p.replace("/", "\\")


def valid_path(p):
    """Windows 接受盘符路径；所有平台接受绝对路径和 ./ ../ 相对路径。"""
    if not p:
        return False
    p = str(p)
    if IS_WIN and re.match(r"^[A-Za-z]:/", p):
        return True
    return p.startswith("/") or p.startswith("./") or p.startswith("../")


def real_path(p):
    """转成当前系统可直接使用的路径字符串。"""
    return os.path.expanduser(disp_path(norm_path(p)))


# ---------- 配置读写 ----------
def read_dy():
    """返回 (path, [urls])"""
    path, urls = "", []
    if DY_CFG.exists():
        text = DY_CFG.read_text(encoding="utf-8")
        # 兼容带引号（'...' / "..."）与不带引号（示例默认 ./Downloaded/）的写法
        m = re.search(r"""(?m)^path:[ \t]*(?:'([^']*)'|"([^"]*)"|([^\r\n#]+?))[ \t]*(?:#.*)?$""", text)
        if m:
            raw = next((g for g in m.groups() if g is not None), "").strip()
            path = disp_path(norm_path(raw)) if raw else ""
        m = re.search(r"(?m)^link:[ \t]*\n((?:[ \t]*-[ \t]+.*\n?)*)", text)
        if m:
            for line in m.group(1).splitlines():
                s = line.strip()
                if s.startswith("- "):
                    u = s[2:].strip().strip("'\"")
                    if u and "://" in u:
                        urls.append(u)
    db = _load_db()
    if not urls:
        urls = db.get("douyin", [])
    return path, urls


def save_dy(path, urls):
    """写抖音 path 与 link，保持无 BOM、其余配置不变。"""
    if not DY_CFG.exists():
        raise FileNotFoundError(f"找不到抖音配置: {DY_CFG}（请先运行安装脚本）")
    norm = norm_path(path)
    if not valid_path(norm):
        raise ValueError("请输入有效地址，例如 D:\\抖音 或 /home/用户/抖音")
    text = DY_CFG.read_text(encoding="utf-8")
    safe = norm.replace("'", "''")
    text = re.sub(r"(?m)^path:.*$", "path: '%s'" % safe, text, count=1)
    block = "link:\n" + "".join("- %s\n" % u.strip() for u in urls if u.strip())
    if re.search(r"(?m)^link:[ \t]*\n(?:[ \t]*-[ \t]+.*\n?)*", text):
        text = re.sub(r"(?m)^link:[ \t]*\n(?:[ \t]*-[ \t]+.*\n?)*", block, text, count=1)
    else:
        text = block + text
    DY_CFG.write_text(text, encoding="utf-8")
    os.makedirs(real_path(norm), exist_ok=True)
    db = _load_db()
    db["douyin"] = [u.strip() for u in urls if u.strip()]
    _save_db(db)


def read_ks():
    """返回 (显示路径, [urls])。兼容新 download_root 与旧 work_path/folder_name。"""
    path = ""
    if KS_CFG.exists():
        text = KS_CFG.read_text(encoding="utf-8-sig")
        m = re.search(r"(?m)^download_root:\s*'?([^']*)'?", text)
        if m and m.group(1).strip():
            path = disp_path(norm_path(m.group(1).strip()))
        else:
            work, folder = "", ""
            m = re.search(r"(?m)^work_path:\s*(.+)$", text)
            if m:
                work = m.group(1).strip().strip("'\"")
            m = re.search(r"(?m)^folder_name:\s*(.+)$", text)
            if m:
                folder = m.group(1).strip().strip("'\"")
            path = disp_path(norm_path(work + "/" + folder)) if (work or folder) else ""
    urls = _load_db().get("kuaishou", [])
    return path, urls


def save_ks(path, urls):
    """写快手下载根目录（UTF-8-SIG）；URL 存入 gui_urls.json。"""
    if not KS_CFG.exists():
        raise FileNotFoundError(f"找不到快手配置: {KS_CFG}（请先运行安装脚本）")
    norm = norm_path(path)
    if not valid_path(norm):
        raise ValueError("请输入有效地址，例如 D:\\快手 或 /home/用户/快手")
    # 写入 download_root（新格式），同时保留旧字段兼容
    text = KS_CFG.read_text(encoding="utf-8-sig")
    safe = norm.replace("'", "''")
    if re.search(r"(?m)^download_root:", text):
        text = re.sub(r"(?m)^download_root:.*$", "download_root: '%s'" % safe, text, count=1)
    else:
        text = "download_root: '%s'\n" % safe + text
    parts = norm.rstrip("/").split("/")
    folder = parts[-1] if parts else "快手"
    work = "/".join(parts[:-1]) or "/"
    if re.match(r"^[A-Za-z]:$", work):
        work = work + "/"
    work = work.replace("'", "''")
    text = re.sub(r"(?m)^work_path:.*$", "work_path: %s" % work, text, count=1) if re.search(r"(?m)^work_path:", text) else "work_path: %s\n" % work + text
    text = re.sub(r"(?m)^folder_name:.*$", "folder_name: %s" % folder, text, count=1) if re.search(r"(?m)^folder_name:", text) else "folder_name: %s\n" % folder + text
    KS_CFG.write_text(text, encoding="utf-8-sig")
    os.makedirs(real_path(norm), exist_ok=True)
    db = _load_db()
    db["kuaishou"] = [u.strip() for u in urls if u.strip()]
    _save_db(db)


def _load_db():
    if URLS_DB.exists():
        try:
            return json.loads(URLS_DB.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_db(db):
    URLS_DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- 启动下载器 ----------
def _clean_log(log_path):
    try:
        log_path.write_text("", encoding="utf-8")
    except Exception:
        pass


def launch_douyin(urls=None):
    """后台静默下载，返回 (ok, proc, msg)。日志写入 dy_download.log。"""
    py = resolve_python()
    if not py:
        return False, None, "找不到 Python，请先运行安装脚本"
    if not DY_RUN.exists():
        return False, None, "找不到抖音下载器程序"
    _clean_log(DY_LOG)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"
    logf = open(DY_LOG, "ab")
    try:
        proc = subprocess.Popen(
            [py, str(DY_RUN), "-c", str(DY_CFG)],
            cwd=str(DY_DIR), stdout=logf, stderr=subprocess.STDOUT,
            creationflags=no_window_flags(), env=env,
        )
    except Exception as e:
        logf.close()
        return False, None, "启动失败: %s" % e
    logf.close()
    return True, proc, "已在后台开始下载，进度见下方日志"


def has_douyin_login():
    """抖音是否已扫码登录：任一 cookie 文件非空即认为有登录态。"""
    for f in DY_COOKIES:
        try:
            if f.exists() and json.loads(f.read_text(encoding="utf-8")):
                return True
        except Exception:
            continue
    return False


def launch_kuaishou(urls, number="0"):
    """后台静默下载（polydl），返回 (ok, proc, msg)。"""
    if not KS_NODE_SCRIPT.exists():
        return False, None, "找不到快手下载驱动(ks-polydl)"
    if not KS_POLYDL_INSTALLED.exists():
        return False, None, "快手驱动未安装，请先运行安装脚本（npm install）"
    if not urls:
        return False, None, "请先填写快手主页或作品链接"
    cookie = read_ks_cookie()
    if not cookie:
        return False, None, "请先扫码登录或设置快手 Cookie"
    root_path, _ = read_ks()
    node = resolve_node()
    if not node:
        return False, None, "找不到 Node.js，请安装 Node 18+ 并加入 PATH"
    _clean_log(KS_LOG)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["NODE_OPTIONS"] = ""
    logf = open(KS_LOG, "ab")
    try:
        payload = json.dumps({"urls": urls, "cookie": cookie, "root": root_path,
                              "number": str(number)}, ensure_ascii=False)
        proc = subprocess.Popen(
            [node, str(KS_NODE_SCRIPT), payload],
            cwd=str(KS_POLYDL_DIR), stdout=logf, stderr=subprocess.STDOUT,
            creationflags=no_window_flags(), env=env,
        )
    except Exception as e:
        logf.close()
        return False, None, "启动失败: %s" % e
    logf.close()
    return True, proc, "已在后台开始下载，进度见下方日志"


# ---------- 登录 / Cookie ----------
def _launch_login_process(cmd, cwd, log_path):
    """后台静默启动扫码登录脚本（无命令行窗口），日志写入 log_path。返回 (ok, proc, msg)。"""
    _clean_log(log_path)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    logf = open(log_path, "ab")
    try:
        proc = subprocess.Popen(
            cmd, cwd=str(cwd), stdout=logf, stderr=subprocess.STDOUT,
            creationflags=no_window_flags(), env=env,
        )
    except Exception as e:
        logf.close()
        return False, None, "启动失败: %s" % e
    logf.close()
    return True, proc, "已打开浏览器，请扫码登录（无需操作命令行）"


def launch_douyin_login():
    """启动抖音扫码登录（自动检测登录并保存 Cookie）。返回 (ok, proc, msg)。"""
    py = resolve_python(console=True)
    fetcher = DY_DIR / "tools" / "cookie_fetcher.py"
    if not py or not fetcher.exists():
        return False, None, "找不到抖音登录程序"
    return _launch_login_process(
        [py, "-m", "tools.cookie_fetcher", "--config", str(DY_CFG), "--keep-open"],
        DY_DIR, DY_LOGIN_LOG,
    )


def launch_kuaishou_login():
    """启动快手扫码登录（自动检测登录并保存 Cookie）。返回 (ok, proc, msg)。"""
    py = resolve_python(console=True)
    if not py or not KS_LOGIN_FETCHER.exists():
        return False, None, "找不到快手扫码登录程序"
    return _launch_login_process(
        [py, str(KS_LOGIN_FETCHER), "--config", str(KS_CFG), "--keep-open"],
        BASE, KS_LOGIN_LOG,
    )


def _login_artifacts(kind):
    """登录脚本成功后会被改写的文件：用于区分「本次新保存」和旧的已有 Cookie。"""
    if kind == "douyin":
        return list(DY_COOKIES) + [DY_CFG]
    return [KS_CFG]


def _login_artifact_snapshot(kind):
    snap = {}
    for p in _login_artifacts(kind):
        try:
            st = p.stat()
            snap[str(p)] = (st.st_mtime_ns, st.st_size)
        except OSError:
            snap[str(p)] = (0, 0)
    return snap


def _login_artifact_changed(kind, before):
    return bool(before) and _login_artifact_snapshot(kind) != before


def _tail_log(log_path, max_chars=220):
    """取日志末尾有信息量的一行，用于登录失败提示。"""
    try:
        if not log_path.exists():
            return ""
        lines = [l.strip() for l in log_path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
        # 优先挑错误/警告行，其次取最后一行
        for line in reversed(lines):
            if any(k in line for k in ("错误", "ERROR", "Error", "警告", "WARN", "超时")):
                return line[:max_chars]
        return (lines[-1] if lines else "")[:max_chars]
    except Exception:
        return ""


def read_ks_cookie():
    if not KS_CFG.exists():
        return ""
    text = KS_CFG.read_text(encoding="utf-8-sig")
    m = re.search(r"(?m)^cookies:\s*(.*)$", text)
    if not m:
        return ""
    val = m.group(1).strip()
    if val in ("''", '""', "null", "~"):
        return ""
    return val.strip("'\"")


def save_ks_cookie(cookie):
    if not KS_CFG.exists():
        raise FileNotFoundError(f"找不到快手配置: {KS_CFG}")
    text = KS_CFG.read_text(encoding="utf-8-sig")
    val = "''" if not cookie.strip() else "'%s'" % cookie.strip().replace("'", "''")
    text = re.sub(r"(?m)^cookies:.*$", "cookies: %s" % val, text, count=1)
    KS_CFG.write_text(text, encoding="utf-8-sig")


def ks_cookie_status():
    c = read_ks_cookie()
    return ("已配置 Cookie (%d 字符)" % len(c)) if c else "未配置 Cookie（主页批量需要）"


# ---------- GUI ----------
class PlatformFrame(ttk.Frame):
    def __init__(self, master, platform, read_fn, save_fn, launch_fn, login_kind="douyin"):
        super().__init__(master, padding=12)
        self.platform = platform
        self.read_fn = read_fn
        self.save_fn = save_fn
        self.launch_fn = launch_fn
        self.login_kind = login_kind

        ttk.Label(self, text=f"{platform} 下载设置", font=("Microsoft YaHei", 12, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))

        ttk.Label(self, text="下载地址：").grid(row=1, column=0, sticky="w", pady=4)
        self.path_var = tk.StringVar()
        self.path_entry = ttk.Entry(self, textvariable=self.path_var, width=52)
        self.path_entry.grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Button(self, text="浏览...", command=self.browse).grid(row=1, column=2, padx=(6, 0))

        link_tip = ("作品链接 / 主页链接（每行一个）：" if self.login_kind == "douyin"
                    else "主页或作品链接（每行一个）：")
        ttk.Label(self, text=link_tip).grid(row=2, column=0, sticky="nw", pady=(8, 4))
        self.url_text = tk.Text(self, width=52, height=8, wrap="word")
        self.url_text.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(8, 4))

        if self.login_kind == "kuaishou":
            hint = ("支持【作者主页】(含作品批量) 和【作品链接】(short-video/...)。\n"
                    "主页批量下载需先登录：点下方【扫码登录】即可，无需手动复制 Cookie。")
            ttk.Label(self, text=hint, foreground="#a05a00", wraplength=520,
                      justify="left").grid(row=3, column=0, columnspan=3, sticky="w", pady=(0, 2))

        btn = ttk.Frame(self)
        btn.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 4))
        ttk.Button(btn, text="保存设置", command=self.save).pack(side="left", padx=(0, 8))
        ttk.Button(btn, text="保存并下载", command=self.save_and_launch).pack(side="left")

        login = ttk.LabelFrame(self, text="登录设置", padding=8)
        login.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        self.login_var = tk.StringVar(value="")
        if self.login_kind == "douyin":
            ttk.Label(login, text="扫码登录（在浏览器扫码，成功后自动保存 Cookie）：").pack(anchor="w")
            ttk.Button(login, text="扫码登录", command=self.douyin_login).pack(anchor="w", pady=(6, 0))
            self.login_var.set(self._douyin_login_status())
            ttk.Label(login, textvariable=self.login_var, foreground="#666").pack(anchor="w", pady=(6, 0))
        else:
            ttk.Label(login, text="扫码登录（在浏览器扫码，成功后自动保存 Cookie，无需手动复制）：").pack(anchor="w")
            ttk.Button(login, text="扫码登录", command=self.kuaishou_login).pack(anchor="w", pady=(6, 0))
            ttk.Label(login, text="扫码失败时，可手动设置：").pack(anchor="w", pady=(6, 0))
            row = ttk.Frame(login)
            row.pack(anchor="w", fill="x", pady=(4, 0))
            ttk.Button(row, text="设置 Cookie", command=self.kuaishou_cookie).pack(side="left")
            self.login_var.set(ks_cookie_status())
            ttk.Label(login, textvariable=self.login_var, foreground="#666").pack(anchor="w", pady=(6, 0))

        self.status = tk.StringVar(value="")
        ttk.Label(self, textvariable=self.status, foreground="#0a7a2f").grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))

        self.log_text = None
        self._log_proc = None
        ttk.Label(self, text="下载日志（实时）：").grid(
            row=7, column=0, columnspan=3, sticky="w", pady=(10, 2))
        logframe = ttk.Frame(self)
        logframe.grid(row=8, column=0, columnspan=3, sticky="nsew", pady=(0, 4))
        self.log_text = tk.Text(logframe, width=74, height=7, wrap="word")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.rowconfigure(7, weight=1)

        self.columnconfigure(1, weight=1)
        self.load()

    def _douyin_login_status(self):
        return "已登录（Cookie 已保存）" if has_douyin_login() else "未登录：请点【扫码登录】"

    def _login_status_text(self, kind):
        return self._douyin_login_status() if kind == "douyin" else ks_cookie_status()

    def _login_saved(self, kind):
        return has_douyin_login() if kind == "douyin" else bool(read_ks_cookie())

    def _start_login(self, kind, launcher, log_path):
        """启动扫码登录：无命令行窗口，自动检测保存；登录后浏览器保持打开。"""
        if not resolve_python():
            messagebox.showerror("错误", "找不到 Python，请先运行安装脚本")
            return
        old = getattr(self, "_login_proc", None)
        if old is not None and old.poll() is None:
            self.status.set("登录窗口已打开，请在浏览器中扫码完成登录")
            return
        self._login_before = _login_artifact_snapshot(kind)
        self._login_notified = False
        ok, proc, msg = launcher()
        if not ok:
            messagebox.showerror("启动失败", msg)
            return
        self._login_proc = proc
        self._login_kind = kind
        self._login_log = log_path
        self._login_started = time.time()
        self.status.set("%s（登录成功后自动保存 Cookie，浏览器窗口保持打开）" % msg)
        self.after(800, self._poll_login)

    def _poll_login(self):
        proc = getattr(self, "_login_proc", None)
        if proc is None:
            return
        kind = self._login_kind
        name = "抖音" if kind == "douyin" else "快手"
        rc = proc.poll()

        # 登录脚本保存 Cookie 后会让浏览器保持打开，此刻进程仍在运行：先检测登录是否已成功
        if not getattr(self, "_login_notified", False) and self._login_saved(kind) and \
                _login_artifact_changed(kind, getattr(self, "_login_before", None)):
            self._login_notified = True
            self.login_var.set(self._login_status_text(kind))
            self.status.set("%s登录成功，Cookie 已保存 ✓（浏览器窗口保持打开，可继续使用；关闭浏览器不影响登录）" % name)

        if rc is None:
            # 仅在尚未登录成功时做超时保护；登录成功后浏览器可一直开着
            if not self._login_notified and time.time() - getattr(self, "_login_started", time.time()) > 330:
                try:
                    proc.terminate()
                except Exception:
                    pass
                self._login_proc = None
                self.status.set("等待扫码超时，请重新点击【扫码登录】")
                return
            self.after(1000, self._poll_login)
            return

        self._login_proc = None
        notified = getattr(self, "_login_notified", False)
        fresh = _login_artifact_changed(kind, getattr(self, "_login_before", None))
        if rc == 0 and self._login_saved(kind) and (notified or fresh):
            self.login_var.set(self._login_status_text(kind))
            self.status.set("%s登录成功，Cookie 已保存 ✓（浏览器已关闭，不影响已保存的登录）" % name)
            return
        log_txt = _tail_log(getattr(self, "_login_log", None))
        self.login_var.set(self._login_status_text(kind))
        detail = log_txt or "浏览器已关闭或等待超时"
        self.status.set("登录未完成：%s" % detail)
        messagebox.showwarning("登录未完成", "未保存新的 Cookie：\n%s" % detail)

    def douyin_login(self):
        self._start_login("douyin", launch_douyin_login, DY_LOGIN_LOG)

    def kuaishou_login(self):
        self._start_login("kuaishou", launch_kuaishou_login, KS_LOGIN_LOG)

    def kuaishou_cookie(self):
        win = tk.Toplevel()
        win.title("快手 Cookie 设置")
        win.geometry("640x340")
        ttk.Label(win, text="从浏览器 F12 → Network → 任选一个请求 → 请求头 Cookie，整段复制粘贴到下方：",
                  wraplength=600).pack(anchor="w", padx=12, pady=(12, 6))
        box = tk.Text(win, wrap="word")
        box.pack(fill="both", expand=True, padx=12)
        box.insert("1.0", read_ks_cookie())
        btn = ttk.Frame(win)
        btn.pack(fill="x", padx=12, pady=8)
        def do_save():
            try:
                save_ks_cookie(box.get("1.0", "end").strip())
                self.login_var.set(ks_cookie_status())
                messagebox.showinfo("成功", "快手 Cookie 已保存", parent=win)
                win.destroy()
            except Exception as e:
                messagebox.showerror("保存失败", str(e), parent=win)
        ttk.Button(btn, text="保存 Cookie", command=do_save).pack(side="left", padx=(0, 8))
        def do_clear():
            try:
                save_ks_cookie("")
                self.login_var.set(ks_cookie_status())
                box.delete("1.0", "end")
                messagebox.showinfo("已清除", "快手 Cookie 已清空", parent=win)
            except Exception as e:
                messagebox.showerror("清除失败", str(e), parent=win)
        ttk.Button(btn, text="清除 Cookie", command=do_clear).pack(side="left")

    def browse(self):
        start = real_path(self.path_var.get()) or str(Path.home())
        d = filedialog.askdirectory(initialdir=start)
        if d:
            self.path_var.set(disp_path(d))

    def load(self):
        path, urls = self.read_fn()
        self.path_var.set(path)
        self.url_text.delete("1.0", "end")
        for u in urls:
            self.url_text.insert("end", u + "\n")
        self.status.set("已读取当前配置")

    def get_urls(self):
        return [l.strip() for l in self.url_text.get("1.0", "end").splitlines() if l.strip()]

    def save(self, quiet=False):
        try:
            self.save_fn(self.path_var.get(), self.get_urls())
            self.status.set("设置已保存")
            if not quiet:
                messagebox.showinfo("保存成功", f"{self.platform} 设置已保存")
            return True
        except Exception as e:
            self.status.set("保存失败")
            messagebox.showerror("保存失败", str(e))
            return False

    def save_and_launch(self):
        if not self.save(quiet=True):
            return
        urls = self.get_urls()
        if not urls:
            messagebox.showwarning("提示", "请先填写作品链接（每行一个）")
            return
        if self.platform == "快手":
            if any("/profile/" in u.lower() for u in urls) and not read_ks_cookie():
                messagebox.showwarning(
                    "需要先登录",
                    "批量下载作者主页需要登录 Cookie。\n\n"
                    "请在下方点【扫码登录】，用快手 App 扫码即可，Cookie 会自动保存。\n"
                    "（单作品链接有时可免 Cookie，但主页批量必须要。）")
                self.status.set("请先点【扫码登录】")
                return
        else:
            if any("/user/" in u.lower() for u in urls) and not has_douyin_login():
                if messagebox.askyesno(
                    "建议先登录",
                    "批量下载抖音作者主页通常需要登录 Cookie。\n\n"
                    "检测到当前可能未扫码登录。是否现在去【扫码登录】？\n"
                    "（选“否”则直接尝试下载。）"):
                    self.douyin_login()
                    self.status.set("请先扫码登录，完成后再点下载")
                    return

        ok, proc, msg = self.launch_fn(urls)
        self.status.set(msg)
        if not ok:
            messagebox.showerror("启动失败", msg)
        elif proc is not None:
            self._log_proc = proc
            if self.log_text is not None:
                self.log_text.delete("1.0", "end")
            self.after(400, self._poll_log)

    def _poll_log(self):
        if self.log_text is None:
            return
        log_file = DY_LOG if self.platform == "抖音" else KS_LOG
        try:
            if log_file.exists():
                content = log_file.read_text(encoding="utf-8", errors="replace")
                self.log_text.delete("1.0", "end")
                self.log_text.insert("1.0", content)
                self.log_text.see("end")
        except Exception:
            pass
        if self._log_proc is not None and self._log_proc.poll() is None:
            self.after(500, self._poll_log)
        else:
            rc = self._log_proc.poll() if self._log_proc is not None else None
            self.status.set(self._diagnose_finish(rc))

    def _diagnose_finish(self, rc):
        if self.platform != "抖音":
            return "快手任务已结束，详见日志"
        if rc == 0:
            return "抖音下载完成 ✓"
        if rc == 3:
            return "登录态失效：请点【扫码登录】重新扫码后再下载"
        if rc == 1:
            return "抖音下载失败：链接无效 / 被限流，详见日志（可稍后重试）"
        return "抖音任务已结束（退出码 %s），详见日志" % rc


def _start_env_repair(label, root):
    """点击【一键修复环境】：开独立窗口运行安装脚本，结束后自动刷新顶部自检。"""
    old = getattr(_start_env_repair, "proc", None)
    if old is not None and old.poll() is None:
        messagebox.showinfo("正在安装", "环境安装/修复正在进行，请查看安装窗口。")
        return
    try:
        if IS_WIN:
            ps1 = BASE / "install.ps1"
            if not ps1.exists():
                raise FileNotFoundError("找不到 install.ps1")
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), "-NoLaunch"]
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        else:
            sh = BASE / "install.sh"
            if not sh.exists():
                raise FileNotFoundError("找不到 install.sh")
            cmd = ["bash", str(sh), "--no-launch"]
            flags = 0
        proc = subprocess.Popen(cmd, cwd=str(BASE), creationflags=flags)
    except Exception as e:
        messagebox.showerror("启动失败", "无法启动安装脚本：%s" % e)
        return
    _start_env_repair.proc = proc
    try:
        label.config(text="正在安装/修复环境... 完成后会自动刷新", foreground="#b26a00")
    except Exception:
        pass

    def poll():
        if proc.poll() is None:
            root.after(1500, poll)
            return
        try:
            label.config(text=env_report(), foreground="#888")
        except Exception:
            pass
        if proc.returncode != 0:
            messagebox.showwarning("安装未完成", "环境安装/修复未成功，请查看安装窗口的提示后重试。")

    root.after(1500, poll)


def main():
    ensure_configs()
    root = tk.Tk()
    root.title("视频批量下载器 - 配置中心")
    root.geometry("720x600")
    root.resizable(True, True)
    try:
        root.iconbitmap(default="")
    except Exception:
        pass

    nb = ttk.Notebook(root)
    nb.pack(fill="both", expand=True, padx=10, pady=10)

    dy = PlatformFrame(nb, "抖音", read_dy, save_dy, launch_douyin, login_kind="douyin")
    ks = PlatformFrame(nb, "快手", read_ks, save_ks, launch_kuaishou, login_kind="kuaishou")
    nb.add(dy, text="  抖音  ")
    nb.add(ks, text="  快手  ")

    env_frame = ttk.Frame(root)
    env_frame.pack(fill="x", padx=12, pady=(0, 4))
    env_label = ttk.Label(env_frame, text=env_report(), foreground="#888", font=("Microsoft YaHei", 8),
                          wraplength=560, justify="left")
    env_label.pack(side="left", fill="x", expand=True)
    ttk.Button(env_frame, text="一键修复环境",
               command=lambda: _start_env_repair(env_label, root)).pack(side="right", padx=(8, 0))
    ttk.Label(root, text="提示：点“保存并下载”即在后台静默下载，进度实时显示在日志区。两个平台都支持作者主页批量和作品链接；登录点【扫码登录】。",
              foreground="#666").pack(pady=(0, 10))

    root.mainloop()


if __name__ == "__main__":
    main()
