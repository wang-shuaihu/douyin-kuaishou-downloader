import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import parse_qs, unquote, urlparse

import yaml

from utils.cookie_utils import parse_cookie_header, sanitize_cookies

DEFAULT_URL = "https://www.douyin.com/"
DEFAULT_OUTPUT = Path("config/cookies.json")
REQUIRED_KEYS = {"msToken", "ttwid", "odin_tt", "passport_csrf_token"}
SUGGESTED_KEYS = REQUIRED_KEYS | {"sid_guard", "sessionid", "sid_tt"}
DEFAULT_AUXILIARY_KEYS = {
    "_waftokenid",
    "s_v_web_id",
    "__ac_nonce",
    "__ac_signature",
    "UIFID",
    "UIFID_TEMP",
    "d_ticket",
    "x-web-secsdk-uid",
    "__security_server_data_status",
}
DEFAULT_AUXILIARY_PREFIXES = (
    "__security_mc_",
    "bd_ticket_guard_",
    "_bd_ticket_crypt_",
)
PRIMARY_WAIT_UNTIL = "networkidle"
FALLBACK_WAIT_UNTIL = "domcontentloaded"
PRIMARY_TIMEOUT_MS = 300_000
FALLBACK_TIMEOUT_MS = 300_000
# 扫码登录自动检测：出现任一非空会话 Cookie 即视为已登录
LOGIN_COOKIE_KEYS = ("sessionid", "sessionid_ss")
LOGIN_POLL_INTERVAL_S = 1.0
LOGIN_SETTLE_S = 1.5
LOGIN_TIMEOUT_S = 300.0
# Playwright 默认会把页面锁在 1280x720 视口并开成小窗口，扫码登录不好用。
# 有头模式：--start-maximized 最大化窗口 + no_viewport 让页面铺满窗口。
BROWSER_LAUNCH_ARGS = ("--start-maximized",)


async def launch_login_browser(browser_factory, engine: str, headless: bool = False):
    """启动扫码登录用的浏览器；有头模式最大化窗口（仅 Chromium 支持相关启动参数）。"""
    if headless or engine != "chromium":
        return await browser_factory.launch(headless=headless)
    return await browser_factory.launch(headless=False, args=list(BROWSER_LAUNCH_ARGS))


async def new_login_context(browser, headless: bool = False):
    """有头模式不锁视口（no_viewport），页面跟随窗口大小；无头模式用默认视口便于调试。"""
    if headless:
        return await browser.new_context()
    return await browser.new_context(no_viewport=True)


async def maximize_window(browser: Any, page: Any) -> None:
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


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Launch a browser, guide manual login, then dump Douyin cookies.",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=f"Login page to open (default: {DEFAULT_URL})",
    )
    parser.add_argument(
        "--browser",
        choices=["chromium", "firefox", "webkit"],
        default="chromium",
        help="Playwright browser engine (default: chromium)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser headless (not recommended for manual login)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="JSON file to write collected cookies",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Optional config.yml to update with captured cookies",
    )
    parser.add_argument(
        "--include-all",
        action="store_true",
        help="Store every cookie from douyin.com instead of the recommended subset",
    )
    parser.add_argument(
        "--keep-open",
        action="store_true",
        help="登录成功后保持浏览器窗口打开，直到用户手动关闭（GUI 使用）",
    )
    return parser.parse_args(argv)


async def capture_cookies(args: argparse.Namespace) -> int:
    try:
        from playwright.async_api import async_playwright  # type: ignore
    except ImportError:  # pragma: no cover - defensive path
        print(
            "[ERROR] Playwright is not installed. Run `pip install playwright` first.",
            file=sys.stderr,
        )
        return 1

    async with async_playwright() as p:
        browser_factory = getattr(p, args.browser)
        browser = await launch_login_browser(browser_factory, args.browser, args.headless)
        context = await new_login_context(browser, args.headless)
        page = await context.new_page()
        if not args.headless:
            await maximize_window(browser, page)
        observed_cookie_headers: List[str] = []
        observed_mstokens: List[str] = []

        def _on_request(request: Any) -> None:
            try:
                headers = request.headers or {}
                cookie_header = headers.get("cookie")
                if cookie_header:
                    observed_cookie_headers.append(cookie_header)
                url = request.url or ""
                query = parse_qs(urlparse(url).query)
                if "msToken" in query and query["msToken"]:
                    observed_mstokens.append((query["msToken"][0] or "").strip())
                token = extract_ms_token_from_text(url)
                if token:
                    observed_mstokens.append(token)
            except Exception:
                # 观察请求失败不应影响主流程
                return

        page.on("request", _on_request)

        print(
            "[INFO] 已打开浏览器，请在弹出的窗口中用抖音 App 扫码登录。\n"
            "[INFO] 登录成功后会自动保存 Cookie，无需在命令行按回车或手动关闭窗口。"
            + ("（浏览器窗口将保持打开直到手动关闭）" if getattr(args, "keep_open", False) else ""),
            flush=True,
        )

        logged_in = await wait_for_login_auto(page, context, args.url)
        if not logged_in:
            print(
                "[ERROR] 未检测到登录成功（浏览器被关闭或等待超时），Cookie 未保存。",
                file=sys.stderr,
                flush=True,
            )
            return 1

        print("[INFO] 检测到登录成功，正在读取并保存 Cookie ...", flush=True)
        # 给页面一点时间，让登录跳转后的其余 Cookie / msToken 落定
        try:
            await page.wait_for_timeout(1200)
        except Exception:
            pass

        try:
            storage = await context.storage_state()
            cookies = {
                cookie["name"]: cookie["value"]
                for cookie in storage["cookies"]
                if cookie["domain"].endswith("douyin.com")
            }
            cookies = sanitize_cookies(cookies)

            try:
                ms_token = await try_extract_ms_token(
                    page, cookies, observed_cookie_headers, observed_mstokens
                )
            except Exception:
                ms_token = None
            if ms_token and not cookies.get("msToken"):
                cookies["msToken"] = ms_token
                print("[INFO] Extracted msToken from alternate sources.", flush=True)
        except Exception as exc:
            print(
                f"[ERROR] 读取浏览器 Cookie 失败：{exc}",
                file=sys.stderr,
                flush=True,
            )
            return 1

        picked = cookies if args.include_all else filter_cookies(cookies)
        picked = sanitize_cookies(picked)
        if not picked:
            print(
                "[ERROR] 未读取到有效的抖音 Cookie，请重新扫码登录。",
                file=sys.stderr,
                flush=True,
            )
            return 1

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(picked, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[INFO] Saved {len(picked)} cookie(s) to {args.output.resolve()}", flush=True)

        missing = REQUIRED_KEYS - picked.keys()
        if missing:
            print(f"[WARN] Missing required cookie keys: {', '.join(sorted(missing))}", flush=True)

        if args.config:
            update_config(args.config, picked)

        if getattr(args, "keep_open", False):
            print(
                "[INFO] Cookie 已保存，浏览器窗口保持打开，可继续使用或手动关闭；"
                "关闭浏览器不影响已保存的登录态。",
                flush=True,
            )
            await wait_for_browser_closed(page)
        return 0


async def wait_for_browser_closed(page: Any, interval_s: float = 1.0) -> None:
    """登录成功后保持浏览器窗口打开，直到用户手动关闭页面/浏览器。"""
    while True:
        try:
            if page.is_closed():
                return
        except Exception:
            return
        await asyncio.sleep(interval_s)


async def fetch_cookies(
    *,
    output: Path,
    config: Optional[Path] = None,
    url: str = DEFAULT_URL,
    browser: str = "chromium",
    headless: bool = False,
    include_all: bool = False,
) -> int:
    """Parameterised entry to the manual-login cookie capture flow.

    Thin wrapper around :func:`capture_cookies` so callers (e.g. the CLI
    auto-relogin flow) don't have to fake an argparse.Namespace.
    """
    args = argparse.Namespace(
        output=output,
        config=config,
        url=url,
        browser=browser,
        headless=headless,
        include_all=include_all,
    )
    return await capture_cookies(args)


def is_timeout_error(exc: Exception) -> bool:
    return exc.__class__.__name__ == "TimeoutError" or "Timeout" in str(exc)


def is_target_closed_error(exc: Exception) -> bool:
    return (
        exc.__class__.__name__ == "TargetClosedError"
        or "Target page, context or browser has been closed" in str(exc)
    )


async def goto_with_fallback(page: Any, url: str) -> str:
    # 部分站点会持续发请求，networkidle 可能一直达不到，超时后降级等待策略。
    try:
        await page.goto(url, wait_until=PRIMARY_WAIT_UNTIL, timeout=PRIMARY_TIMEOUT_MS)
        return PRIMARY_WAIT_UNTIL
    except Exception as exc:
        if is_target_closed_error(exc):
            print(
                "[WARN] Browser/page was closed during initial navigation, "
                "continuing with current browser state."
            )
            return "target_closed"
        if not is_timeout_error(exc):
            raise
        print(
            f"[WARN] goto(wait_until={PRIMARY_WAIT_UNTIL}) timed out after {PRIMARY_TIMEOUT_MS}ms, "
            f"falling back to {FALLBACK_WAIT_UNTIL}."
        )
    try:
        await page.goto(url, wait_until=FALLBACK_WAIT_UNTIL, timeout=FALLBACK_TIMEOUT_MS)
        return FALLBACK_WAIT_UNTIL
    except Exception as exc:
        if is_target_closed_error(exc):
            print(
                "[WARN] Browser/page was closed during fallback navigation, "
                "continuing with current browser state."
            )
            return "target_closed"
        if is_timeout_error(exc):
            print(
                f"[WARN] goto(wait_until={FALLBACK_WAIT_UNTIL}) also timed out after {FALLBACK_TIMEOUT_MS}ms, "
                "continuing anyway."
            )
            return "timeout"
        raise


async def wait_for_login_auto(
    page: Any,
    context: Any,
    url: str,
    timeout_s: float = LOGIN_TIMEOUT_S,
) -> bool:
    """打开登录页并轮询浏览器 Cookie；检测到登录会话后自动返回 True。

    不依赖终端输入，命令行窗口关不关都不影响保存时机；若浏览器被关闭或
    等待超时则返回 False。
    """
    nav_task = asyncio.create_task(
        page.goto(url, wait_until=FALLBACK_WAIT_UNTIL, timeout=120_000)
    )
    await asyncio.sleep(0)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    try:
        while True:
            try:
                if page.is_closed():
                    print("[WARN] 浏览器窗口已关闭，未检测到登录。", flush=True)
                    return False
            except Exception:
                return False

            try:
                raw_cookies = await context.cookies()
            except Exception as exc:
                if is_target_closed_error(exc):
                    print("[WARN] 浏览器窗口已关闭，未检测到登录。", flush=True)
                    return False
                raw_cookies = []

            for cookie in raw_cookies or []:
                name = cookie.get("name") or ""
                value = cookie.get("value") or ""
                domain = cookie.get("domain") or ""
                if name in LOGIN_COOKIE_KEYS and value and "douyin.com" in domain:
                    await asyncio.sleep(LOGIN_SETTLE_S)
                    return True

            if loop.time() >= deadline:
                print(
                    f"[WARN] 等待扫码登录超时（{int(timeout_s)} 秒），Cookie 未保存。",
                    flush=True,
                )
                return False
            await asyncio.sleep(LOGIN_POLL_INTERVAL_S)
    finally:
        if not nav_task.done():
            nav_task.cancel()
            try:
                await nav_task
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                print(f"[WARN] Navigation task ended with error: {exc}", flush=True)
        else:
            try:
                nav_task.result()
            except Exception as exc:
                print(f"[WARN] Navigation task ended with error: {exc}", flush=True)


async def wait_for_login_confirmation(page: Any, url: str, input_func: Any = input) -> None:
    # 页面导航放到后台执行，避免在导航等待期间终端无法响应 Enter。
    nav_task = asyncio.create_task(goto_with_fallback(page, url))
    # 让 nav_task 至少进入第一个 await 点。否则在某些调度时序下，
    # 若 input_func 立即返回（例如自动化测试或用户立刻按 Enter），
    # 可能导致 goto 尚未被调度便被 cancel，从而漏掉页面加载。
    await asyncio.sleep(0)
    await asyncio.to_thread(input_func)

    if not nav_task.done():
        nav_task.cancel()
        try:
            await nav_task
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            print(f"[WARN] Navigation task ended with error after cancel: {exc}")
        return

    try:
        await nav_task
    except Exception as exc:
        print(f"[WARN] Navigation task ended with error: {exc}")


async def try_extract_ms_token(
    page: Any,
    cookies: Dict[str, str],
    observed_cookie_headers: List[str],
    observed_mstokens: List[str],
) -> Optional[str]:
    existing = cookies.get("msToken")
    if existing:
        return existing

    for token in reversed(observed_mstokens):
        token = (token or "").strip()
        if token:
            return token

    for header in reversed(observed_cookie_headers):
        parsed = parse_cookie_header(header)
        token = (parsed.get("msToken") or "").strip()
        if token:
            return token
        extra = extract_ms_token_from_text(header)
        if extra:
            return extra

    try:
        doc_cookie = await page.evaluate("() => document.cookie || ''")
        parsed = parse_cookie_header(doc_cookie)
        token = (parsed.get("msToken") or "").strip()
        if token:
            return token
        extra = extract_ms_token_from_text(doc_cookie)
        if extra:
            return extra
    except Exception:
        pass

    js = """
() => {
  const values = [];
  const pushIf = (v) => {
    if (typeof v === 'string' && v.trim()) values.push(v.trim());
  };
  try {
    for (const key of Object.keys(localStorage || {})) {
      if (key.toLowerCase().includes('mstoken')) {
        pushIf(localStorage.getItem(key));
      }
    }
  } catch (e) {}
  try {
    for (const key of Object.keys(sessionStorage || {})) {
      if (key.toLowerCase().includes('mstoken')) {
        pushIf(sessionStorage.getItem(key));
      }
    }
  } catch (e) {}
  return values;
}
"""
    try:
        candidates = await page.evaluate(js)
        for candidate in candidates or []:
            if not isinstance(candidate, str):
                continue
            text = candidate.strip()
            if not text:
                continue
            parsed = parse_cookie_header(text)
            if parsed.get("msToken"):
                return parsed["msToken"]
            extra = extract_ms_token_from_text(text)
            if extra:
                return extra
            if len(text) <= 2048 and all(ch not in text for ch in [";", " ", "\n", "\r", "\t"]):
                return text
    except Exception:
        pass

    return None


def extract_ms_token_from_text(text: str) -> Optional[str]:
    if not text:
        return None

    patterns = [
        r"(?:^|[;,&\s\"'])msToken=([^;,&\s\"']+)",
        r'"msToken"\s*:\s*"([^"]+)"',
        r"'msToken'\s*:\s*'([^']+)'",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        token = (match.group(1) or "").strip()
        if token:
            return unquote(token)
    return None


def filter_cookies(cookies: Dict[str, str]) -> Dict[str, str]:
    cookies = sanitize_cookies(cookies)
    picked = {}
    for key, value in cookies.items():
        if key in SUGGESTED_KEYS or key in DEFAULT_AUXILIARY_KEYS:
            picked[key] = value
            continue
        if any(key.startswith(prefix) for prefix in DEFAULT_AUXILIARY_PREFIXES):
            picked[key] = value

    if not picked:
        return cookies
    return picked


def update_config(config_path: Path, cookies: Dict[str, str]) -> None:
    existing: Dict[str, object] = {}
    if config_path.exists():
        existing = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    existing["cookies"] = cookies

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        yaml.safe_dump(existing, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(f"[INFO] Updated config file: {config_path.resolve()}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    return asyncio.run(capture_cookies(args))


if __name__ == "__main__":
    raise SystemExit(main())
