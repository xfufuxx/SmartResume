"""优化链路「问答注入 → 提示词 → 结果情绪价值字段」的确定性接线测试。

真实链路（/api/optimize/async）依赖 LLM 与 DB，跑起来动辄数分钟且受免费模型限流影响；
这里把 LLM 客户端换成桩，只验证接线本身：
1. probe_context 真的进了 OPTIMIZE_SYSTEM_PROMPT 的 extra_instructions；
2. 优化记录序列化（_to_response）一定带上 highlights / encouragement / next_step / version_stats。
"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.services import agent_optimizer
from app.services.encouragement import build_result_feedback, build_version_stats
from app.services.job_probe_rules import build_probe_questions, format_probe_context


class _FakeCompletions:
    def __init__(self, payload: dict):
        self.payload = payload
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.payload, ensure_ascii=False)))]
        )


@pytest.fixture
def fake_llm(monkeypatch):
    completions = _FakeCompletions({"summary": "优化后的自我介绍", "skills": ["叉车证", "仓储管理"]})
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    monkeypatch.setattr(agent_optimizer, "_get_client", lambda: client)
    monkeypatch.setattr(agent_optimizer, "has_valid_api_key", lambda: True)
    monkeypatch.setattr(agent_optimizer, "check_before_call", lambda *a, **k: None)
    monkeypatch.setattr(agent_optimizer, "resolve_policy_model", lambda model: (model, None))
    return completions


def _prompt_of(completions: _FakeCompletions) -> str:
    assert completions.calls, "未发起 LLM 调用"
    return completions.calls[0]["messages"][0]["content"]


def test_probe_context_enters_optimize_prompt(fake_llm):
    job_json = {"title": "仓库理货员", "description": "负责货物搬运、装卸、盘点，能适应两班倒"}
    probe = build_probe_questions(job_json)
    assert probe["job_type"] == "physical"
    answers = {
        "physical_stamina": "可连续高强度作业 8 小时以上",
        "physical_experience": "3 年仓库理货，日均搬运 8 吨，持叉车证",
    }
    context = format_probe_context(answers, probe)
    assert context and "8 吨" in context

    asyncio.run(
        agent_optimizer.optimize_resume(
            {"summary": "原简历"}, job_json, {"rewrite_strategy": {}}, None, context
        )
    )

    prompt = _prompt_of(fake_llm)
    # 用户答过的具体事实必须原样出现在提示词里（模型据此改写，而不是自己编）
    assert "8 吨" in prompt
    assert "叉车证" in prompt
    assert "连续高强度作业" in prompt
    # 「不得编造」约束随片段一起进提示词
    assert "编造" in prompt


def test_optimize_prompt_without_probe_has_no_probe_block(fake_llm):
    asyncio.run(
        agent_optimizer.optimize_resume({"summary": "原简历"}, {"title": "后端开发"}, {"rewrite_strategy": {}})
    )
    prompt = _prompt_of(fake_llm)
    assert "候选人补充信息" not in prompt


def _fake_record(original: dict, optimized: dict, match_score: int | None = 82):
    return SimpleNamespace(
        id="opt-1",
        resume_id="res-1",
        job_image_id="job-1",
        optimized_json=optimized,
        original_json=original,
        layout_json=None,
        template=None,
        theme_config=None,
        changes_description="补充量化描述 2 条",
        custom_instructions=None,
        pdf_url=None,
        match_score=match_score,
        job_title="仓库理货员",
        company="示例物流",
        category="其他",
        thumbnail_url=None,
        is_favorite=False,
        satisfaction_score=None,
        feedback_text=None,
        parent_record_id=None,
        refine_count=0,
        deleted_at=None,
        status="completed",
        created_at=None,
    )


def test_to_response_always_carries_feedback_fields():
    """异步任务完成时结果由 _to_response 序列化，四个字段必须齐备。"""
    from app.api.optimization import _to_response

    original = {"summary": "负责仓库日常作业", "skills": ["Excel"], "experience": []}
    optimized = {
        "summary": "负责仓库日常作业，日均处理 300 单，差错率低于 0.1%",
        "skills": ["Excel", "叉车证", "WMS"],
        "experience": [{"name": "某物流", "role": "理货员", "points": ["连续搬运 25 公斤货物 4 小时"]}],
    }
    resp = _to_response(_fake_record(original, optimized))

    assert resp.highlights, "highlights 不应为空"
    assert len(resp.highlights) <= 4
    assert resp.encouragement and resp.next_step
    assert resp.version_stats["skill_count"] == 3
    assert resp.version_stats["new_skill_count"] == 2
    # 与独立规则引擎口径一致（同一记录同 seed → 措辞恒定）
    again = _to_response(_fake_record(original, optimized))
    assert again.encouragement == resp.encouragement
    assert build_result_feedback(original, optimized, 82, seed="opt-1")["highlights"] == resp.highlights
    assert build_version_stats(original, optimized) == resp.version_stats


def test_to_response_survives_empty_json():
    """老记录/异常数据（optimized_json 为空）不能 500。"""
    from app.api.optimization import _to_response

    resp = _to_response(_fake_record({}, {}, match_score=None))
    assert isinstance(resp.highlights, list)
    assert resp.encouragement
    assert resp.version_stats == build_version_stats({}, {})
