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
# 登录成功后浏览器写入的会话 Cookie 名称随快手版本变化：
# 旧版 kuaishou.server.web_st / web_ph，新版 kuaishou.server.webday7_st / webday7_ph 等，
# 因此按前缀 + 后缀匹配，而不是写死固定名称（写死会漏掉 webday7_st 导致登录后检测不到）。
SESSION_KEY_RE = re.compile(r"^kuaishou\.server\.web\w*_(st|ph)$", re.IGNORECASE)
LOGIN_POLL_INTERVAL_S = 1.0
LOGIN_SETTLE_S = 1.5
LOGIN_TIMEOUT_S = 300.0


def is_session_cookie(name: str, value: str, domain: str) -> bool:
    """判断是否为快手登录会话 Cookie（任意 kuaishou.server.web*_st/_ph）。"""
    return bool(name and value and "kuaishou" in (domain or "") and SESSION_KEY_RE.match(name))


def session_cookie_names(cookies) -> list:
    names = []
    for c in cookies or []:
        name = c.get("name") or ""
        if is_session_cookie(name, c.get("value") or "", c.get("domain") or ""):
            names.append(name)
    return names


def extract_ks_cookies(cookies) -> dict:
    """取所有快手域 Cookie，同名时优先保留非空值。"""
    pairs = {}
    for c in cookies or []:
        name = c.get("name") or ""
        value = c.get("value")
        domain = c.get("domain") or ""
        if "kuaishou" in domain and name and value is not None:
            if value or name not in pairs:
                pairs[name] = value
    return pairs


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
        raw = []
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

        hits = session_cookie_names(raw)
        if hits:
            print("[提示] 检测到登录会话 Cookie：%s" % ", ".join(sorted(set(hits))), flush=True)
            await asyncio.sleep(LOGIN_SETTLE_S)
            return True

        if loop.time() >= deadline:
            names = sorted({c.get("name") for c in raw or [] if c.get("name")})
            print(
                "[警告] 等待扫码登录超时（%d 秒），Cookie 未保存。当前浏览器 Cookie：%s"
                % (int(timeout_s), ", ".join(names) or "无"),
                flush=True,
            )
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


# Playwright 默认会把页面锁在 1280x720 视口并开成小窗口，扫码登录不好用。
# 有头模式：--start-maximized 最大化窗口 + no_viewport 让页面铺满窗口。
BROWSER_LAUNCH_ARGS = ("--start-maximized",)


async def launch_login_browser(playwright, headless: bool = False):
    """启动扫码登录用的浏览器；有头模式最大化并让页面铺满窗口。"""
    if headless:
        return await playwright.chromium.launch(headless=True)
    return await playwright.chromium.launch(headless=False, args=list(BROWSER_LAUNCH_ARGS))


async def new_login_context(browser, headless: bool = False):
    """有头模式不锁视口（no_viewport），页面跟随窗口大小；无头模式用默认视口便于调试。"""
    if headless:
        return await browser.new_context()
    return await browser.new_context(no_viewport=True)


async def maximize_window(browser, page) -> None:
    """通过 CDP 再确保窗口最大化（部分环境下 --start-maximized 会被覆盖）。"""
    try:
        cdp = await browser.new_browser_cdp_session()
    except Exception:
        return
    try:
        targets = await cdp.send("Target.getTargets")
        pages = [t for t in (targets.get("targetInfos") or []) if t.get("type") == "page"]
        target_id = pages[0]["targetId"] if pages else None
        info = await cdp.send("Browser.getWindowForTarget", {"targetId": target_id} if target_id else {})
        window_id = info.get("windowId")
        if window_id is not None:
            await cdp.send(
                "Browser.setWindowBounds",
                {"windowId": window_id, "bounds": {"windowState": "maximized"}},
            )
    except Exception:
        pass
    finally:
        try:
            await cdp.detach()
        except Exception:
            pass


async def run(args: argparse.Namespace) -> int:
    from playwright.async_api import async_playwright

    cfg = Path(args.config).resolve()
    if not cfg.exists():
        print("[错误] 找不到配置文件：%s" % cfg, flush=True)
        return 1

    async with async_playwright() as p:
        browser = await launch_login_browser(p, headless=args.headless)
        ctx = await new_login_context(browser, headless=args.headless)
        page = await ctx.new_page()
        if not args.headless:
            await maximize_window(browser, page)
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
                pairs = extract_ks_cookies(cookies)
                cookie_str = "; ".join("%s=%s" % (k, v) for k, v in pairs.items())

                # 登录跳转后部分 Cookie（如 kwfv1）可能稍晚落定：补等最多 3 秒
                for _ in range(6):
                    if cookie_str and all(k in cookie_str for k in REQUIRED):
                        break
                    try:
                        await asyncio.sleep(0.5)
                        pairs = extract_ks_cookies(await ctx.cookies())
                        cookie_str = "; ".join("%s=%s" % (k, v) for k, v in pairs.items())
                    except Exception:
                        break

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
