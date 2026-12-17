# -*- coding: utf-8 -*-
"""快手扫码登录获取 Cookie（模仿抖音 tools/cookie_fetcher.py 的交互）。

流程：弹有头浏览器 -> 用户用快手 App 扫码登录 -> 回终端按回车 ->
从浏览器上下文读取全部 kuaishou Cookie（含 httpOnly，比 F12 手抄更全） ->
拼接成 polydl 需要的 "k=v; k=v" 字符串写入 config/kuaishou.yaml 的 cookies 字段。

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


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="扫码登录快手并把 Cookie 写入配置")
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="config.yaml 路径")
    p.add_argument("--url", default=DEFAULT_URL, help="打开的登录页")
    p.add_argument("--headless", action="store_true", help="无头模式（仅调试用）")
    return p.parse_args(argv)


def read_config(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def write_cookie_config(path: Path, cookie_str: str) -> None:
    """把 cookie 字符串写回 config.yaml 的 cookies 字段，保持 utf-8-sig 编码。"""
    text = read_config(path)
    val = "''" if not cookie_str.strip() else "'%s'" % cookie_str.strip().replace("'", "''")
    if re.search(r"(?m)^cookies:.*$", text):
        text = re.sub(r"(?m)^cookies:.*$", "cookies: %s" % val, text, count=1)
    else:
        text = text.rstrip("\r\n") + "\ncookies: %s\n" % val
    path.write_text(text, encoding="utf-8-sig")


async def wait_for_login(page, url: str) -> None:
    """后台导航，主线程等待用户按回车，避免导航等待期间无法响应。"""
    nav = asyncio.create_task(
        page.goto(url, wait_until="domcontentloaded", timeout=120_000)
    )
    await asyncio.sleep(0)
    try:
        await nav
    except Exception as exc:
        print("[提示] 页面加载异常：%s" % str(exc)[:120])
    print("\n" + "=" * 56)
    print("  请在浏览器里用【快手 App】扫码登录")
    print("  登录成功后，回到这个黑色窗口，按【回车键】继续")
    print("=" * 56 + "\n")
    await asyncio.to_thread(input)


async def run(args: argparse.Namespace) -> int:
    from playwright.async_api import async_playwright

    cfg = Path(args.config).resolve()
    if not cfg.exists():
        print("[错误] 找不到配置文件：%s" % cfg)
        return 1

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=args.headless)
        ctx = await browser.new_context()
        page = await ctx.new_page()
        try:
            await wait_for_login(page, args.url)
            # 给用户一点时间让登录态 Cookie 完全落定
            await page.wait_for_timeout(1200)
            # 尝试再访问一次首页，触发任何懒加载的登录 Cookie
            try:
                await page.goto(args.url, wait_until="domcontentloaded", timeout=60_000)
                await page.wait_for_timeout(1500)
            except Exception:
                pass

            cookies = await ctx.cookies()
            pairs = []
            for c in cookies:
                name = c.get("name", "")
                value = c.get("value", "")
                domain = c.get("domain", "")
                # 只保留快手相关域的 Cookie
                if "kuaishou" in domain or "kuaishou" in args.url:
                    if name and value is not None:
                        pairs.append("%s=%s" % (name, value))
            cookie_str = "; ".join(pairs)

            if not cookie_str:
                print("[错误] 未读取到任何快手 Cookie。请确认已成功扫码登录后再按回车。")
                await browser.close()
                return 1

            write_cookie_config(cfg, cookie_str)
            print("[成功] 已写入 %d 个 Cookie 到：%s" % (len(pairs), cfg))

            # 校验必需字段
            missing = [k for k in REQUIRED if k not in cookie_str]
            if missing:
                print("[警告] 缺少可能的必需字段：%s" % ", ".join(missing))
                print("        若下载仍提示 Cookie 不完整，请重新扫码登录后再试。")
            else:
                print("[校验] 登录态 Cookie 齐全（kwfv1 + kuaishou.server.web*），可以开始下载。")
            await browser.close()
            return 0
        except Exception as exc:
            print("[错误] %s: %s" % (type(exc).__name__, exc))
            try:
                await browser.close()
            except Exception:
                pass
            return 1


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
