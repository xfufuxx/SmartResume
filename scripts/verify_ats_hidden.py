"""ATS 简历体检入口可见性 E2E（需 :8000 + :3000 在线，Playwright）。

守护 `frontend/src/lib/feature-flags.ts` 的 `ATS_ENABLED` 开关与各入口保持一致：

开关 = false（当前）时断言隐藏：
1. 侧边栏无「ATS 体检」，其它工具项不受影响
2. 首页快捷工具无「ATS 体检」，且补位为「学习路线」（保持 2×2）
3. 直接访问 /ats 被重定向到 /dashboard
4. 简历列表快捷操作无「ATS 体检」，补位为「学习路线」

开关 = true 时反向断言（导航项存在、/ats 可停留），用于功能恢复后回归。

注意：首页优化结果里的「ATS 评分」是匹配分析的维度指标（`ats_score`），
与本开关无关，不在此脚本断言范围内。

运行：.venv/Scripts/python.exe scripts/verify_ats_hidden.py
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
    """从 feature-flags.ts 解析 ATS_ENABLED（避免脚本与前端开关脱节）。"""
    text = FLAGS.read_text(encoding="utf-8")
    m = re.search(r"export const ATS_ENABLED\s*=\s*(true|false)", text)
    if not m:
        raise SystemExit(f"无法从 {FLAGS} 解析 ATS_ENABLED")
    return m.group(1) == "true"


def main() -> int:
    enabled = read_flag()
    print(f"ATS_ENABLED = {enabled}（{'恢复模式' if enabled else '隐藏模式'}）")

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
            check("侧边栏有「ATS 体检」", "ATS 体检" in nav_text, nav_text[:160])
        else:
            check("侧边栏无「ATS 体检」", "ATS 体检" not in nav_text, nav_text[:160])
        check("侧边栏其它工具仍在", "模拟面试" in nav_text and "证书推荐" in nav_text, nav_text[:160])

        # 2. 首页快捷工具
        tools = page.locator("div.app-card", has_text="快捷工具").first
        tools_text = tools.inner_text()
        if enabled:
            check("首页快捷工具有「ATS 体检」", "ATS 体检" in tools_text, tools_text[:160])
        else:
            check("首页快捷工具无「ATS 体检」", "ATS 体检" not in tools_text, tools_text[:160])
            check("首页快捷工具补位「学习路线」", "学习路线" in tools_text, tools_text[:160])
        check("首页快捷工具有「岗位匹配罗盘」", "岗位匹配罗盘" in tools_text, tools_text[:160])

        # 3. /ats 直达
        page.goto(f"{BASE}/ats", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(3500)
        if enabled:
            check("/ats 可正常停留", "/ats" in page.url, page.url)
        else:
            check("/ats 重定向到 /dashboard", "/ats" not in page.url, page.url)
            body = page.locator("body").inner_text()
            check("/ats 未残留体检界面", "ATS 友好度得分" not in body, body[:120])

        # 4. 简历列表快捷操作（必须限定在「快捷操作」卡片内：
        #    侧边栏本身就有「学习路线」导航项，用 body 文本会恒真）
        page.goto(f"{BASE}/resumes", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_selector(".ant-card", timeout=45000)
        page.wait_for_timeout(2500)
        quick = page.locator("div.ant-card").filter(has_text="快捷操作").last
        quick_text = quick.inner_text()
        if enabled:
            check("简历页快捷操作有「ATS 体检」", "ATS 体检" in quick_text, quick_text[:160])
        else:
            check("简历页快捷操作无「ATS 体检」", "ATS 体检" not in quick_text, quick_text[:160])
            check("简历页快捷操作补位「学习路线」", "学习路线" in quick_text, quick_text[:160])

        browser.close()

    print(f"\n合计 {passed} passed / {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
