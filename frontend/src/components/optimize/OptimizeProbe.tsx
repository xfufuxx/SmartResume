'use client'

/**
 * OptimizeProbe —— 优化前的「针对性提问」。
 *
 * 背景：通用简历优化容易把一线岗位写成互联网黑话。这里在提交优化前，按岗位类型
 * （体力/技术/销售/设计/运营/财会/教育/医疗/管理）问 3~5 个具体问题，
 * 答案随优化请求回传，由后端拼进提示词（带「不得编造」约束）。
 *
 * 交互约定：
 * - 完全可选：可跳过，跳过时优化行为与旧版一致；
 * - 换岗位自动重新拉题并清空旧答案（避免把 A 岗位的回答带进 B 岗位）；
 * - 拉题失败静默隐藏，绝不阻塞优化主流程。
 */
import React, { useEffect, useMemo, useState } from 'react'
import { Button, Input, Radio, Spin, Tag } from 'antd'
import { BulbOutlined, CloseOutlined, FormOutlined } from '@ant-design/icons'
import { optimize } from '@/lib/api'

interface ProbeQuestion {
  id: string
  question: string
  kind: 'single' | 'multi' | 'text'
  options: string[]
  placeholder?: string
  why?: string
}

interface ProbeData {
  job_type: string
  job_type_label: string
  job_title?: string
  questions: ProbeQuestion[]
}

interface OptimizeProbeProps {
  jobId: string
  /** 受控：答案变化时回调给首页，提交优化时带上 */
  onChange: (answers: Record<string, string>) => void
}

export default function OptimizeProbe({ jobId, onChange }: OptimizeProbeProps) {
  const [probe, setProbe] = useState<ProbeData | null>(null)
  const [loading, setLoading] = useState(false)
  const [hidden, setHidden] = useState(false)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [multi, setMulti] = useState<Record<string, string[]>>({})
  const [open, setOpen] = useState(true)

  useEffect(() => {
    if (!jobId) { setProbe(null); return }
    let alive = true
    setLoading(true)
    setProbe(null)
    setAnswers({})
    setMulti({})
    setHidden(false)
    onChange({})
    optimize.probe(jobId)
      .then((res) => {
        if (!alive) return
        const data = res.data as ProbeData
        setProbe(data && Array.isArray(data.questions) && data.questions.length ? data : null)
      })
      .catch(() => { if (alive) setProbe(null) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
    // onChange 由首页用 useCallback 稳定，不放进依赖以避免重复拉题
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId])

  const answeredCount = useMemo(
    () => Object.values(answers).filter((v) => v && v.trim()).length,
    [answers],
  )

  const emit = (next: Record<string, string>) => {
    setAnswers(next)
    onChange(next)
  }

  const setOne = (qid: string, value: string) => {
    const next = { ...answers, [qid]: value }
    if (!value.trim()) delete next[qid]
    emit(next)
  }

  const setMany = (q: ProbeQuestion, values: string[]) => {
    setMulti((prev) => ({ ...prev, [q.id]: values }))
    setOne(q.id, values.join('、'))
  }

  if (!jobId || hidden || (!loading && !probe)) return null

  if (loading) {
    return (
      <div className="probe-card" data-testid="opt-probe-loading">
        <Spin size="small" /> <span style={{ fontSize: 12, color: 'var(--text-tertiary)' }}>正在准备针对性问题…</span>
      </div>
    )
  }

  return (
    <div className="probe-card" data-testid="opt-probe">
      <div className="probe-head">
        <div className="probe-head-main" onClick={() => setOpen((v) => !v)}>
          <BulbOutlined style={{ color: 'var(--warning-500)' }} />
          <div>
            <div className="probe-title">
              针对性提问
              <Tag color="blue" style={{ marginLeft: 6 }}>{probe?.job_type_label}</Tag>
              {answeredCount > 0 && <Tag color="green">已答 {answeredCount} 题</Tag>}
            </div>
            <div className="probe-sub">
              回答后 AI 会把这些真实信息写进简历（不会编造），约 30 秒
            </div>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
          <Button size="small" type="text" onClick={() => setOpen((v) => !v)}>
            {open ? '收起' : '展开'}
          </Button>
          <Button
            size="small"
            type="text"
            icon={<CloseOutlined />}
            data-testid="opt-probe-skip"
            onClick={() => { setHidden(true); emit({}) }}
          >
            跳过
          </Button>
        </div>
      </div>

      {open && (
        <div className="probe-body">
          {(probe?.questions || []).map((q) => (
            <div key={q.id} className="probe-q" data-testid="opt-probe-question">
              <div className="probe-label">
                <FormOutlined /> {q.question}
              </div>
              {q.why && <div className="probe-why">{q.why}</div>}
              {q.kind === 'single' && (
                <Radio.Group
                  value={answers[q.id] || undefined}
                  onChange={(e) => setOne(q.id, e.target.value as string)}
                >
                  <div className="probe-options">
                    {q.options.map((opt) => (
                      <Radio key={opt} value={opt}>{opt}</Radio>
                    ))}
                  </div>
                </Radio.Group>
              )}
              {q.kind === 'multi' && (
                <div className="probe-options">
                  {q.options.map((opt) => {
                    const checked = (multi[q.id] || []).includes(opt)
                    return (
                      <label key={opt} className={`probe-chip${checked ? ' is-checked' : ''}`}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => {
                            const cur = multi[q.id] || []
                            setMany(q, checked ? cur.filter((x) => x !== opt) : [...cur, opt])
                          }}
                        />
                        {opt}
                      </label>
                    )
                  })}
                </div>
              )}
              {q.kind === 'text' && (
                <Input.TextArea
                  value={answers[q.id] || ''}
                  onChange={(e) => setOne(q.id, e.target.value)}
                  placeholder={q.placeholder || '有就写清楚，没有可以留空'}
                  autoSize={{ minRows: 1, maxRows: 4 }}
                  maxLength={300}
                  style={{ fontSize: 12 }}
                />
              )}
            </div>
          ))}
          <div className="probe-foot">
            回答只用于本次优化，不会公开；没提到的内容 AI 不会编。
          </div>
        </div>
      )}

      <style jsx global>{`
        .probe-card { margin-top: 10px; border: 1px solid var(--border-light); border-radius: 10px; background: var(--bg-page); padding: 10px 12px; }
        .probe-head { display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; }
        .probe-head-main { display: flex; gap: 8px; align-items: flex-start; cursor: pointer; flex: 1; min-width: 0; }
        .probe-title { font-size: 13px; font-weight: 600; color: var(--text-primary); display: flex; align-items: center; flex-wrap: wrap; }
        .probe-sub { margin-top: 2px; font-size: 11px; color: var(--text-tertiary); }
        .probe-body { margin-top: 10px; display: flex; flex-direction: column; gap: 12px; max-height: 320px; overflow-y: auto; padding-right: 4px; }
        .probe-q { display: flex; flex-direction: column; gap: 5px; }
        .probe-label { font-size: 12px; font-weight: 600; color: var(--text-primary); line-height: 1.6; }
        .probe-why { font-size: 11px; color: var(--text-tertiary); line-height: 1.5; }
        .probe-options { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 2px; }
        .probe-options .ant-radio-wrapper { font-size: 12px; margin-inline-end: 0; }
        .probe-chip { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: var(--text-secondary); border: 1px solid var(--border-light); border-radius: 999px; padding: 3px 10px; cursor: pointer; background: var(--bg-card); }
        .probe-chip.is-checked { border-color: var(--primary-500); color: var(--primary-600); background: var(--primary-50, rgba(37, 99, 235, 0.08)); }
        .probe-chip input { accent-color: var(--primary-500); }
        .probe-foot { font-size: 11px; color: var(--text-tertiary); border-top: 1px dashed var(--border-light); padding-top: 8px; }
      `}</style>
    </div>
  )
}
