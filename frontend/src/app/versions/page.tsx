'use client'

/**
 * 版本对比 /versions
 *
 * 同一份简历针对多个目标岗位生成的不同版本，并排比较客观指标与亮点，
 * 帮用户决定「这份简历投哪个岗位更合适」，而不是凭感觉挑。
 * 数据源：GET /api/optimize/versions?resume_id=（含匹配分、技能/量化统计、亮点）。
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Alert, Button, Card, Checkbox, Col, Empty, Modal, Row, Select, Space, Spin, Tag, Typography, message,
} from 'antd'
import {
  AimOutlined, CopyOutlined, EditOutlined, FileTextOutlined, RiseOutlined,
  StarFilled, SwapOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { useRouter } from 'next/navigation'
import { optimize, resumes } from '@/lib/api'
import { getToken } from '@/lib/auth'
import { BATCH_ENABLED } from '@/lib/feature-flags'
import AppLayout from '@/components/AppLayout'
import AuthGate from '@/components/AuthGate'
import type { ResumeRecord } from '@/types'

const { Text } = Typography

interface VersionItem {
  id: string
  job_title: string | null
  company: string | null
  category: string | null
  match_score: number | null
  created_at: string | null
  thumbnail_url: string | null
  template: string | null
  pdf_url: string | null
  status: string
  highlights: string[]
  version_stats: { skill_count: number; quantified_count: number; point_count: number; new_skill_count: number }
  summary: string
  skills: string[]
}

interface VersionsResponse {
  resume_id: string
  total: number
  recommended_id: string | null
  versions: VersionItem[]
}

const fmtTime = (iso: string | null) => {
  if (!iso) return '-'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '-'
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

const scoreTone = (score: number | null) => {
  if (typeof score !== 'number') return { color: 'var(--text-tertiary)', label: '未评分' }
  if (score >= 80) return { color: 'var(--success-600)', label: '高匹配' }
  if (score >= 65) return { color: 'var(--warning-600)', label: '可投递' }
  return { color: 'var(--error-600)', label: '需补强' }
}

export default function VersionsPage() {
  const router = useRouter()
  const [token, setToken] = useState<string | null>(null)
  const [resumeList, setResumeList] = useState<ResumeRecord[]>([])
  const [resumeId, setResumeId] = useState('')
  const [data, setData] = useState<VersionsResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [errorText, setErrorText] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const [compareOpen, setCompareOpen] = useState(false)

  useEffect(() => {
    const t = getToken()
    if (!t) { router.push('/login'); return }
    setToken(t)
  }, [router])

  useEffect(() => {
    if (!token) return
    resumes.list()
      .then((res) => {
        const list = ((res.data || []) as ResumeRecord[]).filter((r) => !!r.parsed_json)
        setResumeList(list)
        const primary = list.find((r) => r.is_primary) || list[0]
        if (primary) setResumeId(primary.id)
      })
      .catch(() => message.error('加载简历失败'))
  }, [token])

  const load = useCallback(async (rid: string) => {
    if (!rid) return
    setLoading(true)
    setErrorText('')
    setPicked([])
    try {
      const res = await optimize.versions(rid)
      setData(res.data as VersionsResponse)
    } catch (e) {
      const err = e as { response?: { status?: number; data?: { detail?: string } } }
      setErrorText(err?.response?.data?.detail || '加载版本失败，请稍后重试')
      setData(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (resumeId) load(resumeId)
  }, [resumeId, load])

  const versions = data?.versions ?? []

  const togglePick = (id: string) => {
    setPicked((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id)
      if (prev.length >= 2) return [prev[1], id]
      return [...prev, id]
    })
  }

  const compareItems = useMemo(
    () => versions.filter((v) => picked.includes(v.id)),
    [versions, picked],
  )

  const goGenerate = () => {
    router.push('/batch')
  }

  if (!token) return <AuthGate activeKey="versions" />

  return (
    <AppLayout activeKey="versions" title="版本对比" subtitle="同一份简历，不同岗位不同版本，投递前先比一比">
      <div className="app-page-enter">
        <div className="app-page-header">
          <div className="app-page-header-left">
            <h1>版本对比</h1>
            <p>同一份简历按不同目标岗位生成的版本会各有侧重，对比后再决定投哪一版</p>
          </div>
          <Space>
            {BATCH_ENABLED && <Button icon={<SwapOutlined />} onClick={goGenerate}>批量生成多版本</Button>}
            <Button
              type="primary"
              icon={<CopyOutlined />}
              disabled={picked.length !== 2}
              onClick={() => setCompareOpen(true)}
              data-testid="versions-compare-btn"
            >
              对比{picked.length ? `（${picked.length}/2）` : ''}
            </Button>
          </Space>
        </div>

        <Card style={{ borderRadius: 12, marginBottom: 16 }} styles={{ body: { padding: 16 } }}>
          <Row gutter={[16, 12]} align="middle">
            <Col xs={24} md={10}>
              <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 6 }}>选择简历</Text>
              <Select
                style={{ width: '100%' }}
                value={resumeId || undefined}
                onChange={setResumeId}
                placeholder="选择已解析的简历"
                data-testid="versions-resume"
                options={resumeList.map((r) => ({ value: r.id, label: r.title || r.id.slice(0, 8) }))}
                notFoundContent="暂无已解析简历"
              />
            </Col>
            <Col xs={24} md={14}>
              {BATCH_ENABLED && (
                <div className="versions-hint">
                  <ThunderboltOutlined /> 想让同一份简历多几个方向？点右上「批量生成多版本」，
                  选 1 份简历 + 多个岗位即可一次生成。
                </div>
              )}
            </Col>
          </Row>
        </Card>

        {errorText && <Alert type="error" showIcon message={errorText} style={{ marginBottom: 16 }} />}

        {loading && (
          <Card style={{ borderRadius: 12, textAlign: 'center', padding: 32 }}><Spin /></Card>
        )}

        {!loading && !errorText && versions.length === 0 && (
          <Card style={{ borderRadius: 12 }}>
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                <span style={{ color: 'var(--text-tertiary)', fontSize: 13 }}>
                  这份简历还没有优化版本<br />
                  先去「批量优化」选多个岗位生成几版，再回来对比
                </span>
              }
            >
              <Button type="primary" onClick={goGenerate}>去生成多版本</Button>
            </Empty>
          </Card>
        )}

        {!loading && versions.length > 0 && (
          <Row gutter={[16, 16]} data-testid="versions-grid">
            {versions.map((v) => {
              const tone = scoreTone(v.match_score)
              const isPicked = picked.includes(v.id)
              const isRecommended = data?.recommended_id === v.id
              return (
                <Col xs={24} md={12} xl={8} key={v.id} style={{ display: 'flex' }}>
                  <article
                    className={`versions-card${isPicked ? ' is-picked' : ''}`}
                    data-testid="versions-card"
                  >
                    <div className="versions-card-head">
                      <div style={{ minWidth: 0 }}>
                        <div className="versions-job">
                          <AimOutlined /> {v.job_title || '未命名岗位'}
                          {isRecommended && (
                            <Tag color="gold" icon={<StarFilled />} style={{ marginLeft: 6 }}>推荐</Tag>
                          )}
                        </div>
                        <div className="versions-sub">
                          {v.company || '未知公司'} · {fmtTime(v.created_at)}
                        </div>
                      </div>
                      <Checkbox
                        checked={isPicked}
                        onChange={() => togglePick(v.id)}
                        data-testid="versions-pick"
                      />
                    </div>

                    <div className="versions-score">
                      <span style={{ color: tone.color }}>{typeof v.match_score === 'number' ? v.match_score : '—'}</span>
                      <span className="versions-score-unit">分 · {tone.label}</span>
                    </div>

                    <div className="versions-stats">
                      <span>技能 <b>{v.version_stats.skill_count}</b></span>
                      <span>量化 <b>{v.version_stats.quantified_count}</b></span>
                      <span>要点 <b>{v.version_stats.point_count}</b></span>
                      {v.version_stats.new_skill_count > 0 && (
                        <span className="is-up"><RiseOutlined /> 新增 <b>{v.version_stats.new_skill_count}</b></span>
                      )}
                    </div>

                    {v.summary && <div className="versions-summary">{v.summary}</div>}

                    {v.highlights.length > 0 && (
                      <ul className="versions-highlights">
                        {v.highlights.map((h, i) => <li key={i}>{h}</li>)}
                      </ul>
                    )}

                    {v.skills.length > 0 && (
                      <div className="versions-skills">
                        {v.skills.slice(0, 8).map((s) => <Tag key={s}>{s}</Tag>)}
                      </div>
                    )}

                    <div className="versions-actions">
                      <Button size="small" icon={<EditOutlined />} onClick={() => router.push(`/history/${v.id}`)}>
                        查看 / 调整
                      </Button>
                      <Button size="small" icon={<CopyOutlined />} onClick={() => togglePick(v.id)}>
                        {isPicked ? '取消对比' : '加入对比'}
                      </Button>
                    </div>
                  </article>
                </Col>
              )
            })}
          </Row>
        )}

        <Modal
          open={compareOpen}
          onCancel={() => setCompareOpen(false)}
          footer={null}
          width={860}
          title="版本对比"
          data-testid="versions-compare-modal"
        >
          {compareItems.length === 2 ? (
            <div className="versions-compare">
              {compareItems.map((v) => (
                <div key={v.id} className="versions-col">
                  <div className="versions-col-head">
                    <div className="versions-job">{v.job_title || '未命名岗位'}</div>
                    <div className="versions-sub">{v.company || '未知公司'} · {fmtTime(v.created_at)}</div>
                  </div>
                  <div className="versions-col-score" style={{ color: scoreTone(v.match_score).color }}>
                    {typeof v.match_score === 'number' ? `${v.match_score} 分` : '未评分'}
                  </div>
                  <div className="versions-col-row"><span>技能数</span><b>{v.version_stats.skill_count}</b></div>
                  <div className="versions-col-row"><span>量化成果</span><b>{v.version_stats.quantified_count}</b></div>
                  <div className="versions-col-row"><span>要点条数</span><b>{v.version_stats.point_count}</b></div>
                  <div className="versions-col-row"><span>新增技能</span><b>{v.version_stats.new_skill_count}</b></div>
                  {v.summary && (
                    <div className="versions-col-block">
                      <div className="versions-col-label"><FileTextOutlined /> 摘要</div>
                      <div>{v.summary}</div>
                    </div>
                  )}
                  {v.highlights.length > 0 && (
                    <div className="versions-col-block">
                      <div className="versions-col-label">亮点</div>
                      <ul className="versions-highlights">
                        {v.highlights.map((h, i) => <li key={i}>{h}</li>)}
                      </ul>
                    </div>
                  )}
                  <Button block type="primary" onClick={() => router.push(`/history/${v.id}`)}>
                    用这一版
                  </Button>
                </div>
              ))}
            </div>
          ) : (
            <Empty description="请勾选两个版本后再对比" />
          )}
        </Modal>
      </div>

      <style jsx global>{`
        .versions-hint { font-size: 12px; color: var(--text-tertiary); line-height: 1.7; display: flex; gap: 6px; align-items: flex-start; }
        .versions-card { display: flex; flex-direction: column; width: 100%; height: 100%; box-sizing: border-box; background: var(--bg-card); border: 1px solid var(--border-light); border-radius: 12px; padding: 16px; }
        .versions-card.is-picked { border-color: var(--primary-500); box-shadow: 0 0 0 2px var(--primary-100, rgba(37, 99, 235, 0.18)); }
        .versions-card-head { display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; }
        .versions-job { font-size: 14px; font-weight: 600; color: var(--text-primary); display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
        .versions-sub { margin-top: 4px; font-size: 12px; color: var(--text-tertiary); }
        .versions-score { margin-top: 12px; font-size: 26px; font-weight: 700; line-height: 1.1; }
        .versions-score-unit { font-size: 12px; font-weight: 400; color: var(--text-tertiary); margin-left: 6px; }
        .versions-stats { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 10px; font-size: 12px; color: var(--text-secondary); }
        .versions-stats .is-up { color: var(--success-600); }
        .versions-summary { margin-top: 10px; font-size: 12px; color: var(--text-secondary); line-height: 1.7; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
        .versions-highlights { margin: 10px 0 0; padding-left: 16px; font-size: 12px; color: var(--text-secondary); line-height: 1.8; }
        .versions-skills { margin-top: 10px; display: flex; flex-wrap: wrap; gap: 6px; }
        .versions-actions { margin-top: auto; padding-top: 12px; display: flex; gap: 8px; }
        .versions-compare { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
        .versions-col { border: 1px solid var(--border-light); border-radius: 10px; padding: 14px; min-width: 0; }
        .versions-col-head { margin-bottom: 8px; }
        .versions-col-score { font-size: 22px; font-weight: 700; margin-bottom: 10px; }
        .versions-col-row { display: flex; justify-content: space-between; font-size: 12px; color: var(--text-secondary); padding: 4px 0; border-bottom: 1px dashed var(--border-light); }
        .versions-col-block { margin-top: 10px; font-size: 12px; color: var(--text-secondary); line-height: 1.7; }
        .versions-col-label { font-weight: 600; color: var(--text-primary); margin-bottom: 4px; display: flex; align-items: center; gap: 4px; }
        @media (max-width: 767px) {
          .versions-compare { grid-template-columns: 1fr; }
        }
      `}</style>
    </AppLayout>
  )
}
