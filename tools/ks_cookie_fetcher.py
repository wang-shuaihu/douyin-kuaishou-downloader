# -*- coding: utf-8 -*-
"""快手扫码登录获取 Cookie（无需命令行交互，自动检测并保存）。

流程：弹出有头浏览器 -> 用户用快手 App 扫码登录 -> 脚本轮询浏览器 Cookie，
检测到登录会话（kuaishou.server.web_st / web_ph）后自动读取全部 kuaishou Cookie
（含 httpOnly，比 F12 手抄更全）并写入 config/kuaishou.yaml 的 cookies 字段，
随后自动写入配置。加 --keep-open 时浏览器窗口保持打开（GUI 默认如此），
直到用户手动关闭。全程不需要在命令行按回车，也不依赖命令行窗口是否打开。

用法：
    python ks_cookie_fetcher.py [--config config/kuaishou.yaml]
"""
import argparse
import asyncio
import re
import sys
from pathlib import Path
from typing import Sequence

DEFAULT_URL = "https://www.kuaishou.com/"
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "kuaishou.yaml"
# polydl 主页批量下载必需的登录态 Cookie
REQUIRED = ("kwfv1", "kuaishou.server.web")
# 登录成功后浏览器里会出现的会话 Cookie（任一非空即视为已登录）
SESSION_KEYS = ("kuaishou.server.web_st", "kuaishou.server.web_ph")
LOGIN_POLL_INTERVAL_S = 1.0
LOGIN_SETTLE_S = 1.5
LOGIN_TIMEOUT_S = 300.0


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="扫码登录快手并把 Cookie 写入配置")
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="config.yaml 路径")
    p.add_argument("--url", default=DEFAULT_URL, help="打开的登录页")
    p.add_argument("--headless", action="store_true", help="无头模式（仅调试用）")
    p.add_argument("--keep-open", action="store_true", help="登录成功后保持浏览器窗口打开，直到用户手动关闭（GUI 使用）")
    return p.parse_args(argv)


def read_config(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def write_cookie_config(path: Path, cookie_str: str) -> None:
    """把 cookie 字符串写回 config.yaml 的 cookies 字段，保持 utf-8-sig 编码。"""
    text = read_config(path)
    val = "''" if not cookie_str.strip() else "'%s'" % cookie_str.strip().replace("'", "''")
    if re.search(r"(?m)^cookies:.*$", text):
        text = re.sub(r"(?m)^cookies:.*$", lambda _m: "cookies: %s" % val, text, count=1)
    else:
        text = text.rstrip("\r\n") + "\ncookies: %s\n" % val
    path.write_text(text, encoding="utf-8-sig")


def is_target_closed(exc: Exception) -> bool:
    name = type(exc).__name__
    return name == "TargetClosedError" or "has been closed" in str(exc) or "Browser closed" in str(exc)


async def wait_for_login(context, page, timeout_s: float = LOGIN_TIMEOUT_S) -> bool:
    """轮询浏览器 Cookie，出现会话 Cookie 即返回 True。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while True:
        try:
            if page.is_closed():
                print("[警告] 浏览器窗口已关闭，未检测到登录。", flush=True)
                return False
        except Exception:
            return False

        try:
            raw = await context.cookies()
        except Exception as exc:
            if is_target_closed(exc):
                print("[警告] 浏览器窗口已关闭，未检测到登录。", flush=True)
                return False
            raw = []

        for c in raw or []:
            name = c.get("name") or ""
            value = c.get("value") or ""
            domain = c.get("domain") or ""
            if name in SESSION_KEYS and value and "kuaishou" in domain:
                await asyncio.sleep(LOGIN_SETTLE_S)
                return True

        if loop.time() >= deadline:
            print("[警告] 等待扫码登录超时（%d 秒），Cookie 未保存。" % int(timeout_s), flush=True)
            return False
        await asyncio.sleep(LOGIN_POLL_INTERVAL_S)


async def wait_for_browser_closed(page, interval_s: float = 1.0) -> None:
    """登录成功后保持浏览器窗口打开，直到用户手动关闭页面/浏览器。"""
    while True:
        try:
            if page.is_closed():
                return
        except Exception:
            return
        await asyncio.sleep(interval_s)


async def run(args: argparse.Namespace) -> int:
    from playwright.async_api import async_playwright

    cfg = Path(args.config).resolve()
    if not cfg.exists():
        print("[错误] 找不到配置文件：%s" % cfg, flush=True)
        return 1

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=args.headless)
        ctx = await browser.new_context()
        page = await ctx.new_page()
        nav = asyncio.create_task(
            page.goto(args.url, wait_until="domcontentloaded", timeout=120_000)
        )
        await asyncio.sleep(0)
        try:
            print(
                "[提示] 已打开浏览器，请在弹出的窗口中用【快手 App】扫码登录。\n"
                "[提示] 登录成功后会自动保存 Cookie，无需在命令行按回车或手动关闭窗口。",
                flush=True,
            )
            ok = await wait_for_login(ctx, page)

            if ok:
                print("[提示] 检测到登录成功，正在读取并保存 Cookie ...", flush=True)
                try:
                    await page.wait_for_timeout(800)
                except Exception:
                    pass

                cookies = await ctx.cookies()
                pairs = {}
                for c in cookies or []:
                    name = c.get("name") or ""
                    value = c.get("value") or ""
                    domain = c.get("domain") or ""
                    if "kuaishou" in domain and name and value is not None:
                        pairs[name] = value
                cookie_str = "; ".join("%s=%s" % (k, v) for k, v in pairs.items())

                if not cookie_str:
                    print("[错误] 未读取到任何快手 Cookie，请重新扫码登录。", flush=True)
                    return 1

                write_cookie_config(cfg, cookie_str)
                print(
                    "[成功] 已写入 %d 个 Cookie 到：%s" % (len(pairs), cfg),
                    flush=True,
                )

                missing = [k for k in REQUIRED if k not in cookie_str]
                if missing:
                    print(
                        "[警告] 缺少可能的必需字段：%s" % ", ".join(missing),
                        flush=True,
                    )
                    print(
                        "        若下载仍提示 Cookie 不完整，请重新扫码登录后再试。",
                        flush=True,
                    )
                else:
                    print(
                        "[校验] 登录态 Cookie 齐全（kwfv1 + kuaishou.server.web*），可以开始下载。",
                        flush=True,
                    )
                if getattr(args, "keep_open", False):
                    print(
                        "[提示] Cookie 已保存，浏览器窗口保持打开，可继续使用或手动关闭；"
                        "关闭浏览器不影响已保存的登录态。",
                        flush=True,
                    )
                    await wait_for_browser_closed(page)
                return 0

            print(
                "[错误] 未检测到登录成功（浏览器被关闭或等待超时），Cookie 未保存。",
                file=sys.stderr,
                flush=True,
            )
            return 1
        except Exception as exc:
            print("[错误] %s: %s" % (type(exc).__name__, exc), file=sys.stderr, flush=True)
            return 1
        finally:
            if not nav.done():
                nav.cancel()
                try:
                    await nav
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
            else:
                try:
                    nav.result()
                except Exception:
                    pass
            try:
                await ctx.close()
            except Exception:
                pass
            try:
                await browser.close()
            except Exception:
                pass


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
