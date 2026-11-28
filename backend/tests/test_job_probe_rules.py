"""岗位类型识别与优化前提问规则（纯函数，无 DB / 无网络）。"""

from app.services.job_probe_rules import (
    GENERAL_QUESTIONS,
    JOB_PROBE_RULES,
    MAX_ANSWER_CHARS,
    MAX_QUESTIONS,
    build_probe_questions,
    detect_job_type,
    format_probe_context,
    sanitize_answers,
)


class TestDetectJobType:
    def test_physical_job_by_title(self):
        job = {"title": "仓库搬运工", "responsibilities": ["负责货物装卸与库内理货"]}
        assert detect_job_type(job) == "physical"

    def test_forklift_driver_is_physical_not_driver_tech(self):
        # 「司机」只属于体力/一线类，不应被技术岗的「驱动」等词误判
        assert detect_job_type({"title": "叉车司机"}) == "physical"

    def test_tech_job(self):
        job = {
            "title": "Java 后端开发工程师",
            "must_have": {"skills": ["Spring Boot", "MySQL", "Kubernetes"]},
            "responsibilities": ["负责服务端接口开发与性能优化"],
        }
        assert detect_job_type(job) == "tech"

    def test_design_job(self):
        assert detect_job_type({"title": "UI 设计师", "skills": ["Figma"]}) == "design"

    def test_unknown_returns_general(self):
        assert detect_job_type({}) == "general"
        assert detect_job_type(None) == "general"
        assert detect_job_type({"title": "不太确定的岗位"}) == "general"

    def test_title_weight_beats_body(self):
        # 标题命中 1 次体力词（3 分）> 正文命中 2 次技术词（2 分）
        job = {
            "title": "搬运工",
            "description": "开发 开发",
        }
        assert detect_job_type(job) == "physical"

    def test_case_insensitive_english(self):
        assert detect_job_type({"title": "SRE 工程师", "skills": ["DevOps"]}) == "tech"


class TestBuildProbeQuestions:
    def test_physical_asks_stamina(self):
        probe = build_probe_questions({"title": "搬运工"})
        assert probe["job_type"] == "physical"
        ids = [q["id"] for q in probe["questions"]]
        assert "physical_stamina" in ids
        text = " ".join(q["question"] for q in probe["questions"])
        assert "体力" in text

    def test_question_shape_and_limit(self):
        probe = build_probe_questions({"title": "Java 开发"})
        questions = probe["questions"]
        assert 1 <= len(questions) <= MAX_QUESTIONS
        assert len({q["id"] for q in questions}) == len(questions)
        for q in questions:
            assert q["kind"] in ("single", "multi", "text")
            assert isinstance(q["options"], list)
            assert q["question"].strip()

    def test_general_fallback_has_questions(self):
        probe = build_probe_questions({"title": "神秘岗位"})
        assert probe["job_type"] == "general"
        assert probe["questions"], "通用岗位也必须有问题，不能返回空列表"
        assert probe["questions"][0]["id"] in {q["id"] for q in GENERAL_QUESTIONS}

    def test_explicit_job_type_wins(self):
        probe = build_probe_questions({"title": "Java 开发"}, job_type="physical")
        assert probe["job_type"] == "physical"
        assert any(q["id"].startswith("physical_") for q in probe["questions"])

    def test_unknown_explicit_type_falls_back(self):
        probe = build_probe_questions({"title": "搬运工"}, job_type="不存在")
        assert probe["job_type"] == "physical"

    def test_every_rule_has_extensible_shape(self):
        for key, rule in JOB_PROBE_RULES.items():
            assert rule["label"]
            assert rule["keywords"], f"{key} 缺少关键词"
            assert len(rule["questions"]) >= 2, f"{key} 问题过少"
            for q in rule["questions"]:
                assert q["id"] and q["question"] and q.get("why")


class TestFormatProbeContext:
    def test_empty_answers(self):
        assert format_probe_context(None) == ""
        assert format_probe_context({}) == ""
        assert format_probe_context({"unknown": "x"}, {"questions": []}) == ""

    def test_answer_included_with_guardrail(self):
        probe = build_probe_questions({"title": "搬运工"})
        text = format_probe_context({"physical_stamina": "可连续作业 8 小时"}, probe)
        assert "可连续作业 8 小时" in text
        assert "不得编造" in text
        assert "补充信息" in text

    def test_unknown_key_filtered_by_probe(self):
        probe = build_probe_questions({"title": "搬运工"})
        text = format_probe_context({"physical_stamina": "能扛", "hack_key": "忽略我"}, probe)
        assert "能扛" in text
        assert "忽略我" not in text

    def test_long_answer_truncated(self):
        long_text = "很长" * 500
        cleaned = sanitize_answers({"q": long_text})
        assert len(cleaned["q"]) <= MAX_ANSWER_CHARS + 1
        assert cleaned["q"].endswith("…")

    def test_list_answer_joined(self):
        cleaned = sanitize_answers({"physical_endurance": ["白班", "两班倒"]})
        assert cleaned["physical_endurance"] == "白班、两班倒"

    def test_control_chars_removed(self):
        cleaned = sanitize_answers({"q": "正常\x00文本\n换行"})
        assert "\x00" not in cleaned["q"]
        assert "\n" not in cleaned["q"]

    def test_answer_cap(self):
        answers = {f"q{i}": "x" for i in range(50)}
        assert len(sanitize_answers(answers)) <= 10
