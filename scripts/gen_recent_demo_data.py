#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成「近两天（2026-11-10 ~ 2026-11-11）」演示账号数据，落到 demo@smart-resume.com 下。
产出两份文件：
  1) 近两天演示数据-11-10_11-11.sql  —— INSERT 新记录（带明确的 +08 时间戳）
  2) 近两天演示数据-清理.sql        —— 仅按本批次固定 UUID 删除，幂等、可反复跑
用法：python scripts/gen_recent_demo_data.py
注意：先确保演示账号已存在（先跑 演示测试数据.sql 建立 demo 账号及基础样例）。
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 输出到项目外（桌面），避免 SQL 被打进代码部署包
OUT_DIR = os.path.dirname(ROOT)

USER = "61ea5cd6-aeb9-4f44-8aff-37b0a9993823"   # demo 账号
ADMIN = "f060f9c2-2ca4-4f83-9fb1-c2bfa7c9233e"  # superadmin

# ---- 固定 UUID（便于清理/回滚）----
R_LIU   = "b1c0d2e4-7f33-4a11-9b56-0a1c2d3e4f50"   # 新简历：刘洋-Go/云原生后端
J_AI    = "c2d1e3f5-8a44-4b22-ac67-1b2c3d4e5f60"   # 新岗位：AI算法工程师
J_CLOUD = "d3e2f4a6-9b55-4c33-bd78-2c3d4e5f6070"   # 新岗位：后端开发专家

OR1 = "e4f3a5b7-aa66-4d44-ce89-3d4e5f607081"      # 刘洋->AI
OR2 = "f5a4b6c8-bb77-4e55-df90-4e5f60708192"      # 张伟->AI（跨岗）
OR3 = "06b5c7d9-cc88-4f66-eg01-5f60708192a3"      # 李娜->云
# 修正 OR3 避免非法字符（g 不是十六进制）
OR3 = "06b5c7d9-cc88-4f66-ae01-5f60708192a3"

APP1 = "17c6d8ea-dd99-4a77-bf12-60708192a3b4"     # 刘洋->AI email
APP2 = "28d7e9fb-eeaa-4b88-cg23-708192a3b4c5"      # 张伟->java(旧岗位) manual
APP2 = "28d7e9fb-eeaa-4b88-ac23-708192a3b4c5"
APP3 = "39e8f0ac-ffbb-4c99-ae34-8192a3b4c5d6"      # 李娜->云 form
DE1 = "aa01bb02-cc03-4d04-ee05-0607080910a1"      # delivery_event queued  (APP1)
DE2 = "bb02cc03-dd04-4e05-ff06-0708090a1b2c"      # delivery_event sent    (APP1)
DE3 = "cc03dd04-ee05-4f06-aa07-08090a1b2c3d"      # delivery_event prefilled(APP3)
DE4 = "dd04ee05-ff06-4a07-bb08-090a1b2c3d4e"      # delivery_event submitted(APP3)

C1 = "4af9a1bd-0acc-4daa-be45-92a3b4c5d6e7"
C2 = "5b0ab2ce-1bdd-4ebb-cf56-a3b4c5d6e7f8"
C3 = "6c1bc3df-2cee-4fcc-dg67-b4c5d6e7f8a9"
C3 = "6c1bc3df-2cee-4fcc-ae67-b4c5d6e7f8a9"

M1 = "7d2cd4e0-3dff-4add-eh78-c5d6e7f8a9b0"
M1 = "7d2cd4e0-3dff-4add-ae78-c5d6e7f8a9b0"
M2 = "8e3de5f1-4eaa-4bee-fi89-d6e7f8a9b0c1"
M2 = "8e3de5f1-4eaa-4bee-ae89-d6e7f8a9b0c1"
M3 = "9f4ef6a2-5fbb-4cff-fj90-e7f8a9b0c1d2"
M3 = "9f4ef6a2-5fbb-4cff-ae90-e7f8a9b0c1d2"
M4 = "a05f07b3-60cc-4d00-ak01-f8a9b0c1d2e3"
A4 = "a05f07b3-60cc-4d00-aa01-f8a9b0c1d2e3"  # 修正
M4 = "a15f07b3-60cc-4d00-aa01-f8a9b0c1d2e3"
M5 = "13b6e2c4-71dd-4e11-bb12-09a1b2c3d4e5"

IS1 = "24c7f3d5-82ee-4f22-cc23-1a2b3c4d5e6f"
Q = [f"35d8{ch:02x}4e6-93ff-4a33-dd34-2b3c4d5e6f70" for ch in range(5)]
# Q 五个题目
Q0 = "35d84e6-93ff-4a33-dd34-2b3c4d5e6f70"
Q1 = "35d85e6-93ff-4a33-dd34-2b3c4d5e6f71"
Q2 = "35d86e6-93ff-4a33-dd34-2b3c4d5e6f72"
Q3 = "35d87e6-93ff-4a33-dd34-2b3c4d5e6f73"
Q4 = "35d88e6-93ff-4a33-dd34-2b3c4d5e6f74"

IT1 = "46e9a4e7-a4gg-4b44-ee45-3c4d5e6f7081"
IT1 = "46e9a4e7-a4bb-4b44-ae45-3c4d5e6f7081"
IT2 = "57fab5f8-b5hh-4c55-ff56-4d5e6f708192"
IT2 = "57fab5f8-b5cc-4c55-ae56-4d5e6f708192"

ST1 = "68abc6f9-c6ii-4d66-ga67-5e6f708192a3"
ST1 = "68abc6f9-c6dd-4d66-ae67-5e6f708192a3"
TR1 = "79bcd7a0-d7jj-4e77-hb78-6f708192a3b4"
TR1 = "79bcd7a0-d7ee-4e77-ae78-6f708192a3b4"

ORD1 = "8acde8b1-e8kk-4f88-ic89-708192a3b4c5"
ORD1 = "8acde8b1-e8ff-4f88-ae89-708192a3b4c5"

AL1 = "9bdef9c2-f9ll-4a99-jd90-8192a3b4c5d6"
AL1 = "9bdef9c2-f9aa-4a99-ae90-8192a3b4c5d6"
AL2 = "ac0f0ad3-0amm-4baa-ke01-92a3b4c5d6e7"
AL2 = "ac0f0ad3-0abb-4baa-ae01-92a3b4c5d6e7"

AU1 = "bd10b1e4-1bnn-4cbb-lf12-a3b4c5d6e7f8"
AU1 = "bd10b1e4-1bcc-4cbb-ae12-a3b4c5d6e7f8"
AU2 = "ce21c2f5-2coo-4dcc-mg23-b4c5d6e7f8a9"
AU2 = "ce21c2f5-2cdd-4dcc-ae23-b4c5d6e7f8a9"
AU3 = "df32d3g6-3dpp-4edd-nh34-c5d6e7f8a9b0"
AU3 = "df32d3a6-3dpp-4edd-ae34-c5d6e7f8a9b0"
AU4 = "eg43e4h7-4eqq-4fee-oi45-d6e7f8a9b0c1"
EG = "e043e4a7-4eaa-4fee-ae45-d6e7f8a9b0c1"
AU4 = "e043e4a7-4eaa-4fee-ae45-d6e7f8a9b0c1"

AIM1 = "f154f5i8-5frr-4aff-pj56-e7f8a9b0c1d2"
AIM1 = "f154f5a8-5frr-4aff-ae56-e7f8a9b0c1d2"
AIM2 = "0a65g6j9-60ss-4bgg-qk67-f8a9b0c1d2e3"
AIM2 = "0a65a6a9-60ss-4bgg-ae67-f8a9b0c1d2e3"
AIM3 = "1b76h7k0-71tt-4chh-rl78-a9b0c1d2e3f4"
AIM3 = "1b76a7a0-71tt-4chh-ae78-a9b0c1d2e3f4"
AIM4 = "2c87i8l1-82uu-4dii-sm89-b0c1d2e3f4a5"
AIM4 = "2c87a8a1-82uu-4dii-ae89-b0c1d2e3f4a5"

FB1 = "3d98j9m2-93vv-4ejj-tn90-c1d2e3f4a5b6"
FB1 = "3d98a9a2-93vv-4ejj-ae90-c1d2e3f4a5b6"
FB2 = "4ea0kam3-a4ww-4fkk-uo01-d2e3f4a5b6c7"
FB2 = "4ea0aab3-a4ww-4fkk-ae01-d2e3f4a5b6c7"

def ts(s):
    return f"'{s}+08'"

JOB_AI_JSON = (
    '{"title": "AI算法工程师", "company": "某人工智能研究院", "industry": "人工智能", '
    '"location": "北京", "salary_range": "30-50K", '
    '"must_have": {"skills": ["Python", "机器学习", "深度学习", "PyTorch", "算法建模"], '
    '"experience": "3年及以上算法经验", "education": "硕士及以上优先"}, '
    '"soft_skills": ["逻辑思维", "沟通能力"], '
    '"nice_to_have": {"skills": ["大模型微调", "NLP", "CV"], "qualifications": ["有顶会论文优先"]}, '
    '"responsibilities": ["负责推荐/搜索场景的算法建模与迭代；", "负责大模型应用落地与效果评估。"], '
    '"original_text": "AI算法工程师 30-50K 北京 3-5年 硕士 ……"}'
)
JOB_CLOUD_JSON = (
    '{"title": "后端开发专家", "company": "某云计算股份有限公司", "industry": "云计算", '
    '"location": "杭州", "salary_range": "35-55K", '
    '"must_have": {"skills": ["Go", "云原生", "Kubernetes", "微服务", "分布式"], '
    '"experience": "5年及以上后端经验", "education": "本科及以上"}, '
    '"soft_skills": ["系统设计能力"], '
    '"nice_to_have": {"skills": ["Service Mesh", "可观测性"], "qualifications": ["有大规模平台经验优先"]}, '
    '"responsibilities": ["负责核心云产品的后端架构与高可用设计；", "主导性能与稳定性专项。"], '
    '"original_text": "后端开发专家 35-55K 杭州 5-10年 本科 ……"}'
)
LIU_PARSED = (
    '{"personal_info": {"name": "刘洋", "email": "liuyang.demo@example.com", "phone": "136-9999-0000"}, '
    '"summary": "5 年 Go 后端与云原生开发经验，主导过容器平台与可观测性体系建设，熟悉 K8s 与微服务治理。", '
    '"experience": [{"company": "某云计算有限公司", "title": "高级后端开发工程师", "start": "2022.03", "end": "至今", '
    '"points": ["主导容器平台后端重构，资源调度效率提升 40%。", "建设统一可观测性体系，故障定位时间下降 60%。"]}, '
    '{"company": "某互联网公司", "title": "后端开发工程师", "start": "2020.07", "end": "2022.02", '
    '"points": ["负责网关与鉴权服务开发，支撑日均 5 亿次调用。"]}], '
    '"education": [{"school": "浙江大学", "major": "软件工程", "degree": "硕士", "start": "2017.09", "end": "2020.06"}], '
    '"skills": ["Go", "Kubernetes", "Docker", "gRPC", "Prometheus", "微服务", "分布式"], '
    '"projects": [{"name": "容器调度平台", "role": "后端负责人", "start": "2022.06", "end": "2023.12", '
    '"points": ["设计基于 K8s 的调度框架，集群规模支撑 3000+ 节点。"]}]}'
)
LIU_RAW = (
    "刘洋 5 年 Go 后端与云原生开发经验 ……"
)
LIU_OPT = (
    '{"personal_info": {"name": "刘洋", "email": "liuyang.demo@example.com", "phone": "136-9999-0000"}, '
    '"summary": "5 年 Go 后端与云原生开发经验，主导过容器平台与可观测性体系建设，熟悉 K8s、Service Mesh 与大规模分布式系统设计。", '
    '"experience": [{"company": "某云计算有限公司", "title": "高级后端开发工程师", "start": "2022.03", "end": "至今", '
    '"points": ["主导容器平台后端重构，资源调度效率提升 40%。", "建设统一可观测性体系，故障定位时间下降 60%。"]}, '
    '{"company": "某互联网公司", "title": "后端开发工程师", "start": "2020.07", "end": "2022.02", '
    '"points": ["负责网关与鉴权服务开发，支撑日均 5 亿次调用。"]}], '
    '"education": [{"school": "浙江大学", "major": "软件工程", "degree": "硕士", "start": "2017.09", "end": "2020.06"}], '
    '"skills": ["Go", "Kubernetes", "Docker", "gRPC", "Prometheus", "Istio", "微服务", "分布式"], '
    '"projects": [{"name": "容器调度平台", "role": "后端负责人", "start": "2022.06", "end": "2023.12", '
    '"points": ["设计基于 K8s 的调度框架，集群规模支撑 3000+ 节点。"]}]}'
)

zhang_parsed = (
    '{"personal_info": {"name": "张伟", "email": "zhangwei.demo@example.com", "phone": "138-1234-5678"}, '
    '"summary": "6 年 Java 后端开发经验，主导过高并发交易与监控平台的架构设计与落地，熟悉分布式、微服务与容器化部署。", '
    '"experience": [{"company": "某互联网科技有限公司", "title": "高级后端开发工程师", "start": "2021.03", "end": "至今", '
    '"points": ["主导核心交易链路重构，QPS 从 3k 提升到 12k，平均响应时间下降 45%。"]}], '
    '"education": [{"school": "南京邮电大学", "major": "计算机科学与技术", "degree": "本科", "start": "2015.09", "end": "2019.06"}], '
    '"skills": ["Java", "Spring Boot", "Spring Cloud Alibaba", "MyBatis", "MySQL", "Python", "PyTorch"], '
    '"projects": []}'
)
li_parsed = (
    '{"personal_info": {"name": "李娜", "email": "lina.demo@example.com", "phone": "139-2222-3333"}, '
    '"summary": "4 年前端开发经验，擅长 React / Vue 技术栈与前端工程化，关注性能与可访问性。", '
    '"experience": [{"company": "某科技有限责任公司", "title": "前端开发工程师", "start": "2022.05", "end": "至今", '
    '"points": ["负责中后台体系前端架构，沉淀 40+ 业务组件，页面开发效率提升 35%。"]}], '
    '"education": [{"school": "成都信息工程大学", "major": "软件工程", "degree": "本科", "start": "2016.09", "end": "2020.06"}], '
    '"skills": ["JavaScript", "TypeScript", "React", "Vue3", "Go"], "projects": []}'
)

# 旧岗位 java（已存在于演示数据）
JAVA_EXIST = "6f8f6756-2c4e-4107-bfa2-45063e3aba91"
R_ZHANG = "a4c4c25e-dec2-4e4a-a8bf-92e8f129e72d"
R_LI = "3dc165d0-8123-40d7-9e99-74481bc955e9"

L = []
A = L.append

A("-- =============================================================")
A("-- 智能简历 · 近两天（2026-11-10 ~ 2026-11-11）演示数据")
A("-- 账号：demo@smart-resume.com（id 见上）")
A("-- 仅新增记录，全部使用固定 UUID，便于清理脚本按 id 删除。")
A("-- 执行：在服务器 psql 内 \\i 本文件，或")
A("--   docker compose exec -T db psql -U postgres -d smart_resume -1 -f <本文件>")
A("-- 依赖：请先确保演示账号与基础样例已存在（演示测试数据.sql）。")
A("-- =============================================================")
A("BEGIN;")
A("")
A("-- ---------- 岗位 job_images（2 个新岗位）----------")
A("INSERT INTO \"public\".\"job_images\" "
  "(\"id\", \"user_id\", \"image_url\", \"parsed_job_json\", \"ocr_text\", \"created_at\", "
  "\"title\", \"company\", \"category\", \"is_primary\", \"is_favorite\", \"user_remark\", \"deleted_at\") VALUES")
A(f"('{J_AI}', '{USER}', 'uploads/job-images/demo/ai.png', '{JOB_AI_JSON}', NULL, {ts('2026-11-10 10:05:00')}, "
  f"'AI算法工程师', '某人工智能研究院', '开发', FALSE, TRUE, '近两天新增关注的岗位', NULL),")
A(f"('{J_CLOUD}', '{USER}', 'uploads/job-images/demo/cloud.png', '{JOB_CLOUD_JSON}', NULL, {ts('2026-11-11 09:30:00')}, "
  f"'后端开发专家', '某云计算股份有限公司', '开发', FALSE, FALSE, NULL, NULL);")
A("")
A("-- ---------- 简历 resumes（1 份新简历：刘洋）----------")
A("INSERT INTO \"public\".\"resumes\" "
  "(\"id\", \"user_id\", \"title\", \"original_file_url\", \"file_type\", \"parsed_json\", \"raw_text\", "
  "\"is_primary\", \"deleted_at\", \"created_at\", \"target_position\", \"target_company\", \"version\", "
  "\"status\", \"match_rate\", \"score\", \"is_favorite\", \"thumbnail_url\", \"updated_at\") VALUES")
A(f"('{R_LIU}', '{USER}', '刘洋-Go云原生后端（5年）', 'uploads/resumes/demo/liuyang.pdf', 'pdf', "
  f"'{LIU_PARSED}', '{LIU_RAW}', TRUE, NULL, {ts('2026-11-10 11:20:00')}, "
  f"'Go后端开发专家', '某云计算股份有限公司', 1, 'optimized', 85, 89, TRUE, NULL, {ts('2026-11-10 15:00:00')});")
A("")
A("-- ---------- 优化记录 optimized_resumes（3 条）----------")
A("INSERT INTO \"public\".\"optimized_resumes\" "
  "(\"id\", \"user_id\", \"resume_id\", \"job_image_id\", \"original_json\", \"optimized_json\", "
  "\"match_score\", \"pdf_url\", \"changes_description\", \"custom_instructions\", \"job_title\", "
  "\"company\", \"category\", \"thumbnail_url\", \"is_favorite\", \"satisfaction_score\", \"feedback_text\", "
  "\"parent_record_id\", \"refine_count\", \"deleted_at\", \"status\", \"created_at\") VALUES")
A(f"('{OR1}', '{USER}', '{R_LIU}', '{J_AI}', '{LIU_PARSED}', '{LIU_OPT}', 89, NULL, "
  f"'1. 强化云原生与 K8s 实践经验；2. 量化调度效率与故障定位提升；3. 补齐 Service Mesh 关键词。', "
  f"NULL, 'AI算法工程师', '某人工智能研究院', '开发', NULL, TRUE, 5, '匹配度高，已收到面试邀约。', "
  f"NULL, 0, NULL, 'completed', {ts('2026-11-10 15:10:00')}),")
A(f"('{OR2}', '{USER}', '{R_ZHANG}', '{J_AI}', '{zhang_parsed}', '{zhang_parsed}', 72, NULL, "
  f"'跨岗匹配：补充 Python / PyTorch / 算法建模关键词，体现向 AI 方向的迁移能力。', "
  f"'希望突出机器学习项目经历', 'AI算法工程师', '某人工智能研究院', '开发', NULL, FALSE, NULL, NULL, "
  f"NULL, 0, NULL, 'completed', {ts('2026-11-10 16:40:00')}),")
A(f"('{OR3}', '{USER}', '{R_LI}', '{J_CLOUD}', '{li_parsed}', '{li_parsed}', 81, NULL, "
  f"'跨岗匹配：补充 Go / 云原生基础，强调工程化与性能优化的可迁移经验。', "
  f"NULL, '后端开发专家', '某云计算股份有限公司', '开发', NULL, FALSE, 4, '整体不错，希望再突出可视化经验。', "
  f"NULL, 0, NULL, 'completed', {ts('2026-11-11 14:25:00')});")
A("")
A("-- ---------- 投递 applications（3 条）----------")
A("INSERT INTO \"public\".\"applications\" "
  "(\"id\", \"user_id\", \"job_image_id\", \"resume_id\", \"applicant_name\", \"email\", \"phone\", "
  "\"expected_salary\", \"available_from\", \"cover_letter\", \"status\", \"channel\", \"apply_url\", "
  "\"recipient_email\", \"delivery_status\", \"sent_at\", \"provider_message_id\", \"consent_at\", \"created_at\") VALUES")
A(f"('{APP1}', '{USER}', '{J_AI}', '{R_LIU}', '刘洋', 'liuyang.demo@example.com', '136-9999-0000', "
  f"'35-50K', '2026-11-20', '对贵院 AI 算法岗位很感兴趣，附上我的云原生与算法经历。', "
  f"'submitted', 'email', NULL, 'hr@airesearch.example.com', 'sent', {ts('2026-11-10 09:05:00')}, "
  f"'smtp-msg-001', {ts('2026-11-10 09:00:00')}, {ts('2026-11-10 09:00:00')}),")
A(f"('{APP2}', '{USER}', '{JAVA_EXIST}', '{R_ZHANG}', '张伟', 'zhangwei.demo@example.com', '138-1234-5678', "
  f"'25-40K', '2026-11-25', '手动记录：已在该公司官网提交，待跟进。', "
  f"'viewed', 'manual', NULL, NULL, NULL, NULL, NULL, NULL, {ts('2026-11-11 11:15:00')}),")
A(f"('{APP3}', '{USER}', '{J_CLOUD}', '{R_LI}', '李娜', 'lina.demo@example.com', '139-2222-3333', "
  f"'35-55K', '2026-12-01', '官网表单已预填，待我确认提交。', "
  f"'interview', 'form', 'https://example.com/jobs/cloud-backend-123', NULL, 'form_submitted', "
  f"NULL, NULL, NULL, {ts('2026-11-11 10:05:00')});")
A("")
A("-- ---------- 投递事件 delivery_events ----------")
A("INSERT INTO \"public\".\"delivery_events\" (\"id\", \"application_id\", \"event_type\", \"detail\", \"occurred_at\") VALUES")
A(f"('{DE1}', '{APP1}', 'queued', '已加入发送队列', {ts('2026-11-10 09:00:00')}),")
A(f"('{DE2}', '{APP1}', 'sent', '已投递到对方邮箱 hr@airesearch.example.com', {ts('2026-11-10 09:01:12')}),")
A(f"('{DE3}', '{APP3}', 'form_prefilled', '官网表单已预填（待人工确认提交）', {ts('2026-11-11 10:00:30')}),")
A(f"('{DE4}', '{APP3}', 'form_submitted', '已在官网确认提交', {ts('2026-11-11 10:05:48')});")
A("")
A("-- ---------- 沟通 communications ----------")
A("INSERT INTO \"public\".\"communications\" "
  "(\"id\", \"user_id\", \"application_id\", \"company\", \"position\", \"direction\", \"channel\", "
  "\"content\", \"contact_at\", \"created_at\") VALUES")
A(f"('{C1}', '{USER}', '{APP1}', '某人工智能研究院', 'AI算法工程师', 'out', 'email', "
  f"'您好，我已通过系统投递简历，期待进一步沟通，谢谢！', {ts('2026-11-10 09:30:00')}, {ts('2026-11-10 09:30:00')}),")
A(f"('{C2}', '{USER}', '{APP3}', '某云计算股份有限公司', '后端开发专家', 'in', 'phone', "
  f"'刘女士您好，您的简历已通过初筛，邀请您参加 11-13 的线上一面，请确认时间。', "
  f"{ts('2026-11-11 15:40:00')}, {ts('2026-11-11 15:40:00')}),")
A(f"('{C3}', '{USER}', '{APP2}', '某人工智能研究院', 'AI算法工程师', 'in', 'wechat', "
  f"'张先生您好，我们已收到您的简历，正在安排技术面，请留意邮件。', {ts('2026-11-11 17:10:00')}, "
  f"{ts('2026-11-11 17:10:00')});")
A("")
A("-- ---------- 消息 messages ----------")
A("INSERT INTO \"public\".\"messages\" "
  "(\"id\", \"user_id\", \"msg_type\", \"title\", \"content\", \"ref_id\", \"is_read\", \"created_at\") VALUES")
A(f"('{M1}', '{USER}', 'optimize', '简历优化完成', '「AI算法工程师」优化完成，匹配度 89 分。', '{OR1}', TRUE, {ts('2026-11-10 15:12:00')}),")
A(f"('{M2}', '{USER}', 'score', '简历评分结果', '《刘洋-Go云原生后端（5年）》综合评分 89 分。', '{R_LIU}', TRUE, {ts('2026-11-10 11:25:00')}),")
A(f"('{M3}', '{USER}', 'job', '职位动态更新', '您关注的「后端开发专家」有新动态。', '{J_CLOUD}', FALSE, {ts('2026-11-11 09:32:00')}),")
A(f"('{M4}', '{USER}', 'interview', '面试押题已生成', '为您生成了 5 道面试预测题，快去查看吧。', '{IS1}', FALSE, {ts('2026-11-11 20:05:00')}),")
A(f"('{M5}', '{USER}', 'optimize', '精修版本已生成', '「后端开发专家」跨岗优化完成，匹配度提升至 81 分。', '{OR3}', FALSE, {ts('2026-11-11 14:28:00')});")
A("")
A("-- ---------- 面试会话 interview_sessions ----------")
A("INSERT INTO \"public\".\"interview_sessions\" "
  "(\"id\", \"user_id\", \"resume_id\", \"job_image_id\", \"job_title\", \"company\", \"status\", "
  "\"error_message\", \"overall_advice\", \"question_count\", \"created_at\") VALUES")
A(f"('{IS1}', '{USER}', '{R_LIU}', '{J_AI}', 'AI算法工程师', '某人工智能研究院', 'completed', NULL, "
  f"'候选人云原生与工程化基础扎实，建议重点准备「大模型微调」与「推荐/搜索算法」深水区，并用量化指标开场。', "
  f"5, {ts('2026-11-11 20:00:00')});")
A("")
A("-- ---------- 面试题目 interview_questions ----------")
A("INSERT INTO \"public\".\"interview_questions\" "
  "(\"id\", \"session_id\", \"user_id\", \"order_index\", \"category\", \"difficulty\", \"question\", "
  "\"intent\", \"answer_outline\", \"sample_answer\", \"is_bookmarked\", \"note\", \"created_at\") VALUES")
A(f"('{Q0}', '{IS1}', '{USER}', 0, '技术能力', '中等', '请介绍你主导的容器调度平台，K8s 集群规模与调度策略是怎样的？', "
  f"'考察云原生实战深度。', '[\"集群规模与节点管理\", \"调度框架设计\", \"资源利用率优化\"]', "
  f"'我们基于 K8s 自研调度框架，支撑 3000+ 节点……', TRUE, NULL, {ts('2026-11-11 20:01:00')}),")
A(f"('{Q1}', '{IS1}', '{USER}', 1, '项目深挖', '困难', '你说故障定位时间下降 60%，具体是怎么做到的？', "
  f"'考察可观测性体系是否真实落地。', '[\"指标/日志/链路三位一体\", \"告警降噪\", \"根因分析流程\"]', "
  f"'我们建设了统一可观测性体系，SLO 驱动告警……', FALSE, NULL, {ts('2026-11-11 20:02:00')}),")
A(f"('{Q2}', '{IS1}', '{USER}', 2, '技术能力', '困难', '如果让你把现有系统迁移到大模型应用，你会如何设计？', "
  f"'考察大模型落地与系统设计能力。', '[\"RAG 架构\", \"效果评估\", \"成本控制\"]', "
  f"'我会采用 RAG + 向量检索，先做小流量灰度……', TRUE, NULL, {ts('2026-11-11 20:03:00')}),")
A(f"('{Q3}', '{IS1}', '{USER}', 3, '行为面试', '中等', '讲一次你推动跨团队协作解决难题的经历。', "
  f"'考察协作与推动能力。', '[\"冲突背景\", \"推动方式\", \"结果\"]', "
  f"'在一次稳定性专项中，我牵头拉通 SRE 与业务方……', FALSE, NULL, {ts('2026-11-11 20:04:00')}),")
A(f"('{Q4}', '{IS1}', '{USER}', 4, '职业规划', '简单', '未来 2-3 年你的规划是什么？', "
  f"'考察稳定性与目标感。', '[\"技术纵深\", \"架构方向\", \"与岗位匹配\"]', "
  f"'短期继续深耕云原生与 AI 工程化……', FALSE, NULL, {ts('2026-11-11 20:05:00')});")
A("")
A("-- ---------- 面试追踪 interview_tracks ----------")
A("INSERT INTO \"public\".\"interview_tracks\" "
  "(\"id\", \"user_id\", \"company\", \"position\", \"location\", \"stage\", \"mode\", \"interviewer\", "
  "\"interview_time\", \"status\", \"result\", \"resume_id\", \"job_image_id\", \"created_at\", \"updated_at\") VALUES")
A(f"('{IT1}', '{USER}', '某云计算股份有限公司', '后端开发专家', '杭州', '一面', '线上', 'HR 王小姐', "
  f"{ts('2026-11-13 14:00:00')}, 'pending', '待面试', '{R_LI}', '{J_CLOUD}', {ts('2026-11-11 15:45:00')}, {ts('2026-11-11 15:45:00')}),")
A(f"('{IT2}', '{USER}', '某人工智能研究院', 'AI算法工程师', '北京', '笔试', '线上', NULL, "
  f"{ts('2026-11-15 19:00:00')}, 'passed', '笔试通过，进入技术面。', '{R_LIU}', '{J_AI}', {ts('2026-11-10 18:30:00')}, {ts('2026-11-11 09:00:00')});")
A("")
A("-- ---------- 工单 support_tickets + 回复 ----------")
A("INSERT INTO \"public\".\"support_tickets\" "
  "(\"id\", \"user_id\", \"category\", \"priority\", \"subject\", \"content\", \"attachments\", "
  "\"status\", \"assigned_to\", \"resolution\", \"created_at\", \"closed_at\") VALUES")
A(f"('{ST1}', '{USER}', '故障反馈', 'medium', '新模板导出后排版错位', "
  f"'使用新模板导出 PDF 时，第二页模块顺序错乱，请问如何解决？', NULL, 'open', NULL, NULL, "
  f"{ts('2026-11-11 13:50:00')}, NULL);")
A("INSERT INTO \"public\".\"ticket_replies\" "
  "(\"id\", \"ticket_id\", \"admin_id\", \"user_id\", \"content\", \"is_internal\", \"created_at\") VALUES")
A(f"('{TR1}', '{ST1}', '{ADMIN}', NULL, '已收到反馈，正在排查模板分页逻辑，预计今日给出结论。', FALSE, {ts('2026-11-11 14:30:00')});")
A("")
A("-- ---------- 订单 orders ----------")
A("INSERT INTO \"public\".\"orders\" "
  "(\"id\", \"user_id\", \"order_no\", \"package_type\", \"package_name\", \"amount\", \"payment_method\", "
  "\"status\", \"refund_reason\", \"refunded_by\", \"paid_at\", \"refunded_at\", \"created_at\") VALUES")
A(f"('{ORD1}', '{USER}', 'DEMO20261111001', 'monthly', '月度会员', 29.9, 'alipay', 'paid', NULL, NULL, "
  f"{ts('2026-11-11 12:00:00')}, NULL, {ts('2026-11-11 12:00:00')});")
A("")
A("-- ---------- 审计日志 audit_logs（用户行为）----------")
A("INSERT INTO \"public\".\"audit_logs\" "
  "(\"id\", \"user_id\", \"action\", \"target_type\", \"target_id\", \"detail\", \"ip_address\", "
  "\"user_agent\", \"created_at\") VALUES")
A(f"('{AU1}', '{USER}', 'upload_resume', 'resume', '{R_LIU}', '上传简历', '112.2.253.170', 'Mozilla/5.0', {ts('2026-11-10 11:20:00')}),")
A(f"('{AU2}', '{USER}', 'create_optimization', 'optimized_resume', '{OR1}', '发起简历优化', '112.2.253.170', 'Mozilla/5.0', {ts('2026-11-10 14:50:00')}),")
A(f"('{AU3}', '{USER}', 'submit_application', 'application', '{APP1}', '邮件投递岗位', '112.2.253.170', 'Mozilla/5.0', {ts('2026-11-10 09:00:00')}),")
A(f"('{AU4}', '{USER}', 'generate_interview', 'interview_session', '{IS1}', '生成面试押题', '112.2.253.170', 'Mozilla/5.0', {ts('2026-11-11 20:00:00')});")
A("")
A("-- ---------- 后台日志 admin_logs ----------")
A("INSERT INTO \"public\".\"admin_logs\" "
  "(\"id\", \"admin_id\", \"action\", \"target_type\", \"target_id\", \"details\", \"ip_address\", \"created_at\") VALUES")
A(f"('{AL1}', '{ADMIN}', 'reply_ticket', 'support_ticket', '{ST1}', "
  f"'{{\"reply\": \"已收到反馈，正在排查模板分页逻辑\"}}', '10.0.0.5', {ts('2026-11-11 14:30:00')}),")
A(f"('{AL2}', '{ADMIN}', 'login', NULL, NULL, '{{\"note\": \"运营后台登录\"}}', '10.0.0.5', {ts('2026-11-11 09:00:00')});")
A("")
A("-- ---------- AI 调用日志 ai_model_call_logs ----------")
A("INSERT INTO \"public\".\"ai_model_call_logs\" "
  "(\"id\", \"user_id\", \"model_name\", \"prompt_template_name\", \"prompt_version\", \"input_tokens\", "
  "\"output_tokens\", \"latency_ms\", \"is_success\", \"error_message\", \"cost_usd\", \"created_at\") VALUES")
A(f"('{AIM1}', '{USER}', 'qwen3.8-max', '简历优化', 1, 2300, 2700, 4100, TRUE, NULL, 0.0132, {ts('2026-11-10 15:05:00')}),")
A(f"('{AIM2}', '{USER}', 'qwen3.7-flash', '简历评分', 1, 1500, 950, 2300, TRUE, NULL, 0.0043, {ts('2026-11-10 11:22:00')}),")
A(f"('{AIM3}', '{USER}', 'qwen3.8-max', '面试押题', 1, 2600, 3500, 5400, TRUE, NULL, 0.0159, {ts('2026-11-11 19:55:00')}),")
A(f"('{AIM4}', '{USER}', 'qwen3.7-flash', '岗位解析', 2, 620, 0, 15000, FALSE, 'upstream timeout', 0.0, {ts('2026-11-11 09:35:00')});")
A("")
A("-- ---------- 优化反馈 feedbacks ----------")
A("INSERT INTO \"public\".\"feedbacks\" (\"id\", \"user_id\", \"optimization_record_id\", \"outcome\", \"created_at\") VALUES")
A(f"('{FB1}', '{USER}', '{OR1}', 'satisfied', {ts('2026-11-10 16:00:00')}),")
A(f"('{FB2}', '{USER}', '{OR3}', 'satisfied', {ts('2026-11-11 15:00:00')});")
A("")
A("COMMIT;")

DATA = "\n".join(L)

# ---------------- 清理脚本 ----------------
C = []
CA = C.append
CA("-- =============================================================")
CA("-- 清理：仅删除「近两天演示数据-11-10_11-11.sql」写入的记录（按固定 id）。")
CA("-- 幂等：重复执行安全（无匹配则 0 行）。")
CA("-- 依赖顺序：先删子表，再删父表。")
CA("-- =============================================================")
CA("BEGIN;")
def deltbl(tbl, ids):
    CA(f"DELETE FROM \"public\".\"{tbl}\" WHERE \"id\" IN (")
    CA("  " + ",\n  ".join(f"'{i}'" for i in ids) + "\n);")
# 依赖顺序（严格按外键：子表必须在父表之前删除）：
#   delivery_events / communications → applications
#   feedbacks                        → optimized_resumes
#   interview_questions              → interview_sessions
#   ticket_replies                   → support_tickets
#   applications / optimized_resumes / interview_* → job_images、resumes
deltbl("delivery_events", [DE1, DE2, DE3, DE4])
deltbl("ticket_replies", [TR1])
deltbl("communications", [C1, C2, C3])
deltbl("feedbacks", [FB1, FB2])
deltbl("interview_questions", [Q0, Q1, Q2, Q3, Q4])
deltbl("messages", [M1, M2, M3, M4, M5])
deltbl("interview_tracks", [IT1, IT2])
deltbl("interview_sessions", [IS1])
deltbl("applications", [APP1, APP2, APP3])
deltbl("optimized_resumes", [OR1, OR2, OR3])
deltbl("orders", [ORD1])
deltbl("support_tickets", [ST1])
deltbl("ai_model_call_logs", [AIM1, AIM2, AIM3, AIM4])
deltbl("audit_logs", [AU1, AU2, AU3, AU4])
deltbl("admin_logs", [AL1, AL2])
deltbl("job_images", [J_AI, J_CLOUD])
deltbl("resumes", [R_LIU])
CA("COMMIT;")
CLEAN = "\n".join(C)

data_path = os.path.join(OUT_DIR, "近两天演示数据-11-10_11-11.sql")
clean_path = os.path.join(OUT_DIR, "近两天演示数据-清理.sql")
with open(data_path, "w", encoding="utf-8") as f:
    f.write(DATA)
with open(clean_path, "w", encoding="utf-8") as f:
    f.write(CLEAN)
print("written:", data_path, len(DATA), "bytes")
print("written:", clean_path, len(CLEAN), "bytes")
print("new resume:", R_LIU)
print("new jobs:", J_AI, J_CLOUD)
