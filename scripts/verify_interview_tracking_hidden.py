"""面试追踪入口可见性 E2E（需 :8000 + :3000 在线，Playwright）。

守护 `frontend/src/lib/feature-flags.ts` 的 `INTERVIEW_TRACKING_ENABLED` 开关：

开关 = false（当前）时断言：
1. 侧边栏无「面试追踪」，但「模拟面试」仍在（两者名称相近，必须区分）
2. 消息中心 interview 类型消息点击后不跳 /interviews
3. 直接访问 /interviews 重定向到 /dashboard，且无面试追踪界面
4. /interview（模拟面试）仍可正常停留并高亮导航项

开关 = true 时反向断言，用于功能恢复后回归。

运行：.venv/Scripts/python.exe scripts/verify_interview_tracking_hidden.py
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:3000"
API = "http://127.0.0.1:8000"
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
    text = FLAGS.read_text(encoding="utf-8")
    m = re.search(
        r"export const INTERVIEW_TRACKING_ENABLED\s*=\s*(true|false)", text
    )
    if not m:
        raise SystemExit(f"无法从 {FLAGS} 解析 INTERVIEW_TRACKING_ENABLED")
    return m.group(1) == "true"


def has_interview_message() -> bool:
    """从 API 判断演示账号是否有 interview 类型消息（没有则跳过 UI 断言）。"""
    req = urllib.request.Request(
        API + "/api/auth/login",
        data=json.dumps({"email": EMAIL, "password": PASSWORD}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as r:
        token = json.loads(r.read())["access_token"]
    req = urllib.request.Request(
        API + "/api/messages?page=1&page_size=200",
        headers={"Authorization": f"Bearer {token}"},
    )
    with opener.open(req, timeout=30) as r:
        items = json.loads(r.read()).get("items", [])
    return any(m.get("msg_type") == "interview" for m in items)


def main() -> int:
    enabled = read_flag()
    print(f"INTERVIEW_TRACKING_ENABLED = {enabled}（{'恢复模式' if enabled else '隐藏模式'}）")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{BASE}/login", wait_until="load", timeout=120000)
        page.get_by_placeholder("邮箱地址").fill(EMAIL)
        page.get_by_placeholder("密码").fill(PASSWORD)
        page.locator('button[type="submit"]').first.click()
        page.wait_for_function("() => location.pathname.includes('/dashboard')", timeout=90000)
        page.wait_for_timeout(3000)

        # 1. 侧边栏（关键：模拟面试必须还在）
        nav_text = page.locator("nav.wb-nav-scroll").inner_text()
        if enabled:
            check("侧边栏有「面试追踪」", "面试追踪" in nav_text, nav_text[:160])
        else:
            check("侧边栏无「面试追踪」", "面试追踪" not in nav_text, nav_text[:160])
        check("侧边栏「模拟面试」仍在", "模拟面试" in nav_text, nav_text[:160])

        # 2. 消息中心 interview 消息
        if has_interview_message():
            page.goto(f"{BASE}/messages", wait_until="domcontentloaded", timeout=90000)
            page.wait_for_timeout(2500)
            # 消息中心分类 Tab 保留（只是消息类型标签，不是模块入口）。
            # 必须用 .ant-tabs-tab 限定：隐藏模式下侧边栏也有同名「模拟面试」等菜单，
            # 用 get_by_text 会命中侧边栏导航而不是筛选 Tab。
            tab = page.locator(".ant-tabs-tab", has_text="面试追踪").first
            if tab.count():
                tab.click()
                page.wait_for_timeout(800)
            row = page.locator("div.stagger-list > div").first
            if row.count():
                row.scroll_into_view_if_needed()
                row.click()
                page.wait_for_timeout(1500)
                if enabled:
                    check("interview 消息跳转 /interviews", "/interviews" in page.url, page.url)
                else:
                    check("interview 消息不跳 /interviews", "/interviews" not in page.url, page.url)
            else:
                print("  （面试追踪 Tab 无消息，跳过第 2 组）")
        else:
            print("  （演示账号无 interview 消息，跳过第 2 组）")

        # 3. /interviews 直达
        page.goto(f"{BASE}/interviews", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(3500)
        if enabled:
            check("/interviews 可正常停留", "/interviews" in page.url, page.url)
        else:
            check("/interviews 重定向到 /dashboard", "/interviews" not in page.url, page.url)
            body = page.locator("body").inner_text()
            check("/interviews 未残留三 Tab 界面", "投递记录" not in body and "面试进度" not in body,
                  body[:120])

        # 4. /interview（模拟面试）不受影响
        page.goto(f"{BASE}/interview", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(4000)
        check("/interview 模拟面试可正常停留", "/interview" in page.url, page.url)
        nav = page.locator(".wb-navitem.active")
        check("模拟面试导航项高亮", nav.count() > 0 and "模拟面试" in nav.first.inner_text(),
              nav.first.inner_text() if nav.count() else "无 active 项")

        browser.close()

    print(f"\n合计 {passed} passed / {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
