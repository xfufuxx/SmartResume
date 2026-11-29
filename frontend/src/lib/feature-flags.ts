/**
 * 前端功能开关（展示层）。
 *
 * 关闭某一功能后，只隐藏「用户可见入口」，后端接口与数据保持完整：
 * - 侧边栏导航项
 * - 首页快捷工具卡
 * - 消息中心里该类型的跳转目标
 * - 简历卡片上的评分环 / 「评分最高」排序 / 快捷操作入口
 * - 功能页本身（直接访问会重定向到 /dashboard）
 *
 * 恢复方式：把开关改回 true 即可，无需改动其他文件。
 */

/** 简历评分（/scoring，四维量化打分）。后端 `/api/resume/{id}/score` 不受影响。 */
export const SCORING_ENABLED = false

/** ATS 简历体检（/ats，机器可读性规则检查）。后端 `/api/ats/check` 不受影响。 */
export const ATS_ENABLED = false

/**
 * 面试追踪（/interviews，投递记录 / 面试进度 / 沟通消息三 Tab）。
 * 与「模拟面试」（/interview，AI 面试官对话）是两个独立功能，本开关不影响后者。
 * 后端 `/api/applications` 等接口与数据保持完整。
 */
export const INTERVIEW_TRACKING_ENABLED = false
