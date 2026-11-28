"""优化结果的积极反馈 / 鼓励文案（纯规则，确定性）。"""

from app.services.encouragement import (
    build_result_feedback,
    build_version_stats,
)

BASE = {
    "skills": ["Python"],
    "summary": "后端开发",
    "experience": [{"company": "A", "title": "开发", "points": ["负责接口开发"]}],
}


class TestHighlights:
    def test_new_skills_reported(self):
        optimized = {**BASE, "skills": ["Python", "FastAPI", "Redis"]}
        result = build_result_feedback(BASE, optimized, seed="s1")
        assert any("新增 2 个" in h for h in result["highlights"])

    def test_quantified_improvement(self):
        optimized = {
            **BASE,
            "experience": [{"company": "A", "title": "开发", "points": ["接口响应降低 60%"]}],
        }
        result = build_result_feedback(BASE, optimized, seed="s1")
        assert any("量化成果" in h for h in result["highlights"])

    def test_added_modules(self):
        optimized = {**BASE, "projects": [{"name": "P", "points": ["做了个系统"]}]}
        result = build_result_feedback(BASE, optimized, seed="s1")
        assert any("项目经历" in h for h in result["highlights"])

    def test_match_score_bands(self):
        high = build_result_feedback(BASE, BASE, match_score=88, seed="s")
        mid = build_result_feedback(BASE, BASE, match_score=70, seed="s")
        low = build_result_feedback(BASE, BASE, match_score=40, seed="s")
        assert any("优先面试区间" in h for h in high["highlights"])
        assert any("基本覆盖" in h for h in mid["highlights"])
        assert any("先把岗位最看重的" in h for h in low["highlights"])

    def test_always_at_least_one_highlight(self):
        result = build_result_feedback({}, {}, seed="empty")
        assert len(result["highlights"]) >= 1
        assert len(result["highlights"]) <= 4

    def test_no_fabricated_praise_when_nothing_changed(self):
        # 无任何真实变化时，不应出现「新增技能 / 量化提升 / 补齐模块」类断言
        result = build_result_feedback(BASE, BASE, seed="same")
        joined = " ".join(result["highlights"])
        assert "新增" not in joined
        assert "量化成果变多了" not in joined

    def test_long_skill_names_stay_readable(self):
        """模型常把技能写成整句（如「数据库基础：熟悉 MySQL…」），亮点不能变成一段话。"""
        optimized = {
            **BASE,
            "skills": [
                "Python",
                "数据库基础：熟悉 MySQL / Oracle 相关查询与设计概念，有 SQL 经验可快速迁移",
                "后端相关技术栈：熟悉 Java、Spring Boot、Spring Cloud Alibaba、MyBatis、Linux",
                "接口需求分析 / 接口服务设计协作",
                "跨团队沟通与协作",
                "项目管理 / 版本发布协同",
            ],
        }
        result = build_result_feedback(BASE, optimized, seed="long")
        for h in result["highlights"]:
            assert len(h) <= 72, f"亮点过长：{h}"
        joined = " ".join(result["highlights"])
        assert "新增 6 个" in joined or "新增 5 个" in joined
        # 只列 3 个样例 + 「等」，不把 6 个全铺开
        assert joined.count("、") <= 4


class TestEncouragement:
    def test_deterministic_for_same_seed(self):
        a = build_result_feedback(BASE, BASE, seed="same-seed")
        b = build_result_feedback(BASE, BASE, seed="same-seed")
        assert a["encouragement"] == b["encouragement"]
        assert a["next_step"] == b["next_step"]

    def test_fields_present(self):
        result = build_result_feedback(BASE, BASE, seed="x")
        assert result["encouragement"].strip()
        assert result["next_step"].startswith("下一步")


class TestVersionStats:
    def test_counts(self):
        optimized = {
            "skills": ["Python", "Redis", "K8s"],
            "summary": "x",
            "experience": [{"points": ["提升 30%", "没有数字"]}],
        }
        stats = build_version_stats(BASE, optimized)
        assert stats["skill_count"] == 3
        assert stats["new_skill_count"] == 2
        assert stats["quantified_count"] == 1
        assert stats["point_count"] >= 2

    def test_empty_inputs(self):
        stats = build_version_stats(None, None)
        assert stats == {
            "skill_count": 0,
            "quantified_count": 0,
            "point_count": 0,
            "new_skill_count": 0,
        }
