"""简历评分入口可见性 E2E（需 :8000 + :3000 在线，Playwright）。

守护 `frontend/src/lib/feature-flags.ts` 的 `SCORING_ENABLED` 开关与各入口保持一致：

开关 = false（当前）时断言隐藏：
1. 侧边栏无「简历评分」，其它工具项不受影响
2. 首页快捷工具无「简历评分」，且补位为「批量优化」（保持 2×2）
3. 直接访问 /scoring 被重定向到 /dashboard
4. 简历列表：无「评分最高」排序、卡片无评分环
5. 消息中心：score 类型消息点击不再跳转 /scoring

开关 = true 时反向断言（导航项存在、/scoring 可停留），用于功能恢复后回归。

运行：.venv/Scripts/python.exe scripts/verify_scoring_hidden.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:3000"
EMAIL, PASSWORD = "demo@smart-resume.com", "Demo@123456"
FLAGS = Path(__file__).resolve().parent.parent / "frontend/src/lib/feature-flags.ts"

passed = failed = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS {name}")
    else:
        failed += 1
        print(f"  FAIL {name} | {detail}")


def read_flag() -> bool:
    """从 feature-flags.ts 解析 SCORING_ENABLED（避免脚本与前端开关脱节）。"""
    text = FLAGS.read_text(encoding="utf-8")
    m = re.search(r"export const SCORING_ENABLED\s*=\s*(true|false)", text)
    if not m:
        raise SystemExit(f"无法从 {FLAGS} 解析 SCORING_ENABLED")
    return m.group(1) == "true"


def main() -> int:
    enabled = read_flag()
    print(f"SCORING_ENABLED = {enabled}（{'恢复模式' if enabled else '隐藏模式'}）")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{BASE}/login", wait_until="load", timeout=120000)
        page.get_by_placeholder("邮箱地址").fill(EMAIL)
        page.get_by_placeholder("密码").fill(PASSWORD)
        page.locator('button[type="submit"]').first.click()
        page.wait_for_function("() => location.pathname.includes('/dashboard')", timeout=90000)
        page.wait_for_timeout(3000)

        # 1. 侧边栏
        nav_text = page.locator("nav.wb-nav-scroll").inner_text()
        if enabled:
            check("侧边栏有「简历评分」", "简历评分" in nav_text)
        else:
            check("侧边栏无「简历评分」", "简历评分" not in nav_text, nav_text[:120])
        check("侧边栏其它工具仍在", "ATS 体检" in nav_text and "模拟面试" in nav_text)

        # 2. 首页快捷工具
        tools = page.locator("div.app-card", has_text="快捷工具").first
        tools_text = tools.inner_text()
        if enabled:
            check("首页快捷工具有「简历评分」", "简历评分" in tools_text)
        else:
            check("首页快捷工具无「简历评分」", "简历评分" not in tools_text, tools_text[:120])
            check("首页快捷工具补位「批量优化」", "批量优化" in tools_text, tools_text[:120])
        check("首页快捷工具有「岗位匹配罗盘」", "岗位匹配罗盘" in tools_text)

        # 3. /scoring 直达
        page.goto(f"{BASE}/scoring", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(3500)
        if enabled:
            check("/scoring 可正常停留", "/scoring" in page.url, page.url)
        else:
            check("/scoring 重定向到 /dashboard", "/scoring" not in page.url, page.url)

        # 4. 简历列表
        page.goto(f"{BASE}/resumes", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_selector(".ant-card", timeout=45000)
        page.wait_for_timeout(2000)
        body = page.locator("body").inner_text()
        circles = page.locator(".ant-progress-circle").count()
        if enabled:
            check("简历页有「评分最高」排序", "评分最高" in body)
            check("简历卡片有评分环", circles > 0, f"circle={circles}")
        else:
            check("简历页无「评分最高」排序", "评分最高" not in body)
            check("简历卡片无评分环", circles == 0, f"circle={circles}")

        # 5. 消息中心 score 消息
        page.goto(f"{BASE}/messages", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(3000)
        rows = page.locator("div.stagger-list > div")
        hit = False
        for i in range(min(rows.count(), 15)):
            row = rows.nth(i)
            if "简历评分" in row.inner_text():
                row.scroll_into_view_if_needed()
                row.click()
                hit = True
                break
        if not hit:
            print("  （消息列表无 score 消息，跳过第 5 组）")
        else:
            page.wait_for_timeout(1800)
            if enabled:
                check("score 消息跳转 /scoring", "/scoring" in page.url, page.url)
            else:
                check("score 消息不再跳转 /scoring", "/scoring" not in page.url, page.url)

        browser.close()

    print(f"\n合计 {passed} passed / {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
