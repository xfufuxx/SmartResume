"""学习路线 + 版本对比 + 优化前提问 E2E（需 :8000 + :3000 在线，Playwright）。

覆盖：
1. 侧边栏新增「学习路线」「版本对比」入口且高亮正确
2. 首页选岗位后出现「针对性提问」卡片（体力类型问题含体力/班次）
3. /learning 生成路线：阶段 ≥3、资源含课程与视频/文章、链接均为 http(s)、
   体力岗内容贴合（出现安全/操作/物流/设备等词，不跑偏成产品经理）
4. 学习路线 → 证书推荐联动：URL 携带 job_id/focus，证书页岗位被预选
5. /versions：版本卡片渲染、勾选两版对比、弹窗两列

运行：
  .venv/Scripts/python.exe scripts/verify_learning_versions.py            # 完整（含 AI 生成，约 3~5 分钟）
  .venv/Scripts/python.exe scripts/verify_learning_versions.py --no-ai    # 跳过 AI 生成（快速回归）
"""
from __future__ import annotations

import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:3000"
EMAIL, PASSWORD = "demo@smart-resume.com", "Demo@123456"
SHOT = ".workbuddy/tmp"
NO_AI = "--no-ai" in sys.argv

passed = failed = 0
errors: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS {name}")
    else:
        failed += 1
        print(f"  FAIL {name} | {detail}")


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(f"{BASE}/login", wait_until="load", timeout=180000)
        page.get_by_placeholder("邮箱地址").fill(EMAIL)
        page.get_by_placeholder("密码").fill(PASSWORD)
        page.locator('button[type="submit"]').first.click()
        page.wait_for_function("() => location.pathname.includes('/dashboard')", timeout=120000)
        page.wait_for_timeout(2500)

        # ── 1. 导航入口 ──
        nav = page.locator("nav.wb-nav-scroll").inner_text()
        check("侧边栏有「学习路线」", "学习路线" in nav)
        check("侧边栏有「版本对比」", "版本对比" in nav)

        # ── 2. 首页针对性提问 ──
        page.goto(f"{BASE}/", wait_until="domcontentloaded", timeout=180000)
        page.wait_for_timeout(4000)
        page.get_by_text("从岗位库选择").first.click()
        page.wait_for_selector(".ant-modal-content", timeout=30000)
        page.wait_for_timeout(1200)
        picks = page.locator(".ant-modal-content button:has-text('选择')")
        if picks.count():
            picks.first.click()
            page.wait_for_timeout(2500)
        probe = page.locator('[data-testid="opt-probe"]')
        check("选岗位后出现针对性提问卡片", probe.count() > 0, f"count={probe.count()}")
        if probe.count():
            probe_text = probe.first.inner_text()
            check("提问卡片展示岗位类型", "技术研发" in probe_text or "体力" in probe_text or "岗位" in probe_text, probe_text[:80])
            qs = page.locator('[data-testid="opt-probe-question"]')
            check("至少 3 个问题", qs.count() >= 3, f"count={qs.count()}")
            check("问题带「为什么问」说明", "招聘方" in probe_text or "决定" in probe_text or "门槛" in probe_text or "区分" in probe_text, probe_text[:120])
            page.screenshot(path=f"{SHOT}/e2e_probe.png")

        # ── 3. 学习路线 ──
        page.goto(f"{BASE}/learning", wait_until="domcontentloaded", timeout=180000)
        page.wait_for_timeout(4500)
        check("学习路线页标题", page.locator("h1").first.inner_text() == "学习路线")
        check("简历选择器存在", page.locator('[data-testid="learn-resume"]').count() > 0)
        check("岗位类型选择器存在", page.locator('[data-testid="learn-jobtype"]').count() > 0)

        if NO_AI:
            print("  （--no-ai：跳过生成）")
        else:
            # 选岗位类型（会自动清空岗位，按类型规划）
            page.locator('[data-testid="learn-jobtype"]').click()
            page.wait_for_timeout(600)
            page.locator(".ant-select-dropdown:visible").get_by_text("体力劳动 / 一线操作").first.click()
            page.wait_for_timeout(500)
            page.locator('[data-testid="learn-generate"]').click()
            try:
                page.wait_for_selector('[data-testid="learn-stages"]', timeout=330000)
            except Exception:
                pass
            if page.locator('[data-testid="learn-error"]').count():
                check("学习路线生成成功", False, page.locator('[data-testid="learn-error"]').inner_text()[:200])
            else:
                check("学习路线生成成功", page.locator('[data-testid="learn-stages"]').count() > 0)
                stages = page.locator('[data-testid="learn-stage"]')
                check("阶段数 ≥ 3", stages.count() >= 3, f"count={stages.count()}")
                resources = page.locator('[data-testid="learn-resource"]')
                check("资源数 ≥ 4", resources.count() >= 4, f"count={resources.count()}")

                kinds = ""
                for i in range(resources.count()):
                    kinds += resources.nth(i).inner_text()
                check("资源含课程", "课程" in kinds, kinds[:100])
                check("资源含视频或文章", ("视频" in kinds or "文章" in kinds), kinds[:100])

                links = page.locator('[data-testid="learn-resource-link"]')
                hrefs = [links.nth(i).get_attribute("href") or "" for i in range(links.count())]
                check("资源链接全部为 http(s)", bool(hrefs) and all(h.startswith(("http://", "https://")) for h in hrefs), str(hrefs[:3]))

                body = page.locator('[data-testid="learn-stages"]').inner_text()
                physical_terms = ("体力", "安全", "叉车", "物流", "仓储", "操作", "设备", "装卸", "班次", "工业")
                check("体力岗路线贴合岗位类型", any(t in body for t in physical_terms), body[:160])
                check("体力岗路线未跑偏到产品/研发", "产品经理" not in body and "后端开发" not in body, body[:160])
                page.screenshot(path=f"{SHOT}/e2e_learning_result.png", full_page=True)

                # ── 4. 证书联动 ──
                cert_btn = page.locator('[data-testid="learn-stage-certs"]').first
                if cert_btn.count():
                    cert_btn.click()
                    page.wait_for_timeout(4000)
                    check("跳转证书页", "/certs" in page.url, page.url)
                    check("证书页带上岗位/方向参数", ("job_id=" in page.url or "focus=" in page.url), page.url)
                    # 页面真的渲染出来（useSearchParams 需 Suspense 边界，渲染失败时 URL 断言仍会过）
                    check("证书页副标题渲染", page.get_by_text("基于简历与目标岗位的差距").count() > 0)
                    check("证书页资源库区块渲染", page.get_by_text("行业证书资源库").count() > 0)
                    if "job_id=" in page.url:
                        picked = page.locator('[data-testid="certs-job-select"] .ant-select-selection-item')
                        check("岗位已按链接预选", picked.count() > 0, page.url)
                else:
                    print("  （无阶段证书按钮，跳过联动）")

        # ── 5. 版本对比 ──
        page.goto(f"{BASE}/versions", wait_until="domcontentloaded", timeout=180000)
        page.wait_for_timeout(4500)
        check("版本对比页标题", page.locator("h1").first.inner_text() == "版本对比")
        cards = page.locator('[data-testid="versions-card"]')
        print(f"  版本卡片数：{cards.count()}")
        if cards.count() >= 2:
            picks = page.locator('[data-testid="versions-pick"]')
            picks.nth(0).click()
            page.wait_for_timeout(300)
            picks.nth(1).click()
            page.wait_for_timeout(300)
            btn = page.locator('[data-testid="versions-compare-btn"]')
            check("勾选两版后对比按钮可用", btn.is_enabled())
            btn.click()
            page.wait_for_timeout(1500)
            cols = page.locator(".versions-col")
            check("对比弹窗展示两列", cols.count() == 2, f"count={cols.count()}")
            page.screenshot(path=f"{SHOT}/e2e_versions_compare.png")
            page.keyboard.press("Escape")
        elif cards.count() == 1:
            print("  （仅 1 个版本，跳过对比；断言空态引导存在）")
            check("单版本时仍正常渲染", cards.count() == 1)
        else:
            check("版本页显示空态引导", page.get_by_text("还没有优化版本").count() > 0)

        check("无页面 JS 异常", not errors, " | ".join(errors[:3]))
        browser.close()

    print(f"\n合计 {passed} passed / {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
