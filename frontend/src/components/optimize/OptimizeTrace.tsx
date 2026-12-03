'use client'

/**
 * OptimizeTrace —— 把「点下立即优化 → 拿到新简历」这段黑盒等待，展开成一条
 * 类似 agent 思考过程的可视化时间线。
 *
 * 数据完全来自后端真实阶段：每次轮询到的 `stage`（pending/match/rewrite/changes/pdf/done）
 * 推进一个节点，`progress` 文案作为该节点的实时旁白，`updated_at` 用于算每步耗时。
 * 前端不伪造任何进度百分比，只做「已完成 / 进行中 / 待开始」三态呈现。
 */

import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  CheckCircleFilled, LoadingOutlined, MinusCircleOutlined,
  ClockCircleOutlined, StopOutlined, ExclamationCircleFilled,
} from '@ant-design/icons'

export type TraceStep = { key: string; title: string; think?: string }

export type TraceState = {
  steps: TraceStep[]
  /** 当前阶段 key；未开始为 null */
  stage: string | null
  /** 后端 progress 文案，作为当前节点旁白 */
  noteText?: string | null
  status: 'idle' | 'pending' | 'processing' | 'completed' | 'failed' | 'cancelled'
  /** 各阶段首次到达的时间戳（毫秒），key 为 stage */
  marks: Record<string, number>
  /** 已用时（秒），由父级秒表驱动 */
  elapsed: number
  errorText?: string | null
}

export default function OptimizeTrace({
  state, onStop, running,
}: {
  state: TraceState
  onStop?: () => void
  running: boolean
}) {
  const { steps, stage, status, elapsed } = state
  const marks = state.marks

  // 新节点进入时自动滚到底，模拟 agent 说话时对话区跟随
  const listRef = useRef<HTMLDivElement>(null)
  const [expanded, setExpanded] = useState(true)
  const activeIndex = useMemo(() => {
    if (!steps.length) return -1
    const i = steps.findIndex((s) => s.key === stage)
    return i < 0 ? 0 : i
  }, [steps, stage])

  useEffect(() => {
    if (!running || !expanded) return
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [activeIndex, running, expanded])

  if (!steps.length) return null

  /** 第 i 步的耗时（秒）：本步开始 → 下一步开始，最后一步用总耗时 */
  const stepSeconds = (i: number): number | null => {
    const start = marks[steps[i].key]
    if (start == null) return null
    const next = steps[i + 1] ? marks[steps[i + 1].key] : null
    if (next != null) return Math.max(0, Math.round((next - start) / 1000))
    if (i === activeIndex && running) return Math.max(0, Math.round((Date.now() - start) / 1000))
    return null
  }

  const doneAll = status === 'completed'
  const aborted = status === 'failed' || status === 'cancelled'

  return (
    <div className="opt-trace" role="status" aria-live="polite">
      <div className="opt-trace-head">
        <span className={`opt-trace-dot${running ? ' is-live' : ''}`} />
        <span className="opt-trace-title">
          {doneAll ? '优化已完成' : aborted ? (status === 'failed' ? '优化中断' : '优化已停止') : 'AI 正在处理你的简历'}
          <span className="opt-trace-time">
            <ClockCircleOutlined /> 已用时 {Math.floor(elapsed / 60) ? `${Math.floor(elapsed / 60)} 分 ` : ''}{elapsed % 60} 秒
          </span>
        </span>
        <span className="opt-trace-progress">
          {Math.min(activeIndex + 1, steps.length)} / {steps.length}
        </span>
        <button type="button" className="opt-trace-toggle" onClick={() => setExpanded((v) => !v)}>
          {expanded ? '收起过程' : '展开过程'}
        </button>
        {running && onStop && (
          <button type="button" className="opt-trace-stop" onClick={onStop}>
            <StopOutlined /> 停止
          </button>
        )}
      </div>

      {expanded && (
        <div className="opt-trace-list" ref={listRef}>
          {steps.map((s, i) => {
            const isActive = i === activeIndex && running
            const isDone = i < activeIndex || doneAll
            const isAborted = aborted && i === activeIndex
            const cls = isAborted ? 'is-error' : isActive ? 'is-active' : isDone ? 'is-done' : 'is-todo'
            const secs = stepSeconds(i)
            return (
              <div className={`opt-trace-item ${cls}`} key={s.key}>
                <span className="opt-trace-icon">
                  {isAborted ? <ExclamationCircleFilled />
                    : isDone ? <CheckCircleFilled />
                      : isActive ? <LoadingOutlined spin />
                        : <MinusCircleOutlined />}
                </span>
                <span className="opt-trace-body">
                  <span className="opt-trace-name">
                    {s.title}
                    {secs != null && isDone && <span className="opt-trace-secs">{secs}s</span>}
                  </span>
                  {/* 进行中显示后端实时旁白；已完成显示该阶段在做什么；待开始则淡显 */}
                  <span className="opt-trace-think">
                    {isActive ? (state.noteText || s.think)
                      : isAborted ? (state.errorText || '任务已中断')
                        : s.think}
                  </span>
                </span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

export const IDLE_TRACE: TraceState = {
  steps: [], stage: null, noteText: null, status: 'idle', marks: {}, elapsed: 0, errorText: null,
}
