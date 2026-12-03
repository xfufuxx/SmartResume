import uuid
import json
import os
import logging
import asyncio
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

from app.database import get_db
from app.core.deps import get_current_user, get_redis, RateLimiter, _get_redis_client
from app.core.errors import app_err
from app.models.user import User
from app.models.resume import Resume
from app.models.job_image import JobImage
from app.models.optimized_resume import OptimizedResume
from app.schemas.optimization import (
    OptimizeRequest, OptimizeResponse, MatchAnalysis, DiffResponse,
    SatisfactionFeedbackRequest, QuickOptimizeRequest, RenderRequest, RenderTextRequest,
    UpdateContentRequest, SaveLayoutRequest, ExportLayoutRequest, TemplateUpdateRequest,
    ThemeUpdateRequest, QrCodeUpdateRequest,
    ChangeReviewResponse, ChangeApplyRequest,
)
from app.services.agent_optimizer import analyze_match, optimize_resume, generate_changes_description
from app.services.encouragement import build_result_feedback, build_version_stats
from app.services.job_probe_rules import (
    build_probe_questions,
    detect_job_type,
    format_probe_context,
    sanitize_answers,
)
from app.services.change_review import apply_decisions, compute_changes
from app.services.optimized_record_cleanup import detach_optimized_record_refs
from app.services.task_recovery import OPTIMIZE_STALE_SECONDS, is_stale
from app.services.storage import storage
from app.services.pdf_styler import _generate_styled_or_fallback, STRATEGY_TEMPLATES

# ── 可视化思考过程：优化任务的阶段清单 ──────────────────────────────
# 前端据此画一条「排队 → 匹配分析 → 内容改写 → 修改说明 → 生成 PDF → 完成」的流程轴，
# 每个阶段带一句"AI 此刻在想什么"的说明，让等待过程可感知（而非只看一个转圈）。
OPTIMIZE_STAGE_PENDING = "pending"
OPTIMIZE_STEPS = [
    {"key": "pending",  "title": "准备任务",   "think": "正在校验简历与岗位信息，准备送进分析流水线。"},
    {"key": "match",    "title": "匹配分析",   "think": "逐条比对简历与岗位要求，定位能力缺口与可加分项。"},
    {"key": "rewrite",  "title": "内容改写",   "think": "围绕缺口重写经历与技能描述，把关键词落进真实项目里。"},
    {"key": "changes",  "title": "生成说明",   "think": "整理每一处改动的原因，生成可核对的修改清单。"},
    {"key": "pdf",      "title": "生成 PDF",   "think": "套用所选版式排版，输出可投递的成品文件。"},
    {"key": "done",     "title": "完成",       "think": "已归档，可查看前后对比并继续微调。"},
]

# 直接渲染（跳过 AI 优化）任务用的短流程
OPTIMIZE_RENDER_STEPS = [
    {"key": "pending", "title": "准备任务",  "think": "正在读取简历内容，准备排入渲染队列。"},
    {"key": "pdf",     "title": "生成 PDF",  "think": "套用选定版式排版，输出可投递的成品文件。"},
    {"key": "done",    "title": "完成",      "think": "文件已生成，可直接下载。"},
]

from app.services.template_meta import TEMPLATE_META, is_registered, resolve_template_id

import redis.asyncio as aioredis

router = APIRouter()
TZ_UTC8 = timezone(timedelta(hours=8))

CATEGORIES = ["产品", "开发", "运营", "设计", "市场", "销售", "其他"]

# 优化接口速率限制：每用户每分钟最多 3 次
_optimize_limiter = RateLimiter(max_requests=3, window_seconds=60)


def _to_response(r: OptimizedResume) -> OptimizeResponse:
    # 情绪价值与版本指标：纯规则、无额外 LLM 调用；老记录同样有值
    feedback = build_result_feedback(
        r.original_json, r.optimized_json, r.match_score, seed=r.id
    )
    stats = build_version_stats(r.original_json, r.optimized_json)
    return OptimizeResponse(
        id=r.id, resume_id=r.resume_id, job_image_id=r.job_image_id,
        optimized_json=r.optimized_json, original_json=r.original_json,
        layout_json=r.layout_json,
        template=r.template,
        theme_config=r.theme_config,
        changes_description=r.changes_description, custom_instructions=r.custom_instructions,
        pdf_url=r.pdf_url, match_score=r.match_score,
        job_title=r.job_title, company=r.company, category=r.category,
        thumbnail_url=r.thumbnail_url, is_favorite=r.is_favorite,
        satisfaction_score=r.satisfaction_score, feedback_text=r.feedback_text,
        parent_record_id=r.parent_record_id, refine_count=r.refine_count,
        deleted_at=r.deleted_at, status=r.status, created_at=r.created_at,
        highlights=feedback["highlights"],
        encouragement=feedback["encouragement"],
        next_step=feedback["next_step"],
        version_stats=stats,
    )


@router.post("/", response_model=OptimizeResponse)
async def optimize(
    body: OptimizeRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    _rl: None = Depends(_optimize_limiter),
):
    resume_result = await db.execute(
        select(Resume).where(Resume.id == body.resume_id, Resume.user_id == user.id)
    )
    resume = resume_result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    job_result = await db.execute(
        select(JobImage).where(JobImage.id == body.job_image_id, JobImage.user_id == user.id)
    )
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job image not found")

    if not resume.parsed_json or not job.parsed_job_json:
        raise app_err("PARSE_BEFORE_OPTIMIZE")

    job_title = job.parsed_job_json.get("title", "")
    company = job.parsed_job_json.get("company", "")
    category = _guess_category(job_title)

    match_result = await analyze_match(resume.parsed_json, job.parsed_job_json)
    # 优化前问答 → 提示词片段（按该岗位的题目白名单过滤，未知 key 一律丢弃）
    probe_context = None
    if body.probe_answers:
        probe = build_probe_questions(job.parsed_job_json)
        probe_context = format_probe_context(body.probe_answers, probe) or None
    optimized = await optimize_resume(
        resume.parsed_json, job.parsed_job_json,
        match_result.get("rewrite_strategy", {}),
        body.custom_instructions,
        probe_context,
    )
    changes = await generate_changes_description(resume.parsed_json, optimized)

    # 用户显式选定模板时传入（含 jinja2/html/latex/preserve 方案名）；
    # 未选则保持 None —— 让 _generate_styled_or_fallback 走「版式保留优先」自动链
    template_choice = (body.template or "").strip()
    template = (
        resolve_template_id(template_choice, extra_allowed=STRATEGY_TEMPLATES)
        if template_choice
        else None
    )

    # ── 生成 PDF（显式模板优先；未选则版式保留优先，逐层回退） ──
    pdf_bytes = await _generate_styled_or_fallback(
        resume, optimized, job.parsed_job_json, body.custom_instructions, template
    )
    pdf_key = f"optimized/{user.id}/{uuid.uuid4()}.pdf"
    pdf_url = await storage.upload_bytes(pdf_bytes, pdf_key, "application/pdf")

    opt_record = OptimizedResume(
        user_id=user.id, resume_id=resume.id, job_image_id=job.id,
        original_json=resume.parsed_json, optimized_json=optimized,
        match_score=match_result.get("match_score"), pdf_url=pdf_url,
        changes_description=changes, custom_instructions=body.custom_instructions,
        job_title=job_title or None, company=company or None, category=category,
        thumbnail_url=job.image_url, status="completed",
        template=template,
    )
    db.add(opt_record)
    await db.flush()
    await db.refresh(opt_record)
    await db.commit()

    resp = _to_response(opt_record)
    resp.match_analysis = MatchAnalysis(
        match_score=match_result.get("match_score", 0),
        strengths=match_result.get("strengths", []),
        gaps=match_result.get("gaps", []),
        rewrite_strategy=match_result.get("rewrite_strategy", {}),
    )
    return resp


@router.get("/", response_model=list[OptimizeResponse])
async def list_optimizations(
    q: str = Query("", description="搜索关键词"),
    category: str = Query("", description="分类筛选"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(OptimizedResume).where(
        OptimizedResume.user_id == user.id,
        OptimizedResume.deleted_at.is_(None),
    ).order_by(OptimizedResume.created_at.desc())

    if category and category != "全部":
        stmt = stmt.where(OptimizedResume.category == category)

    result = await db.execute(stmt)
    records = result.scalars().all()

    if q:
        q_lower = q.lower()
        records = [
            r for r in records
            if (r.job_title and q_lower in r.job_title.lower())
            or (r.company and q_lower in r.company.lower())
            or (r.changes_description and q_lower in r.changes_description.lower())
        ]

    return [_to_response(r) for r in records]


@router.get("/categories")
async def list_categories(
    user: User = Depends(get_current_user),
):
    return CATEGORIES


@router.get("/favorites", response_model=list[OptimizeResponse])
async def list_favorites(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(
            OptimizedResume.user_id == user.id,
            OptimizedResume.is_favorite == True,
            OptimizedResume.deleted_at.is_(None),
        ).order_by(OptimizedResume.created_at.desc())
    )
    return [_to_response(r) for r in result.scalars().all()]


@router.post("/{opt_id}/favorite")
async def toggle_favorite(
    opt_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="记录不存在")
    record.is_favorite = not record.is_favorite
    await db.commit()
    return {"is_favorite": record.is_favorite}


@router.get("/trash", response_model=list[OptimizeResponse])
async def list_trash(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(
            OptimizedResume.user_id == user.id,
            OptimizedResume.deleted_at.isnot(None),
        ).order_by(OptimizedResume.deleted_at.desc())
    )
    return [_to_response(r) for r in result.scalars().all()]


@router.post("/{opt_id}/trash")
async def soft_delete(
    opt_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="记录不存在")
    record.deleted_at = datetime.now(TZ_UTC8)
    record.is_favorite = False
    await db.commit()
    return {"detail": "已移至回收站"}


@router.post("/{opt_id}/restore")
async def restore(
    opt_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="记录不存在")
    record.deleted_at = None
    await db.commit()
    return {"detail": "已恢复"}


@router.delete("/{opt_id}")
async def permanent_delete(
    opt_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="记录不存在")
    if record.pdf_url:
        await storage.delete(record.pdf_url)
    # 先解除 feedbacks / batch_optimizations / 子记录 parent 对该记录的引用，再删除，避免 FK 违规 500
    await detach_optimized_record_refs(db, [record.id])
    await db.delete(record)
    await db.commit()
    return {"detail": "已永久删除"}


@router.get("/diff", response_model=DiffResponse)
async def diff_versions(
    id1: str = Query(...),
    id2: str = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(
            OptimizedResume.id.in_([id1, id2]),
            OptimizedResume.user_id == user.id,
        )
    )
    records = {r.id: r for r in result.scalars().all()}
    a = records.get(id1)
    b = records.get(id2)
    if not a or not b:
        raise HTTPException(status_code=404, detail="记录不存在")

    diff_summary = _compute_diff_summary(a, b)
    return DiffResponse(record_a=_to_response(a), record_b=_to_response(b), diff_summary=diff_summary)


# ── 我的信息：从个人中心 saved_texts 一键优化 ──

@router.post("/quick")
async def optimize_quick(
    body: QuickOptimizeRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    redis: aioredis.Redis = Depends(get_redis),
    _rl: None = Depends(_optimize_limiter),
):
    """一键优化：使用个人中心中保存的简历文本和岗位文本直接优化"""
    if not body.resume_text or not body.resume_text.strip():
        raise HTTPException(status_code=400, detail="简历文本不能为空")
    if not body.job_text or not body.job_text.strip():
        raise HTTPException(status_code=400, detail="岗位文本不能为空")

    task_id = str(uuid.uuid4())
    task_key = f"optimize_task:{task_id}"

    await redis.setex(task_key, _TASK_TTL, json.dumps({
        "status": "pending",
        "progress": "正在解析文本...",
        "user_id": user.id,
        "created_at": datetime.now(TZ_UTC8).isoformat(),
        "updated_at": datetime.now(TZ_UTC8).isoformat(),
    }))

    _spawn_task(task_id, _run_optimize_task_from_text(
        task_id, user.id, body.resume_text, body.job_text, body.custom_instructions, body.template
    ))

    return {"task_id": task_id, "status": "pending"}


@router.get("/probe")
async def get_optimize_probe(
    job_image_id: str = Query(..., description="目标岗位 ID"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """优化前针对性提问：按岗位类型动态生成（规则驱动，零 LLM、不耗额度）。

    前端在提交优化前调用；用户可跳过，跳过时优化行为与旧版一致。
    """
    job_result = await db.execute(
        select(JobImage).where(JobImage.id == job_image_id, JobImage.user_id == user.id)
    )
    job = job_result.scalar_one_or_none()
    if not job:
        raise app_err("JOB_NOT_FOUND")
    job_json = job.parsed_job_json or {}
    probe = build_probe_questions(job_json)
    probe["job_title"] = job_json.get("title") or getattr(job, "user_remark", "") or ""
    probe["job_type"] = probe.get("job_type") or detect_job_type(job_json)
    return probe


@router.get("/versions")
async def list_resume_versions(
    resume_id: str = Query(..., description="简历 ID"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """同一份简历的多个岗位版本（版本对比页数据源）。

    返回客观指标与两条亮点，前端并排对比；`recommended_id` 为匹配分最高的版本
    （仅作参考，用户仍可自行选择投递）。
    """
    resume_result = await db.execute(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    )
    if not resume_result.scalar_one_or_none():
        raise app_err("RESUME_NOT_FOUND")

    rows = (
        await db.execute(
            select(OptimizedResume)
            .where(
                OptimizedResume.user_id == user.id,
                OptimizedResume.resume_id == resume_id,
                OptimizedResume.deleted_at.is_(None),
            )
            .order_by(OptimizedResume.created_at.desc())
            .limit(30)
        )
    ).scalars().all()

    versions = []
    recommended_id = None
    best_score = -1
    for record in rows:
        feedback = build_result_feedback(
            record.original_json, record.optimized_json, record.match_score, seed=record.id
        )
        stats = build_version_stats(record.original_json, record.optimized_json)
        if isinstance(record.match_score, int) and record.match_score > best_score:
            best_score = record.match_score
            recommended_id = record.id
        versions.append(
            {
                "id": record.id,
                "job_title": record.job_title,
                "company": record.company,
                "category": record.category,
                "match_score": record.match_score,
                "created_at": record.created_at.isoformat() if record.created_at else None,
                "thumbnail_url": record.thumbnail_url,
                "template": record.template,
                "pdf_url": record.pdf_url,
                "status": record.status,
                "highlights": feedback["highlights"][:2],
                "version_stats": stats,
                "summary": (record.optimized_json or {}).get("summary", "")[:160],
                "skills": [
                    str(s) for s in ((record.optimized_json or {}).get("skills") or [])[:10]
                ],
            }
        )

    return {
        "resume_id": resume_id,
        "total": len(versions),
        "recommended_id": recommended_id,
        "versions": versions,
    }


@router.get("/{opt_id}", response_model=OptimizeResponse)
async def get_optimization(
    opt_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise app_err("OPTIMIZATION_NOT_FOUND")
    return _to_response(record)


@router.get("/{opt_id}/changes", response_model=ChangeReviewResponse)
async def list_optimization_changes(
    opt_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """AI 修改逐条确认（P0 第一步）：把优化前后简历对比成条/点级变更清单。

    每条建议含稳定 id、类型（改写/新增/移除）、修改前后文本与定位信息，
    由前端逐条呈现给用户做「接受 / 拒绝 / 编辑后接受」决策。
    """
    record = (
        await db.execute(
            select(OptimizedResume).where(
                OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if not record:
        raise app_err("OPTIMIZATION_NOT_FOUND")
    changes = compute_changes(record.original_json or {}, record.optimized_json or {})
    counts = {"modified": 0, "added": 0, "removed": 0}
    for c in changes:
        counts[c["kind"]] = counts.get(c["kind"], 0) + 1
    warn_count = sum(1 for c in changes if (c.get("fact_check") or {}).get("level") == "warn")
    return ChangeReviewResponse(
        record_id=record.id, changes=changes, counts=counts, warn_count=warn_count
    )


@router.post("/{opt_id}/changes/apply", response_model=OptimizeResponse, status_code=201)
async def apply_optimization_changes(
    opt_id: str,
    body: ChangeApplyRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """AI 修改逐条确认（P0 第二步）：应用用户决策，生成「人工确认版」新记录。

    - 以**原始简历**为底，仅叠加被接受的变更（拒绝/未决策一律保留原文）。
    - 生成的新记录通过 parent_record_id 挂在源优化记录下（进入简历版本树），
      不覆盖原优化结果。
    """
    record = (
        await db.execute(
            select(OptimizedResume).where(
                OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if not record:
        raise app_err("OPTIMIZATION_NOT_FOUND")
    if record.deleted_at is not None:
        raise HTTPException(status_code=404, detail="优化记录已删除")

    changes = compute_changes(record.original_json or {}, record.optimized_json or {})
    known_ids = {c["id"] for c in changes}
    decisions = {d.id: {"action": d.action, "text": d.text} for d in body.decisions if d.id in known_ids}
    if not any(d.get("action") == "accept" for d in decisions.values()):
        raise HTTPException(status_code=400, detail="至少接受一条修改建议才能生成新版本")

    new_json, accepted, rejected = apply_decisions(
        record.original_json or {}, changes, decisions
    )

    new_record = OptimizedResume(
        user_id=user.id,
        resume_id=record.resume_id,
        job_image_id=record.job_image_id,
        original_json=record.original_json,
        optimized_json=new_json,
        match_score=record.match_score,
        changes_description=f"逐条确认版：接受 {accepted} 条 / 拒绝 {rejected} 条",
        custom_instructions=record.custom_instructions,
        job_title=record.job_title,
        company=record.company,
        category=record.category,
        parent_record_id=record.id,
        refine_count=0,
        status="completed",
    )
    db.add(new_record)
    await db.commit()
    await db.refresh(new_record)
    return _to_response(new_record)


@router.post("/{opt_id}/feedback")
async def submit_satisfaction(
    opt_id: str,
    body: SatisfactionFeedbackRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if body.satisfaction_score < 1 or body.satisfaction_score > 5:
        raise HTTPException(status_code=400, detail="评分需在 1-5 之间")
    if body.feedback_text and len(body.feedback_text) > 200:
        raise HTTPException(status_code=400, detail="反馈文字不能超过200字")

    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="优化记录不存在")
    if record.satisfaction_score is not None:
        raise HTTPException(status_code=409, detail="该记录已评价过")

    record.satisfaction_score = body.satisfaction_score
    record.feedback_text = body.feedback_text
    await db.commit()

    return {"detail": "评价已提交"}


# ── 在线编辑 + 重新导出 PDF ──

# 允许落库/导出的模板集合：单一事实源为 template_meta.TEMPLATE_META
# （旧的硬编码清单极易与前端 registry 漂移，已改为派生）
_ALLOWED_TEMPLATES = set(TEMPLATE_META.keys())

# ── 可视化排版编辑器：预览字体（与 PDF 同一份 Noto Sans SC，保证 1:1） ──

_LAYOUT_FONT_FILES = {"NotoSansSC-Regular.ttf", "NotoSansSC-Bold.ttf"}
_LAYOUT_FONTS_DIR = os.path.join(os.path.dirname(__file__), "..", "fonts")


@router.get("/layout/fonts.css")
async def layout_fonts_css():
    """预览用字体样式表：@font-face 指向本路由的字体文件（跨域由 CORS 中间件放行）"""
    css = (
        "@font-face{font-family:'Noto Sans SC';"
        "src:url('/api/optimize/layout/fonts/NotoSansSC-Regular.ttf') format('truetype');"
        "font-weight:400;font-style:normal;}"
        "@font-face{font-family:'Noto Sans SC';"
        "src:url('/api/optimize/layout/fonts/NotoSansSC-Bold.ttf') format('truetype');"
        "font-weight:700;font-style:normal;}"
    )
    return Response(content=css, media_type="text/css", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/layout/fonts/{filename}")
async def layout_font_file(filename: str):
    """字体文件（白名单直出，禁目录穿越）"""
    if filename not in _LAYOUT_FONT_FILES:
        raise HTTPException(status_code=404, detail="字体不存在")
    path = os.path.join(_LAYOUT_FONTS_DIR, filename)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="字体文件缺失")
    return FileResponse(
        path,
        media_type="font/ttf",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


@router.put("/{opt_id}/content", response_model=OptimizeResponse)
async def update_optimized_content(
    opt_id: str,
    body: UpdateContentRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """在线微调 AI 优化结果（改摘要、增删经历要点、调整技能顺序等）。"""
    if not body.optimized_json:
        raise HTTPException(status_code=400, detail="内容不能为空")

    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="优化记录不存在")

    data = dict(body.optimized_json)
    # 保护个人信息：不允许通过编辑接口篡改姓名/联系方式等身份字段
    if record.optimized_json and isinstance(record.optimized_json.get("personal_info"), dict):
        data.setdefault("personal_info", record.optimized_json["personal_info"])
    if len(json.dumps(data, ensure_ascii=False)) > 200_000:
        raise HTTPException(status_code=413, detail="内容过长，请精简后再保存")

    record.optimized_json = data
    await db.commit()
    return _to_response(record)


async def _render_record_pdf(record: OptimizedResume, user_id: str, template: str) -> str:
    """按指定模板把记录内容渲染成 PDF 并上传，返回新的 pdf_url（不写库）。

    主题与模板一样来自记录本身（theme_config），调用方无需显式传递——
    「导出不猜测」原则：PDF 只反映记录里持久化的选择。
    """
    from app.services.pdf_generator import generate_pdf

    pdf_bytes = await generate_pdf(
        record.optimized_json, f"{template}.html", theme_config=record.theme_config
    )
    pdf_key = f"optimized/{user_id}/{uuid.uuid4()}.pdf"
    return await storage.upload_bytes(pdf_bytes, pdf_key, "application/pdf")


async def _get_owned_record(db: AsyncSession, opt_id: str, user: User) -> OptimizedResume:
    """取当前用户的优化记录；不存在则 404。"""
    record = (
        await db.execute(
            select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="优化记录不存在")
    return record


@router.put("/{opt_id}/template", response_model=OptimizeResponse)
async def update_template(
    opt_id: str,
    body: TemplateUpdateRequest,
    reexport: bool = Query(False, description="true = 切换后立即按新模板重新生成 PDF"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """切换记录使用的模板（模板 ID 落库，成为预览/导出的唯一事实来源）。

    - 非法模板 ID → 400（显式失败，绝不静默换成别的模板）
    - reexport=true → 同时重新生成 PDF，避免「记录已切换、文件还是旧模板」
    """
    record = await _get_owned_record(db, opt_id, user)

    key = body.template.strip().removesuffix(".html")
    if not is_registered(key):
        raise HTTPException(
            status_code=400,
            detail=f"未注册的模板 ID: {body.template}（可通过 GET /api/templates 查询可用模板）",
        )

    old_url = record.pdf_url
    record.template = key

    if reexport:
        if not record.optimized_json:
            raise HTTPException(status_code=400, detail="该记录没有可导出的内容")
        try:
            new_url = await _render_record_pdf(record, user.id, key)
        except Exception as e:
            logger.error(f"[切换模板] PDF 生成失败 opt={opt_id} template={key}: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=f"PDF 生成失败: {type(e).__name__}: {str(e)[:200]}")
        record.pdf_url = new_url

    await db.commit()
    await db.refresh(record)

    if reexport and old_url and old_url != record.pdf_url:
        try:
            await storage.delete(old_url)
        except Exception:
            pass  # 旧文件清理失败不影响主流程

    return _to_response(record)


@router.put("/{opt_id}/theme", response_model=OptimizeResponse)
async def update_theme(
    opt_id: str,
    body: ThemeUpdateRequest,
    reexport: bool = Query(False, description="true = 保存后立即按新主题重新生成 PDF"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新记录的主题定制（与模板默认合并，预览/导出/PDF 元数据消费同一套值）。

    - 字段校验（hex / 白名单 / 范围）不通过 → 400，消息可直接展示给用户
    - 只提交想改的字段：未提供的字段保持记录里已保存的值（增量更新，不是整体替换）
    - reexport=true → 同时重新生成 PDF，PDF 元数据 keywords 追加主题摘要
    """
    from app.services.resume_theme import normalize_theme_config
    from app.services.template_meta import get_template_meta

    record = await _get_owned_record(db, opt_id, user)

    # 增量合并：旧 theme_config ← 本次提交（None 不算提交）
    merged = dict(record.theme_config or {})
    merged.update(body.to_config())

    meta = get_template_meta(record.template)
    try:
        normalize_theme_config(
            merged,
            template_id=meta.id if meta else None,
            text_defaults=meta.text_defaults if meta else None,
            page_margin_mm=(meta.layout_features.page_margin_y_mm if meta else None),
            strict=True,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    old_url = record.pdf_url
    record.theme_config = merged

    if reexport:
        if not record.optimized_json:
            raise HTTPException(status_code=400, detail="该记录没有可导出的内容")
        key = resolve_template_id(record.template)
        try:
            new_url = await _render_record_pdf(record, user.id, key)
        except Exception as e:
            logger.error(f"[切换主题] PDF 生成失败 opt={opt_id}: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=f"PDF 生成失败: {type(e).__name__}: {str(e)[:200]}")
        record.pdf_url = new_url

    await db.commit()
    await db.refresh(record)

    if reexport and old_url and old_url != record.pdf_url:
        try:
            await storage.delete(old_url)
        except Exception:
            pass  # 旧文件清理失败不影响主流程

    return _to_response(record)


@router.put("/{opt_id}/qr-code", response_model=OptimizeResponse)
async def set_qr_code(
    opt_id: str,
    body: QrCodeUpdateRequest,
    reexport: bool = Query(True, description="true = 保存后立即重新生成 PDF（默认开，保证文件与记录一致）"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """设置/移除简历底部二维码（存于 optimized_json['qr_code']）。

    - image 传有效 data URL → 写入并（默认）重导出 PDF
    - image 为空 → 移除已有二维码并重导出（恢复无码版式）
    - 数据校验不过 → 400，消息可直接展示给用户
    """
    from app.services.qr_footer import QrCodeInvalid, sanitize_qr_code

    record = await _get_owned_record(db, opt_id, user)
    if not record.optimized_json:
        raise HTTPException(status_code=400, detail="该记录没有可导出的内容")

    try:
        qr = sanitize_qr_code(body.model_dump())
    except QrCodeInvalid as e:
        raise HTTPException(status_code=400, detail=str(e))

    data = dict(record.optimized_json)
    if qr:
        data["qr_code"] = qr
    else:
        data.pop("qr_code", None)
    record.optimized_json = data

    old_url = record.pdf_url
    if reexport:
        try:
            new_url = await _render_record_pdf(record, user.id, resolve_template_id(record.template))
        except Exception as e:
            logger.error(f"[二维码] PDF 重导出失败 opt={opt_id}: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=f"PDF 生成失败: {type(e).__name__}: {str(e)[:200]}")
        record.pdf_url = new_url

    await db.commit()
    await db.refresh(record)

    if reexport and old_url and old_url != record.pdf_url:
        try:
            await storage.delete(old_url)
        except Exception:
            pass  # 旧文件清理失败不影响主流程

    return _to_response(record)


@router.post("/{opt_id}/reexport")
async def reexport_pdf(
    opt_id: str,
    template: str | None = Query(
        None,
        description="可选；缺省用记录中已保存的模板（GET /api/templates 可查全部 ID）",
    ),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按当前 optimized_json 重新生成 PDF。

    模板解析顺序：显式入参 → 记录持久化的 template → 默认模板。
    显式传入未注册的 ID 直接 400；记录里的历史脏值 warning 后回退。
    """
    record = await _get_owned_record(db, opt_id, user)
    if not record.optimized_json:
        raise HTTPException(status_code=400, detail="该记录没有可导出的内容")

    if template is not None:
        key = template.strip().removesuffix(".html")
        if not is_registered(key):
            raise HTTPException(
                status_code=400,
                detail=f"未注册的模板 ID: {template}（可通过 GET /api/templates 查询可用模板）",
            )
    else:
        # 记录里的值可能来自旧版本/策略名，统一收口（非法值 warning 后回退）
        key = resolve_template_id(record.template)

    try:
        new_url = await _render_record_pdf(record, user.id, key)
    except Exception as e:
        logger.error(f"[重新导出] PDF 生成失败 opt={opt_id} template={key}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"PDF 生成失败: {type(e).__name__}: {str(e)[:200]}")

    old_url = record.pdf_url
    record.pdf_url = new_url
    # 重新导出即固化模板选择：下次不传参数也能复现同一版式
    record.template = key
    await db.commit()

    if old_url:
        try:
            await storage.delete(old_url)
        except Exception:
            pass  # 旧文件清理失败不影响主流程

    return {"pdf_url": new_url, "template": key}


# ── 可视化排版编辑器：布局存取 + 按布局导出 ──


def _sync_qr_code_from_layout(record, layout) -> None:
    """把排版画布里的二维码块同步回 ``optimized_json['qr_code']``。

    排版模式是绝对定位画布，二维码必须作为独立块存在才能所见即所得；而模板
    导出走 ``qr_footer.py`` 注入，读的是 ``optimized_json['qr_code']``——两条
    链路的数据源不同，不打通就会出现「排版里有、模板导出没有」的分裂。

    规则：块里拿到合法数据就回写；没有二维码块（用户在画布里删了）也同步清空，
    保持「画布即真相」；数据不合法只 warning，绝不阻断保存/导出。
    """
    blocks = (layout or {}).get("blocks") if isinstance(layout, dict) else None
    if not isinstance(blocks, list):
        return
    qr_block = None
    for b in blocks:
        if isinstance(b, dict) and b.get("type") == "qrcode" and b.get("visible") is not False:
            qr_block = b
            break
    raw = None
    if qr_block is not None:
        ref = qr_block.get("contentRef") or {}
        payload = ref.get("payload") if isinstance(ref, dict) else None
        if isinstance(payload, dict):
            raw = payload
    try:
        from app.services.qr_footer import sanitize_qr_code

        cleaned = sanitize_qr_code(raw)
    except Exception as e:  # noqa: BLE001 —— 坏数据不阻断保存
        logger.warning("[排版二维码] 同步跳过（数据不合法）: %s", e)
        return
    data = dict(record.optimized_json or {})
    if cleaned:
        data["qr_code"] = cleaned
    else:
        data.pop("qr_code", None)
    record.optimized_json = data


def _is_valid_layout(value) -> bool:
    """最基础的形状校验：version/canvas/blocks 三要素齐备即接受（细校验在前端 validateLayout）"""
    if not isinstance(value, dict):
        return False
    if not isinstance(value.get("version"), int):
        return False
    canvas = value.get("canvas")
    if not isinstance(canvas, dict) or not isinstance(canvas.get("width"), (int, float)):
        return False
    blocks = value.get("blocks")
    return isinstance(blocks, list) and len(blocks) <= 500


@router.put("/{opt_id}/layout")
async def save_layout(
    opt_id: str,
    body: SaveLayoutRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """保存可视化排版布局（与 optimized_json 正交存储，互不改写）。"""
    if not _is_valid_layout(body.layout):
        raise HTTPException(status_code=400, detail="布局数据不合法")

    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="优化记录不存在")

    # 画布即真相：二维码块 ↔ optimized_json.qr_code 双向一致（模板导出也带得上）
    _sync_qr_code_from_layout(record, body.layout)
    record.layout_json = body.layout
    await db.commit()
    return {"detail": "布局已保存"}


@router.post("/{opt_id}/export-layout")
async def export_layout_pdf(
    opt_id: str,
    body: ExportLayoutRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按可视化布局导出 PDF：前端生成 body HTML + CSS，后端包字体壳后走 Playwright A4。"""
    result = await db.execute(
        select(OptimizedResume).where(OptimizedResume.id == opt_id, OptimizedResume.user_id == user.id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="优化记录不存在")
    if not record.optimized_json:
        raise HTTPException(status_code=400, detail="该记录没有可导出的内容")
    if not body.html.strip():
        raise HTTPException(status_code=400, detail="导出内容为空")
    if len(body.html) > 2_000_000:
        raise HTTPException(status_code=413, detail="导出内容过大")

    # 顺带持久化布局（导出即存档，下次打开排版不丢）
    if body.layout is not None:
        if _is_valid_layout(body.layout):
            # 导出即存档：布局与二维码一起落库（模板导出链路同源）
            _sync_qr_code_from_layout(record, body.layout)
            record.layout_json = body.layout
        else:
            raise HTTPException(status_code=400, detail="布局数据不合法")

    from app.services.pdf_generator import generate_pdf_from_layout_html

    try:
        pdf_bytes = await generate_pdf_from_layout_html(
            body.html, body.css, record.optimized_json,
        )
    except Exception as e:
        logger.error(f"[布局导出] PDF 生成失败 opt={opt_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"PDF 生成失败: {type(e).__name__}")

    pdf_key = f"optimized/{user.id}/{uuid.uuid4()}.pdf"
    new_url = await storage.upload_bytes(pdf_bytes, pdf_key, "application/pdf")

    old_url = record.pdf_url
    record.pdf_url = new_url
    await db.commit()

    if old_url:
        try:
            await storage.delete(old_url)
        except Exception:
            pass  # 旧文件清理失败不影响主流程

    return {"pdf_url": new_url, "template": "layout"}


# ── 异步优化（任务队列 + 轮询） ──

_TASK_TTL = 3600  # 任务状态在 Redis 中保留 1 小时


# ── 任务取消（前端「停止优化」）──────────────────────────────────────
# 两级中断，保证点击停止后立刻回到可操作状态：
#   1) 进程内 asyncio.Task 注册表：直接 cancel 正在执行的任务，中断在途的 LLM / PDF 调用；
#   2) Redis 取消标记：跨进程兜底（多 worker 部署时，取消请求可能落在别的进程），
#      后台任务在每个进度检查点读取该标记，命中即中断，且不再写库。
_running_tasks: dict[str, asyncio.Task] = {}


class _TaskCancelled(Exception):
    """内部信号：任务被用户主动停止（需与执行失败区分开）。"""


def _cancel_key(task_id: str) -> str:
    return f"optimize_task_cancel:{task_id}"


def _spawn_task(task_id: str, coro) -> None:
    """登记并启动后台任务；任务结束（含被取消）后自动摘除登记。

    可靠性兜底（P0）：若协程异常逃逸（自身 except 未覆盖到），在此把任务状态
    落为 failed，避免任务永远悬挂在 processing（配合启动恢复 + 心跳超时双保险）。
    """
    task = asyncio.create_task(coro)
    _running_tasks[task_id] = task

    def _cleanup(_t: asyncio.Task, _id: str = task_id) -> None:
        _running_tasks.pop(_id, None)
        exc = None if _t.cancelled() else _t.exception()
        if exc is None:
            return
        logger.error(f"[任务执行器] 任务 {_id} 异常逃逸: {type(exc).__name__}: {exc}", exc_info=exc)

        async def _fail_terminal() -> None:
            try:
                redis = _get_redis_client()
                key = f"optimize_task:{_id}"
                raw = await redis.get(key)
                if not raw:
                    return
                info = json.loads(raw)
                if info.get("status") in ("pending", "processing"):
                    info["status"] = "failed"
                    info["progress"] = f"任务执行异常（{type(exc).__name__}），请重试"
                    info["updated_at"] = datetime.now(TZ_UTC8).isoformat()
                    await redis.setex(key, _TASK_TTL, json.dumps(info))
            except Exception:  # noqa: BLE001
                logger.warning(f"[任务执行器] 任务 {_id} 兜底写 failed 失败", exc_info=True)

        asyncio.get_running_loop().create_task(_fail_terminal())

    task.add_done_callback(_cleanup)


async def _is_cancelled(redis: aioredis.Redis, task_id: str) -> bool:
    """任务是否已被标记停止；Redis 异常时不阻断正常流程。"""
    try:
        return bool(await redis.exists(_cancel_key(task_id)))
    except Exception:
        return False


async def _abort_if_cancelled(redis: aioredis.Redis, task_key: str) -> None:
    """写库前的最后一道护栏：任务已停止则中断，避免留下半成品优化记录。"""
    if await _is_cancelled(redis, task_key.split(":", 1)[-1]):
        raise _TaskCancelled()


async def _mark_task_cancelled(redis: aioredis.Redis, task_key: str) -> None:
    """把任务状态落为 cancelled；此处不再检查取消标记，失败也不抛出。"""
    try:
        await _update_status_impl(redis, task_key, "cancelled", "已停止优化")
    except Exception:
        pass


@router.post("/async")
async def optimize_async(
    body: OptimizeRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    redis: aioredis.Redis = Depends(get_redis),
    _rl: None = Depends(_optimize_limiter),
):
    """提交异步优化任务，立即返回 task_id"""
    resume_result = await db.execute(
        select(Resume).where(Resume.id == body.resume_id, Resume.user_id == user.id)
    )
    resume = resume_result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    job_result = await db.execute(
        select(JobImage).where(JobImage.id == body.job_image_id, JobImage.user_id == user.id)
    )
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job image not found")

    if not resume.parsed_json or not job.parsed_job_json:
        raise app_err("PARSE_BEFORE_OPTIMIZE")

    task_id = str(uuid.uuid4())
    task_key = f"optimize_task:{task_id}"

    await redis.setex(task_key, _TASK_TTL, json.dumps({
        "status": "pending",
        "progress": "排队中...",
        # 可视化思考过程：stage 为当前阶段 key，steps 为完整阶段清单（供前端画流程轴）
        "stage": OPTIMIZE_STAGE_PENDING,
        "steps": OPTIMIZE_STEPS,
        "user_id": user.id,
        "created_at": datetime.now(TZ_UTC8).isoformat(),
        "updated_at": datetime.now(TZ_UTC8).isoformat(),
    }))

    # 后台异步执行（登记到任务表，便于「停止优化」时立即取消）
    _spawn_task(task_id, _run_optimize_task(
        task_id, user.id, resume, job, body.custom_instructions, body.template, body.probe_answers
    ))

    return {"task_id": task_id, "status": "pending"}


def _compute_diff_summary(a: OptimizedResume, b: OptimizedResume) -> str:
    parts = []
    if a.match_score and b.match_score:
        parts.append(f"匹配分: {a.match_score} → {b.match_score} ({b.match_score - a.match_score:+d})")
    if a.company != b.company:
        parts.append(f"公司: {a.company or '-'} → {b.company or '-'}")
    if a.job_title != b.job_title:
        parts.append(f"岗位: {a.job_title or '-'} → {b.job_title or '-'}")
    parts.append(f"A: {a.created_at}, B: {b.created_at}")
    return " | ".join(parts) if parts else "无显著差异"


@router.get("/async/{task_id}")
async def get_optimize_status(
    task_id: str,
    redis: aioredis.Redis = Depends(get_redis),
    user: User = Depends(get_current_user),
):
    """查询异步优化任务状态（需登录，且只能查看本人任务，防止越权读取他人简历 PII）"""
    task_key = f"optimize_task:{task_id}"
    data = await redis.get(task_key)
    if not data:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")

    task_info = json.loads(data)
    # 越权防护：任务归属（pending 时写顶层 user_id，完成后结果里也带 user_id）须与当前用户一致
    owner = task_info.get("user_id") or (task_info.get("result") or {}).get("user_id")
    if owner is not None and owner != user.id:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")

    # 心跳超时兜底（可靠任务队列 P0）：执行进程异常死亡时，
    # 依据最后心跳时间把超时任务判为 failed，前端立即得到明确错误而非无限等待
    if task_info.get("status") in ("pending", "processing") and is_stale(
        task_info.get("updated_at"), OPTIMIZE_STALE_SECONDS
    ):
        task_info["status"] = "failed"
        task_info["progress"] = "任务长时间无进展，已自动判定为失败，请重试"
        task_info["updated_at"] = datetime.now(TZ_UTC8).isoformat()
        await redis.setex(task_key, _TASK_TTL, json.dumps(task_info))
    return task_info


@router.post("/async/{task_id}/cancel")
async def cancel_optimize_task(
    task_id: str,
    redis: aioredis.Redis = Depends(get_redis),
    user: User = Depends(get_current_user),
):
    """停止进行中的异步任务（AI 优化 / 一键优化 / PDF 渲染）。

    行为：
    - 置 Redis 取消标记（跨进程有效）并取消本进程内正在执行的任务，立即中断在途调用；
    - 后台任务随后把状态落为 cancelled，且不再写库（不会留下半成品记录）；
    - 幂等：任务已结束（completed/failed）时返回 cancelled=False，不报错。
    """
    task_key = f"optimize_task:{task_id}"
    data = await redis.get(task_key)
    if not data:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")

    info = json.loads(data)
    owner = info.get("user_id") or (info.get("result") or {}).get("user_id")
    if owner is not None and owner != user.id:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")

    status = info.get("status")
    if status in ("completed", "failed"):
        return {"task_id": task_id, "status": status, "cancelled": False}

    # ① 取消标记（跨进程兜底） ② 取消本进程内任务（立即中断在途 LLM / PDF 调用）
    await redis.setex(_cancel_key(task_id), _TASK_TTL, "1")
    task = _running_tasks.get(task_id)
    if task is not None and not task.done():
        task.cancel()

    # 等后台任务自己收尾写入 cancelled，避免与它的收尾写入互相覆盖
    for _ in range(20):
        fresh = await redis.get(task_key)
        if not fresh:
            break
        if json.loads(fresh).get("status") == "cancelled":
            break
        await asyncio.sleep(0.05)

    fresh = await redis.get(task_key)
    current = json.loads(fresh).get("status") if fresh else "cancelled"
    if current not in ("completed", "failed", "cancelled"):
        # 任务不在本进程（多 worker）或已异常退出：由本接口兜底落状态
        await _mark_task_cancelled(redis, task_key)
        current = "cancelled"

    return {"task_id": task_id, "status": current, "cancelled": current == "cancelled"}


async def _run_optimize_task(
    task_id: str,
    user_id: str,
    resume: Resume,
    job: JobImage,
    custom_instructions: str | None,
    template: str | None = None,
    probe_answers: dict | None = None,
):
    """后台执行优化任务，完成后更新 Redis 状态"""
    from app.database import async_session_factory
    from app.config import settings as app_config

    task_key = f"optimize_task:{task_id}"
    redis = None

    # 初始化 Redis 连接
    try:
        redis = aioredis.from_url(app_config.REDIS_URL, decode_responses=True)
    except Exception as e:
        # Redis 不可达，任务无法追踪，直接返回
        import logging
        logging.getLogger(__name__).error(f"优化任务 {task_id} 无法连接 Redis: {e}")
        return

    try:
        await _update_status_impl(redis, task_key, "processing", "正在分析匹配度...", stage="match")

        match_result = await analyze_match(resume.parsed_json, job.parsed_job_json)

        await _update_status_impl(redis, task_key, "processing", "正在优化简历内容...", stage="rewrite")

        probe_context = None
        if probe_answers:
            probe_context = format_probe_context(
                probe_answers, build_probe_questions(job.parsed_job_json)
            ) or None

        optimized = await optimize_resume(
            resume.parsed_json, job.parsed_job_json,
            match_result.get("rewrite_strategy", {}),
            custom_instructions,
            probe_context,
        )

        await _update_status_impl(redis, task_key, "processing", "正在生成修改说明...", stage="changes")

        changes = await generate_changes_description(resume.parsed_json, optimized)

        await _update_status_impl(redis, task_key, "processing", "正在生成 PDF...", stage="pdf")

        # 用户显式选定模板才传（未选保持 None → 自动链：版式保留优先）
        resolved_template = (
            resolve_template_id(template, extra_allowed=STRATEGY_TEMPLATES)
            if (template or "").strip()
            else None
        )
        pdf_bytes = await _generate_styled_or_fallback(resume, optimized, job.parsed_job_json, custom_instructions, resolved_template)
        pdf_key = f"optimized/{user_id}/{uuid.uuid4()}.pdf"
        pdf_url = await storage.upload_bytes(pdf_bytes, pdf_key, "application/pdf")

        # 写库前最后护栏：已停止则不落库，并回收刚上传的 PDF，避免留下半成品记录与孤儿文件
        try:
            await _abort_if_cancelled(redis, task_key)
        except _TaskCancelled:
            try:
                await storage.delete(pdf_key)
            except Exception:
                pass
            raise

        # 保存到数据库
        job_title = job.parsed_job_json.get("title", "")
        company = job.parsed_job_json.get("company", "")
        category = _guess_category(job_title)

        async with async_session_factory() as db:
            opt_record = OptimizedResume(
                user_id=user_id, resume_id=resume.id, job_image_id=job.id,
                original_json=resume.parsed_json, optimized_json=optimized,
                match_score=match_result.get("match_score"), pdf_url=pdf_url,
                changes_description=changes, custom_instructions=custom_instructions,
                job_title=job_title or None, company=company or None, category=category,
                thumbnail_url=job.image_url, status="completed",
                template=resolved_template,
            )
            db.add(opt_record)
            await db.flush()
            await db.refresh(opt_record)
            await db.commit()

            response = _to_response(opt_record)
            response.match_analysis = MatchAnalysis(
                match_score=match_result.get("match_score", 0),
                strengths=match_result.get("strengths", []),
                gaps=match_result.get("gaps", []),
                rewrite_strategy=match_result.get("rewrite_strategy", {}),
            )

        await _update_status_impl(redis, task_key, "completed", "优化完成", stage="done", result=response.model_dump(mode="json"))

    except _TaskCancelled:
        # 命中取消标记：用户在检查点之间点了停止
        await _mark_task_cancelled(redis, task_key)
    except asyncio.CancelledError:
        # 进程内任务被直接取消（中断在途 LLM / PDF 调用）：落状态后继续上抛，保持“已取消”语义
        await _mark_task_cancelled(redis, task_key)
        raise
    except Exception as e:
        try:
            await _update_status_impl(redis, task_key, "failed", f"优化失败: {str(e)[:200]}")
        except Exception:
            pass
    finally:
        if redis is not None:
            try:
                await redis.close()
            except Exception:
                pass


async def _run_optimize_task_from_text(
    task_id: str,
    user_id: str,
    resume_text: str,
    job_text: str,
    custom_instructions: str | None,
    template: str | None = None,
):
    """后台执行基于文本的一键优化任务（从个人中心 saved_texts）"""
    from app.database import async_session_factory
    from app.config import settings as app_config
    from app.services.resume_parser import parse_resume_text
    from app.services.job_parser import parse_job_text

    task_key = f"optimize_task:{task_id}"
    redis = None

    try:
        redis = aioredis.from_url(app_config.REDIS_URL, decode_responses=True)
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"优化任务 {task_id} 无法连接 Redis: {e}")
        return

    try:
        # 1. 解析简历文本
        await _update_status_impl(redis, task_key, "processing", "正在解析简历文本...")
        parsed_resume = await parse_resume_text(resume_text)

        # 2. 解析岗位文本
        await _update_status_impl(redis, task_key, "processing", "正在解析岗位文本...")
        parsed_job = await parse_job_text(job_text)

        job_title = parsed_job.get("title", "")
        company = parsed_job.get("company", "")
        category = _guess_category(job_title)

        # 3. 匹配分析
        await _update_status_impl(redis, task_key, "processing", "正在分析匹配度...")
        match_result = await analyze_match(parsed_resume, parsed_job)

        # 4. 优化简历
        await _update_status_impl(redis, task_key, "processing", "正在优化简历内容...")
        optimized = await optimize_resume(
            parsed_resume, parsed_job,
            match_result.get("rewrite_strategy", {}),
            custom_instructions,
        )

        # 5. 生成修改说明
        await _update_status_impl(redis, task_key, "processing", "正在生成修改说明...")
        changes = await generate_changes_description(parsed_resume, optimized)

        # 6. 生成 PDF（使用选定的模板方案；非法值显式 warning 后回退）
        resolved_template = resolve_template_id(template, extra_allowed=STRATEGY_TEMPLATES)
        await _update_status_impl(redis, task_key, "processing", f"正在使用 {resolved_template} 方案生成 PDF...")
        pdf_bytes = await _generate_styled_or_fallback(None, optimized, parsed_job, custom_instructions, resolved_template)
        pdf_key = f"optimized/{user_id}/{uuid.uuid4()}.pdf"
        pdf_url = await storage.upload_bytes(pdf_bytes, pdf_key, "application/pdf")

        # 7. 保存到数据库（写库前最后护栏：已停止则不落库，并回收刚上传的 PDF）
        try:
            await _abort_if_cancelled(redis, task_key)
        except _TaskCancelled:
            try:
                await storage.delete(pdf_key)
            except Exception:
                pass
            raise
        async with async_session_factory() as db:
            opt_record = OptimizedResume(
                user_id=user_id,
                original_json=parsed_resume,
                optimized_json=optimized,
                match_score=match_result.get("match_score"),
                pdf_url=pdf_url,
                changes_description=changes,
                custom_instructions=custom_instructions,
                job_title=job_title or None,
                company=company or None,
                category=category,
                status="completed",
                template=resolved_template,
            )
            db.add(opt_record)
            await db.flush()
            await db.refresh(opt_record)
            await db.commit()

            response = _to_response(opt_record)
            response.match_analysis = MatchAnalysis(
                match_score=match_result.get("match_score", 0),
                strengths=match_result.get("strengths", []),
                gaps=match_result.get("gaps", []),
                rewrite_strategy=match_result.get("rewrite_strategy", {}),
            )

        await _update_status_impl(redis, task_key, "completed", "优化完成", stage="done", result=response.model_dump(mode="json"))

    except _TaskCancelled:
        # 命中取消标记：用户在检查点之间点了停止
        await _mark_task_cancelled(redis, task_key)
    except asyncio.CancelledError:
        # 进程内任务被直接取消（中断在途 LLM / PDF 调用）：落状态后继续上抛，保持“已取消”语义
        await _mark_task_cancelled(redis, task_key)
        raise
    except Exception as e:
        try:
            await _update_status_impl(redis, task_key, "failed", f"优化失败: {str(e)[:200]}")
        except Exception:
            pass
    finally:
        if redis is not None:
            try:
                await redis.close()
            except Exception:
                pass


async def _update_status_impl(
    redis: aioredis.Redis, task_key: str, status: str, progress: str,
    stage: str | None = None, **extra,
):
    # 取消护栏：任务被停止后，后续任何 "processing" 进度写入都转为中断信号，
    # 使后台任务在下一个检查点立刻退出，不再继续消耗 LLM 与写库
    if status == "processing" and await _is_cancelled(redis, task_key.split(":", 1)[-1]):
        raise _TaskCancelled()
    existing = await redis.get(task_key)
    if not existing:
        import logging
        logging.getLogger(__name__).warning(f"任务状态 key 不存在: {task_key}（可能已过期或 Redis 重启）")
        return
    info = json.loads(existing)
    info["status"] = status
    info["progress"] = progress
    info["updated_at"] = datetime.now(TZ_UTC8).isoformat()  # 心跳：供轮询端点做超时兜底
    if stage:
        info["stage"] = stage
    # 顺手补充阶段清单：老任务（上线前创建）没有该字段，轮询侧仍可正常工作
    info.setdefault("steps", OPTIMIZE_STEPS)
    info.update(extra)
    await redis.setex(task_key, _TASK_TTL, json.dumps(info))


def _guess_category(title: str) -> str:
    t = title.lower()
    if any(w in t for w in ["开发", "工程师", "后端", "前端", "算法", "architect", "developer"]):
        return "开发"
    if any(w in t for w in ["产品", "product"]):
        return "产品"
    if any(w in t for w in ["运营", "operation"]):
        return "运营"
    if any(w in t for w in ["设计", "designer", "ui", "ux"]):
        return "设计"
    if any(w in t for w in ["市场", "marketing", "销售"]):
        return "市场"
    return "其他"


# ── 直接渲染（跳过 AI 优化，仅格式转化） ──

@router.post("/render")
async def render_resume(
    body: RenderRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    redis: aioredis.Redis = Depends(get_redis),
    _rl: None = Depends(_optimize_limiter),
):
    """跳过 AI 优化，直接将简历解析结果渲染为 PDF。

    用于测试 PDF 生成管线是否正常，不依赖 LLM 优化。
    """
    resume_result = await db.execute(
        select(Resume).where(Resume.id == body.resume_id, Resume.user_id == user.id)
    )
    resume = resume_result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    if not resume.parsed_json:
        raise HTTPException(status_code=400, detail="Resume has not been parsed yet")

    task_id = str(uuid.uuid4())
    task_key = f"optimize_task:{task_id}"

    await redis.setex(task_key, _TASK_TTL, json.dumps({
        "status": "pending",
        "progress": "正在准备渲染...",
        "stage": OPTIMIZE_STAGE_PENDING,
        "steps": OPTIMIZE_RENDER_STEPS,
        "user_id": user.id,
        "created_at": datetime.now(TZ_UTC8).isoformat(),
        "updated_at": datetime.now(TZ_UTC8).isoformat(),
    }))

    # 直接渲染：只接受风格模板 ID，非法值 warning 后回退默认
    template = resolve_template_id(body.template)
    _spawn_task(task_id, _run_render_task(task_id, user.id, resume, template))

    return {"task_id": task_id, "status": "pending"}


@router.post("/render-text")
async def render_resume_text(
    body: RenderTextRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    redis: aioredis.Redis = Depends(get_redis),
    _rl: None = Depends(_optimize_limiter),
):
    """跳过 AI 优化，解析简历文本后直接渲染为 PDF。

    用于测试：从个人中心保存的文本直接生成简历 PDF。
    """
    if not body.resume_text or not body.resume_text.strip():
        raise HTTPException(status_code=400, detail="简历文本不能为空")

    task_id = str(uuid.uuid4())
    task_key = f"optimize_task:{task_id}"

    await redis.setex(task_key, _TASK_TTL, json.dumps({
        "status": "pending",
        "progress": "正在解析文本...",
        "user_id": user.id,
        "created_at": datetime.now(TZ_UTC8).isoformat(),
        "updated_at": datetime.now(TZ_UTC8).isoformat(),
    }))

    # 直接渲染（文本）：只接受风格模板 ID，非法值 warning 后回退默认
    template = resolve_template_id(body.template)
    _spawn_task(task_id, _run_render_text_task(task_id, user.id, body.resume_text, template))

    return {"task_id": task_id, "status": "pending"}


async def _run_render_task(
    task_id: str,
    user_id: str,
    resume: Resume,
    template: str,
):
    """后台执行直接渲染任务（从已解析的简历 JSON）"""
    from app.database import async_session_factory
    from app.config import settings as app_config
    from app.services.pdf_generator import generate_pdf

    task_key = f"optimize_task:{task_id}"
    redis = None

    try:
        redis = aioredis.from_url(app_config.REDIS_URL, decode_responses=True)
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"渲染任务 {task_id} 无法连接 Redis: {e}")
        return

    try:
        parsed = resume.parsed_json
        name = (parsed.get("personal_info") or {}).get("name", "")

        logger.info(f"[渲染任务] 开始渲染: template={template}, template_name={template}.html, name={name}")

        await _update_status_impl(redis, task_key, "processing", "正在生成 PDF...", stage="pdf")

        template_name = f"{template}.html"
        logger.info(f"[渲染任务] 调用 generate_pdf: template_name={template_name}")
        pdf_bytes = await generate_pdf(parsed, template_name)
        logger.info(f"[渲染任务] generate_pdf 返回: {len(pdf_bytes)} bytes")
        pdf_key = f"optimized/{user_id}/{uuid.uuid4()}.pdf"
        pdf_url = await storage.upload_bytes(pdf_bytes, pdf_key, "application/pdf")

        async with async_session_factory() as db:
            opt_record = OptimizedResume(
                user_id=user_id,
                resume_id=resume.id,
                original_json=parsed,
                optimized_json=parsed,  # 未优化，原样输出
                match_score=None,
                pdf_url=pdf_url,
                changes_description="（直接渲染模式，未进行 AI 优化）",
                job_title=name or "简历",
                category="其他",
                status="completed",
                template=template,
            )
            db.add(opt_record)
            await db.flush()
            await db.refresh(opt_record)
            await db.commit()

            response = _to_response(opt_record)

        await _update_status_impl(redis, task_key, "completed", "渲染完成", stage="done", result=response.model_dump(mode="json"))

    except _TaskCancelled:
        await _mark_task_cancelled(redis, task_key)
    except asyncio.CancelledError:
        await _mark_task_cancelled(redis, task_key)
        raise
    except Exception as e:
        try:
            await _update_status_impl(redis, task_key, "failed", f"渲染失败: {str(e)[:200]}")
        except Exception:
            pass
    finally:
        if redis is not None:
            try:
                await redis.close()
            except Exception:
                pass


async def _run_render_text_task(
    task_id: str,
    user_id: str,
    resume_text: str,
    template: str,
):
    """后台执行直接渲染任务（从文本解析后生成 PDF）"""
    from app.database import async_session_factory
    from app.config import settings as app_config
    from app.services.resume_parser import parse_resume_text
    from app.services.pdf_generator import generate_pdf

    task_key = f"optimize_task:{task_id}"
    redis = None

    try:
        redis = aioredis.from_url(app_config.REDIS_URL, decode_responses=True)
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"渲染任务 {task_id} 无法连接 Redis: {e}")
        return

    try:
        await _update_status_impl(redis, task_key, "processing", "正在解析简历文本...")
        parsed = await parse_resume_text(resume_text)

        name = (parsed.get("personal_info") or {}).get("name", "")

        await _update_status_impl(redis, task_key, "processing", "正在生成 PDF...", stage="pdf")

        template_name = f"{template}.html"
        pdf_bytes = await generate_pdf(parsed, template_name)
        pdf_key = f"optimized/{user_id}/{uuid.uuid4()}.pdf"
        pdf_url = await storage.upload_bytes(pdf_bytes, pdf_key, "application/pdf")

        async with async_session_factory() as db:
            opt_record = OptimizedResume(
                user_id=user_id,
                original_json=parsed,
                optimized_json=parsed,  # 未优化，原样输出
                match_score=None,
                pdf_url=pdf_url,
                changes_description="（直接渲染模式，未进行 AI 优化）",
                job_title=name or "简历",
                category="其他",
                status="completed",
                template=template,
            )
            db.add(opt_record)
            await db.flush()
            await db.refresh(opt_record)
            await db.commit()

            response = _to_response(opt_record)

        await _update_status_impl(redis, task_key, "completed", "渲染完成", stage="done", result=response.model_dump(mode="json"))

    except _TaskCancelled:
        await _mark_task_cancelled(redis, task_key)
    except asyncio.CancelledError:
        await _mark_task_cancelled(redis, task_key)
        raise
    except Exception as e:
        try:
            await _update_status_impl(redis, task_key, "failed", f"渲染失败: {str(e)[:200]}")
        except Exception:
            pass
    finally:
        if redis is not None:
            try:
                await redis.close()
            except Exception:
                pass


# ── 模板测试（跳过 LLM，直接渲染 PDF） ──

_MOCK_RESUME_DATA = {
    "personal_info": {
        "name": "张三",
        "email": "zhangsan@example.com",
        "phone": "138-0000-0000",
    },
    "summary": "5年全栈开发经验，熟悉 Python、TypeScript、React、FastAPI。主导过多个中大型项目的架构设计与落地，具备良好的团队协作与技术攻关能力。",
    "experience": [
        {
            "title": "高级后端工程师",
            "company": "某科技有限公司",
            "start": "2021.06",
            "end": "至今",
            "points": [
                "主导微服务架构迁移，将单体应用拆分为 8 个独立服务，系统可用性从 99.5% 提升至 99.95%",
                "设计并实现统一网关层，支持限流、熔断、灰度发布，日均处理请求 500 万+",
                "推动 CI/CD 流水线自动化，部署频率从每周一次提升至每日多次",
            ],
        },
        {
            "title": "全栈开发工程师",
            "company": "另一家科技公司",
            "start": "2019.07",
            "end": "2021.05",
            "points": [
                "使用 React + FastAPI 开发内部数据平台，覆盖 200+ 日活用户",
                "优化 PostgreSQL 慢查询 30+ 条，平均响应时间降低 60%",
            ],
        },
    ],
    "education": [
        {
            "school": "某某大学",
            "degree": "硕士",
            "major": "计算机科学与技术",
            "start": "2017.09",
            "end": "2019.06",
        },
        {
            "school": "某某大学",
            "degree": "学士",
            "major": "软件工程",
            "start": "2013.09",
            "end": "2017.06",
        },
    ],
    "skills": ["Python", "TypeScript", "React", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "Redis", "Git"],
    "projects": [
        {
            "name": "智能简历优化系统",
            "role": "核心开发",
            "start": "2023-03",
            "end": "2023.12",
            "points": [
                "基于 AI 的简历分析与优化平台，支持多种格式导入、智能内容优化、多模板 PDF 导出",
                "使用 Playwright + Chromium 渲染 PDF，解决 Windows 无 GTK3 依赖问题",
                "设计批量优化任务队列，单任务平均耗时从 45s 降至 18s",
            ],
        },
    ],
}


@router.post("/test-template")
async def test_template(
    template: str = Query("professional", description=f"模板 ID，可选值：{', '.join(sorted(TEMPLATE_META))}"),
    body: dict | None = None,
    user: User = Depends(get_current_user),
    redis: aioredis.Redis = Depends(get_redis),
):
    """测试模板渲染（跳过 LLM 优化，直接用数据生成 PDF）

    用法:
      POST /api/optimize/test-template?template=professional
      POST /api/optimize/test-template?template=modern  （body 可传自定义 resume JSON）

    安全措施（见《项目全面审查与优化建议》问题 13）：
      - 生产环境直接 404：该端点仅供开发调试，任意登录用户触发全模板 Chromium
        渲染（每个 1-2s）属于可被滥用烧 CPU 的面；
      - 用户维度限流 10 次/分钟（Redis 计数，复用投递额度同款模式）。
    """
    from app.services.pdf_generator import generate_pdf
    from app.config import settings

    if settings.APP_ENV.strip().lower() == "production":
        raise HTTPException(status_code=404, detail="接口不存在")

    key = template.strip().removesuffix(".html")
    if not is_registered(key):
        raise HTTPException(
            status_code=400,
            detail=f"未注册的模板 ID: {template}（可通过 GET /api/templates 查询可用模板）",
        )

    # 用户维度渲染限流：固定窗口 10 次/分钟（自首次请求起 60s，
    # 不用自然分钟键——连续 12 次调用约 16s，跨分钟边界会放大成 2 分钟窗口）。
    # 放在模板校验之后：非法模板根本不触发渲染，不应消耗配额。
    rate_key = f"render_test:count:{user.id}"
    count = await redis.incr(rate_key)
    if count == 1:
        await redis.expire(rate_key, 60)
    if count > 10:
        raise HTTPException(
            status_code=429,
            detail="模板测试渲染过于频繁（限 10 次/分钟），请稍后再试",
        )

    data = (body or {}).get("resume_data") or _MOCK_RESUME_DATA
    template_name = f"{key}.html"

    try:
        pdf_bytes = await generate_pdf(data, template_name)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF 生成失败: {type(e).__name__}: {e}")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="test_{template}.pdf"'},
    )


def _compute_diff_summary(a: OptimizedResume, b: OptimizedResume) -> str:
    parts = []
    if a.match_score and b.match_score:
        parts.append(f"匹配分: {a.match_score} → {b.match_score} ({b.match_score - a.match_score:+d})")
    if a.company != b.company:
        parts.append(f"公司: {a.company or '-'} → {b.company or '-'}")
    if a.job_title != b.job_title:
        parts.append(f"岗位: {a.job_title or '-'} → {b.job_title or '-'}")
    parts.append(f"A: {a.created_at}, B: {b.created_at}")
    return " | ".join(parts) if parts else "无显著差异"