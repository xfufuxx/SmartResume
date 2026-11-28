"""岗位类型识别 + 优化前针对性提问（规则表，可扩展）。

设计目标
--------
1. **规则可扩展**：新增岗位类型只需往 `JOB_PROBE_RULES` 里加一条，不改任何调用方；
2. **零 LLM 成本**：问题由规则生成，不调大模型、不耗额度，毫秒级返回；
3. **回答必须可追溯**：只把用户真实回答拼进优化提示词，并显式约束「不得编造」；
4. **可测试**：全部纯函数，输入输出确定（`tests/test_job_probe_rules.py`）。

岗位类型判定用关键词加权：岗位标题权重最高（3），技能/职责次之（1）。
命中数为 0 时回退 `general`（通用提问），绝不返回空问题列表。
"""
from __future__ import annotations

import re
from typing import Any

#: 用户单个回答的最大长度（字符）。超出截断，防止把整段简历塞进 prompt。
MAX_ANSWER_CHARS = 300
#: 单次最多采纳的回答条数（防御异常请求）
MAX_ANSWERS = 10
#: 单次返回的最大问题数（避免优化前问卷过长）
MAX_QUESTIONS = 5

# ── 问题结构 ─────────────────────────────────────────────────────
# kind: single=单选 / multi=多选 / text=简答
# options: single/multi 的选项（text 类型为空）
# why: 这题用来补什么信息（展示给用户，解释"为什么问这个"）

JOB_PROBE_RULES: dict[str, dict[str, Any]] = {
    "physical": {
        "label": "体力劳动 / 一线操作",
        "keywords": [
            "普工", "操作工", "搬运", "装卸", "仓储", "仓库", "物流", "配送", "快递",
            "司机", "驾驶", "叉车", "保安", "保洁", "清洁", "服务员", "餐饮", "厨师",
            "后厨", "施工", "建筑", "电工", "焊工", "装配", "流水线", "车间", "巡检",
            "体力", "高空", "夜班", "押运", "理货", "分拣",
        ],
        "questions": [
            {
                "id": "physical_stamina",
                "question": "这份工作需要长时间站立 / 走动 / 搬运，你的体力状况如何？",
                "kind": "single",
                "options": ["可连续高强度作业 8 小时以上", "可胜任常规强度，重体力需协助", "能适应，但需要规律休息", "暂未做过重体力工作"],
                "why": "招聘方最关心能否扛住班次强度，写清体力边界比空喊「吃苦耐劳」可信",
            },
            {
                "id": "physical_endurance",
                "question": "你能接受的班次与连续作业节奏是？",
                "kind": "multi",
                "options": ["白班", "两班倒", "三班倒", "长期夜班", "旺季加班 / 连班", "仅固定白班不加班"],
                "why": "班次匹配度直接决定到岗后能否稳定留下",
            },
            {
                "id": "physical_experience",
                "question": "相关一线经验与持证情况（有就写清年限与设备/场景）",
                "kind": "text",
                "placeholder": "例：3 年仓库理货，日均搬运 8 吨；持叉车证，熟练驾驶前移式叉车",
                "why": "同岗位经验 + 特种作业证是最硬的加分项，比通用描述更有说服力",
            },
            {
                "id": "physical_safety",
                "question": "安全与规范方面，有哪些可写的记录？",
                "kind": "multi",
                "options": ["连续 X 个月零安全事故", "熟悉 5S / 6S 现场管理", "接受过安全培训并考核合格", "带过新人 / 小组", "暂无"],
                "why": "一线岗位的安全记录与带人能力，是从普工往班组长走的信号",
            },
        ],
    },
    "tech": {
        "label": "技术研发 / 工程",
        "keywords": [
            "开发", "工程师", "研发", "后端", "前端", "全栈", "算法", "架构", "测试",
            "运维", "devops", "sre", "数据", "java", "python", "go", "c++", "javascript",
            "react", "vue", "spring", "kubernetes", "docker", "云原生", "嵌入式", "驱动",
            "数据库", "dba", "安全", "网络", "实施", "技术支持",
        ],
        "questions": [
            {
                "id": "tech_stack",
                "question": "这个岗位最核心的技术栈，你实际用过哪些？（写清深度）",
                "kind": "text",
                "placeholder": "例：Python/FastAPI 3 年（主导过 2 个线上系统）；K8s 仅了解，未独立运维",
                "why": "区分「熟练 / 了解」能避免面试被追问时露怯，也让简历更可信",
            },
            {
                "id": "tech_scale",
                "question": "你负责过的系统规模或复杂度是？",
                "kind": "single",
                "options": ["日均百万级以上请求 / 亿级数据", "十万级请求 / 千万级数据", "内部系统或中小流量", "以个人项目 / 学习项目为主"],
                "why": "规模是技术岗最直观的能力刻度，比「高并发」这类形容词有力",
            },
            {
                "id": "tech_ownership",
                "question": "你在项目中的角色与贡献边界是？",
                "kind": "multi",
                "options": ["独立负责模块设计与落地", "主导技术选型 / 架构评审", "带 2 人以上小团队", "负责线上故障排查与稳定性", "参与需求评审与排期", "配合他人完成分配任务"],
                "why": "「主导」与「参与」对应不同职级，写错会在背调或面试中被戳破",
            },
            {
                "id": "tech_result",
                "question": "有没有可量化的技术成果？（性能、稳定性、成本、效率）",
                "kind": "text",
                "placeholder": "例：接口 P99 从 800ms 降到 120ms；服务器成本每月降 30%；发布效率从 2 天缩短到 2 小时",
                "why": "技术岗的差异化几乎全靠数字，写不出数字时至少写清影响范围",
            },
        ],
    },
    "design": {
        "label": "设计 / 创意",
        "keywords": ["设计", "ui", "ux", "视觉", "交互", "平面", "美工", "插画", "动画", "剪辑", "摄影", "品牌", "创意", "美术", "工业设计", "建模"],
        "questions": [
            {
                "id": "design_portfolio",
                "question": "你的作品集方向与代表项目是？",
                "kind": "text",
                "placeholder": "例：B 端后台重构（12 个核心页面），上线后任务完成率提升 18%；作品集链接…",
                "why": "设计岗先看作品再看简历，把作品集入口写进简历能显著提高回复率",
            },
            {
                "id": "design_process",
                "question": "你完整参与过哪几个设计环节？",
                "kind": "multi",
                "options": ["用户调研 / 访谈", "信息架构与流程", "交互原型", "视觉定稿", "设计规范 / 组件库", "上线后数据复盘", "与开发对接走查"],
                "why": "环节覆盖度决定你是执行型还是全链路设计师",
            },
            {
                "id": "design_impact",
                "question": "设计带来的业务结果（转化、效率、口碑）",
                "kind": "text",
                "placeholder": "例：改版后注册转化率从 12% 提升到 19%；组件库让设计交付提速 40%",
                "why": "能讲清设计价值的候选人，比只放效果图的更稀缺",
            },
        ],
    },
    "sales": {
        "label": "销售 / 客户成功",
        "keywords": ["销售", "客户", "商务", "bd", "渠道", "大客户", "电话销售", "门店", "导购", "招商", "客户成功", "售后", "客服"],
        "questions": [
            {
                "id": "sales_number",
                "question": "你的业绩数字（写清周期、口径、排名）",
                "kind": "text",
                "placeholder": "例：2024 年个人回款 680 万，完成率 135%，团队 12 人中排第 2",
                "why": "销售岗只看数字：周期 + 口径 + 排名，三样齐全才可信",
            },
            {
                "id": "sales_channel",
                "question": "你擅长哪类客户与获客方式？",
                "kind": "multi",
                "options": ["大客户 / 招投标", "中小企业批量签单", "电话 / 线上获客", "门店到店转化", "渠道 / 代理商拓展", "老客户续约与增购"],
                "why": "客户类型决定方法可迁移性，跨类型转岗需要主动解释",
            },
            {
                "id": "sales_cycle",
                "question": "典型成单周期与客单价",
                "kind": "single",
                "options": ["1 周内 / 低客单", "1 个月内 / 中等客单", "3~6 个月 / 高客单", "6 个月以上 / 项目型"],
                "why": "周期与客单决定岗位画像，写错会显得不了解行业",
            },
        ],
    },
    "ops": {
        "label": "运营 / 市场 / 内容",
        "keywords": ["运营", "市场", "营销", "推广", "新媒体", "内容", "编辑", "文案", "策划", "活动", "社群", "用户", "增长", "投放", "电商", "直播"],
        "questions": [
            {
                "id": "ops_metric",
                "question": "你负责过的核心指标与结果",
                "kind": "text",
                "placeholder": "例：公众号从 2 万涨到 9 万粉；投放 ROI 从 1.2 提到 2.6；社群月活 3 万",
                "why": "运营岗最忌只写「负责××」，写清指标变化才有说服力",
            },
            {
                "id": "ops_channel",
                "question": "你实操过的渠道 / 平台",
                "kind": "multi",
                "options": ["微信公众号 / 视频号", "抖音 / 快手", "小红书", "B 站", "知乎", "电商平台（淘系/京东/拼多多）", "信息流投放", "私域社群", "线下活动"],
                "why": "渠道经验迁移成本高，明确写出来能过滤掉不匹配的岗位",
            },
            {
                "id": "ops_budget",
                "question": "你管理过的预算或团队规模",
                "kind": "single",
                "options": ["无预算 / 个人执行", "10 万以内 / 1~2 人", "10~100 万 / 3~5 人", "100 万以上 / 5 人以上"],
                "why": "预算与团队规模决定你是执行岗还是操盘岗",
            },
        ],
    },
    "finance": {
        "label": "财会 / 金融 / 法务",
        "keywords": ["会计", "财务", "审计", "税务", "出纳", "成本", "金融", "投资", "风控", "信贷", "证券", "基金", "法务", "合规", "cpa", "acca"],
        "questions": [
            {
                "id": "fin_cert",
                "question": "你已取得或正在考的资格",
                "kind": "multi",
                "options": ["初级会计", "中级会计", "CPA（含在考科目）", "税务师", "ACCA", "CFA / FRM", "法律职业资格", "暂无"],
                "why": "财会岗证书是硬门槛，在考科目也值得写（体现规划性）",
            },
            {
                "id": "fin_scope",
                "question": "你处理过的业务体量",
                "kind": "single",
                "options": ["单体小微企业", "中型企业（年营收千万级）", "集团 / 多主体合并", "上市公司 / 需对外披露"],
                "why": "体量决定你熟悉的是记账还是合并报表、披露",
            },
            {
                "id": "fin_achievement",
                "question": "可写进简历的具体成果",
                "kind": "text",
                "placeholder": "例：主导年度汇算清缴零补税；搭建成本核算模型，月结从 7 天缩到 3 天",
                "why": "财务的「效率提升 / 风险规避」比「熟悉报税流程」更有分量",
            },
        ],
    },
    "education": {
        "label": "教育 / 培训",
        "keywords": ["教师", "老师", "讲师", "培训", "教研", "课程", "助教", "班主任", "辅导", "留学", "教务"],
        "questions": [
            {
                "id": "edu_license",
                "question": "教师资格与授课科目",
                "kind": "text",
                "placeholder": "例：高中数学教师资格证；主讲高考数学 5 年，累计 600+ 课时",
                "why": "持证与科目直接决定能否上岗，课时量体现经验厚度",
            },
            {
                "id": "edu_outcome",
                "question": "你的教学成果",
                "kind": "multi",
                "options": ["学员提分 / 通过率数据", "续班率 / 满意度", "公开课 / 讲座场次", "教研产品 / 教材编写", "带教新教师", "竞赛或升学成果"],
                "why": "教学成果是教育岗唯一硬通货，能量化就不要只写「认真负责」",
            },
            {
                "id": "edu_style",
                "question": "你擅长的班型与学段",
                "kind": "single",
                "options": ["小学", "初中", "高中", "成人 / 职业培训", "一对一", "大班课"],
                "why": "学段与班型决定教学方法的可迁移性",
            },
        ],
    },
    "healthcare": {
        "label": "医疗 / 健康",
        "keywords": ["医生", "护士", "护理", "药师", "医技", "康复", "临床", "诊所", "口腔", "影像", "检验", "健康管理", "养老"],
        "questions": [
            {
                "id": "med_license",
                "question": "执业资格与职称",
                "kind": "text",
                "placeholder": "例：执业护士证；护师职称；三甲医院内科 4 年",
                "why": "医疗岗资质是准入条件，缺失会直接被筛掉",
            },
            {
                "id": "med_scope",
                "question": "你熟悉的科室 / 场景与操作",
                "kind": "text",
                "placeholder": "例：ICU 3 年，熟练呼吸机、CRRT、深静脉维护；参与 200+ 例危重抢救",
                "why": "具体操作与病例量比「熟悉护理流程」更能证明能力",
            },
        ],
    },
    "management": {
        "label": "管理 / 综合职能",
        "keywords": ["经理", "主管", "总监", "负责人", "项目管理", "项目经理", "行政", "人事", "hr", "招聘", "运营总监", "厂长", "店长"],
        "questions": [
            {
                "id": "mgmt_team",
                "question": "你的团队规模与管理边界",
                "kind": "single",
                "options": ["无下属 / 个人贡献者", "1~3 人", "4~10 人", "11~50 人", "50 人以上"],
                "why": "管理幅度是职级判断的第一依据",
            },
            {
                "id": "mgmt_result",
                "question": "你主导过的关键项目与结果",
                "kind": "text",
                "placeholder": "例：主导仓储系统切换，3 个月上线，人均效率提升 25%，零停产",
                "why": "管理岗看的不是「管了谁」，而是「带来了什么变化」",
            },
            {
                "id": "mgmt_scope",
                "question": "你负责过的职能范围",
                "kind": "multi",
                "options": ["目标制定与考核", "预算与成本", "招聘与培养", "跨部门协同", "流程与制度搭建", "对外客户 / 供应商"],
                "why": "职能覆盖度决定你能否直接接管同类团队",
            },
        ],
    },
}

#: 通用问题（所有岗位都会追问，最多取前若干条补齐到 MAX_QUESTIONS）
GENERAL_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "general_motivation",
        "question": "你选择这个岗位/行业的原因是什么？（一句话即可）",
        "kind": "text",
        "placeholder": "例：做过 3 年仓储，想转到更有成长空间的供应链管理岗",
        "why": "转岗动机写得清楚，能显著降低 HR 对稳定性的疑虑",
    },
    {
        "id": "general_highlight",
        "question": "这份简历里你最希望被看到的一件事是？",
        "kind": "text",
        "placeholder": "例：独立把一条产线的良率从 92% 提到 98%",
        "why": "把最强的一点提到摘要与首条经历，是提升回复率最有效的一步",
    },
    {
        "id": "general_constraint",
        "question": "有没有必须写清的客观情况？（到岗时间、地点、证书在途等）",
        "kind": "text",
        "placeholder": "例：一个月内到岗；可接受长三角出差；叉车证 12 月下证",
        "why": "提前说清限制条件，避免面试后因硬条件谈崩",
    },
]

#: 岗位类型识别时的权重：标题命中算 3 分，其它文本命中算 1 分
_TITLE_WEIGHT = 3
_BODY_WEIGHT = 1


def _collect_text(job_json: dict | None) -> tuple[str, str]:
    """把岗位 JSON 拆成「标题文本」与「正文文本」两段，便于加权。"""
    if not isinstance(job_json, dict):
        return "", ""

    title_parts: list[str] = []
    for key in ("title", "job_title", "position", "name"):
        value = job_json.get(key)
        if isinstance(value, str):
            title_parts.append(value)

    body_parts: list[str] = []
    for key in ("company", "description", "requirements", "responsibilities", "summary"):
        value = job_json.get(key)
        if isinstance(value, str):
            body_parts.append(value)
        elif isinstance(value, list):
            body_parts.extend(str(v) for v in value)

    for group_key in ("must_have", "nice_to_have"):
        group = job_json.get(group_key)
        if isinstance(group, dict):
            for value in group.values():
                if isinstance(value, str):
                    body_parts.append(value)
                elif isinstance(value, list):
                    body_parts.extend(str(v) for v in value)

    skills = job_json.get("skills")
    if isinstance(skills, list):
        body_parts.extend(str(v) for v in skills)
    elif isinstance(skills, str):
        body_parts.append(skills)

    return " ".join(title_parts).lower(), " ".join(body_parts).lower()


def detect_job_type(job_json: dict | None) -> str:
    """按关键词加权识别岗位类型；无命中时回退 `general`。

    纯函数：同一输入永远得到同一结果（便于单测与前端预览）。
    """
    title, body = _collect_text(job_json)
    best_key = "general"
    best_score = 0
    for key, rule in JOB_PROBE_RULES.items():
        score = 0
        for keyword in rule["keywords"]:
            kw = keyword.lower()
            if kw in title:
                score += _TITLE_WEIGHT
            if kw in body:
                score += _BODY_WEIGHT
        if score > best_score:
            best_key, best_score = key, score
    return best_key


def job_type_label(job_type: str) -> str:
    rule = JOB_PROBE_RULES.get(job_type)
    return rule["label"] if rule else "通用岗位"


def build_probe_questions(job_json: dict | None, job_type: str | None = None) -> dict:
    """生成优化前问卷：类型专属问题在前，通用问题补齐。

    返回 `{job_type, job_type_label, questions}`；questions 最多 MAX_QUESTIONS 条，
    同 id 不重复（规则表里类型专属题与通用题 id 不冲突，仍做一次防御性去重）。
    """
    resolved = job_type if job_type in JOB_PROBE_RULES else detect_job_type(job_json)
    rule = JOB_PROBE_RULES.get(resolved)
    specific = list(rule["questions"]) if rule else []
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for question in [*specific, *GENERAL_QUESTIONS]:
        qid = str(question.get("id") or "").strip()
        if not qid or qid in seen:
            continue
        seen.add(qid)
        merged.append(
            {
                "id": qid,
                "question": question["question"],
                "kind": question.get("kind", "text"),
                "options": list(question.get("options") or []),
                "placeholder": question.get("placeholder", ""),
                "why": question.get("why", ""),
            }
        )
        if len(merged) >= MAX_QUESTIONS:
            break

    return {
        "job_type": resolved,
        "job_type_label": job_type_label(resolved),
        "questions": merged,
    }


def _clean_answer(value: Any) -> str:
    if isinstance(value, list):
        value = "、".join(str(v) for v in value if str(v).strip())
    if not isinstance(value, str):
        return ""
    # 去掉控制字符与多余空白，压缩换行，避免污染提示词结构
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > MAX_ANSWER_CHARS:
        cleaned = cleaned[:MAX_ANSWER_CHARS] + "…"
    return cleaned


def sanitize_answers(answers: dict | None, allowed_ids: set[str] | None = None) -> dict[str, str]:
    """过滤非法 key / 空值 / 超长值，返回干净的 `{question_id: answer}`。"""
    if not isinstance(answers, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in answers.items():
        qid = str(key).strip()
        if not qid or (allowed_ids is not None and qid not in allowed_ids):
            continue
        cleaned = _clean_answer(value)
        if cleaned:
            out[qid] = cleaned
        if len(out) >= MAX_ANSWERS:
            break
    return out


def format_probe_context(answers: dict | None, probe: dict | None = None) -> str:
    """把问答转成提示词片段；无有效回答时返回空串（调用方据此不加额外约束）。

    输出显式包含「不得编造」约束——模型很容易把用户提到的 3 年经验扩写成 8 年，
    这条约束与 OPTIMIZE_SYSTEM_PROMPT 的第 1 条形成双重保险。
    """
    if not isinstance(answers, dict) or not answers:
        return ""
    id_to_question: dict[str, str] = {}
    has_probe = isinstance(probe, dict)
    if has_probe:
        for q in probe.get("questions") or []:
            if isinstance(q, dict) and q.get("id"):
                id_to_question[str(q["id"])] = str(q.get("question") or "")
    # 给了问卷就按题目白名单过滤（哪怕题目列表为空，也不接受任何 key）；
    # 未给问卷（None）时才退化为不过滤，供内部/测试直接调用
    cleaned = sanitize_answers(answers, set(id_to_question) if has_probe else None)
    if not cleaned:
        return ""

    lines = []
    for qid, answer in cleaned.items():
        label = id_to_question.get(qid) or qid
        lines.append(f"- {label} → {answer}")
    return (
        "\n【候选人补充信息（优化前问答，来自用户本人回答）】\n"
        + "\n".join(lines)
        + "\n使用约束：只在上述回答明确覆盖的范围内强化表述；"
        "不得编造年限、证书、业绩数字或未提及的设备/技能。"
        "若回答与简历原文冲突，以回答为准，并在措辞上保持保守。"
    )
