"""优化结果的积极反馈与鼓励文案（纯规则，确定性输出）。

原则
----
- **只基于真实差异**：每一条「亮点」都必须能从原简历 → 优化简历的实际变化中
  找到依据（新增技能数、量化要点数、补齐模块、匹配分区间）。不做无根据的夸奖。
- **确定性**：同一份简历多次打开得到同一句鼓励（用内容 hash 选句），
  避免刷新就换一句话造成「随机鸡汤」的廉价感，也让测试可断言。
- **不替代事实**：鼓励语只出现在结果页的情绪位，不写进简历正文。
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

#: 量化表达正则（与 scoring_engine 的判定口径保持一致，避免同一段文字两套结论）
_QUANT_RE = re.compile(
    r"\d+\s*%|\d+\s*(?:倍|万|亿|人|个|次|天|月|年|小时|分钟|吨|件|单)"
    r"|提升\s*\d+|降低\s*\d+|增长\s*\d+|节省\s*\d+|\d+k\b",
    re.IGNORECASE,
)

_ENCOURAGEMENTS = [
    "方向对了：这次改写把「你做过什么」变成了「你带来了什么」，HR 一眼能看懂价值。",
    "已经有竞争力了。接下来把最想被看到的一条经历挪到最前面，回复率还会再涨一截。",
    "这份简历现在能自己说话了——数字和结果都在替你做证明。",
    "别小看这次调整：同样的经历，换个讲法，筛选通过率就是不一样。",
    "看得出来你在认真打磨。投递时按岗位微调摘要，会比一份通投更有效。",
    "已经比大多数人认真了。剩下的交给节奏：小步投递、按反馈微调，很快会有回音。",
]

_NEXT_STEPS = [
    "下一步：挑 3 个最想去的岗位，用「岗位匹配罗盘」看看差距在哪，再针对性改一版。",
    "下一步：去「学习路线」补 1 个最关键的技能，简历和面试都会更有底气。",
    "下一步：用「模拟面试」把这份简历讲一遍，能讲顺的才算真的写好了。",
]


def _points_texts(resume: dict | None) -> list[str]:
    """收集简历里所有要点/描述文本（经历、项目、自我评价）。"""
    if not isinstance(resume, dict):
        return []
    texts: list[str] = []
    summary = resume.get("summary")
    if isinstance(summary, str) and summary.strip():
        texts.append(summary)
    for key in ("experience", "projects"):
        items = resume.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            for field in ("points", "description", "desc"):
                value = item.get(field)
                if isinstance(value, str):
                    texts.append(value)
                elif isinstance(value, list):
                    texts.extend(str(v) for v in value)
    return texts


def _skill_set(resume: dict | None) -> set[str]:
    if not isinstance(resume, dict):
        return set()
    skills = resume.get("skills")
    if isinstance(skills, str):
        return {s.strip().lower() for s in re.split(r"[,，、/\s]+", skills) if s.strip()}
    if isinstance(skills, list):
        return {str(s).strip().lower() for s in skills if str(s).strip()}
    return set()


def _quantified_count(resume: dict | None) -> int:
    return sum(1 for text in _points_texts(resume) if _QUANT_RE.search(text))


def _has_module(resume: dict | None, key: str) -> bool:
    if not isinstance(resume, dict):
        return False
    value = resume.get(key)
    return bool(value)


def _pick(pool: list[str], seed: str) -> str:
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return pool[int(digest[:8], 16) % len(pool)]


def _short(text: Any, limit: int = 14) -> str:
    """压缩单个技能名/短语，避免模型写的长句把亮点撑成一段话。"""
    value = str(text).strip().replace("\n", " ")
    for sep in ("：", ":", "（", "("):
        if sep in value:
            value = value.split(sep, 1)[0].strip() or value
    return value if len(value) <= limit else value[:limit].rstrip() + "…"


def _clip(text: str, limit: int = 72) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def build_result_feedback(
    original_json: dict | None,
    optimized_json: dict | None,
    match_score: int | None = None,
    seed: str = "",
) -> dict[str, Any]:
    """生成结果页的正反馈、鼓励语与下一步建议。

    返回 `{highlights: list[str], encouragement: str, next_step: str}`；
    highlights 至少 1 条（保底为「表达更凝练」），最多 4 条，按信息价值排序。
    """
    highlights: list[str] = []

    new_skills = _skill_set(optimized_json) - _skill_set(original_json)
    if len(new_skills) >= 2:
        names = sorted(new_skills)
        sample = "、".join(_short(n) for n in names[:3])
        more = " 等" if len(names) > 3 else ""
        highlights.append(f"技能覆盖更聚焦：新增 {len(names)} 个岗位关键词（{sample}{more}）")
    elif len(new_skills) == 1:
        highlights.append(f"补上了 1 个岗位关键词：{_short(next(iter(new_skills)))}")

    before_q = _quantified_count(original_json)
    after_q = _quantified_count(optimized_json)
    if after_q > before_q:
        highlights.append(f"量化成果变多了：{before_q} 条 → {after_q} 条，用数字替代了形容词")
    elif after_q >= 3:
        highlights.append(f"已有 {after_q} 条经历带量化结果，这是筛选时最容易被记住的部分")

    added_modules = [
        name
        for key, name in (("projects", "项目经历"), ("education", "教育背景"), ("summary", "个人总结"))
        if not _has_module(original_json, key) and _has_module(optimized_json, key)
    ]
    if added_modules:
        highlights.append(f"补齐了「{' / '.join(added_modules)}」，结构完整度提升")

    if isinstance(match_score, int) and match_score > 0:
        if match_score >= 80:
            highlights.append(f"与目标岗位的匹配度 {match_score} 分，已进入优先面试区间")
        elif match_score >= 65:
            highlights.append(f"匹配度 {match_score} 分，核心要求基本覆盖，补齐短板后更高")
        else:
            highlights.append(f"匹配度 {match_score} 分，先把岗位最看重的 1~2 项补上，提升会很快")

    if not highlights:
        highlights.append("表达更凝练了：重点前置、动词更强，同样的事实读起来更有分量")

    seed_text = seed or str((optimized_json or {}).get("summary") or "")[:40] or "resume"
    return {
        "highlights": [_clip(h) for h in highlights[:4]],
        "encouragement": _pick(_ENCOURAGEMENTS, seed_text),
        "next_step": _pick(_NEXT_STEPS, seed_text + ":next"),
    }


def build_version_stats(original_json: dict | None, optimized_json: dict | None) -> dict[str, int]:
    """版本对比用的客观指标（技能数 / 量化条数 / 要点条数）。"""
    points = _points_texts(optimized_json)
    return {
        "skill_count": len(_skill_set(optimized_json)),
        "quantified_count": _quantified_count(optimized_json),
        "point_count": len(points),
        "new_skill_count": len(_skill_set(optimized_json) - _skill_set(original_json)),
    }
