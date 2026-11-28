"""学习推荐路线服务：目标岗位 → 分阶段学习路径 + 视频/文章/课程资源。

可靠性设计
----------
1. **链接不信任 LLM**：优先按 `catalog_name` 回填内置资源库（`cert_catalog.py`）的
   官方链接；其次用白名单校验 LLM 给的 URL；都没有时生成本站搜索链接
   （B 站 / 知乎 / Coursera 的公开搜索页），**绝不编造具体视频或文章地址**。
2. **无 Key 可降级**：development 环境走规则化 mock（按岗位类型从资源库挑），
   页面结构一致，便于本地开发与 E2E；production 由 `ensure_mock_allowed` 抛错。
3. **结构兜底**：阶段数 1~5、每阶段资源 1~4、kind 白名单、标题去重，
   模型输出再乱也不会把页面撑坏。
"""
from __future__ import annotations

import json
import logging
from urllib.parse import quote

from app.config import settings
from app.prompts.learning_path import LEARNING_PATH_SYSTEM_PROMPT, LEARNING_PATH_USER_PROMPT
from app.services import ensure_mock_allowed, has_valid_api_key
from app.services.agent_optimizer import _call_with_retry, _get_client, _require_content
from app.services.cert_catalog import CERT_CATALOG
from app.services.cert_recommend import _safe_link, _strip_json_fences
from app.services.job_probe_rules import detect_job_type, job_type_label

logger = logging.getLogger(__name__)

MAX_STAGES = 5
MAX_RESOURCES_PER_STAGE = 4
MAX_TITLE_CHARS = 60
MAX_TEXT_CHARS = 220

#: 资源形式白名单 → 中文标签（前端也有一份，改这里记得同步）
RESOURCE_KINDS = {
    "video": "视频",
    "article": "文章",
    "course": "课程",
    "doc": "文档",
}

#: 搜索兜底链接（公开搜索页，非伪造内容页）
_SEARCH_ENDPOINTS = {
    "video": "https://search.bilibili.com/all?keyword=",
    "article": "https://www.zhihu.com/search?type=content&q=",
    "course": "https://www.coursera.org/search?query=",
    "doc": "https://developer.mozilla.org/zh-CN/search?q=",
}

#: 岗位类型 → 资源库分类（用于 mock 与 LLM 参考）
JOB_TYPE_CATEGORIES: dict[str, list[str]] = {
    "tech": ["IT互联网/云计算/开发运维", "数据/AI/算法", "测试/软件质量", "网络安全"],
    "physical": ["物流/供应链", "工程/建筑/制造"],
    "design": ["设计/创意", "市场/运营/电商"],
    "sales": ["市场/运营/电商", "人力资源/行政"],
    "ops": ["市场/运营/电商", "数据/AI/算法"],
    "finance": ["金融/财会"],
    "education": ["教育/法律/体制内", "语言/外贸"],
    "healthcare": ["医药/生物", "教育/法律/体制内"],
    "management": ["项目管理/产品", "人力资源/行政"],
    "general": ["教育/法律/体制内", "项目管理/产品", "IT互联网/云计算/开发运维"],
}

_CATALOG_BY_NAME = {str(it["name"]).strip(): it for it in CERT_CATALOG}


def _clip(value, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        text = text[:limit] + "…"
    return text


def _search_link(kind: str, title: str) -> str | None:
    endpoint = _SEARCH_ENDPOINTS.get(kind)
    if not endpoint or not title:
        return None
    return endpoint + quote(title)


def _match_catalog(name: str) -> dict | None:
    """按名称精确匹配；失败再做「目录名包含候选名」的单向包含匹配。"""
    if not name:
        return None
    exact = _CATALOG_BY_NAME.get(name.strip())
    if exact:
        return exact
    lowered = name.strip().lower()
    for item in CERT_CATALOG:
        catalog_name = str(item["name"]).lower()
        if lowered and (lowered in catalog_name or catalog_name in lowered):
            return item
    return None


def _normalize_resource(raw: dict, used_titles: set[str]) -> dict | None:
    if not isinstance(raw, dict):
        return None
    title = _clip(raw.get("title"), MAX_TITLE_CHARS)
    if not title or title in used_titles:
        return None

    kind = str(raw.get("kind") or "course").strip().lower()
    if kind not in RESOURCE_KINDS:
        kind = "course"

    # ① 资源库回填（最高优先级：官方链接 + 机构名可信）
    catalog_item = _match_catalog(str(raw.get("catalog_name") or title))
    if catalog_item:
        used_titles.add(title)
        return {
            "title": title,
            "kind": kind,
            "provider": str(catalog_item.get("issuer") or "").strip(),
            "link": catalog_item.get("link"),
            "source": "catalog",
            "is_cert": catalog_item.get("type") == "certificate",
            "why": _clip(raw.get("why") or catalog_item.get("desc"), MAX_TEXT_CHARS),
            "free": bool(raw.get("free", catalog_item.get("type") == "course")),
        }

    # ② 白名单校验 LLM 给的链接
    link = _safe_link(raw.get("link"))
    used_titles.add(title)
    if link:
        return {
            "title": title,
            "kind": kind,
            "provider": _clip(raw.get("provider"), 40),
            "link": link,
            "source": "web",
            "is_cert": False,
            "why": _clip(raw.get("why"), MAX_TEXT_CHARS),
            "free": bool(raw.get("free", False)),
        }

    # ③ 搜索兜底：给公开搜索页，不编造内容地址
    return {
        "title": title,
        "kind": kind,
        "provider": _clip(raw.get("provider"), 40),
        "link": _search_link(kind, title),
        "source": "search",
        "is_cert": False,
        "why": _clip(raw.get("why"), MAX_TEXT_CHARS),
        "free": bool(raw.get("free", False)),
    }


def normalize_learning_path(data: dict, job_type: str, job_json: dict | None = None) -> dict:
    """清洗 LLM/规则输出，保证前端拿到的结构稳定可用。"""
    resolved_type = job_type if job_type in JOB_TYPE_CATEGORIES else detect_job_type(job_json)

    readiness_raw = data.get("readiness") if isinstance(data.get("readiness"), dict) else {}
    readiness = {
        "level": _clip(readiness_raw.get("level") or "进阶", 12),
        "summary": _clip(readiness_raw.get("summary"), MAX_TEXT_CHARS),
        "strengths": [_clip(s, 80) for s in (readiness_raw.get("strengths") or []) if str(s).strip()][:4],
        "gaps": [_clip(s, 80) for s in (readiness_raw.get("gaps") or []) if str(s).strip()][:4],
    }

    used_titles: set[str] = set()
    stages: list[dict] = []
    raw_stages = data.get("stages") if isinstance(data.get("stages"), list) else []
    for idx, raw_stage in enumerate(raw_stages[:MAX_STAGES]):
        if not isinstance(raw_stage, dict):
            continue
        title = _clip(raw_stage.get("title"), MAX_TITLE_CHARS)
        if not title:
            continue
        resources: list[dict] = []
        for raw_res in (raw_stage.get("resources") or [])[:MAX_RESOURCES_PER_STAGE]:
            normalized = _normalize_resource(raw_res, used_titles)
            if normalized:
                resources.append(normalized)
        stages.append(
            {
                "index": len(stages) + 1,
                "title": title,
                "goal": _clip(raw_stage.get("goal"), MAX_TEXT_CHARS),
                "duration": _clip(raw_stage.get("duration") or "1~2 周", 20),
                "checkpoint": _clip(raw_stage.get("checkpoint"), MAX_TEXT_CHARS),
                "cert_focus": _clip(raw_stage.get("cert_focus"), 40),
                "resources": resources,
            }
        )

    if not stages:
        return _mock_learning_path(job_type=resolved_type, job_json=job_json)

    return {
        "job_type": resolved_type,
        "job_type_label": job_type_label(resolved_type),
        "target_role": _clip(data.get("target_role"), 60) or job_type_label(resolved_type),
        "readiness": readiness,
        "stages": stages,
        "cert_focuses": _collect_cert_focuses(stages),
        "source": data.get("source") or "ai",
    }


def _collect_cert_focuses(stages: list[dict]) -> list[str]:
    focuses: list[str] = []
    for stage in stages:
        focus = str(stage.get("cert_focus") or "").strip()
        if focus and focus not in focuses:
            focuses.append(focus)
        for res in stage.get("resources") or []:
            if res.get("is_cert"):
                name = str(res.get("title") or "").strip()
                if name and name not in focuses:
                    focuses.append(name)
    return focuses[:6]


# ── mock / 规则化降级 ────────────────────────────────────────────


#: 岗位类型 → 资源偏好词（同分类内优先展示更贴岗位的资源）
JOB_TYPE_PREFERRED_TERMS: dict[str, tuple[str, ...]] = {
    "physical": ("特种作业", "安全员", "工业机器人", "物流", "供应链", "操作", "维护", "仓储"),
    "tech": ("云", "开发", "Kubernetes", "Python", "Java", "算法", "数据", "测试", "安全", "架构"),
    "design": ("设计", "UX", "UI", "Figma", "Adobe", "作品集"),
    "sales": ("营销", "电商", "客户", "商务"),
    "ops": ("运营", "营销", "数据", "电商", "新媒体"),
    "finance": ("会计", "CPA", "ACCA", "税务", "金融", "审计"),
    "education": ("教师", "教资", "课程", "MOOC", "普通话"),
    "healthcare": ("医师", "药师", "GMP", "护理"),
    "management": ("项目管理", "PMP", "人力资源", "敏捷"),
    "general": ("课程", "入门", "MOOC"),
}


def _catalog_pool(job_type: str, limit: int = 8) -> list[dict]:
    categories = JOB_TYPE_CATEGORIES.get(job_type) or JOB_TYPE_CATEGORIES["general"]
    pool = [it for it in CERT_CATALOG if it.get("category") in categories]
    preferred = JOB_TYPE_PREFERRED_TERMS.get(job_type, ())
    if preferred:
        # 稳定排序：命中偏好词的排前面，其余保持原顺序（不改变资源库本身）
        pool.sort(key=lambda it: 0 if any(term in str(it.get("name")) for term in preferred) else 1)
    # 证书与课程交替取，保证路线里既有体系化课程也有可考证书
    certs = [it for it in pool if it.get("type") == "certificate"]
    courses = [it for it in pool if it.get("type") == "course"]
    merged: list[dict] = []
    for i in range(max(len(certs), len(courses))):
        if i < len(certs):
            merged.append(certs[i])
        if i < len(courses):
            merged.append(courses[i])
    return merged[:limit]


def _mock_learning_path(job_type: str, job_json: dict | None = None) -> dict:
    """无 LLM 时的规则化路线：按岗位类型从资源库组合 3 阶段。"""
    resolved = job_type if job_type in JOB_TYPE_CATEGORIES else detect_job_type(job_json)
    label = job_type_label(resolved)
    pool = _catalog_pool(resolved)
    certs = [it for it in pool if it.get("type") == "certificate"]
    courses = [it for it in pool if it.get("type") == "course"]
    # 部分岗位分类（如物流/工程）资源库里只有证书，没有课程：
    # 用通用学习平台补位，保证每阶段既有系统课也有可速查的视频/文章
    for name in ("中国大学 MOOC", "国家高等教育智慧教育平台", "哈佛 CS50 计算机导论"):
        item = _CATALOG_BY_NAME.get(name)
        if item and item not in courses:
            courses.append(item)

    def res(item: dict, kind: str, why: str) -> dict:
        return {
            "title": _clip(item["name"], MAX_TITLE_CHARS),
            "kind": kind,
            "provider": str(item.get("issuer") or ""),
            "link": item.get("link"),
            "source": "catalog",
            "is_cert": item.get("type") == "certificate",
            "why": _clip(why or item.get("desc"), MAX_TEXT_CHARS),
            "free": item.get("type") == "course",
        }

    def searched(title: str, kind: str, provider: str, why: str) -> dict:
        return {
            "title": _clip(title, MAX_TITLE_CHARS),
            "kind": kind,
            "provider": provider,
            "link": _search_link(kind, title),
            "source": "search",
            "is_cert": False,
            "why": _clip(why, MAX_TEXT_CHARS),
            "free": True,
        }

    stages: list[dict] = [
        {
            "index": 1,
            "title": "打地基：补齐岗位硬门槛",
            "goal": f"把{label}最基础的准入条件与术语补齐，能看懂岗位 JD 的每一句话",
            "duration": "2~3 周",
            "checkpoint": "能用自己的话解释岗位核心职责，并说清自己已具备哪几条",
            "cert_focus": certs[0]["name"] if certs else "",
            "resources": [
                res(courses[0], "course", "体系化课程，先把行业通用语言建立起来") if courses else None,
                res(certs[0], "course", "先把报考条件与考试大纲看清楚，避免走弯路") if certs else None,
                searched(f"{label} 岗位入门导论", "video", "公开视频平台", "先看 3~5 个从业者视角的视频，判断自己是否真的了解这份工作"),
            ],
        },
        {
            "index": 2,
            "title": "练手感：做出一件能讲的作品",
            "goal": "用一个真实小项目/案例把知识变成可验证的成果，面试时有话可讲",
            "duration": "3~4 周",
            "checkpoint": "产出一份可展示的成果（项目、报告、作品集或案例复盘）",
            "cert_focus": certs[1]["name"] if len(certs) > 1 else "",
            "resources": [
                res(courses[1] if len(courses) > 1 else courses[0], "course", "跟着课程做一个完整练手项目") if courses else None,
                searched(f"{label} 实操案例拆解", "article", "公开技术社区", "看别人怎么把过程讲成结果，照着改自己的表达"),
            ],
        },
        {
            "index": 3,
            "title": "拿凭证：把能力固化成证书 / 作品集",
            "goal": "用一张证书或一份整理好的作品集，让招聘方快速相信你的能力",
            "duration": "4~8 周",
            "checkpoint": "完成报名并进入备考/整理阶段，简历上能写「在考」或已拿证",
            "cert_focus": certs[2]["name"] if len(certs) > 2 else (certs[0]["name"] if certs else ""),
            "resources": [
                res(certs[2] if len(certs) > 2 else certs[0], "course", "含金量明确、报考门槛适中的证书，优先拿下") if certs else None,
                searched(f"{label} 高频面试题", "article", "公开面经", "把学习成果翻译成面试官听得懂的答案"),
                searched(f"{label} 面试实战模拟", "video", "公开视频平台", "跟着真实面试录像练表达，减少临场失误"),
            ],
        },
    ]

    cleaned: list[dict] = []
    for stage in stages:
        stage["resources"] = [r for r in stage["resources"] if r]
        cleaned.append(stage)

    return {
        "job_type": resolved,
        "job_type_label": label,
        "target_role": label,
        "readiness": {
            "level": "进阶",
            "summary": f"当前为规则化学习路线（AI 服务未启用），按{label}的通用成长路径给出三阶段建议。",
            "strengths": [],
            "gaps": [],
        },
        "stages": cleaned,
        "cert_focuses": _collect_cert_focuses(cleaned),
        "source": "rule",
    }


# ── 入口 ────────────────────────────────────────────────────────


def _catalog_digest(limit: int = 60) -> str:
    """压缩资源库：一行一条，供模型挂靠（避免模型自己拼链接）。"""
    lines = []
    for it in CERT_CATALOG[:limit]:
        type_label = "证书" if it.get("type") == "certificate" else "课程"
        lines.append(f"- {it['name']}｜{type_label}｜{it.get('issuer', '')}")
    return "\n".join(lines)


async def generate_learning_path(
    resume_json: dict,
    job_json: dict | None = None,
    job_type: str | None = None,
) -> dict:
    """生成学习路线（返回已清洗结构）。"""
    resolved = job_type if job_type in JOB_TYPE_CATEGORIES else detect_job_type(job_json)

    if not has_valid_api_key():
        ensure_mock_allowed("学习路线")
        return _mock_learning_path(resolved, job_json)

    resume_str = json.dumps(resume_json, ensure_ascii=False, indent=2)[:8000]
    job_str = json.dumps(job_json, ensure_ascii=False, indent=2)[:5000] if job_json else "（未提供具体 JD，按岗位类型生成）"

    try:
        resp = await _call_with_retry(
            _get_client(),
            task="学习路线",
            max_attempts=2,
            model=settings.LLM_MODEL_TEXT,
            messages=[
                {
                    "role": "system",
                    "content": LEARNING_PATH_SYSTEM_PROMPT.format(
                        job_type_label=job_type_label(resolved),
                        catalog=_catalog_digest(),
                    ),
                },
                {
                    "role": "user",
                    "content": LEARNING_PATH_USER_PROMPT.format(
                        job_type_label=job_type_label(resolved),
                        transition_hint=(
                            "（已提供具体 JD，以 JD 要求为准）"
                            if job_json
                            else "（用户未提供 JD，但已明确选择该岗位类型：请按该类型规划，可与简历当前职位不同；跨行业时给出转岗补救路径）"
                        ),
                        resume_json=resume_str,
                        job_json=job_str,
                    ),
                },
            ],
            response_format={"type": "json_object"},
            max_tokens=3600,
            timeout=240.0,
        )
        content = _require_content(resp, "学习路线")
        data = json.loads(_strip_json_fences(content))
        if not isinstance(data, dict):
            raise ValueError("AI 返回格式异常")
        data.setdefault("source", "ai")
        return normalize_learning_path(data, resolved, job_json)
    except Exception as e:  # noqa: BLE001 —— 模型不可用时降级到规则路线，页面仍可用
        logger.warning("学习路线生成失败，降级规则路线: %s", e)
        fallback = _mock_learning_path(resolved, job_json)
        fallback["notice"] = "AI 路线生成暂时不可用，已为你展示通用的三阶段路线。"
        return fallback
