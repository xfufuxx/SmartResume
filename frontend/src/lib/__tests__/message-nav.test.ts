import { test } from 'node:test'
import assert from 'node:assert/strict'
import { resolveMessageTarget } from '../message-nav.ts'
import { SCORING_ENABLED, INTERVIEW_TRACKING_ENABLED } from '../feature-flags.ts'

test('简历评分开关关闭时，score 消息退化为「不跳转」', () => {
  const msg = { msg_type: 'score', ref_id: 'r-1', title: '简历评分结果' } as never
  const target = resolveMessageTarget(msg)
  if (SCORING_ENABLED) {
    assert.equal(target?.path, '/scoring')
  } else {
    assert.equal(target, null, '开关关闭后 score 消息不应再有跳转目标')
  }
})

test('面试追踪开关关闭时，interview 消息退化为「不跳转」', () => {
  const msg = { msg_type: 'interview', ref_id: 'i-1', title: '面试提醒' } as never
  const target = resolveMessageTarget(msg)
  if (INTERVIEW_TRACKING_ENABLED) {
    assert.equal(target?.path, '/interviews')
  } else {
    assert.equal(target, null, '开关关闭后 interview 消息不应再有跳转目标')
  }
})

test('其它类型消息的跳转不受隐藏开关影响', () => {
  const cases: [string, string][] = [
    ['optimize', '/history'],
    ['warning', '/resumes'],
  ]
  for (const [type, path] of cases) {
    const target = resolveMessageTarget({ msg_type: type, ref_id: null } as never)
    assert.ok(target?.path.startsWith(path), `${type} 应跳转 ${path}`)
  }
})
