"""城市级联选择卡片全量验证：遍历 31 省 / 126 个城市的区县面板。

用法：
    .venv/Scripts/python.exe scripts/verify_city_picker.py            # 全量（约 6-8 分钟）
    .venv/Scripts/python.exe scripts/verify_city_picker.py --sample 12 # 抽查前 12 个城市（调试用）

期望值直接从前端数据源解析，保证与代码同步：
- frontend/src/lib/cities-data.ts  → 城市 / 区县（自动生成，126 城 1300+ 区县）
- frontend/src/lib/cities.ts       → 省份城市清单 / 热门城市

覆盖点：
1. 数据一致性（纯 Python）：每个城市都有区县、无重复、无开发区类脏值
2. 全部城市浏览器流程：选省 → 选市 → 区县面板（数量 + 名称集合 + 「全市」）
3. 区县数量最多的重庆：39 个标签全部落在面板内（无裁切，高度回归）
4. 写回与重开：直辖市 / 不设区的地级市（东莞街镇）/ 县级市（义乌）/ 单城省份（兰州）
5. 热门城市 chip 高亮转移 + 省份高亮同步
6. 省份列表可滚到最后一个省份（西藏）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

FRONT = "http://localhost:3000"
EMAIL = "demo@smart-resume.com"
PASSWORD = "Demo@123456"

# 非行政区脏值：数据源生成的表里不应再出现这些冗长开发区名
# （「工业园区」「高新园区」是人工保留的短名，不算脏值）
DEV_ZONE_RE = re.compile(r"(开发区|示范区|管理区|实验区|食品区)$")


def is_dirty_zone(name: str) -> bool:
    return bool(DEV_ZONE_RE.search(name)) or (name.endswith("园区") and len(name) > 5)

passed = 0
failed = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS {name}")
    else:
        failed += 1
        print(f"  FAIL {name}" + (f" —— {detail}" if detail else ""))


def parse_sources() -> tuple[dict[str, list[str]], dict[str, list[str]], list[str]]:
    """cities-data.ts 取 CITY_DISTRICTS，cities.ts 取 PROVINCE_CITIES / HOT_CITIES。"""
    root = Path(__file__).resolve().parent.parent
    data_text = (root / "frontend/src/lib/cities-data.ts").read_text(encoding="utf-8")
    body = data_text.split("= {", 1)[1]
    districts = {
        city: re.findall(r"'([^']+)'", arr)
        for city, arr in re.findall(r"(\w+):\s*\[([^\]]*)\]", body, re.DOTALL)
    }

    text = (root / "frontend/src/lib/cities.ts").read_text(encoding="utf-8")
    m = re.search(r"export const PROVINCE_CITIES[^=]*=\s*\[(.*?)\n\]", text, re.DOTALL)
    assert m, "未找到 PROVINCE_CITIES"
    provinces = {
        province: re.findall(r"'([^']+)'", arr)
        for province, arr in re.findall(
            r"province:\s*'([^']+)',\s*cities:\s*\[([^\]]*)\]", m.group(1)
        )
    }
    m = re.search(r"export const HOT_CITIES\s*=\s*\[([^\]]*)\]", text)
    assert m, "未找到 HOT_CITIES"
    hot = re.findall(r"'([^']+)'", m.group(1))
    return districts, provinces, hot


def province_of(city: str, provinces: dict[str, list[str]]) -> str:
    return next(p for p, cs in provinces.items() if city in cs)


def wait_closed(page) -> None:
    try:
        page.locator('[data-testid="match-city-popover"]').wait_for(state="hidden", timeout=3000)
    except Exception:  # noqa: BLE001 本来就没开
        pass


def open_panel(page) -> None:
    """状态感知打开：面板已开时不要再点触发按钮（toggle 会把它关掉）。

    关闭动画期间 is_visible / wait_for(visible) 都会误判为「开着」，
    因此等动画沉降后再确认一次；仍未打开则重试点击。
    """
    pop = page.locator('[data-testid="match-city-popover"]')
    trig = page.locator('[data-testid="match-city-trigger"]')
    for _ in range(4):
        if not pop.is_visible():
            trig.click()
        try:
            pop.wait_for(state="visible", timeout=1500)
        except Exception:  # noqa: BLE001 还在动画里，重试
            continue
        page.wait_for_timeout(320)  # 沉降：若其实在关闭动画中，此时已隐藏
        if pop.is_visible():
            return
    raise RuntimeError("城市选择面板无法打开")


def close_panel(page) -> None:
    page.keyboard.press("Escape")
    page.wait_for_timeout(220)
    if page.locator('[data-testid="match-city-popover"]').is_visible():
        page.mouse.click(6, 6)  # 点面板外关闭（rc-trigger 的外部点击）
        page.wait_for_timeout(220)
    wait_closed(page)


def enter_districts(page, province: str, city: str | None, provinces: dict[str, list[str]]) -> None:
    """选省；多城省份再选市；直达区县面板。"""
    open_panel(page)
    page.locator(".match-city-province", has_text=province).first.click()
    page.wait_for_timeout(120)
    if len(provinces[province]) > 1:
        assert city, f"{province} 有多个城市，需指定 city"
        page.locator('[data-testid="match-city-option"]').filter(
            has_text=re.compile(rf"^{re.escape(city)}$")
        ).first.click()
    page.locator('[data-testid="match-city-districts"]').wait_for(state="visible", timeout=3000)


def main() -> int:
    global passed, failed
    districts, provinces, hot = parse_sources()
    all_cities = [c for cs in provinces.values() for c in cs]
    sample = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--sample=")), 0)
    browse = all_cities[:sample] if sample else all_cities
    print(f"数据源：{len(provinces)} 省 / {len(all_cities)} 城市 / {sum(len(v) for v in districts.values())} 区县")
    print(f"本次浏览：{len(browse)} 个城市")

    # ── 1. 数据一致性（不走浏览器）──
    print("\n── 数据一致性 ──")
    missing = [c for c in all_cities if not districts.get(c)]
    check("每个城市都有区县可选", not missing, f"缺少区县：{missing}")
    unknown = [c for c in districts if c not in all_cities]
    check("区县表不含游离城市", not unknown, f"未挂到省份：{unknown}")
    dup = {c: [d for d in set(v) if v.count(d) > 1] for c, v in districts.items() if len(set(v)) != len(v)}
    check("区县无重复", not dup, f"重复：{dup}")
    dirty = [(c, d) for c, v in districts.items() for d in v if is_dirty_zone(d)]
    check("不再含开发区类冗长条目", not dirty, f"残留：{dirty[:5]}")
    thin = [c for c, v in districts.items() if len(v) < 3]
    check("每个城市至少 3 个选项", not thin, f"过少：{thin}")
    check("热门城市全部有区县", all(c in districts for c in hot),
          f"缺少：{[c for c in hot if c not in districts]}")
    check("历史产业园区仍可选",
          all(z in districts.get(c, []) for c, zs in {
              "苏州": ["工业园区", "高新区"], "成都": ["天府新区"], "武汉": ["东湖高新区"],
              "西安": ["曲江新区"], "郑州": ["郑东新区", "航空港区"], "重庆": ["两江新区"],
          }.items() for z in zs))

    errs: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(f"{FRONT}/login", wait_until="load", timeout=120000)
        page.get_by_placeholder("邮箱地址").fill(EMAIL)
        page.get_by_placeholder("密码").fill(PASSWORD)
        page.locator('button[type="submit"]').first.click()
        page.wait_for_function("() => location.pathname.includes('/dashboard')", timeout=90000)
        page.goto(f"{FRONT}/match", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)

        # ── 2. 全部城市：省 → 市 → 区县面板 ──
        print(f"\n── 城市区县面板全流程（{len(browse)} 个）──")
        for i, city in enumerate(browse, 1):
            province = province_of(city, provinces)
            expect = districts[city]
            enter_districts(page, province, city, provinces)
            labels = page.locator('[data-testid="match-city-district"]').all_inner_texts()
            labels = [x.strip() for x in labels]
            ok = labels == expect
            check(f"[{i}/{len(browse)}] {province}→{city} 区县 {len(labels)}/{len(expect)}",
                  ok, "" if ok else f"不一致：多 {[x for x in labels if x not in expect]} 少 {[x for x in expect if x not in labels]}")
            check(f"{city}：有「全市（不选区县）」",
                  page.locator('[data-testid="match-city-district-all"]').count() == 1)
            check(f"{city}：返回按钮显示城市",
                  city in page.locator(".match-city-back").inner_text())
            close_panel(page)

        # ── 3. 最长列表（重庆 39）不裁切 ──
        print("\n── 最长区县列表（重庆）──")
        enter_districts(page, "重庆", None, provinces)
        geo = page.evaluate(
            """() => {
                const right = document.querySelector('.match-city-right');
                const chips = [...document.querySelectorAll('[data-testid="match-city-district"]')];
                const box = right.getBoundingClientRect();
                const last = chips[chips.length - 1].getBoundingClientRect();
                return { overflow: right.scrollHeight > right.clientHeight + 1,
                         inside: last.bottom <= box.bottom + 1, count: chips.length };
            }"""
        )
        check("重庆 39 个区县全部可见（面板内滚动即可）", geo["count"] == 39, f"实际 {geo['count']}")
        check("最后一个区县未被裁切", not geo["overflow"] and geo["inside"], str(geo))
        close_panel(page)

        # ── 4. 写回与重开（代表类型）──
        print("\n── 写回 / 重开 ──")
        picks = [
            ("重庆", None, None),      # 直辖市：点省即进区县
            ("广东", "东莞", None),    # 不设区的地级市：下辖街镇
            ("浙江", "义乌", None),    # 县级市：下辖街镇
            ("甘肃", "兰州", None),    # 单城省份
            ("江苏", "苏州", "工业园区"),  # 历史产业园区值仍可写回
        ]
        for province, city, wanted in picks:
            enter_districts(page, province, city, provinces)
            target_city = city or province_of_city_first(province, provinces)
            chips = page.locator('[data-testid="match-city-district"]')
            if wanted:
                chips.filter(has_text=re.compile(rf"^{re.escape(wanted)}$")).first.click()
                expect_value = f"{target_city}·{wanted}"
            else:
                first = chips.first.inner_text().strip()
                chips.first.click()
                expect_value = f"{target_city}·{first}"
            page.wait_for_timeout(200)
            value = page.locator('[data-testid="match-city-trigger"]').inner_text().strip()
            check(f"{target_city} 选中区县写回「{expect_value}」", value == expect_value, f"实际「{value}」")
            wait_closed(page)

        # 重开恢复层级 + 「全市」退回市级
        enter_districts(page, "上海", None, provinces)
        page.locator('[data-testid="match-city-district"]').filter(
            has_text=re.compile(r"^浦东新区$")).first.click()
        wait_closed(page)
        open_panel(page)
        check("已选区县重开后仍停在区县面板",
              page.locator('[data-testid="match-city-districts"]').is_visible())
        pudong = page.locator('[data-testid="match-city-district"]').filter(
            has_text=re.compile(r"^浦东新区$")).first
        check("已选区县高亮", "active" in (pudong.get_attribute("class") or ""))
        check("省份高亮为上海",
              "active" in (page.locator(".match-city-province", has_text="上海").first.get_attribute("class") or ""))
        page.locator('[data-testid="match-city-district-all"]').click()
        wait_closed(page)
        value = page.locator('[data-testid="match-city-trigger"]').inner_text().strip()
        check("「全市」退回市级（值不含区县）", value == "上海", f"实际「{value}」")
        open_panel(page)
        check("市级值重开仍显示区县面板", page.locator('[data-testid="match-city-districts"]').is_visible())
        check("「全市」高亮",
              "active" in (page.locator('[data-testid="match-city-district-all"]').get_attribute("class") or ""))
        close_panel(page)

        # ── 5. 热门城市：chip 高亮 + 省份高亮同步 ──
        print(f"\n── 热门城市（{len(hot)} 个）──")
        for city in hot:
            province = province_of(city, provinces)
            open_panel(page)
            page.locator(".match-city-hot .match-city-chip", has_text=city).first.click()
            page.locator('[data-testid="match-city-districts"]').wait_for(state="visible", timeout=3000)
            chip_cls = page.locator(".match-city-hot .match-city-chip", has_text=city).first.get_attribute("class") or ""
            prov_cls = page.locator(".match-city-province", has_text=province).first.get_attribute("class") or ""
            check(f"热门 {city}：进入区县面板", page.locator('[data-testid="match-city-districts"]').count() == 1)
            check(f"热门 {city}：chip 高亮", "active" in chip_cls)
            check(f"热门 {city}：省份高亮同步", "active" in prov_cls)
            close_panel(page)

        # ── 6. 省份列表滚动到最后一个省份 ──
        print("\n── 省份列表滚动 ──")
        enter_districts(page, "西藏", None, provinces)
        check("滚动到西藏进入拉萨区县面板",
              "拉萨" in page.locator(".match-city-back").inner_text())
        page.locator('[data-testid="match-city-district-all"]').click()
        wait_closed(page)
        value = page.locator('[data-testid="match-city-trigger"]').inner_text().strip()
        check("拉萨「全市」写回市级值", value == "拉萨", f"实际「{value}」")

        # ── 7. 清除 ──
        open_panel(page)
        page.locator(".match-city-clear-all").click()
        page.wait_for_timeout(200)
        value = page.locator('[data-testid="match-city-trigger"]').inner_text().strip()
        check("清除后回到占位文案", "期望城市" in value, f"实际「{value}」")
        wait_closed(page)

        browser.close()

    print(f"\n错误：{errs[:3] if errs else '无'}")
    print(f"结果：{passed} passed, {failed} failed")
    return 1 if failed or errs else 0


def province_of_city_first(province: str, provinces: dict[str, list[str]]) -> str:
    return provinces[province][0]


if __name__ == "__main__":
    sys.exit(main())
