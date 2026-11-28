"""学习推荐路线 API：目标岗位 → 分阶段路径 + 视频/文章/课程资源。

端点：
- GET  /api/learning/job-types   可选岗位类型（前端手选，零 LLM、不耗额度）
- POST /api/learning/path       生成学习路线（简历 + 可选岗位/岗位类型）

与证书模块联动：返回的 `cert_focuses` 可直接带到 `/certs?job_id=&focus=`，
由证书页预填并高亮对应推荐。
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.deps import RateLimiter, get_current_user, get_db
from app.core.errors import app_err
from app.core.llm_errors import LLMQuotaExhausted, wrap_llm_error
from app.core.llm_policy import PaidCallBlocked
from app.models.job_image import JobImage
from app.models.resume import Resume
from app.models.user import User
from app.services.job_probe_rules import JOB_PROBE_RULES, detect_job_type
from app.services.learning_path import JOB_TYPE_CATEGORIES, generate_learning_path

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/learning", tags=["Learning Path"])

_learning_limiter = RateLimiter(max_requests=3, window_seconds=60)


class LearningPathRequest(BaseModel):
    resume_id: str
    job_id: str | None = None
    #: 无岗位时可手选岗位类型（physical / tech / design / sales / ops / finance / education / healthcare / management / general）
    job_type: str | None = Field(default=None, max_length=32)


@router.get("/job-types")
async def list_job_types(user: User = Depends(get_current_user)):
    """可选岗位类型（规则表直出，前后端同一事实源）。"""
    return [
        {"value": key, "label": rule["label"]}
        for key, rule in JOB_PROBE_RULES.items()
    ] + [{"value": "general", "label": "通用岗位"}]


@router.post("/path")
async def create_learning_path(
    body: LearningPathRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    _rl: None = Depends(_learning_limiter),
):
    resume_result = await db.execute(
        select(Resume).where(Resume.id == body.resume_id, Resume.user_id == user.id)
    )
    resume = resume_result.scalar_one_or_none()
    if not resume:
        raise app_err("RESUME_NOT_FOUND")
    if not resume.parsed_json:
        raise app_err("PARSE_BEFORE_OPTIMIZE")

    job_json = None
    if body.job_id:
        job_result = await db.execute(
            select(JobImage).where(JobImage.id == body.job_id, JobImage.user_id == user.id)
        )
        job = job_result.scalar_one_or_none()
        if not job:
            raise app_err("JOB_NOT_FOUND")
        job_json = job.parsed_job_json

    job_type = body.job_type if body.job_type in JOB_TYPE_CATEGORIES else None
    if not job_type and not job_json:
        raise HTTPException(status_code=400, detail="请选择目标岗位或岗位类型后再生成学习路线")
    if not job_type:
        job_type = detect_job_type(job_json)

    try:
        return await generate_learning_path(resume.parsed_json, job_json, job_type)
    except PaidCallBlocked as e:
        logger.warning("学习路线被计费策略拦截: %s", e)
        raise HTTPException(
            status_code=503,
            detail=(
                "AI 模型额度已用尽（当前模型已转为按量计费）。"
                "请在 backend/.env 将 LLM_MODEL_TEXT 换成免费额度内的模型，"
                "或设置 LLM_ALLOW_PAID=true 允许按量计费后重试。"
            ),
        ) from e
    except LLMQuotaExhausted as e:
        logger.warning("学习路线额度耗尽: %s", e)
        raise HTTPException(status_code=402, detail=str(e)) from e
    except ValueError as e:
        logger.warning("学习路线返回异常: %s", e)
        raise HTTPException(status_code=502, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001 —— 兜底转中文，不裸 500
        logger.exception("学习路线生成失败")
        friendly = wrap_llm_error(e, settings.LLM_MODEL_TEXT)
        raise HTTPException(status_code=502, detail=str(friendly)) from e
