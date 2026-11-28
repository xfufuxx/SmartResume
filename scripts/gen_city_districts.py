"""从离线行政区划数据集生成前端「城市 → 区县」映射（frontend/src/lib/cities-data.ts）。

用法：
    .venv/Scripts/python.exe scripts/gen_city_districts.py          # 生成/覆盖
    .venv/Scripts/python.exe scripts/gen_city_districts.py --check   # 只校验是否最新

数据源：
- scripts/data/china-pca.json          省 → 市 → 区县（china-division v2.7.0，国家统计局口径）
- 县级市（如义乌）数据集只到「市」这一级，其下辖区镇取自同一数据集的 streets.csv，
  见 COUNTY_LEVEL_CITIES（数值固定、随数据源一起演进）。

生成规则：
1. 城市清单以 frontend/src/lib/cities.ts 的 PROVINCE_CITIES 为准，保证两者不会漂移；
2. 直辖市取「市辖区」+「县」全部区县（重庆 38 个）；
3. 自治州 / 地区 / 盟 按前缀匹配（大理 → 大理白族自治州）；
4. 追加 FUNCTIONAL_ZONES 中的产业园区 / 新区——它们不是行政区，但招聘场景高频，
   且是历史版本已经提供过的选项，删掉会让老用户已选值失效。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CITIES_TS = ROOT / "frontend/src/lib/cities.ts"
DATA_JSON = ROOT / "scripts/data/china-pca.json"
OUT_TS = ROOT / "frontend/src/lib/cities-data.ts"

# 县级市：数据集只有市一级，用同源 streets.csv 的下辖街镇补第三级
COUNTY_LEVEL_CITIES: dict[str, list[str]] = {
    "义乌": [
        "稠城街道", "江东街道", "稠江街道", "北苑街道", "后宅街道", "城西街道",
        "廿三里街道", "福田街道", "佛堂镇", "赤岸镇", "义亭镇", "上溪镇", "苏溪镇", "大陈镇",
    ],
}

# 非行政区的产业园区 / 新区（历史版本已提供，保留兼容；排在行政区之后）
FUNCTIONAL_ZONES: dict[str, list[str]] = {
    "苏州": ["工业园区", "高新区"],
    "成都": ["高新区", "天府新区"],
    "武汉": ["东湖高新区"],
    "西安": ["高新区", "曲江新区"],
    "重庆": ["两江新区"],
    "郑州": ["郑东新区", "高新区", "航空港区"],
    "合肥": ["高新区", "经开区"],
    "济南": ["高新区"],
    "大连": ["高新园区"],
}

# 国家统计局口径把各类「开发区 / 示范区 / 管理区 / 新区」也列在区县一级，
# 名称冗长（如「新乡市平原城乡一体化示范区」）且大多与其所在行政区重叠，招聘场景无用：
# 一律剔除，只保留下方白名单里的真行政区与 FUNCTIONAL_ZONES 里人工挑选的高频功能区。
DEV_ZONE_RE = re.compile(r"(开发区|示范区|管理区|园区|实验区|食品区)$")
KEEP_NEW_AREAS = {"浦东新区", "滨海新区", "两江新区", "沈北新区"}

HEADER = """/* 自动生成，请勿手改 —— 由 scripts/gen_city_districts.py 从
 * scripts/data/china-pca.json（china-division v2.7.0，国家统计局行政区划）生成。
 * 覆盖 PROVINCE_CITIES 中全部城市的区县/县级市，另含少量高频产业园区（见生成脚本）。 */

export const CITY_DISTRICTS: Record<string, string[]> = {
"""


def load_city_list() -> dict[str, list[str]]:
    """从 cities.ts 解析 PROVINCE_CITIES，避免城市清单与区县表两处维护。"""
    text = CITIES_TS.read_text(encoding="utf-8")
    m = re.search(r"export const PROVINCE_CITIES[^=]*=\s*\[(.*?)\n\]", text, re.DOTALL)
    if not m:
        raise SystemExit("未在 cities.ts 中找到 PROVINCE_CITIES")
    out: dict[str, list[str]] = {}
    for province, arr in re.findall(
        r"province:\s*'([^']+)',\s*cities:\s*\[([^\]]*)\]", m.group(1)
    ):
        out[province] = re.findall(r"'([^']+)'", arr)
    return out


def resolve_province(data: dict, short: str) -> str:
    """短名（广东）→ 数据集全名（广东省 / 广西壮族自治区）。"""
    hits = [k for k in data if k.startswith(short)]
    if len(hits) != 1:
        raise SystemExit(f"省份 {short} 在数据集中匹配到 {hits}")
    return hits[0]


def _merge(node) -> list[str]:
    return [x for group in node.values() for x in group] if isinstance(node, dict) else list(node)


def areas_of(data: dict, province_full: str, city: str) -> list[str]:
    cities = data[province_full]
    if province_full == f"{city}市" and "市辖区" in cities:  # 直辖市
        return _merge(cities)
    for key in (f"{city}市", city):
        node = cities.get(key)
        if node is None:
            continue
        if isinstance(node, dict):  # 直辖市：{"市辖区": [...], "县": [...]}
            return [x for group in node.values() for x in group]
        return list(node)
    for key, node in cities.items():  # 自治州 / 地区 / 盟
        if key.startswith(city):
            return [x for group in node.values() for x in group] if isinstance(node, dict) else list(node)
    raise SystemExit(f"数据集缺少城市：{province_full}/{city}")


def normalize(city: str, districts: list[str]) -> list[str]:
    """剔除开发区类条目、去掉区县名前重复的城市名，再按原序去重。

    - 「苏州工业园区」→「工业园区」；「长沙县」不动（只处理园区 / 新区 / 港区）
    - 开发区 / 示范区 / 管理区等非行政区直接丢弃（见 DEV_ZONE_RE）
    """
    out: list[str] = []
    for d in districts:
        if DEV_ZONE_RE.search(d):
            continue
        if d.endswith("新区") and d not in KEEP_NEW_AREAS:
            continue
        name = d
        if name.startswith(city) and name.endswith(("园区", "新区", "港区")):
            name = name[len(city):]
        if name not in out:
            out.append(name)
    return out


def build() -> dict[str, list[str]]:
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    result: dict[str, list[str]] = {}
    for short_province, cities in load_city_list().items():
        full = resolve_province(data, short_province)
        for city in cities:
            if city in COUNTY_LEVEL_CITIES:
                districts = list(COUNTY_LEVEL_CITIES[city])
            else:
                districts = normalize(city, areas_of(data, full, city))
            extra = [z for z in FUNCTIONAL_ZONES.get(city, []) if z not in districts]
            result[city] = districts + extra
    return result


def render(mapping: dict[str, list[str]]) -> str:
    lines = [HEADER]
    for city, districts in mapping.items():
        lines.append(f"  {city}: [\n")
        for i in range(0, len(districts), 8):
            chunk = ", ".join(f"'{d}'" for d in districts[i:i + 8])
            lines.append(f"    {chunk},\n")
        lines.append("  ],\n")
    lines.append("}\n")
    return "".join(lines)


def main() -> int:
    mapping = build()
    content = render(mapping)
    check = "--check" in sys.argv
    if check:
        current = OUT_TS.read_text(encoding="utf-8") if OUT_TS.exists() else ""
        if current != content:
            print("cities-data.ts 与数据源不一致，请重新运行本脚本")
            return 1
        print(f"cities-data.ts 已是最新（{len(mapping)} 个城市）")
        return 0
    OUT_TS.write_text(content, encoding="utf-8", newline="\n")
    total = sum(len(v) for v in mapping.values())
    counts = sorted(mapping.items(), key=lambda kv: -len(kv[1]))[:5]
    print(f"已生成 {OUT_TS.relative_to(ROOT)}：{len(mapping)} 个城市 / {total} 个区县")
    print("区县最多：" + "、".join(f"{c}({len(d)})" for c, d in counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
