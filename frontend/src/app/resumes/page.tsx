'use client'

import React, { useEffect, useState, useCallback, useMemo } from 'react'
import {
  Button, Card, Typography, Spin, Row, Col, message, Tag, Space,
  Modal, Input, Empty, Tooltip, Popconfirm, Alert, Descriptions,
  Progress, Dropdown, Select, Segmented, Pagination, Divider, Tree,
} from 'antd'
import {
  PlusOutlined, CrownOutlined, CopyOutlined, DeleteOutlined, EditOutlined,
  EyeOutlined, StarOutlined, StarFilled, MoreOutlined, AppstoreOutlined,
  BarsOutlined, ThunderboltOutlined, TrophyOutlined, FireOutlined,
  FileTextOutlined, BulbOutlined, ClockCircleOutlined, DownloadOutlined, RollbackOutlined,
  ApartmentOutlined, SafetyCertificateOutlined, ReadOutlined,
} from '@ant-design/icons'
import { useRouter } from 'next/navigation'
import { resumes, toBackendUrl, RESUMES_CHANGED_EVENT } from '@/lib/api'
import { getToken } from '@/lib/auth'
import { SCORING_ENABLED, ATS_ENABLED } from '@/lib/feature-flags'
import { useTheme } from '@/lib/theme'
import { formatDate } from '@/lib/utils'
import { useResumeUpload } from '@/hooks/useResumeUpload'
import type { ResumeRecord, ResumeStats, ResumeVersionTree, VersionNode } from '@/types'
import AppLayout from '@/components/AppLayout'
import AuthGate from '@/components/AuthGate'
import ResumeUploadProgress from '@/components/ResumeUploadProgress'

const { Text, Title } = Typography

// 状态 → 标签映射（暗色用半透明同色系底 + 亮色字，避免浅底亮岛）
const STATUS_MAP: Record<string, { text: string; color: string; bg: string; colorDark: string; bgDark: string }> = {
  optimized: { text: '已优化', color: '#059669', bg: '#ECFDF5', colorDark: '#30D158', bgDark: 'rgba(48, 209, 88, 0.14)' },
  draft: { text: '草稿', color: '#475569', bg: '#F1F5F9', colorDark: 'rgba(235, 235, 245, 0.60)', bgDark: '#2C2C2E' },
  unoptimized: { text: '未优化', color: '#64748B', bg: '#F8FAFC', colorDark: 'rgba(235, 235, 245, 0.60)', bgDark: '#2C2C2E' },
}

const SCORE_COLOR = (score?: number | null) =>
  !score ? '#CBD5E1' : score >= 75 ? '#10B981' : score >= 60 ? '#F59E0B' : '#EF4444'

// 回收站保留期（与后端 TRASH_RETENTION_DAYS 保持一致），到期自动彻底清除
const TRASH_RETENTION_DAYS = 7
const trashDaysLeft = (deletedAt?: string | null) => {
  if (!deletedAt) return TRASH_RETENTION_DAYS
  const ms = new Date(deletedAt).getTime() + TRASH_RETENTION_DAYS * 86400000 - Date.now()
  return Math.max(0, Math.ceil(ms / 86400000))
}

const SUGGESTIONS = [
  { icon: <BulbOutlined />, title: '优化简历可提升面试机会', desc: '根据职位要求针对性优化内容' },
  { icon: <FileTextOutlined />, title: '完善项目经历描述', desc: '建议使用 STAR 法则展示项目成果' },
  { icon: <FireOutlined />, title: '补充量化成果数据', desc: '包含具体数字可提升简历说服力' },
  { icon: <ThunderboltOutlined />, title: '优化技能关键词', desc: '增加与目标职位匹配的关键词' },
]

// 「更多操作」菜单的单字母快捷键（仅在菜单展开时生效）。
// d 专供「删除」(Delete)；下载用 w 取自 doWnload，避免与 d 冲突。
const MENU_SHORTCUTS = {
  preview: 'p',   // Preview
  download: 'w',  // doWnload
  primary: 's',   // Set default
  copy: 'c',      // Copy
  tree: 't',      // Tree
  edit: 'r',      // Rename
  delete: 'd',    // Delete
  restore: 'r',   // Restore（回收站菜单）
} as const

/** 菜单项 label：文字 + 右侧键盘徽标，让快捷键可见可发现 */
function menuLabel(text: string, key: string, isDark: boolean, danger = false) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'space-between', gap: 24, minWidth: 116 }}>
      <span>{text}</span>
      <kbd
        aria-hidden
        style={{
          fontFamily: 'inherit', fontSize: 11, lineHeight: '16px', height: 16, minWidth: 18,
          padding: '0 4px', borderRadius: 4, textAlign: 'center',
          border: `1px solid ${isDark ? 'rgba(255,255,255,0.22)' : '#CBD5E1'}`,
          background: isDark ? 'rgba(255,255,255,0.06)' : '#F8FAFC',
          color: danger
            ? (isDark ? '#FF7B72' : '#EF4444')
            : (isDark ? 'rgba(235,235,245,0.65)' : '#64748B'),
        }}
      >
        {key.toUpperCase()}
      </kbd>
    </span>
  )
}

/** 原文件无法在线预览时的降级视图：明确说明原因 + 展示已解析内容（或原文）。
 *  解决「demo/历史简历只写了原件 URL 但文件已不在磁盘」时预览空白的问题。 */
function ParsedResumeView({ resume, reason }: {
  resume: ResumeRecord
  reason: 'docx' | 'missing' | 'unsupported'
}) {
  const banner = reason === 'missing'
    ? '原始文件不存在或已被删除，无法在线预览。以下展示已解析的简历内容；如需查看原件请重新上传。'
    : reason === 'docx'
      ? 'Word 文档无法直接在浏览器中预览，以下是解析后的内容'
      : `${(resume.file_type || '').toUpperCase()} 格式不支持在线预览，以下是解析后的内容`

  const pj = resume.parsed_json
  const hasParsed = !!pj && Object.keys(pj).length > 0

  return (
    <div style={{ padding: 16 }}>
      <Alert type={reason === 'missing' ? 'warning' : 'info'} message={banner} showIcon style={{ marginBottom: 16 }} />
      {hasParsed && pj ? (
        <div>
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="姓名">{pj.personal_info?.name || '-'}</Descriptions.Item>
            <Descriptions.Item label="邮箱">{pj.personal_info?.email || '-'}</Descriptions.Item>
            <Descriptions.Item label="电话">{pj.personal_info?.phone || '-'}</Descriptions.Item>
          </Descriptions>
          <Divider />
          <Title level={5}>个人总结</Title>
          <Typography.Paragraph>{pj.summary || '-'}</Typography.Paragraph>
          <Divider />
          <Title level={5}>工作经历</Title>
          {(pj.experience || []).length > 0 ? (pj.experience || []).map((exp, i) => (
            <Card size="small" key={i} style={{ marginBottom: 8 }}>
              <Text strong>{exp.title} @ {exp.company}</Text>
              <div style={{ color: '#94A3B8', fontSize: 12 }}>{exp.start} - {exp.end}</div>
              <ul style={{ paddingLeft: 20, marginTop: 4 }}>
                {(exp.points || []).map((p, j) => <li key={j} style={{ fontSize: 13 }}>{p}</li>)}
              </ul>
            </Card>
          )) : <Text type="secondary">暂无工作经历</Text>}
          <Divider />
          <Title level={5}>技能</Title>
          <Space wrap>{(pj.skills || []).map((s) => <Tag key={s} style={{ color: 'var(--text-secondary)', background: 'var(--gray-100)', border: 'none' }}>{s}</Tag>)}</Space>
        </div>
      ) : resume.raw_text ? (
        <div>
          <Title level={5}>简历原文</Title>
          <pre style={{ whiteSpace: 'pre-wrap', background: 'var(--gray-50)', padding: 12, borderRadius: 8 }}>{resume.raw_text}</pre>
        </div>
      ) : (
        <Empty description="该简历暂无解析内容，请重新上传以生成" />
      )}
    </div>
  )
}

export default function ResumeLibrary() {
  const router = useRouter()
  const { theme } = useTheme()
  const isDark = theme === 'dark'
  const [token, setToken] = useState<string | null>(null)
  const [list, setList] = useState<ResumeRecord[]>([])
  const [stats, setStats] = useState<ResumeStats>({ total: 0, optimized: 0, draft: 0, unoptimized: 0, favorite: 0 })
  const [loading, setLoading] = useState(false)

  // 筛选状态
  const [activeTab, setActiveTab] = useState<string>('all')
  const [searchKeyword, setSearchKeyword] = useState('')
  const [typeFilter, setTypeFilter] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [sortBy, setSortBy] = useState<string>('update_desc')
  const [viewMode, setViewMode] = useState<'grid' | 'list'>('grid')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(6)

  // 弹窗状态
  const [createModalOpen, setCreateModalOpen] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [copySourceId, setCopySourceId] = useState<string | null>(null)
  const [editModalOpen, setEditModalOpen] = useState(false)
  const [treeOpen, setTreeOpen] = useState(false)
  const [treeData, setTreeData] = useState<ResumeVersionTree | null>(null)
  const [treeLoading, setTreeLoading] = useState(false)
  const [editId, setEditId] = useState<string | null>(null)
  const [editTitle, setEditTitle] = useState('')
  const [previewModalOpen, setPreviewModalOpen] = useState(false)
  const [previewResume, setPreviewResume] = useState<ResumeRecord | null>(null)
  const [previewBlobUrl, setPreviewBlobUrl] = useState<string | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  // 原件不可在线渲染的原因；非 null 时预览弹窗降级展示已解析内容，
  // 而不是误导用户「刷新重试」（文件缺失时刷新也没用）。
  const [previewReason, setPreviewReason] = useState<'docx' | 'missing' | 'unsupported' | null>(null)
  const [downloadingId, setDownloadingId] = useState<string | null>(null)

  // 上传阶段化进度：准备 → 上传（真实字节进度）→ 解析（缓慢爬升）→ 完成 / 失败 / 取消
  const {
    phase: uploadPhase, percent: uploadPercent, elapsed: uploadElapsed,
    fileName: uploadingFileName, errorMsg: uploadErrorMsg, estimateSec: uploadEstimateSec,
    busy: uploading, upload: uploadResumeFile,
    cancel: cancelUpload, reset: resetUpload,
  } = useResumeUpload()

  // 回收站
  const [trashList, setTrashList] = useState<ResumeRecord[]>([])
  const [trashLoading, setTrashLoading] = useState(false)

  // 批量管理
  const [selectMode, setSelectMode] = useState(false)
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [batchDeleting, setBatchDeleting] = useState(false)

  // 「更多操作」菜单：记录当前展开的简历卡片，供菜单内字母快捷键定位目标
  const [openMenuId, setOpenMenuId] = useState<string | null>(null)

  useEffect(() => {
    const t = getToken()
    if (!t) {
      router.push('/login')
      return
    }
    setToken(t)
    router.prefetch('/dashboard')
    router.prefetch('/')
  }, [router])

  const loadList = useCallback(async () => {
    setLoading(true)
    try {
      const res = await resumes.list()
      setList(res.data || [])
    } catch {
      message.error('加载简历列表失败')
    } finally {
      setLoading(false)
    }
  }, [])

  const loadStats = useCallback(async () => {
    try {
      const res = await resumes.stats()
      if (res.data) setStats(res.data)
    } catch {
      // 统计失败不阻塞主流程
    }
  }, [])

  useEffect(() => {
    if (!token) return
    loadList()
    loadStats()
  }, [token, loadList, loadStats])

  // 跨页面 / 跨标签同步：首页上传成功后广播该事件；从别的标签页切回来也刷新，
  // 避免「上传成功但列表不变，必须按 F5 才看到新简历」。
  useEffect(() => {
    if (!token) return
    const refresh = () => { loadList(); loadStats() }
    const onVisible = () => { if (document.visibilityState === 'visible') refresh() }
    window.addEventListener(RESUMES_CHANGED_EVENT, refresh)
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.removeEventListener(RESUMES_CHANGED_EVENT, refresh)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [token, loadList, loadStats])

  // 切到回收站 Tab 时加载软删除列表
  const loadTrash = useCallback(async () => {
    setTrashLoading(true)
    try {
      const res = await resumes.trash()
      setTrashList(res.data || [])
    } catch {
      message.error('加载回收站失败')
    } finally {
      setTrashLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!token) return
    if (activeTab === 'recycle') loadTrash()
  }, [token, activeTab, loadTrash])

  // 筛选 + 搜索 + 排序后的派生列表
  const filteredList = useMemo(() => {
    let result = [...list]

    if (activeTab === 'optimized') {
      result = result.filter((r) => r.status === 'optimized')
    } else if (activeTab === 'favorite') {
      result = result.filter((r) => r.is_favorite)
    } else if (activeTab === 'recent') {
      result = result
        .filter((r) => r.updated_at || r.created_at)
        .sort((a, b) => (b.updated_at || b.created_at).localeCompare(a.updated_at || a.created_at))
    } else if (activeTab === 'recycle') {
      // 回收站：展示软删除列表（后端 GET /api/resumes/trash）
      result = [...trashList]
    }

    if (searchKeyword.trim()) {
      const kw = searchKeyword.trim().toLowerCase()
      result = result.filter((r) =>
        (r.title || '').toLowerCase().includes(kw) ||
        (r.target_position || '').toLowerCase().includes(kw) ||
        (r.target_company || '').toLowerCase().includes(kw) ||
        (r.parsed_json?.skills || []).join(' ').toLowerCase().includes(kw)
      )
    }

    if (typeFilter !== 'all') {
      result = result.filter((r) => r.file_type === typeFilter)
    }
    if (statusFilter !== 'all') {
      result = result.filter((r) => r.status === statusFilter)
    }

    if (sortBy === 'update_desc') {
      result.sort((a, b) => (b.updated_at || b.created_at).localeCompare(a.updated_at || a.created_at))
    } else if (sortBy === 'update_asc') {
      result.sort((a, b) => (a.updated_at || a.created_at).localeCompare(b.updated_at || b.created_at))
    } else if (sortBy === 'score_desc') {
      result.sort((a, b) => (b.score || 0) - (a.score || 0))
    }

    return result
  }, [list, trashList, activeTab, searchKeyword, typeFilter, statusFilter, sortBy])

  const paginatedList = useMemo(() => {
    const start = (page - 1) * pageSize
    return filteredList.slice(start, start + pageSize)
  }, [filteredList, page, pageSize])

  const handleSearch = useCallback((value: string) => {
    setSearchKeyword(value)
    setPage(1)
  }, [])

  const handleToggleFavorite = useCallback(async (resume: ResumeRecord) => {
    const next = !resume.is_favorite
    try {
      await resumes.toggleFavorite(resume.id, next)
      setList((prev) => prev.map((r) => (r.id === resume.id ? { ...r, is_favorite: next } : r)))
      loadStats()
    } catch {
      message.error('操作失败')
    }
  }, [loadStats])

  const handleSetPrimary = useCallback(async (id: string) => {
    try {
      await resumes.setPrimary(id)
      setList((prev) => prev.map((r) => ({ ...r, is_primary: r.id === id })))
      message.success('已设置为主简历')
    } catch {
      message.error('设置失败')
    }
  }, [])

  const handleDelete = useCallback(async (id: string) => {
    try {
      await resumes.delete(id)
      setList((prev) => prev.filter((r) => r.id !== id))
      loadStats()
      message.success('已移入回收站')
    } catch {
      message.error('删除失败')
    }
  }, [loadStats])

  const handleCopy = useCallback((id: string) => {
    setCopySourceId(id)
    setNewTitle('')
    setCreateModalOpen(true)
  }, [])

  const handleCreate = useCallback(async () => {
    if (!copySourceId) return
    try {
      await resumes.create(newTitle || undefined, copySourceId)
      setCreateModalOpen(false)
      setCopySourceId(null)
      setNewTitle('')
      message.success('简历副本已创建')
      loadList()
      loadStats()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '创建失败')
    }
  }, [copySourceId, newTitle, loadList, loadStats])

  const handleEdit = useCallback((id: string, currentTitle: string) => {
    setEditId(id)
    setEditTitle(currentTitle || '')
    setEditModalOpen(true)
  }, [])

  const handleSaveEdit = useCallback(async () => {
    if (!editId) return
    try {
      await resumes.update(editId, editTitle)
      setEditModalOpen(false)
      setEditId(null)
      message.success('标题已更新')
      loadList()
    } catch {
      message.error('更新失败')
    }
  }, [editId, editTitle, loadList])

  /* ── 版本树：原始版 → 各岗位优化版 → 微调链 ── */
  const handleOpenVersionTree = useCallback(async (resume: ResumeRecord) => {
    setTreeOpen(true)
    setTreeData(null)
    setTreeLoading(true)
    try {
      const r = await resumes.versionTree(resume.id)
      setTreeData(r.data || null)
    } catch {
      message.error('版本树加载失败')
    } finally {
      setTreeLoading(false)
    }
  }, [])

  const renderTreeNodeTitle = useCallback((node: VersionNode) => {
    if (node.kind === 'original') {
      return (
        <span>
          <FileTextOutlined style={{ marginRight: 6, color: 'var(--primary-600)' }} />
          {node.title || '原始简历'}
          <Tag style={{ marginLeft: 8 }}>原始版</Tag>
        </span>
      )
    }
    if (node.kind === 'optimized') {
      return (
        <span>
          <ThunderboltOutlined style={{ marginRight: 6, color: '#F59E0B' }} />
          {node.job_title || node.company || '岗位优化版'}
          {node.company ? <span style={{ color: 'var(--text-tertiary)' }}> @ {node.company}</span> : null}
          {node.match_score != null ? (
            <Tag color="green" style={{ marginLeft: 8 }}>匹配 {node.match_score}</Tag>
          ) : null}
          <span style={{ marginLeft: 8, fontSize: 12, color: 'var(--text-tertiary)' }}>
            {formatDate(node.created_at || '')}
          </span>
        </span>
      )
    }
    return (
      <span>
        <BulbOutlined style={{ marginRight: 6, color: '#8B5CF6' }} />
        微调版
        {node.refine_count ? <Tag style={{ marginLeft: 8 }}>第 {node.refine_count + 1} 次修改</Tag> : null}
        <span style={{ marginLeft: 8, fontSize: 12, color: 'var(--text-tertiary)' }}>
          {formatDate(node.created_at || '')}
        </span>
      </span>
    )
  }, [])

  const toAntTreeData = useCallback((node: VersionNode): { key: string; title: React.ReactNode; children: ReturnType<typeof toAntTreeData> }[] => {
    return [{
      key: node.id,
      title: renderTreeNodeTitle(node),
      children: node.children.map((c) => toAntTreeData(c)[0]),
    }]
  }, [renderTreeNodeTitle])

  const handleRestore = useCallback(async (id: string) => {
    try {
      await resumes.restore(id)
      setTrashList((prev) => prev.filter((r) => r.id !== id))
      message.success('简历已恢复')
      loadList()
      loadStats()
    } catch {
      message.error('恢复失败')
    }
  }, [loadList, loadStats])

  const handleUpload = useCallback(async (file: File) => {
    try {
      const res = await uploadResumeFile(file)
      if (!res) return // 用户取消：进度条已展示「已取消」，不打断为错误
      message.success('简历上传成功')
      // 新简历可能被当前 Tab / 搜索词 / 类型状态筛选 / 分页挡住，
      // 重置到「全部」第 1 页，保证上传完立刻可见，而不是让用户以为没成功。
      setActiveTab('all')
      setSearchKeyword('')
      setTypeFilter('all')
      setStatusFilter('all')
      setPage(1)
      loadList()
      loadStats()
    } catch (err: any) {
      const detail = err?.response?.data?.detail
      const msg = detail || (String(err?.message || '').includes('timeout')
        ? '处理超时，请稍后重试或改用 Word（.docx）格式'
        : '上传失败')
      message.error(msg)
    }
  }, [loadList, loadStats, uploadResumeFile])

  const handlePreview = useCallback(async (resume: ResumeRecord) => {
    const url = toBackendUrl(resume.original_file_url)
    const type = (resume.file_type || '').toLowerCase()
    const visualTypes = ['pdf', 'png', 'jpg', 'jpeg', 'webp']

    setPreviewResume(resume)
    setPreviewBlobUrl(null)

    // Word 无法在浏览器内渲染、原件缺失或格式不支持：统一降级展示已解析内容。
    // 尤其原件 404 时，旧逻辑提示「刷新页面后重试」是误导（刷新也变不出文件）。
    if (!url || type === 'docx' || !visualTypes.includes(type)) {
      setPreviewReason(!url ? 'missing' : type === 'docx' ? 'docx' : 'unsupported')
      setPreviewLoading(false)
      setPreviewModalOpen(true)
      return
    }

    // PDF / 图片：fetch blob 后用 <embed>/<img> 内嵌渲染（不触发下载）
    setPreviewReason(null)
    setPreviewModalOpen(true)
    setPreviewLoading(true)
    try {
      // no-store：签名 URL 在有效期内不变，浏览器会按 ETag 启发式缓存旧副本，
      // 导致原件被替换/删除后仍显示旧 PDF。每次预览都真实校验文件是否存在。
      const resp = await fetch(url, { cache: 'no-store' })
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      setPreviewBlobUrl(URL.createObjectURL(await resp.blob()))
    } catch {
      // 原文件不存在 / 链接失效 → 保留弹窗，降级展示解析内容
      setPreviewReason('missing')
    } finally {
      setPreviewLoading(false)
    }
  }, [])

  const closePreview = useCallback(() => {
    setPreviewModalOpen(false)
    setPreviewResume(null)
    setPreviewReason(null)
    if (previewBlobUrl) {
      URL.revokeObjectURL(previewBlobUrl)
      setPreviewBlobUrl(null)
    }
  }, [previewBlobUrl])

  const handleDownload = useCallback(async (resume: ResumeRecord) => {
    const url = toBackendUrl(resume.original_file_url)
    if (!url) {
      message.warning('该简历没有可下载的原始文件')
      return
    }
    setDownloadingId(resume.id)
    try {
      // 直接下载签名 URL 的内容并以简历标题命名（跨域直链的 download 属性无效，故走 blob）
      // no-store：避免浏览器按 ETag 缓存，下载到已被替换的旧版本
      const resp = await fetch(url, { cache: 'no-store' })
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const blob = await resp.blob()
      const ext = (resume.file_type || 'pdf').toLowerCase()
      const safeName = (resume.title || '简历').replace(/[\\/:*?"<>|]/g, '_')
      const blobUrl = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = blobUrl
      a.download = `${safeName}.${ext}`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(blobUrl)
      message.success('简历已开始下载')
    } catch {
      message.error('下载失败，链接可能已过期，请刷新页面后重试')
    } finally {
      setDownloadingId(null)
    }
  }, [])

  const toggleSelectMode = useCallback(() => {
    setSelectMode((prev) => !prev)
    setSelectedIds([])
  }, [])

  const toggleSelect = useCallback((id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    )
  }, [])

  /* ── 批量管理：整卡点选 ────────────────────────────────────────
   * 点击卡片任意位置即切换选中；卡片内部的按钮 / 菜单 / 输入框等控件
   * 属于独立交互，不触发选中（否则点「删除」会顺带把这张卡选上）。 */
  const isInteractiveTarget = useCallback((target: EventTarget | null): boolean => {
    const el = target as HTMLElement | null
    if (!el || typeof el.closest !== 'function') return false
    return !!el.closest(
      'button, a, input, textarea, select, .ant-dropdown, .ant-popover, .ant-checkbox, .ant-progress'
    )
  }, [])

  const handleCardSelect = useCallback((e: React.MouseEvent, id: string) => {
    if (isInteractiveTarget(e.target)) return
    toggleSelect(id)
  }, [isInteractiveTarget, toggleSelect])

  /** 键盘可达：Enter / 空格切换选中（与鼠标点击等价） */
  const handleCardSelectKeyDown = useCallback((e: React.KeyboardEvent, id: string) => {
    if (e.key !== 'Enter' && e.key !== ' ') return
    if (isInteractiveTarget(e.target)) return
    e.preventDefault()
    toggleSelect(id)
  }, [isInteractiveTarget, toggleSelect])

  const toggleSelectAll = useCallback(() => {
    if (selectedIds.length === list.length && list.length > 0) {
      setSelectedIds([])
    } else {
      setSelectedIds(list.map((r) => r.id))
    }
  }, [list, selectedIds])

  const handleBatchDelete = useCallback(async () => {
    if (selectedIds.length === 0) return
    setBatchDeleting(true)
    try {
      await resumes.batchDelete(selectedIds)
      message.success(`已删除 ${selectedIds.length} 份简历`)
      setSelectedIds([])
      setSelectMode(false)
      loadList()
      loadStats()
    } catch {
      message.error('批量删除失败')
    } finally {
      setBatchDeleting(false)
    }
  }, [selectedIds, loadList, loadStats])

  /* ── 「更多操作」菜单的字母快捷键 ──────────────────────────────
   * 只在菜单展开期间挂 document keydown；按修饰键、输入法组合中、
   * 焦点在输入控件、或有弹窗打开时一律不响应，避免误触发（尤其是删除）。
   * 快捷键与点击菜单项完全等价：删除仍是移入回收站，可恢复。 */
  const shortcutActions = useMemo<Record<string, () => void> | null>(() => {
    if (!openMenuId) return null
    const inTrash = activeTab === 'recycle'
    const resume = (inTrash ? trashList : list).find((r) => r.id === openMenuId)
    if (!resume) return null
    const actions: Record<string, () => void> = inTrash
      ? {
          [MENU_SHORTCUTS.preview]: () => handlePreview(resume),
          [MENU_SHORTCUTS.download]: () => handleDownload(resume),
          [MENU_SHORTCUTS.restore]: () => handleRestore(resume.id),
        }
      : {
          [MENU_SHORTCUTS.preview]: () => handlePreview(resume),
          [MENU_SHORTCUTS.download]: () => handleDownload(resume),
          [MENU_SHORTCUTS.primary]: () => handleSetPrimary(resume.id),
          [MENU_SHORTCUTS.copy]: () => handleCopy(resume.id),
          [MENU_SHORTCUTS.tree]: () => handleOpenVersionTree(resume),
          [MENU_SHORTCUTS.edit]: () => handleEdit(resume.id, resume.title || ''),
          [MENU_SHORTCUTS.delete]: () => handleDelete(resume.id),
        }
    return actions
  }, [
    openMenuId, activeTab, list, trashList,
    handlePreview, handleDownload, handleSetPrimary, handleCopy,
    handleOpenVersionTree, handleEdit, handleDelete, handleRestore,
  ])

  useEffect(() => {
    if (!openMenuId || !shortcutActions) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || e.isComposing) return
      if (createModalOpen || editModalOpen || previewModalOpen || treeOpen) return
      const target = e.target as HTMLElement | null
      if (target?.closest?.('input, textarea, select, [contenteditable="true"]')) return
      const action = shortcutActions[e.key.toLowerCase()]
      if (!action) return
      e.preventDefault()
      setOpenMenuId(null)
      action()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [openMenuId, shortcutActions, createModalOpen, editModalOpen, previewModalOpen, treeOpen])

  if (!token) return <AuthGate activeKey="resumes" />

  const tabs = [
    { key: 'all', label: `全部 (${stats.total})` },
    { key: 'recent', label: '最近编辑' },
    { key: 'optimized', label: `已优化 (${stats.optimized})` },
    { key: 'favorite', label: `收藏 (${stats.favorite})` },
    { key: 'recycle', label: '回收站' },
  ]

  const donutPct = stats.total > 0
    ? {
        optimized: Math.round((stats.optimized / stats.total) * 100),
        draft: Math.round((stats.draft / stats.total) * 100),
      }
    : { optimized: 0, draft: 0 }

  const donutBackground = `conic-gradient(
    #10B981 0 ${donutPct.optimized}%,
    #3B82F6 ${donutPct.optimized}% ${donutPct.optimized + donutPct.draft}%,
    ${isDark ? '#3A3A3C' : '#E2E8F0'} ${donutPct.optimized + donutPct.draft}% 100%
  )`

  const renderResumeCard = (resume: ResumeRecord) => {
    const statusMeta = STATUS_MAP[resume.status || 'draft'] || STATUS_MAP.draft
    const status = {
      text: statusMeta.text,
      color: isDark ? statusMeta.colorDark : statusMeta.color,
      bg: isDark ? statusMeta.bgDark : statusMeta.bg,
    }
    const targetText = [resume.target_position, resume.target_company].filter(Boolean).join(' @ ') || '未设置目标职位'
    const isTrash = activeTab === 'recycle'
    const actions = isTrash
      ? [
          <Tooltip title="预览" key="preview">
            <Button type="text" icon={<EyeOutlined />} onClick={() => handlePreview(resume)} />
          </Tooltip>,
          <Tooltip title="下载" key="download">
            <Button type="text" icon={<DownloadOutlined spin={downloadingId === resume.id} />} onClick={() => handleDownload(resume)} />
          </Tooltip>,
          <Tooltip title="恢复到我的简历" key="restore">
            <Button type="text" icon={<RollbackOutlined />} onClick={() => handleRestore(resume.id)} />
          </Tooltip>,
        ]
      : [
          <Tooltip title="预览" key="preview">
            <Button type="text" icon={<EyeOutlined />} onClick={() => handlePreview(resume)} />
          </Tooltip>,
          <Tooltip title="下载" key="download">
            <Button type="text" icon={<DownloadOutlined spin={downloadingId === resume.id} />} onClick={() => handleDownload(resume)} />
          </Tooltip>,
          <Tooltip title="设为默认" key="primary">
            <Button
              type="text"
              icon={<CrownOutlined style={{ color: resume.is_primary ? '#F59E0B' : '#94A3B8' }} />}
              onClick={() => handleSetPrimary(resume.id)}
              disabled={resume.is_primary}
            />
          </Tooltip>,
          <Tooltip title="复制" key="copy">
            <Button type="text" icon={<CopyOutlined />} onClick={() => handleCopy(resume.id)} />
          </Tooltip>,
          <Tooltip title="重命名" key="edit">
            <Button type="text" icon={<EditOutlined />} onClick={() => handleEdit(resume.id, resume.title || '')} />
          </Tooltip>,
          <Popconfirm key="delete" title="确定移入回收站？" onConfirm={() => handleDelete(resume.id)} okText="删除" cancelText="取消">
            <Tooltip title="删除">
              <Button type="text" danger icon={<DeleteOutlined />} />
            </Tooltip>
          </Popconfirm>,
        ]
    const selectable = selectMode && !isTrash
    const selected = selectable && selectedIds.includes(resume.id)
    return (
      <Card
        hoverable
        key={resume.id}
        className={`resume-card selectable-card${selectable ? ' is-selectable' : ''}${selected ? ' is-selected' : ''}`}
        style={{ borderRadius: 12, overflow: 'hidden', position: 'relative', height: '100%' }}
        actions={actions}
        onClick={selectable ? (e) => handleCardSelect(e, resume.id) : undefined}
        onKeyDown={selectable ? (e) => handleCardSelectKeyDown(e, resume.id) : undefined}
        tabIndex={selectable ? 0 : undefined}
        role={selectable ? 'checkbox' : undefined}
        aria-checked={selectable ? selected : undefined}
        aria-label={selectable ? `选择简历 ${resume.title || ''}` : undefined}
        data-testid={`resume-card-${resume.id}`}
        data-selected={selected ? 'true' : undefined}
      >
        <div style={{ display: 'flex', gap: 14, alignItems: 'stretch', flexWrap: 'wrap', rowGap: 10 }}>
          {/* 缩略图 / 图标占位 */}
          <div style={{
            width: 60, height: 76, borderRadius: 10, flexShrink: 0, alignSelf: 'center',
            background: isDark ? 'linear-gradient(135deg, rgba(10, 132, 255, 0.18), rgba(10, 132, 255, 0.08))' : 'linear-gradient(135deg, #EFF6FF, #DBEAFE)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: isDark ? '#409CFF' : '#2563EB', fontSize: 24,
          }}>
            <FileTextOutlined />
          </div>

          <div style={{ flex: 1, minWidth: 160, alignSelf: 'center' }}>
            <Text strong ellipsis={{ tooltip: resume.title }} style={{ fontSize: 15, display: 'block', paddingRight: 4 }}>
              {resume.title || resume.id.slice(0, 8) + '...'}
              {resume.version && resume.version > 1 ? ` v${resume.version}` : ''}
            </Text>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 3, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {targetText}
            </div>
            <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <Tag style={{ color: status.color, background: status.bg, border: 'none', margin: 0, borderRadius: 6 }}>{status.text}</Tag>
              {resume.is_primary && !isTrash && <Tag color="gold" style={{ margin: 0, borderRadius: 6 }}>默认</Tag>}
              {isTrash && (
                <Tooltip title={`保留期剩余 ${trashDaysLeft(resume.deleted_at)} 天，到期将自动彻底清除`}>
                  <Tag color="warning" style={{ margin: 0, borderRadius: 6 }}>
                    {trashDaysLeft(resume.deleted_at)} 天后清除
                  </Tag>
                </Tooltip>
              )}
            </div>
            <div style={{ marginTop: 9, fontSize: 12, color: '#94A3B8', display: 'flex', alignItems: 'center', gap: 10, whiteSpace: 'nowrap', overflow: 'hidden' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap' }}>
                <ClockCircleOutlined /> {resume.updated_at || resume.created_at ? formatDate(resume.updated_at || resume.created_at) : '-'}
              </span>
              {typeof resume.match_rate === 'number' && (
                <span style={{ color: '#2563EB', whiteSpace: 'nowrap', flexShrink: 0 }}>匹配度 {resume.match_rate}%</span>
              )}
            </div>
          </div>

          {/* 右侧：评分环 + 收藏/更多（文档流内排列，绝不重叠；卡片过窄时整块换行） */}
          <div style={{ flexShrink: 0, display: 'flex', alignItems: 'center', gap: 10, marginLeft: 'auto' }}>
            {SCORING_ENABLED && (
              <>
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
                  <Progress
                    type="circle"
                    size={48}
                    percent={resume.score ?? undefined}
                    format={() => resume.score ?? '-'}
                    strokeColor={SCORE_COLOR(resume.score)}
                  />
                  <span style={{ fontSize: 11, color: '#94A3B8' }}>评分</span>
                </div>
                <Divider type="vertical" style={{ height: 52, margin: 0 }} />
              </>
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              {isTrash ? (
                <Tooltip title="恢复到我的简历">
                  <Button type="text" size="small" icon={<RollbackOutlined style={{ color: '#10B981' }} />} onClick={() => handleRestore(resume.id)} />
                </Tooltip>
              ) : (
                <Button
                  type="text"
                  size="small"
                  icon={resume.is_favorite ? <StarFilled style={{ color: '#F59E0B' }} /> : <StarOutlined style={{ color: '#94A3B8' }} />}
                  onClick={() => handleToggleFavorite(resume)}
                />
              )}
              <Dropdown
                open={openMenuId === resume.id}
                onOpenChange={(open) => setOpenMenuId(open ? resume.id : null)}
                menu={{
                  items: isTrash
                    ? [
                        { key: 'preview', label: menuLabel('预览', MENU_SHORTCUTS.preview, isDark), icon: <EyeOutlined />, onClick: () => handlePreview(resume) },
                        { key: 'download', label: menuLabel('下载', MENU_SHORTCUTS.download, isDark), icon: <DownloadOutlined />, onClick: () => handleDownload(resume) },
                        { key: 'restore', label: menuLabel('恢复', MENU_SHORTCUTS.restore, isDark), icon: <RollbackOutlined />, onClick: () => handleRestore(resume.id) },
                      ]
                    : [
                        { key: 'preview', label: menuLabel('预览', MENU_SHORTCUTS.preview, isDark), icon: <EyeOutlined />, onClick: () => handlePreview(resume) },
                        { key: 'download', label: menuLabel('下载', MENU_SHORTCUTS.download, isDark), icon: <DownloadOutlined />, onClick: () => handleDownload(resume) },
                        { key: 'primary', label: menuLabel('设为默认', MENU_SHORTCUTS.primary, isDark), icon: <CrownOutlined />, onClick: () => handleSetPrimary(resume.id) },
                        { key: 'copy', label: menuLabel('复制', MENU_SHORTCUTS.copy, isDark), icon: <CopyOutlined />, onClick: () => handleCopy(resume.id) },
                        { key: 'tree', label: menuLabel('版本树', MENU_SHORTCUTS.tree, isDark), icon: <ApartmentOutlined />, onClick: () => handleOpenVersionTree(resume) },
                        { key: 'edit', label: menuLabel('重命名', MENU_SHORTCUTS.edit, isDark), icon: <EditOutlined />, onClick: () => handleEdit(resume.id, resume.title || '') },
                        { type: 'divider' },
                        { key: 'delete', label: menuLabel('删除', MENU_SHORTCUTS.delete, isDark, true), danger: true, icon: <DeleteOutlined />, onClick: () => handleDelete(resume.id) },
                      ],
                }}
                trigger={['click']}
              >
                <Button
                  type="text"
                  size="small"
                  icon={<MoreOutlined style={{ color: '#94A3B8' }} />}
                  data-testid={`resume-more-${resume.id}`}
                  title="更多操作（展开后可按字母键快速执行）"
                />
              </Dropdown>
            </div>
          </div>
        </div>
      </Card>
    )
  }

  const renderResumeListItem = (resume: ResumeRecord) => {
    const status = STATUS_MAP[resume.status || 'draft'] || STATUS_MAP.draft
    const selectable = selectMode && activeTab !== 'recycle'
    const selected = selectable && selectedIds.includes(resume.id)
    return (
      <Card
        key={resume.id}
        className={`selectable-card${selectable ? ' is-selectable' : ''}${selected ? ' is-selected' : ''}`}
        style={{ borderRadius: 12, marginBottom: 12 }}
        onClick={selectable ? (e) => handleCardSelect(e, resume.id) : undefined}
        onKeyDown={selectable ? (e) => handleCardSelectKeyDown(e, resume.id) : undefined}
        tabIndex={selectable ? 0 : undefined}
        role={selectable ? 'checkbox' : undefined}
        aria-checked={selectable ? selected : undefined}
        aria-label={selectable ? `选择简历 ${resume.title || ''}` : undefined}
        data-testid={`resume-row-${resume.id}`}
        data-selected={selected ? 'true' : undefined}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <div style={{
            width: 40, height: 40, borderRadius: 8, flexShrink: 0,
            background: isDark ? 'linear-gradient(135deg, rgba(10, 132, 255, 0.18), rgba(10, 132, 255, 0.08))' : 'linear-gradient(135deg, #EFF6FF, #DBEAFE)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', color: isDark ? '#409CFF' : '#2563EB',
          }}>
            <FileTextOutlined />
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <Space>
              <Text strong ellipsis={{ tooltip: resume.title }} style={{ maxWidth: 320 }}>
                {resume.title || resume.id.slice(0, 8) + '...'}
              </Text>
              {resume.is_primary && <Tag color="gold" style={{ margin: 0 }}>默认</Tag>}
              <Tag style={{ color: status.color, background: status.bg, border: 'none', margin: 0 }}>{status.text}</Tag>
            </Space>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4 }}>
              {[resume.target_position, resume.target_company].filter(Boolean).join(' @ ') || '未设置目标职位'}
              {' · '}{resume.file_type?.toUpperCase()}
              {' · '}{resume.updated_at || resume.created_at ? formatDate(resume.updated_at || resume.created_at) : ''}
              {activeTab === 'recycle' && ` · ${trashDaysLeft(resume.deleted_at)} 天后自动清除`}
            </div>
          </div>
          {typeof resume.match_rate === 'number' && (
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: 18, fontWeight: 700, color: '#2563EB' }}>{resume.match_rate}%</div>
              <div style={{ fontSize: 11, color: '#94A3B8' }}>匹配度</div>
            </div>
          )}
          {SCORING_ENABLED && (
            <Progress type="circle" size={44} percent={resume.score ?? undefined} format={() => resume.score ?? '-'} strokeColor={SCORE_COLOR(resume.score)} />
          )}
          {activeTab === 'recycle' ? (
            <Space>
              <Tooltip title="预览"><Button type="text" icon={<EyeOutlined />} onClick={() => handlePreview(resume)} /></Tooltip>
              <Tooltip title="下载"><Button type="text" icon={<DownloadOutlined spin={downloadingId === resume.id} />} onClick={() => handleDownload(resume)} /></Tooltip>
              <Button icon={<RollbackOutlined />} onClick={() => handleRestore(resume.id)}>恢复</Button>
            </Space>
          ) : (
            <Space>
              <Tooltip title="收藏">
                <Button
                  type="text"
                  icon={resume.is_favorite ? <StarFilled style={{ color: '#F59E0B' }} /> : <StarOutlined style={{ color: '#94A3B8' }} />}
                  onClick={() => handleToggleFavorite(resume)}
                />
              </Tooltip>
              <Tooltip title="预览"><Button type="text" icon={<EyeOutlined />} onClick={() => handlePreview(resume)} /></Tooltip>
              <Tooltip title="下载"><Button type="text" icon={<DownloadOutlined spin={downloadingId === resume.id} />} onClick={() => handleDownload(resume)} /></Tooltip>
              <Tooltip title="设为默认"><Button type="text" icon={<CrownOutlined style={{ color: resume.is_primary ? '#F59E0B' : '#94A3B8' }} />} onClick={() => handleSetPrimary(resume.id)} disabled={resume.is_primary} /></Tooltip>
              <Popconfirm title="确定移入回收站？" onConfirm={() => handleDelete(resume.id)} okText="删除" cancelText="取消">
                <Button type="text" danger icon={<DeleteOutlined />} />
              </Popconfirm>
            </Space>
          )}
        </div>
      </Card>
    )
  }

  return (
    <AppLayout
      activeKey="resumes"
      title="我的简历"
      subtitle={`共 ${stats.total} 份简历`}
      onSearch={handleSearch}
      searchable
    >
      <div className="app-page-enter">
        {/* 顶部操作栏 */}
        <div className="app-page-header">
          <div className="app-page-header-left">
            <h1>我的简历{stats.total > 0 && <span style={{ color: '#94A3B8', fontSize: 14, fontWeight: 400, marginLeft: 8 }}>共 {stats.total} 份</span>}</h1>
          </div>
          <Space>
            {selectMode && selectedIds.length > 0 && (
              <Popconfirm title={`确定删除选中的 ${selectedIds.length} 份简历？`} onConfirm={handleBatchDelete} okText="删除" cancelText="取消">
                <Button danger loading={batchDeleting}>批量删除（{selectedIds.length}）</Button>
              </Popconfirm>
            )}
            {activeTab !== 'recycle' && list.length > 0 && <Button onClick={toggleSelectMode}>{selectMode ? '取消选择' : '批量管理'}</Button>}
            <input
              type="file" id="upload-resume" accept=".pdf,.docx,.png,.jpg,.jpeg"
              style={{ display: 'none' }}
              onChange={(e) => { const f = e.target.files?.[0]; if (f) handleUpload(f); e.target.value = '' }}
            />
            <Button type="primary" icon={<PlusOutlined />} loading={uploading} onClick={() => document.getElementById('upload-resume')?.click()}>
              创建简历
            </Button>
          </Space>
        </div>

        <div className="resume-layout" style={{ display: 'flex', gap: 24, alignItems: 'flex-start' }}>
          {/* 左侧主内容 */}
          <div style={{ flex: 1, minWidth: 0 }}>
            {/* 上传阶段化进度条：准备 → 上传（真实进度）→ 解析（爬升）→ 成功 / 失败 / 取消 */}
            {uploadPhase !== 'idle' && (
              <ResumeUploadProgress
                phase={uploadPhase}
                percent={uploadPercent}
                elapsed={uploadElapsed}
                fileName={uploadingFileName}
                errorMsg={uploadErrorMsg}
                estimateSec={uploadEstimateSec}
                onCancel={cancelUpload}
                onReset={resetUpload}
              />
            )}

            {/* 筛选标签页 */}
            <div style={{ marginBottom: 12 }}>
              <Segmented
                options={tabs.map((t) => ({ label: t.label, value: t.key }))}
                value={activeTab}
                onChange={(v) => { setActiveTab(v as string); setPage(1) }}
              />
            </div>

            {/* 筛选控件行 */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
              <Select
                value={typeFilter}
                onChange={setTypeFilter}
                style={{ width: 120 }}
                options={[
                  { value: 'all', label: '全部类型' },
                  { value: 'pdf', label: 'PDF' },
                  { value: 'docx', label: 'Word' },
                  { value: 'png', label: '图片' },
                ]}
              />
              <Select
                value={statusFilter}
                onChange={setStatusFilter}
                style={{ width: 120 }}
                options={[
                  { value: 'all', label: '全部状态' },
                  { value: 'optimized', label: '已优化' },
                  { value: 'draft', label: '草稿' },
                  { value: 'unoptimized', label: '未优化' },
                ]}
              />
              <Select
                value={sortBy}
                onChange={setSortBy}
                style={{ width: 130 }}
                options={[
                  { value: 'update_desc', label: '最近修改' },
                  { value: 'update_asc', label: '最早修改' },
                  ...(SCORING_ENABLED ? [{ value: 'score_desc', label: '评分最高' }] : []),
                ]}
              />
              <span style={{ flex: 1 }} />
              <Segmented
                value={viewMode}
                onChange={(v) => setViewMode(v as 'grid' | 'list')}
                options={[
                  { value: 'grid', icon: <AppstoreOutlined /> },
                  { value: 'list', icon: <BarsOutlined /> },
                ]}
              />
            </div>

            {/* 主体内容 */}
            {(activeTab === 'recycle' ? trashLoading : loading) ? (
              <Spin size="large" style={{ display: 'block', textAlign: 'center', padding: 60 }} />
            ) : filteredList.length === 0 ? (
              <Empty description={activeTab === 'recycle' ? '回收站是空的' : searchKeyword ? '未找到匹配的简历' : '还没有简历，请上传或创建你的第一份简历'}>
                {activeTab !== 'recycle' && !searchKeyword && (
                  <input type="file" id="upload-resume-empty" accept=".pdf,.docx,.png,.jpg,.jpeg" style={{ display: 'none' }}
                    onChange={(e) => { const f = e.target.files?.[0]; if (f) handleUpload(f); e.target.value = '' }} />
                )}
                {activeTab !== 'recycle' && !searchKeyword && (
                  <Button type="primary" disabled={uploading} onClick={() => document.getElementById('upload-resume-empty')?.click()}>
                    <PlusOutlined /> 上传简历
                  </Button>
                )}
              </Empty>
            ) : viewMode === 'grid' ? (
              <>
                {selectMode && (
                  <div style={{ marginBottom: 12 }}>
                    <Button size="small" onClick={toggleSelectAll}>
                      {selectedIds.length === filteredList.length && filteredList.length > 0 ? '取消全选' : '全选'}
                    </Button>
                    <span style={{ marginLeft: 8, color: '#94A3B8', fontSize: 13 }}>已选 {selectedIds.length} / {filteredList.length}</span>
                  </div>
                )}
                <Row gutter={[16, 16]}>
                  {paginatedList.map((resume) => (
                    <Col xs={24} md={24} lg={12} xxl={8} key={resume.id}>
                      {renderResumeCard(resume)}
                    </Col>
                  ))}
                  {/* 上传占位卡 */}
                  {activeTab === 'all' && list.length < 10 && (
                    <Col xs={24} md={24} lg={12} xxl={8}>
                      <Card
                        style={{ borderRadius: 12, height: '100%', borderStyle: 'dashed', cursor: 'pointer' }}
                        onClick={() => { if (!uploading) document.getElementById('upload-resume')?.click() }}
                        styles={{ body: { height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: 220 } }}
                      >
                        <PlusOutlined style={{ fontSize: 32, color: '#94A3B8', marginBottom: 12 }} />
                        <Text strong>上传或新建简历</Text>
                        <Text type="secondary" style={{ marginTop: 4, fontSize: 12 }}>支持 PDF / DOCX / 图片 格式</Text>
                      </Card>
                    </Col>
                  )}
                </Row>
              </>
            ) : (
              <>
                {selectMode && (
                  <div style={{ marginBottom: 12 }}>
                    <Button size="small" onClick={toggleSelectAll}>
                      {selectedIds.length === filteredList.length && filteredList.length > 0 ? '取消全选' : '全选'}
                    </Button>
                    <span style={{ marginLeft: 8, color: '#94A3B8', fontSize: 13 }}>已选 {selectedIds.length} / {filteredList.length}</span>
                  </div>
                )}
                {paginatedList.map(renderResumeListItem)}
              </>
            )}

            {/* 分页 */}
            {filteredList.length > pageSize && (
              <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 12, marginTop: 16 }}>
                <span style={{ color: '#94A3B8', fontSize: 13 }}>每页</span>
                <Select
                  size="small"
                  value={pageSize}
                  onChange={(v) => { setPageSize(v); setPage(1) }}
                  style={{ width: 70 }}
                  options={[6, 12, 20].map((n) => ({ value: n, label: `${n} 条` }))}
                />
                <Pagination
                  current={page}
                  pageSize={pageSize}
                  total={filteredList.length}
                  onChange={setPage}
                  showSizeChanger={false}
                  size="small"
                />
              </div>
            )}
          </div>

          {/* 右侧面板 */}
          <div className="resume-side" style={{ width: 280, flexShrink: 0 }}>
            {/* 简历概览环形图 */}
            <Card style={{ borderRadius: 12, marginBottom: 16 }} styles={{ body: { padding: 20 } }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
                <Text strong>简历概览</Text>
                <Text type="secondary" style={{ fontSize: 12 }}>本月</Text>
              </div>
              <div style={{ display: 'flex', justifyContent: 'center' }}>
                <div style={{ position: 'relative', width: 150, height: 150, borderRadius: '50%', background: donutBackground }}>
                  <div style={{
                    position: 'absolute', inset: 22, background: isDark ? '#1C1C1E' : '#fff', borderRadius: '50%',
                    display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
                  }}>
                    <div style={{ fontSize: 32, fontWeight: 700, color: isDark ? '#FFFFFF' : '#1E293B', lineHeight: 1 }}>{stats.total}</div>
                    <div style={{ fontSize: 12, color: isDark ? 'rgba(235, 235, 245, 0.6)' : '#94A3B8' }}>份简历</div>
                  </div>
                </div>
              </div>
              <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                  <span style={{ color: 'var(--text-secondary)' }}><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: '#10B981', marginRight: 6 }} />已优化</span>
                  <strong>{stats.optimized}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                  <span style={{ color: 'var(--text-secondary)' }}><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: '#3B82F6', marginRight: 6 }} />草稿</span>
                  <strong>{stats.draft}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                  <span style={{ color: 'var(--text-secondary)' }}><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: isDark ? '#3A3A3C' : '#E2E8F0', marginRight: 6 }} />未优化</span>
                  <strong>{stats.unoptimized}</strong>
                </div>
              </div>
            </Card>

            {/* 使用建议 */}
            <Card style={{ borderRadius: 12, marginBottom: 16 }} styles={{ body: { padding: 20 } }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <Text strong>简历使用建议</Text>
                <a style={{ fontSize: 12 }}>查看全部</a>
              </div>
              {SUGGESTIONS.map((s, i) => (
                <div key={i} style={{ display: 'flex', gap: 12, padding: '10px 0', borderTop: i > 0 ? '1px solid var(--gray-100)' : 'none' }}>
                  <div style={{ width: 32, height: 32, borderRadius: 8, background: isDark ? 'rgba(10, 132, 255, 0.16)' : '#EFF6FF', color: isDark ? '#409CFF' : '#2563EB', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                    {s.icon}
                  </div>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--text-primary)' }}>{s.title}</div>
                    <div style={{ fontSize: 12, color: '#94A3B8', marginTop: 2 }}>{s.desc}</div>
                  </div>
                </div>
              ))}
            </Card>

            {/* 快捷操作 */}
            <Card style={{ borderRadius: 12 }} styles={{ body: { padding: 20 } }}>
              <Text strong style={{ display: 'block', marginBottom: 12 }}>快捷操作</Text>
              <Row gutter={[12, 12]}>
                <Col span={12}>
                  <div
                    style={{ borderRadius: 12, padding: 16, background: isDark ? 'linear-gradient(135deg, rgba(10, 132, 255, 0.20), rgba(10, 132, 255, 0.08))' : 'linear-gradient(135deg, #EFF6FF, #DBEAFE)', cursor: 'pointer', textAlign: 'center' }}
                    onClick={() => router.push('/')}
                  >
                    <ThunderboltOutlined style={{ fontSize: 20, color: isDark ? '#409CFF' : '#2563EB' }} />
                    <div style={{ fontSize: 13, marginTop: 6, color: 'var(--text-primary)' }}>AI 优化</div>
                  </div>
                </Col>
                <Col span={12}>
                  {SCORING_ENABLED ? (
                    <div
                      style={{ borderRadius: 12, padding: 16, background: isDark ? 'linear-gradient(135deg, rgba(48, 209, 88, 0.18), rgba(48, 209, 88, 0.08))' : 'linear-gradient(135deg, #F0FDF4, #DCFCE7)', cursor: 'pointer', textAlign: 'center' }}
                      onClick={() => router.push('/scoring')}
                    >
                      <TrophyOutlined style={{ fontSize: 20, color: isDark ? '#34C759' : '#10B981' }} />
                      <div style={{ fontSize: 13, marginTop: 6, color: 'var(--text-primary)' }}>简历评分</div>
                    </div>
                  ) : ATS_ENABLED ? (
                    <div
                      style={{ borderRadius: 12, padding: 16, background: isDark ? 'linear-gradient(135deg, rgba(255, 149, 0, 0.18), rgba(255, 149, 0, 0.08))' : 'linear-gradient(135deg, #FFF7ED, #FFEDD5)', cursor: 'pointer', textAlign: 'center' }}
                      onClick={() => router.push('/ats')}
                    >
                      <SafetyCertificateOutlined style={{ fontSize: 20, color: isDark ? '#FF9500' : '#F59E0B' }} />
                      <div style={{ fontSize: 13, marginTop: 6, color: 'var(--text-primary)' }}>ATS 体检</div>
                    </div>
                  ) : (
                    // 评分与 ATS 都隐藏时用「学习路线」补位，避免 2×2 网格留空
                    <div
                      style={{ borderRadius: 12, padding: 16, background: isDark ? 'linear-gradient(135deg, rgba(48, 209, 88, 0.18), rgba(48, 209, 88, 0.08))' : 'linear-gradient(135deg, #F0FDF4, #DCFCE7)', cursor: 'pointer', textAlign: 'center' }}
                      onClick={() => router.push('/learning')}
                    >
                      <ReadOutlined style={{ fontSize: 20, color: isDark ? '#34C759' : '#10B981' }} />
                      <div style={{ fontSize: 13, marginTop: 6, color: 'var(--text-primary)' }}>学习路线</div>
                    </div>
                  )}
                </Col>
                <Col span={12}>
                  <div
                    style={{ borderRadius: 12, padding: 16, background: isDark ? 'linear-gradient(135deg, rgba(255, 149, 0, 0.18), rgba(255, 149, 0, 0.08))' : 'linear-gradient(135deg, #FFF7ED, #FFEDD5)', cursor: 'pointer', textAlign: 'center' }}
                    onClick={() => router.push('/dashboard')}
                  >
                    <FireOutlined style={{ fontSize: 20, color: isDark ? '#FF9500' : '#F59E0B' }} />
                    <div style={{ fontSize: 13, marginTop: 6, color: 'var(--text-primary)' }}>批量优化</div>
                  </div>
                </Col>
                <Col span={12}>
                  <div
                    style={{ borderRadius: 12, padding: 16, background: isDark ? 'linear-gradient(135deg, rgba(124, 58, 237, 0.22), rgba(124, 58, 237, 0.10))' : 'linear-gradient(135deg, #F5F3FF, #EDE9FE)', cursor: 'pointer', textAlign: 'center' }}
                    onClick={() => router.push('/')}
                  >
                    <FileTextOutlined style={{ fontSize: 20, color: isDark ? '#A78BFA' : '#7C3AED' }} />
                    <div style={{ fontSize: 13, marginTop: 6, color: 'var(--text-primary)' }}>模板库</div>
                  </div>
                </Col>
              </Row>
            </Card>
          </div>
        </div>

        {/* 创建副本弹窗 */}
        <Modal title="创建简历副本" open={createModalOpen} onOk={handleCreate} onCancel={() => { setCreateModalOpen(false); setCopySourceId(null) }} okText="创建" cancelText="取消">
          <div style={{ marginBottom: 12 }}><Text type="secondary">新简历名称（留空则自动命名）</Text></div>
          <Input value={newTitle} onChange={(e) => setNewTitle(e.target.value)} placeholder="例如: 前端开发专用版" maxLength={50} />
        </Modal>

        {/* 重命名弹窗 */}
        <Modal title="重命名简历" open={editModalOpen} onOk={handleSaveEdit} onCancel={() => { setEditModalOpen(false); setEditId(null) }} okText="保存" cancelText="取消">
          <Input value={editTitle} onChange={(e) => setEditTitle(e.target.value)} placeholder="输入简历名称" maxLength={50} />
        </Modal>

        {/* 版本树弹窗：原始版 → 各岗位优化版 → 微调链 */}
        <Modal
          title={<span><ApartmentOutlined style={{ marginRight: 8 }} />简历版本树</span>}
          open={treeOpen}
          footer={<Button onClick={() => setTreeOpen(false)}>关闭</Button>}
          onCancel={() => setTreeOpen(false)}
          width={560}
          destroyOnHidden
        >
          {treeLoading ? (
            <div style={{ textAlign: 'center', padding: 32 }}><Spin /></div>
          ) : !treeData ? (
            <Empty description="暂无版本数据" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <>
              <div style={{ marginBottom: 12, fontSize: 13, color: 'var(--text-tertiary)' }}>
                {treeData.optimized_count} 个岗位优化版 · {treeData.refined_count} 次微调修改
              </div>
              {treeData.root.children.length === 0 ? (
                <Empty
                  description="还没有优化版本——用「岗位优化」生成第一个版本后，这里会展示完整版本谱系"
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                />
              ) : (
                <Tree
                  defaultExpandAll
                  blockNode
                  showLine
                  treeData={toAntTreeData(treeData.root)}
                />
              )}
            </>
          )}
        </Modal>

        {/* 预览弹窗：PDF/图片 fetch blob 后页面内渲染（不触发下载），docx 展示解析内容 */}
        <Modal
          title={previewResume?.title || '简历预览'}
          open={previewModalOpen}
          onCancel={closePreview}
          footer={
            previewResume && previewReason !== 'missing' ? (
              <Button
                icon={<DownloadOutlined />}
                loading={downloadingId === previewResume.id}
                onClick={() => handleDownload(previewResume)}
              >
                下载原文件
              </Button>
            ) : null
          }
          width={900}
          style={{ top: 20 }}
        >
          {previewResume && previewReason === null ? (
            <div style={{ minHeight: 320, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              {previewLoading ? (
                <Spin size="large" />
              ) : previewBlobUrl && (previewResume.file_type || '').toLowerCase() === 'pdf' ? (
                <embed
                  src={previewBlobUrl}
                  type="application/pdf"
                  style={{ width: '100%', height: '75vh', border: 'none', borderRadius: 8 }}
                />
              ) : previewBlobUrl ? (
                <img src={previewBlobUrl} alt="简历预览" style={{ maxWidth: '100%', borderRadius: 8 }} />
              ) : null}
            </div>
          ) : previewResume && previewReason ? (
            <ParsedResumeView resume={previewResume} reason={previewReason} />
          ) : null}
        </Modal>
      </div>
    </AppLayout>
  )
}