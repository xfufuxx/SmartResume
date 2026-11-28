"""学习推荐路线：结构清洗、链接回填、mock 降级（纯函数，无网络）。"""

import pytest

from app.services import learning_path as lp
from app.services.cert_catalog import CERT_CATALOG
from app.services.learning_path import (
    MAX_STAGES,
    RESOURCE_KINDS,
    _mock_learning_path,
    generate_learning_path,
    normalize_learning_path,
)

CATALOG_LINKS = {str(it["link"]) for it in CERT_CATALOG}


class TestNormalize:
    def test_stage_limit_and_shape(self):
        raw = {
            "target_role": "数据分析师",
            "readiness": {"level": "进阶", "summary": "基础不错", "strengths": ["SQL"], "gaps": ["统计"]},
            "stages": [
                {"title": f"阶段{i}", "resources": [{"title": f"资源{i}", "kind": "course"}]}
                for i in range(8)
            ],
        }
        result = normalize_learning_path(raw, "tech")
        assert result["job_type"] == "tech"
        assert 1 <= len(result["stages"]) <= MAX_STAGES
        for idx, stage in enumerate(result["stages"], start=1):
            assert stage["index"] == idx
            assert stage["title"]
            assert isinstance(stage["resources"], list)

    def test_empty_stages_falls_back_to_rule_route(self):
        result = normalize_learning_path({"stages": []}, "tech", {"title": "开发"})
        assert result["source"] == "rule"
        assert len(result["stages"]) >= 3

    def test_kind_whitelist(self):
        raw = {
            "stages": [
                {
                    "title": "阶段一",
                    "resources": [
                        {"title": "A", "kind": "podcast"},
                        {"title": "B", "kind": "video"},
                    ],
                }
            ]
        }
        resources = normalize_learning_path(raw, "tech")["stages"][0]["resources"]
        assert all(r["kind"] in RESOURCE_KINDS for r in resources)
        assert resources[0]["kind"] == "course"  # 非法类型归为课程

    def test_catalog_link_backfill(self):
        raw = {
            "stages": [
                {
                    "title": "阶段一",
                    "resources": [{"title": "华为认证 HCIA/HCIP/HCIE（数通/云/鸿蒙）", "kind": "course"}],
                }
            ]
        }
        res = normalize_learning_path(raw, "tech")["stages"][0]["resources"][0]
        assert res["source"] == "catalog"
        assert res["link"].startswith("https://e.huawei.com")
        assert res["provider"] == "华为"

    def test_untrusted_link_falls_back_to_search(self):
        raw = {
            "stages": [
                {
                    "title": "阶段一",
                    "resources": [
                        {"title": "某个不存在的视频", "kind": "video", "link": "https://evil.example.com/x"},
                    ],
                }
            ]
        }
        res = normalize_learning_path(raw, "tech")["stages"][0]["resources"][0]
        assert res["source"] == "search"
        assert res["link"].startswith("https://search.bilibili.com/")
        # 绝不能把未白名单的域名透给前端
        assert "evil.example.com" not in res["link"]

    def test_duplicate_titles_removed(self):
        raw = {
            "stages": [
                {"title": "阶段一", "resources": [{"title": "同名资源"}, {"title": "同名资源"}]},
                {"title": "阶段二", "resources": [{"title": "同名资源"}]},
            ]
        }
        stages = normalize_learning_path(raw, "tech")["stages"]
        titles = [r["title"] for s in stages for r in s["resources"]]
        assert titles.count("同名资源") == 1

    def test_missing_title_resource_skipped(self):
        raw = {"stages": [{"title": "阶段一", "resources": [{"kind": "video"}, {"title": "有效"}]}]}
        resources = normalize_learning_path(raw, "tech")["stages"][0]["resources"]
        assert [r["title"] for r in resources] == ["有效"]

    def test_cert_focuses_collected(self):
        raw = {
            "stages": [
                {"title": "A", "cert_focus": "云原生认证", "resources": []},
                {
                    "title": "B",
                    "resources": [{"title": "华为认证 HCIA/HCIP/HCIE（数通/云/鸿蒙）", "kind": "course"}],
                },
            ]
        }
        result = normalize_learning_path(raw, "tech")
        assert "云原生认证" in result["cert_focuses"]
        assert any("华为" in f for f in result["cert_focuses"])


class TestRuleRoute:
    @pytest.mark.parametrize("job_type", ["physical", "tech", "finance", "design", "sales", "general"])
    def test_all_types_produce_usable_route(self, job_type):
        route = _mock_learning_path(job_type)
        assert route["job_type"] == job_type
        assert len(route["stages"]) == 3
        kinds = set()
        for stage in route["stages"]:
            assert stage["title"] and stage["goal"] and stage["checkpoint"]
            assert stage["resources"], f"{job_type} 的 {stage['title']} 没有资源"
            for res in stage["resources"]:
                assert res["title"]
                assert res["kind"] in RESOURCE_KINDS
                assert res["link"] and res["link"].startswith(("https://", "http://"))
                kinds.add(res["kind"])
        # 需求要求同时给出视频、文章、课程三类内容
        assert {"course", "video", "article"} <= kinds, f"{job_type} 资源形式不足：{kinds}"

    def test_physical_route_is_job_relevant(self):
        route = _mock_learning_path("physical")
        text = " ".join(
            f"{s['title']} {s['goal']} {s.get('cert_focus', '')} " + " ".join(r["title"] for r in s["resources"])
            for s in route["stages"]
        )
        assert any(word in text for word in ("特种作业", "安全员", "工业机器人", "物流", "供应链"))
        # 体力岗不应出现纯编程课程
        assert "CS50" not in text or "编程" not in text

    def test_catalog_links_are_real(self):
        route = _mock_learning_path("tech")
        for stage in route["stages"]:
            for res in stage["resources"]:
                if res["source"] == "catalog":
                    assert res["link"] in CATALOG_LINKS


class TestDegrade:
    @pytest.mark.asyncio
    async def test_no_api_key_uses_rule_route(self, monkeypatch):
        monkeypatch.setattr(lp, "has_valid_api_key", lambda: False)
        monkeypatch.setattr(lp, "ensure_mock_allowed", lambda *a, **k: None)
        route = await generate_learning_path({"skills": ["a"]}, {"title": "搬运工"})
        assert route["source"] == "rule"
        assert route["job_type"] == "physical"
        assert route["stages"]
