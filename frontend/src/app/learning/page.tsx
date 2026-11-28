'use client'

/**
 * 学习推荐路线 /learning
 *
 * 目标：把「简历 → 目标岗位」的差距，翻译成 3~5 个可执行阶段，每个阶段给
 * 课程 / 视频 / 文章 / 文档资源（链接来自内置资源库或公开搜索页，不编造内容地址），
 * 并能一键跳到证书推荐模块（/certs?job_id=&focus=）继续看考证建议。
 */
import React, { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Card, Col, Empty, Row, Select, Skeleton, Tag, Typography, message } from 'antd'
import {
  AimOutlined, BookOutlined, CheckCircleOutlined,
  FileTextOutlined, LinkOutlined, PlayCircleOutlined, ReadOutlined,
  RocketOutlined, SafetyCertificateOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { useRouter } from 'next/navigation'
import { jobs, learning, resumes } from '@/lib/api'
import { getToken } from '@/lib/auth'
import AppLayout from '@/components/AppLayout'
import AuthGate from '@/components/AuthGate'
import type { JobRecord, ResumeRecord } from '@/types'

const { Text } = Typography

type ResourceKind = 'video' | 'article' | 'course' | 'doc'

interface LearnResource {
  title: string
  kind: ResourceKind
  provider: string
  link: string | null
  source: 'catalog' | 'web' | 'search'
  is_cert?: boolean
  why: string
  free?: boolean
}

interface LearnStage {
  index: number
  title: string
  goal: string
  duration: string
  checkpoint: string
  cert_focus: string
  resources: LearnResource[]
}

interface LearnRoute {
  job_type: string
  job_type_label: string
  target_role: string
  readiness: { level: string; summary: string; strengths: string[]; gaps: string[] }
  stages: LearnStage[]
  cert_focuses: string[]
  source: 'ai' | 'rule'
  notice?: string
}

const KIND_META: Record<ResourceKind, { label: string; icon: React.ReactNode; color: string }> = {
  video: { label: '视频', icon: <PlayCircleOutlined />, color: '#EF4444' },
  article: { label: '文章', icon: <FileTextOutlined />, color: '#F59E0B' },
  course: { label: '课程', icon: <ReadOutlined />, color: '#2563EB' },
  doc: { label: '文档', icon: <BookOutlined />, color: '#7C3AED' },
}

export default function LearningPathPage() {
  const router = useRouter()
  const [token, setToken] = useState<string | null>(null)
  const [resumeList, setResumeList] = useState<ResumeRecord[]>([])
  const [jobList, setJobList] = useState<JobRecord[]>([])
  const [jobTypes, setJobTypes] = useState<{ value: string; label: string }[]>([])
  const [resumeId, setResumeId] = useState('')
  const [jobId, setJobId] = useState('')
  const [jobType, setJobType] = useState<string | undefined>(undefined)
  const [loadingData, setLoadingData] = useState(true)
  const [loading, setLoading] = useState(false)
  const [route, setRoute] = useState<LearnRoute | null>(null)
  const [errorText, setErrorText] = useState('')

  useEffect(() => {
    const t = getToken()
    if (!t) { router.push('/login'); return }
    setToken(t)
  }, [router])

  useEffect(() => {
    if (!token) return
    const load = async () => {
      try {
        const [rRes, jRes, tRes] = await Promise.all([
          resumes.list().catch(() => ({ data: [] as ResumeRecord[] })),
          jobs.list('', '').catch(() => ({ data: [] as JobRecord[] })),
          learning.jobTypes().catch(() => ({ data: [] as { value: string; label: string }[] })),
        ])
        const rs = ((rRes.data || []) as ResumeRecord[]).filter((r) => !!r.parsed_json)
        const js = ((jRes.data || []) as JobRecord[]).filter((j) => !!j.parsed_job_json)
        setResumeList(rs)
        setJobList(js)
        setJobTypes((tRes.data || []) as { value: string; label: string }[])
        const primary = rs.find((r) => r.is_primary) || rs[0]
        if (primary) setResumeId(primary.id)
        if (js[0]) setJobId(js[0].id)
      } catch {
        message.error('加载简历 / 岗位数据失败')
      } finally {
        setLoadingData(false)
      }
    }
    load()
  }, [token])

  const jobTitle = useMemo(() => {
    const job = jobList.find((j) => j.id === jobId)
    return (job?.parsed_job_json?.title as string | undefined) || ''
  }, [jobList, jobId])

  const generate = async () => {
    if (!resumeId) { message.warning('请先选择一份已解析的简历'); return }
    if (!jobId && !jobType) { message.warning('请选择目标岗位，或至少选一个岗位类型'); return }
    setLoading(true)
    setRoute(null)
    setErrorText('')
    try {
      const res = await learning.path({
        resume_id: resumeId,
        job_id: jobId || undefined,
        job_type: jobType,
      })
      setRoute(res.data as LearnRoute)
    } catch (e) {
      const err = e as { response?: { status?: number; data?: { detail?: string } } }
      const detail = err?.response?.data?.detail
      const status = err?.response?.status
      setErrorText(
        detail
        || (status === 429 ? '操作过于频繁，请稍等片刻再试'
          : status === 503 ? 'AI 服务暂时不可用，已尝试降级；请稍后重试'
            : status === 402 ? 'AI 额度已用尽，请稍后重试'
              : '学习路线生成失败，请稍后重试'),
      )
    } finally {
      setLoading(false)
    }
  }

  const goCerts = (focus?: string) => {
    const params = new URLSearchParams()
    if (jobId) params.set('job_id', jobId)
    if (focus) params.set('focus', focus)
    router.push(`/certs${params.toString() ? `?${params.toString()}` : ''}`)
  }

  if (!token) return <AuthGate activeKey="learning" />

  const strengths = route?.readiness?.strengths || []
  const gaps = route?.readiness?.gaps || []

  return (
    <AppLayout activeKey="learning" title="学习路线" subtitle="按目标岗位补齐差距，每一步都有具体资源">
      <div className="app-page-enter">
        <div className="app-page-header">
          <div className="app-page-header-left">
            <h1>学习路线</h1>
            <p>选一份简历和目标岗位，得到「先补什么 → 再练什么 → 最后考什么」的分阶段计划</p>
          </div>
          {route && (
            <Button icon={<SafetyCertificateOutlined />} onClick={() => goCerts(route.cert_focuses[0])}>
              相关证书建议
            </Button>
          )}
        </div>

        <Card style={{ borderRadius: 12, marginBottom: 16 }} styles={{ body: { padding: 16 } }}>
          <Row gutter={[16, 12]} align="bottom">
            <Col xs={24} md={8}>
              <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 6 }}>简历</Text>
              <Select
                style={{ width: '100%' }}
                value={resumeId || undefined}
                onChange={setResumeId}
                loading={loadingData}
                placeholder="选择已解析的简历"
                data-testid="learn-resume"
                options={resumeList.map((r) => ({ value: r.id, label: r.title || r.id.slice(0, 8) }))}
                notFoundContent={loadingData ? '加载中…' : '暂无已解析简历'}
              />
            </Col>
            <Col xs={24} md={7}>
              <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 6 }}>目标岗位（可选）</Text>
              <Select
                style={{ width: '100%' }}
                value={jobId || undefined}
                onChange={(v) => { setJobId(v || ''); if (v) setJobType(undefined) }}
                allowClear
                loading={loadingData}
                placeholder={jobTitle || '从岗位库选择'}
                data-testid="learn-job"
                options={jobList.map((j) => ({
                  value: j.id,
                  label: (j.parsed_job_json?.title as string) || j.parsed_job_json?.company || `岗位-${j.id.slice(0, 6)}`,
                }))}
              />
            </Col>
            <Col xs={24} md={5}>
              <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 6 }}>岗位类型（无岗位时用）</Text>
              <Select
                style={{ width: '100%' }}
                value={jobType}
                onChange={(v) => { setJobType(v); if (v) setJobId('') }}
                allowClear
                placeholder="不限"
                data-testid="learn-jobtype"
                options={jobTypes}
              />
            </Col>
            <Col xs={24} md={4}>
              <Button
                type="primary"
                block
                icon={<RocketOutlined />}
                loading={loading}
                onClick={generate}
                data-testid="learn-generate"
              >
                生成路线
              </Button>
            </Col>
          </Row>
          <div style={{ marginTop: 10, fontSize: 12, color: 'var(--text-tertiary)' }}>
            生成需要 1~2 分钟；已生成的路线不会自动保存，可随时重新生成。
          </div>
        </Card>

        {errorText && (
          <Alert
            type="error"
            showIcon
            message="生成失败"
            description={errorText}
            style={{ marginBottom: 16 }}
            data-testid="learn-error"
          />
        )}

        {loading && (
          <Card style={{ borderRadius: 12 }}>
            <Skeleton active paragraph={{ rows: 8 }} />
            <div style={{ marginTop: 8, fontSize: 12, color: 'var(--text-tertiary)' }}>
              正在分析简历与岗位差距，规划阶段与资源…
            </div>
          </Card>
        )}

        {!loading && !route && !errorText && (
          <Card style={{ borderRadius: 12 }}>
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                <span style={{ color: 'var(--text-tertiary)', fontSize: 13 }}>
                  选好简历和目标岗位后点「生成路线」<br />
                  会按「补门槛 → 练成果 → 拿凭证」三段给资源和完成标准
                </span>
              }
            />
          </Card>
        )}

        {route && (
          <>
            {route.notice && (
              <Alert type="info" showIcon message={route.notice} style={{ marginBottom: 12 }} />
            )}

            <Card style={{ borderRadius: 12, marginBottom: 16 }} data-testid="learn-overview">
              <div className="learn-overview">
                <div style={{ minWidth: 0 }}>
                  <div className="learn-role">
                    <AimOutlined style={{ color: 'var(--primary-500)' }} />
                    {route.target_role}
                    <Tag color="blue" style={{ marginLeft: 4 }}>{route.job_type_label}</Tag>
                    <Tag color={route.source === 'ai' ? 'purple' : 'default'}>
                      {route.source === 'ai' ? 'AI 规划' : '通用模板'}
                    </Tag>
                  </div>
                  <div className="learn-summary">{route.readiness.summary}</div>
                  <div className="learn-level">当前阶段：{route.readiness.level}</div>
                </div>
                <div className="learn-gap-block">
                  {strengths.length > 0 && (
                    <div className="learn-gap-col">
                      <div className="learn-gap-title is-strong">已具备</div>
                      {strengths.map((s) => (
                        <div key={s} className="learn-gap-item"><CheckCircleOutlined /> {s}</div>
                      ))}
                    </div>
                  )}
                  {gaps.length > 0 && (
                    <div className="learn-gap-col">
                      <div className="learn-gap-title is-weak">要补齐</div>
                      {gaps.map((s) => (
                        <div key={s} className="learn-gap-item"><ThunderboltOutlined /> {s}</div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </Card>

            <div className="learn-stages" data-testid="learn-stages">
              {route.stages.map((stage) => (
                <div key={stage.index} className="learn-stage" data-testid="learn-stage">
                  <div className="learn-stage-rail">
                    <span className="learn-stage-index">{stage.index}</span>
                  </div>
                  <div className="learn-stage-body">
                    <div className="learn-stage-head">
                      <div>
                        <div className="learn-stage-title">{stage.title}</div>
                        <div className="learn-stage-goal">{stage.goal}</div>
                      </div>
                      <Tag>{stage.duration}</Tag>
                    </div>

                    {stage.resources.length > 0 && (
                      <div className="learn-res-list">
                        {stage.resources.map((res, i) => {
                          const meta = KIND_META[res.kind] || KIND_META.course
                          return (
                            <div key={`${res.title}-${i}`} className="learn-res" data-testid="learn-resource">
                              <div className="learn-kind" style={{ color: meta.color }}>
                                {meta.icon}
                                <span>{meta.label}</span>
                              </div>
                              <div className="learn-res-main">
                                <div className="learn-res-title">
                                  {res.title}
                                  {res.is_cert && <Tag color="gold" style={{ marginLeft: 6 }}>证书</Tag>}
                                  {res.free && <Tag color="green" style={{ marginLeft: 6 }}>免费</Tag>}
                                  {res.source === 'search' && <Tag style={{ marginLeft: 6 }}>搜索入口</Tag>}
                                </div>
                                <div className="learn-res-why">{res.why || res.provider}</div>
                              </div>
                              {res.link && (
                                <a
                                  className="learn-res-link"
                                  href={res.link}
                                  target="_blank"
                                  rel="noreferrer"
                                  data-testid="learn-resource-link"
                                >
                                  <LinkOutlined /> 去学习
                                </a>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    )}

                    <div className="learn-stage-foot">
                      {stage.checkpoint && (
                        <span className="learn-checkpoint">
                          <CheckCircleOutlined /> {stage.checkpoint}
                        </span>
                      )}
                      {stage.cert_focus && (
                        <Button
                          size="small"
                          type="link"
                          data-testid="learn-stage-certs"
                          onClick={() => goCerts(stage.cert_focus)}
                        >
                          查看「{stage.cert_focus}」相关证书 →
                        </Button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <Card style={{ borderRadius: 12, marginTop: 16 }} styles={{ body: { padding: 16 } }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <SafetyCertificateOutlined style={{ color: 'var(--warning-500)' }} />
                <div style={{ flex: 1, minWidth: 220 }}>
                  <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)' }}>
                    学完这些，下一步就是拿证
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-tertiary)' }}>
                    已按你的岗位目标匹配证书与课程，可直接看报考条件、费用与周期
                  </div>
                </div>
                <Button type="primary" icon={<SafetyCertificateOutlined />} onClick={() => goCerts(route.cert_focuses[0])}>
                  进入证书推荐
                </Button>
              </div>
            </Card>
          </>
        )}
      </div>

      <style jsx global>{`
        .learn-overview { display: flex; gap: 20px; justify-content: space-between; flex-wrap: wrap; }
        .learn-role { display: flex; align-items: center; gap: 6px; font-size: 16px; font-weight: 700; color: var(--text-primary); flex-wrap: wrap; }
        .learn-summary { margin-top: 6px; font-size: 13px; color: var(--text-secondary); line-height: 1.7; }
        .learn-level { margin-top: 6px; font-size: 12px; color: var(--text-tertiary); }
        .learn-gap-block { display: flex; gap: 28px; flex-wrap: wrap; }
        .learn-gap-col { min-width: 160px; }
        .learn-gap-title { font-size: 12px; font-weight: 600; margin-bottom: 6px; }
        .learn-gap-title.is-strong { color: var(--success-600); }
        .learn-gap-title.is-weak { color: var(--warning-600); }
        .learn-gap-item { font-size: 12px; color: var(--text-secondary); line-height: 1.9; display: flex; gap: 6px; align-items: flex-start; }
        .learn-stages { display: flex; flex-direction: column; gap: 12px; }
        .learn-stage { display: flex; gap: 14px; }
        .learn-stage-rail { display: flex; flex-direction: column; align-items: center; width: 28px; flex-shrink: 0; }
        .learn-stage-index { width: 28px; height: 28px; border-radius: 50%; background: var(--primary-500); color: #fff; display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 700; }
        .learn-stage-body { flex: 1; min-width: 0; background: var(--bg-card); border: 1px solid var(--border-light); border-radius: 12px; padding: 16px; }
        .learn-stage-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
        .learn-stage-title { font-size: 15px; font-weight: 600; color: var(--text-primary); }
        .learn-stage-goal { margin-top: 4px; font-size: 12px; color: var(--text-secondary); line-height: 1.7; }
        .learn-res-list { margin-top: 12px; display: flex; flex-direction: column; gap: 8px; }
        .learn-res { display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; border-radius: 10px; background: var(--bg-page); border: 1px solid var(--border-light); }
        .learn-kind { display: flex; align-items: center; gap: 4px; font-size: 12px; flex-shrink: 0; width: 56px; padding-top: 2px; }
        .learn-res-main { flex: 1; min-width: 0; }
        .learn-res-title { font-size: 13px; font-weight: 600; color: var(--text-primary); word-break: break-word; }
        .learn-res-why { margin-top: 3px; font-size: 12px; color: var(--text-tertiary); line-height: 1.6; }
        .learn-res-link { flex-shrink: 0; font-size: 12px; display: inline-flex; align-items: center; gap: 4px; }
        .learn-stage-foot { display: flex; justify-content: space-between; gap: 12px; align-items: center; flex-wrap: wrap; margin-top: 12px; padding-top: 10px; border-top: 1px dashed var(--border-light); }
        .learn-checkpoint { font-size: 12px; color: var(--text-secondary); display: inline-flex; gap: 6px; align-items: flex-start; }
        @media (max-width: 767px) {
          .learn-res { flex-wrap: wrap; }
          .learn-kind { width: auto; }
          .learn-stage-foot { flex-direction: column; align-items: flex-start; }
        }
      `}</style>
    </AppLayout>
  )
}
