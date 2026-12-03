'use client'

import React, { useEffect, useMemo, useRef, useState, useCallback } from 'react'
import Link from 'next/link'
import { Avatar, Badge, Button, Dropdown, Spin, Tag, type MenuProps } from 'antd'
import {
  HomeOutlined,
  FileTextOutlined,
  FileSearchOutlined,
  UserOutlined,
  LogoutOutlined,
  BellOutlined,
  ThunderboltOutlined,
  SearchOutlined,
  MenuOutlined,
  MoonOutlined,
  SunOutlined,
  TrophyOutlined,
  SnippetsOutlined,
  MessageOutlined,
  HistoryOutlined,
  DeleteOutlined,
  ArrowLeftOutlined,
  TeamOutlined,
  SafetyCertificateOutlined,
  AimOutlined,
  BookOutlined,
  ExperimentOutlined,
  PictureOutlined,
  CameraOutlined,
  QrcodeOutlined,
  EditOutlined,
  ReadOutlined,
  SwapOutlined,
} from '@ant-design/icons'
import { useRouter, usePathname } from 'next/navigation'
import { clearAuth } from '@/lib/auth'
import { SCORING_ENABLED, ATS_ENABLED, INTERVIEWS_ENABLED, BATCH_ENABLED } from '@/lib/feature-flags'
import { useTheme } from '@/lib/theme'
import { messages, search } from '@/lib/api'
import { resolveMessageTarget } from '@/lib/message-nav'
import type { SearchResult, MessageItem } from '@/types'

interface AppLayoutProps {
  children: React.ReactNode
  /** 当前激活的导航项 key（用于高亮） */
  activeKey?: string
  /** 顶部标题 */
  title?: string
  subtitle?: string
  /** 隐藏整个导航外壳（用于登录、版本对比等全屏页） */
  hideNav?: boolean
  /** 提供则返回箭头（网页端详情页返回） */
  backPath?: string
  backLabel?: string
  /** 顶部右侧自定义内容 */
  headerExtra?: React.ReactNode
  /** 是否显示搜索框 */
  searchable?: boolean
  /** 页面级本地搜索回调（提供后，回车会同时触发页面内过滤） */
  onSearch?: (value: string) => void
}

interface NavItem {
  key: string
  label: string
  icon: React.ReactNode
  path: string
}

/** 网页端侧边栏导航（完整功能，不限 5 项） */
const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: '主功能',
    items: [
      { key: 'dashboard', label: '首页', icon: <HomeOutlined />, path: '/dashboard' },
      { key: 'home', label: '优化', icon: <ThunderboltOutlined />, path: '/' },
      { key: 'resumes', label: '简历', icon: <FileTextOutlined />, path: '/resumes' },
      { key: 'jobs', label: '岗位库', icon: <FileSearchOutlined />, path: '/jobs' },
      { key: 'profile', label: '我的', icon: <UserOutlined />, path: '/profile' },
    ],
  },
  {
    label: '求职工具',
    items: [
      { key: 'templates', label: '模板库', icon: <PictureOutlined />, path: '/templates' },
      { key: 'photo', label: 'AI 职业照', icon: <CameraOutlined />, path: '/photo' },
      { key: 'qrcode', label: '二维码工具', icon: <QrcodeOutlined />, path: '/qrcode' },
      { key: 'interview', label: '模拟面试', icon: <TeamOutlined />, path: '/interview' },
      { key: 'match', label: '岗位匹配罗盘', icon: <AimOutlined />, path: '/match' },
      { key: 'ats', label: 'ATS 体检', icon: <SafetyCertificateOutlined />, path: '/ats' },
      { key: 'scoring', label: '简历评分', icon: <TrophyOutlined />, path: '/scoring' },
      { key: 'capability', label: '岗位能力测评', icon: <ExperimentOutlined />, path: '/capability' },
      { key: 'certs', label: '证书推荐', icon: <BookOutlined />, path: '/certs' },
      { key: 'learning', label: '学习路线', icon: <ReadOutlined />, path: '/learning' },
      { key: 'batch', label: '批量优化', icon: <SnippetsOutlined />, path: '/batch' },
    ],
  },
  {
    label: '记录',
    items: [
      { key: 'interviews', label: '面试追踪', icon: <MessageOutlined />, path: '/interviews' },
      { key: 'history', label: '历史记录', icon: <HistoryOutlined />, path: '/history' },
      { key: 'versions', label: '版本对比', icon: <SwapOutlined />, path: '/versions' },
      { key: 'recycle', label: '回收站', icon: <DeleteOutlined />, path: '/recycle' },
    ],
  },
]

/** 按功能开关过滤后的导航：关闭的功能既不出现在侧边栏，也不参与路由预取 */
const VISIBLE_NAV_GROUPS = NAV_GROUPS.map((group) => ({
  ...group,
  items: group.items.filter((it) => {
    if (it.key === 'scoring') return SCORING_ENABLED
    if (it.key === 'ats') return ATS_ENABLED
    if (it.key === 'interviews') return INTERVIEWS_ENABLED
    if (it.key === 'batch') return BATCH_ENABLED
    return true
  }),
})).filter((group) => group.items.length > 0)

/** 搜索结果分组配色与跳转路径 */
const SEARCH_GROUPS = [
  { key: 'resumes' as const, label: '简历', path: (id: string) => `/resumes` },
  { key: 'jobs' as const, label: '岗位库', path: (id: string) => `/jobs` },
  { key: 'optimizations' as const, label: '优化记录', path: (id: string) => `/history/${id}` },
]

/** 全局搜索：跨简历 / 岗位 / 优化记录聚合检索 */
function GlobalSearch({ onPageSearch }: { onPageSearch?: (value: string) => void }) {
  const router = useRouter()
  const [value, setValue] = useState('')
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<SearchResult | null>(null)
  const boxRef = useRef<HTMLDivElement>(null)
  const reqSeq = useRef(0)

  // 输入防抖 350ms 后请求后端，避免每敲一个字打一次接口
  useEffect(() => {
    const kw = value.trim()
    if (!kw) {
      setResult(null)
      setOpen(false)
      return
    }
    setLoading(true)
    const timer = setTimeout(async () => {
      const seq = ++reqSeq.current
      try {
        const res = await search.all(kw, 5)
        if (seq === reqSeq.current) {
          setResult(res.data)
          setOpen(true)
        }
      } catch {
        if (seq === reqSeq.current) setResult(null)
      } finally {
        if (seq === reqSeq.current) setLoading(false)
      }
    }, 350)
    return () => clearTimeout(timer)
  }, [value])

  // 点击空白关闭结果面板
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  const total = result?.total ?? 0

  return (
    <div ref={boxRef} style={{ position: 'relative' }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          background: 'var(--ios-systemfill)',
          borderRadius: 10,
          padding: '7px 12px',
          width: 240,
          maxWidth: '42vw',
        }}
      >
        {loading ? <Spin size="small" /> : <SearchOutlined style={{ color: 'var(--text-tertiary)', fontSize: 15 }} />}
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onFocus={() => { if (result && total > 0) setOpen(true) }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              onPageSearch?.(value)
              setOpen(true)
            }
            if (e.key === 'Escape') setOpen(false)
          }}
          placeholder="搜索简历 / 岗位 / 优化记录"
          className="ios-search-input"
          aria-label="全局搜索"
          style={{
            flex: 1,
            border: 'none',
            background: 'transparent',
            outline: 'none',
            fontSize: 14,
            color: 'var(--text-primary)',
            minWidth: 0,
          }}
        />
        {value && (
          <button
            onClick={() => { setValue(''); setResult(null); setOpen(false); onPageSearch?.('') }}
            aria-label="清除"
            className="ios-press"
            style={{
              border: 'none',
              background: 'transparent',
              color: 'var(--text-tertiary)',
              cursor: 'pointer',
              fontSize: 14,
              lineHeight: 1,
              padding: 0,
            }}
          >
            ✕
          </button>
        )}
      </div>

      {open && value.trim() && (
        <div
          style={{
            position: 'absolute',
            top: 'calc(100% + 6px)',
            left: 0,
            width: 400,
            maxWidth: '86vw',
            maxHeight: 420,
            overflowY: 'auto',
            background: 'var(--bg-card, #fff)',
            border: '1px solid var(--border-light)',
            borderRadius: 12,
            boxShadow: '0 12px 32px rgba(15, 23, 42, 0.14)',
            zIndex: 120,
            padding: '6px 0',
          }}
        >
          {!result || total === 0 ? (
            <div style={{ padding: '18px 16px', textAlign: 'center', color: 'var(--text-tertiary)', fontSize: 13 }}>
              {loading ? '搜索中…' : '没有匹配的简历、岗位或优化记录'}
            </div>
          ) : (
            SEARCH_GROUPS.map((group) => {
              const items = result[group.key] || []
              if (!items.length) return null
              return (
                <div key={group.key}>
                  <div style={{ padding: '8px 16px 4px', fontSize: 11, color: 'var(--text-tertiary)', letterSpacing: 0.5 }}>
                    {group.label}
                  </div>
                  {items.map((item) => (
                    <div
                      key={item.id}
                      onClick={() => {
                        setOpen(false)
                        router.push(group.path(item.id))
                      }}
                      style={{
                        padding: '8px 16px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 8,
                      }}
                      onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = 'var(--bg-page)' }}
                      onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = 'transparent' }}
                    >
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {item.title}
                          {item.company ? <span style={{ fontWeight: 400, color: 'var(--text-tertiary)', marginLeft: 6 }}>@ {item.company}</span> : null}
                        </div>
                        {item.snippet && (
                          <div style={{ fontSize: 12, color: 'var(--text-tertiary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {item.snippet}
                          </div>
                        )}
                      </div>
                      {item.match_score != null && (
                        <Tag color="blue" style={{ marginInlineEnd: 0, flexShrink: 0 }}>{item.match_score}%</Tag>
                      )}
                    </div>
                  ))}
                </div>
              )
            })
          )}
        </div>
      )}
    </div>
  )
}

function isActive(item: NavItem, pathname: string, activeKey?: string) {
  if (activeKey && activeKey === item.key) return true
  if (item.path === '/') return pathname === '/' || pathname === ''
  return pathname === item.path || pathname.startsWith(item.path + '/')
}

const BELL_TYPE_LABEL: Record<string, string> = {
  optimize: '简历优化',
  score: '简历评分',
  system: '系统通知',
  interview: '面试追踪',
  job: '职位动态',
  activity: '活动通知',
}

/**
 * 右上角消息中心：点击展开下拉预览面板（最近消息 + 未读数），
 * 点击某条消息会按类型跳转到对应功能模块（测评/历史/评分/面试等，见 lib/message-nav），
 * 无对应模块的类型（系统通知/活动通知）则进入统一消息中心 /messages；
 * 面板底部「查看全部消息」始终进 /messages，消息管理（分类、标记、删除、统计）收敛在该页。
 * 修复此前「点击无响应」：用 antd Dropdown 包裹，点击必然展开。
 */
function MessageBell() {
  const router = useRouter()
  const pathname = usePathname()
  const [open, setOpen] = useState(false)
  const [unread, setUnread] = useState(0)
  const [recent, setRecent] = useState<MessageItem[]>([])
  const [loading, setLoading] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const res = await messages.list(1, 6, false)
      setRecent(res.data?.items || [])
      setUnread(res.data?.unread_count || 0)
    } catch {
      /* 静默失败：铃铛仍可正常展开 */
    }
  }, [])

  // 挂载拉取一次；离开 /messages 回到其它页面时再刷新（捕获在消息页内的已读操作）
  useEffect(() => {
    if (pathname !== '/messages') refresh()
  }, [pathname, refresh])

  const handleOpenChange = useCallback((next: boolean) => {
    setOpen(next)
    if (next) refresh()
  }, [refresh])

  const goAll = useCallback(() => {
    setOpen(false)
    router.push('/messages')
  }, [router])

  const markRead = useCallback(async (id: string) => {
    try {
      await messages.markRead(id)
      setRecent((prev) => prev.map((m) => (m.id === id ? { ...m, is_read: true } : m)))
      setUnread((u) => Math.max(0, u - 1))
    } catch {
      /* ignore */
    }
  }, [])

  const markAll = useCallback(async () => {
    try {
      await messages.markAllRead()
      setRecent((prev) => prev.map((m) => ({ ...m, is_read: true })))
      setUnread(0)
    } catch {
      /* ignore */
    }
  }, [])

  /** 点击某条消息：标记已读 + 跳转到该消息对应的功能模块（无对应模块则进消息中心） */
  const goMessage = useCallback((msg: MessageItem) => {
    setOpen(false)
    markRead(msg.id)
    const target = resolveMessageTarget(msg)
    router.push(target ? target.path : '/messages')
  }, [markRead, router])

  const panel = (
    <div
      style={{
        width: 360,
        maxWidth: '90vw',
        background: 'var(--bg-card, #fff)',
        border: '1px solid var(--border-light)',
        borderRadius: 12,
        boxShadow: '0 12px 32px rgba(15,23,42,0.14)',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '12px 16px',
          borderBottom: '1px solid var(--border-light)',
        }}
      >
        <span style={{ fontWeight: 600, fontSize: 14, color: 'var(--text-primary)' }}>
          消息通知
          {unread > 0 && (
            <span style={{ marginLeft: 6, color: 'var(--error-600)' }}>· {unread} 条未读</span>
          )}
        </span>
        {unread > 0 && (
          <Button type="link" size="small" style={{ padding: 0 }} onClick={markAll}>
            全部已读
          </Button>
        )}
      </div>

      <div style={{ maxHeight: 360, overflowY: 'auto' }}>
        {loading ? (
          <div style={{ padding: 40, textAlign: 'center' }}>
            <Spin />
          </div>
        ) : recent.length === 0 ? (
          <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-tertiary)', fontSize: 13 }}>
            暂无消息
          </div>
        ) : (
          recent.map((msg) => (
            <div
              key={msg.id}
              onClick={() => goMessage(msg)}
              style={{
                display: 'flex',
                gap: 10,
                alignItems: 'flex-start',
                padding: '12px 16px',
                cursor: 'pointer',
                borderBottom: '1px solid var(--border-light)',
                background: msg.is_read ? 'transparent' : 'var(--bg-hover)',
              }}
              onMouseEnter={(e) => {
                if (msg.is_read) (e.currentTarget as HTMLDivElement).style.background = 'var(--bg-page)'
              }}
              onMouseLeave={(e) => {
                if (msg.is_read) (e.currentTarget as HTMLDivElement).style.background = 'transparent'
              }}
            >
              <span
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  marginTop: 7,
                  flexShrink: 0,
                  background: msg.is_read ? 'transparent' : 'var(--primary-500)',
                }}
              />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div
                  style={{
                    fontSize: 13,
                    fontWeight: msg.is_read ? 400 : 600,
                    color: 'var(--text-primary)',
                    display: 'flex',
                    gap: 8,
                  }}
                >
                  <span style={{ fontSize: 11, color: 'var(--text-tertiary)', flexShrink: 0 }}>
                    {BELL_TYPE_LABEL[msg.msg_type] || '通知'}
                  </span>
                  <span
                    style={{
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {msg.title || BELL_TYPE_LABEL[msg.msg_type] || '通知'}
                  </span>
                </div>
                {msg.content && (
                  <div
                    style={{
                      fontSize: 12,
                      color: 'var(--text-tertiary)',
                      marginTop: 2,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {msg.content}
                  </div>
                )}
              </div>
            </div>
          ))
        )}
      </div>

      <div style={{ padding: '10px 16px', borderTop: '1px solid var(--border-light)', textAlign: 'center' }}>
        <Button type="link" onClick={goAll} style={{ padding: 0 }}>
          查看全部消息
        </Button>
      </div>
    </div>
  )

  return (
    <Dropdown
      trigger={['click']}
      open={open}
      onOpenChange={handleOpenChange}
      popupRender={() => panel}
      placement="bottomRight"
    >
      <Badge count={unread} size="small">
        <Button
          type="text"
          icon={<BellOutlined style={{ fontSize: 18 }} />}
          style={{ color: 'var(--text-tertiary)' }}
          aria-label="消息中心"
        />
      </Badge>
    </Dropdown>
  )
}

export default function AppLayout({
  children,
  activeKey,
  title,
  subtitle,
  hideNav = false,
  backPath,
  backLabel = '返回',
  headerExtra,
  searchable = true,
  onSearch,
}: AppLayoutProps) {
  const router = useRouter()
  const pathname = usePathname()
  const { theme, toggleTheme } = useTheme()
  const [navigating, setNavigating] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const prevPathRef = useRef(pathname)
  const prefetchedRef = useRef(false)
  // 侧边栏滚动容器 + 当前高亮项：路由变化时把高亮项滚进可视区
  //（否则点 ATS 体检等靠下功能后，视口停留在「首页」，看不到自己在哪里）
  const navScrollRef = useRef<HTMLElement>(null)
  const activeItemRef = useRef<HTMLAnchorElement>(null)

  useEffect(() => {
    // 双 rAF：等路由切换后的新布局真正绘制完成再测量滚动，避免量到旧布局
    const raf = requestAnimationFrame(() => requestAnimationFrame(() => {
      const nav = navScrollRef.current
      const el = activeItemRef.current
      if (!nav || !el) return
      const navRect = nav.getBoundingClientRect()
      const rect = el.getBoundingClientRect()
      const margin = 12
      if (rect.top < navRect.top + margin) {
        nav.scrollTop += rect.top - navRect.top - margin
      } else if (rect.bottom > navRect.bottom - margin) {
        nav.scrollTop += rect.bottom - navRect.bottom + margin
      }
    }))
    return () => cancelAnimationFrame(raf)
    // drawerOpen：移动端抽屉每次重新打开也要把高亮项带到可视区
  }, [pathname, activeKey, drawerOpen])

  // 路由切换时顶部显示细进度条；在新路由真正提交（commit）后通过双 rAF 收起，
  // 不再写死 600ms，避免“进度条走完但页面还没好”的虚假即时反馈
  useEffect(() => {
    if (prevPathRef.current !== pathname) {
      prevPathRef.current = pathname
      setNavigating(true)
    }
  }, [pathname])

  useEffect(() => {
    if (!navigating) return
    const raf = requestAnimationFrame(() =>
      requestAnimationFrame(() => setNavigating(false)),
    )
    return () => cancelAnimationFrame(raf)
  }, [navigating, pathname])

  // 登录后预热所有板块路由 chunk：使首次点击即时跳转，
  // 解决「首次登录点击功能板块卡顿/需点击多次」的问题（路由按需编译/下载导致白屏）
  useEffect(() => {
    if (prefetchedRef.current) return
    prefetchedRef.current = true
    VISIBLE_NAV_GROUPS.forEach((group) =>
      group.items.forEach((it) => {
        try {
          router.prefetch(it.path)
        } catch {
          /* 预取失败不影响导航 */
        }
      })
    )
    // 侧边栏未列出的高频入口（铃铛消息）也预热，确保点击即时跳转
    ;['/messages'].forEach((p) => {
      try {
        router.prefetch(p)
      } catch {
        /* 预取失败不影响导航 */
      }
    })
  }, [router])

  const handleLogout = () => {
    clearAuth()
    router.push('/login')
  }

  const userMenuItems: MenuProps['items'] = useMemo(
    () => [
      { key: 'profile', label: '个人中心', icon: <UserOutlined />, onClick: () => router.push('/profile') },
      { type: 'divider' as const },
      { key: 'logout', label: '退出登录', icon: <LogoutOutlined />, onClick: handleLogout },
    ],
    [router],
  )

  // ── 全屏模式（隐藏导航外壳）──
  if (hideNav) {
    return <div className="wb-shell">{children}</div>
  }

  const navRight = (
    <div className="wb-header-right">
      {headerExtra}
      <Button
        type="text"
        icon={theme === 'dark' ? <SunOutlined style={{ fontSize: 18 }} /> : <MoonOutlined style={{ fontSize: 18 }} />}
        onClick={toggleTheme}
        style={{ color: 'var(--text-tertiary)' }}
        title={theme === 'dark' ? '切换浅色主题' : '切换深色主题'}
      />
      <MessageBell />
      <Dropdown menu={{ items: userMenuItems }} placement="bottomRight">
        <Avatar style={{ cursor: 'pointer', background: 'var(--primary-500)' }} icon={<UserOutlined />} />
      </Dropdown>
    </div>
  )

  return (
    <div className="wb-shell">
      {/* 路由切换进度条（全宽） */}
      {navigating && (
        <div
          style={{
            position: 'fixed',
            top: 0,
            left: 0,
            right: 0,
            height: 2,
            zIndex: 200,
            background: 'linear-gradient(90deg, transparent, var(--primary-500), transparent)',
            animation: 'route-progress 0.6s ease-in-out',
          }}
        />
      )}

      {/* 左侧玻璃侧边栏（网页端） */}
      <aside className={`wb-sidebar${drawerOpen ? ' open' : ''}`}>
        <div className="wb-brand">
          <div className="wb-brand-logo">
            {/* 与站点 logo（favicon icon.png）一致：文档+星光 */}
            <img
              src="/logo.png"
              alt="智能简历"
              style={{ width: '100%', height: '100%', borderRadius: 9, objectFit: 'cover', display: 'block' }}
            />
          </div>
          <span className="wb-brand-name">智能简历</span>
        </div>

        <nav className="wb-nav-scroll" aria-label="功能导航" ref={navScrollRef}>
        {VISIBLE_NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <div className="wb-nav-group-label">{group.label}</div>
            {group.items.map((it) => {
              const active = isActive(it, pathname, activeKey)
              return (
                <Link
                  key={it.key}
                  href={it.path}
                  ref={active ? activeItemRef : undefined}
                  className={`wb-navitem${active ? ' active' : ''}`}
                  onClick={() => { setNavigating(true); setDrawerOpen(false) }}
                >
                  <span className="wb-nav-icon">{it.icon}</span>
                  <span>{it.label}</span>
                </Link>
              )
            })}
          </div>
        ))}
        </nav>

        <div className="wb-sidebar-footer">
          <Avatar style={{ background: 'var(--primary-500)' }} size={32} icon={<UserOutlined />} />
          <div style={{ lineHeight: 1.2, minWidth: 0 }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)' }}>我的账户</div>
            <div style={{ fontSize: 11, color: 'var(--text-tertiary)' }}>免费版</div>
          </div>
        </div>
      </aside>

      {/* 移动端抽屉遮罩 */}
      {drawerOpen && <div className="wb-backdrop" onClick={() => setDrawerOpen(false)} />}

      {/* 主区域：顶部栏 + 内容 */}
      <div className="wb-main">
        <header className="wb-header">
          <button className="wb-hamburger" onClick={() => setDrawerOpen((v) => !v)} aria-label="菜单">
            <MenuOutlined />
          </button>
          {backPath && (
            <button
              onClick={() => router.push(backPath)}
              className="ios-press"
              aria-label={backLabel}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 4,
                border: 'none',
                background: 'transparent',
                color: 'var(--ios-blue)',
                fontSize: 15,
                cursor: 'pointer',
                padding: '6px 4px',
              }}
            >
              <ArrowLeftOutlined />
              <span>{backLabel}</span>
            </button>
          )}
          {(title || subtitle) && (
            <div className="wb-header-title">
              {title && <b>{title}</b>}
              {subtitle && <span>{subtitle}</span>}
            </div>
          )}
          {searchable !== false && <GlobalSearch onPageSearch={onSearch} />}
          {navRight}
        </header>

        <main className="wb-content">{children}</main>
      </div>
    </div>
  )
}
