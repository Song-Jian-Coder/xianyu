import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  MOCK_TOTAL_ITEMS,
  MOCK_USER,
  buildMockDetail,
  buildMockItemId,
  buildMockItems,
  buildQrCells,
  mockOutcome,
  type MockDetail,
} from '../mock/mockData'
import {
  PAGE_SIZE,
  buildPageNumbers,
  clampPage,
  pageCount,
  pageSlice,
  toggleKey,
  togglePageAll,
} from '../lib/pagination'
import {
  cycleSortRule,
  removeSortRule,
  sortItems,
  type SortKey,
  type SortRule,
} from '../lib/sorting'
import {
  fetchCollectStatus,
  fetchHealth,
  fetchLoginStatus,
  fetchPublishStatus,
  logoutApi,
  startCollect as apiStartCollect,
  startLogin as apiStartLogin,
  startPublish as apiStartPublish,
  type ApiItem,
  type ApiPublishResult,
} from '../api/client'
import type {
  CollectedItem,
  LoginPhase,
  LoginUser,
  PublishResult,
  PublishStatus,
  ReportSummary,
} from '../types'

type CollectStatus = 'idle' | 'collecting' | 'done'
type PublishRunStatus = 'idle' | 'running' | 'done'
export type ApiMode = 'checking' | 'real' | 'mock'

const PUBLISH_STEPS: Array<{ status: PublishStatus; delayMs: number }> = [
  { status: 'fetching_detail', delayMs: 110 },
  { status: 'downloading_images', delayMs: 110 },
  { status: 'uploading', delayMs: 130 },
  { status: 'publishing', delayMs: 150 },
  { status: 'verifying', delayMs: 120 },
]

const REAL_PUBLISH_INTERVAL_SECONDS = 6

const KNOWN_STATUSES: PublishStatus[] = [
  'queued',
  'fetching_detail',
  'downloading_images',
  'uploading',
  'publishing',
  'verifying',
  'published',
  'rolled_back',
  'failed',
]

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

function mapApiItems(raw: ApiItem[]): CollectedItem[] {  return raw.map((item) => ({
    key: item.key,
    sourceItemId: item.sourceItemId,
    title: item.title,
    priceYuan: item.priceYuan,
    picUrl: item.picUrl,
    statusLabel: item.statusLabel,
    wantCount: item.wantCount ?? null,
    publishedAt: item.publishedAt ?? null,
  }))
}

function mapPublishResults(raw: Record<string, ApiPublishResult>): Record<string, PublishResult> {
  const mapped: Record<string, PublishResult> = {}
  for (const [key, entry] of Object.entries(raw)) {
    mapped[key] = {
      key,
      title: entry.title ?? '',
      status: KNOWN_STATUSES.includes(entry.status as PublishStatus)
        ? (entry.status as PublishStatus)
        : 'failed',
      itemId: entry.itemId,
      error: entry.error,
      note: entry.note,
    }
  }
  return mapped
}

export interface Workbench {
  mode: ApiMode
  notice: string | null
  clearNotice: () => void

  loginPhase: LoginPhase
  user: LoginUser | null
  qrCells: boolean[][]
  qrContent: string | null
  startLogin: () => void
  simulateScanned: () => void
  logout: () => void

  collectStatus: CollectStatus
  fetched: number
  total: number
  canStopCollect: boolean
  collectWarning: string | null
  items: CollectedItem[]
  visibleItems: CollectedItem[]
  keyword: string
  setKeyword: (value: string) => void
  startCollect: (profileUrl: string) => void
  stopCollect: () => void

  page: number
  pageTotal: number
  pageItems: CollectedItem[]
  pageNumbers: Array<number | '...'>
  setPage: (page: number) => void
  sortRules: SortRule[]
  toggleSort: (key: SortKey, append: boolean) => void
  removeSort: (key: SortKey) => void
  clearSort: () => void
  selectedKeys: Set<string>
  selectedCount: number
  toggleItem: (key: string) => void
  togglePage: () => void
  clearSelection: () => void
  pageAllSelected: boolean

  previewItem: CollectedItem | null
  previewDetail: MockDetail | null
  openPreview: (key: string) => void
  closePreview: () => void

  confirmOpen: boolean
  requestPublish: () => void
  cancelPublish: () => void
  startPublish: () => void

  publishStatus: PublishRunStatus
  publishOrder: string[]
  results: Record<string, PublishResult>
  summary: ReportSummary
  publishProgress: number
  exportReport: () => void
}

export function useWorkbench(): Workbench {
  const [mode, setMode] = useState<ApiMode>('checking')
  const [notice, setNotice] = useState<string | null>(null)

  const [loginPhase, setLoginPhase] = useState<LoginPhase>('logged_out')
  const [user, setUser] = useState<LoginUser | null>(null)
  const [qrSeed, setQrSeed] = useState(1)
  const [qrContent, setQrContent] = useState<string | null>(null)

  const [collectStatus, setCollectStatus] = useState<CollectStatus>('idle')
  const [fetched, setFetched] = useState(0)
  const [total, setTotal] = useState(0)
  const [collectWarning, setCollectWarning] = useState<string | null>(null)
  const [items, setItems] = useState<CollectedItem[]>([])

  const [keyword, setKeywordState] = useState('')
  const [sortRules, setSortRules] = useState<SortRule[]>([])
  const [page, setPageState] = useState(1)
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set())
  const [previewKey, setPreviewKey] = useState<string | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [publishStatus, setPublishStatus] = useState<PublishRunStatus>('idle')
  const [publishOrder, setPublishOrder] = useState<string[]>([])
  const [results, setResults] = useState<Record<string, PublishResult>>({})

  const cancelledRef = useRef(false)
  const selectedKeysRef = useRef(selectedKeys)
  selectedKeysRef.current = selectedKeys

  const qrCells = useMemo(() => buildQrCells(qrSeed), [qrSeed])

  const resetLocalState = useCallback(() => {
    setLoginPhase('logged_out')
    setUser(null)
    setQrContent(null)
    setCollectStatus('idle')
    setFetched(0)
    setTotal(0)
    setCollectWarning(null)
    setItems([])
    setSelectedKeys(new Set())
    setSortRules([])
    setPublishStatus('idle')
    setPublishOrder([])
    setResults({})
  }, [])

  // 启动探测后端；连不上回退 mock 演示
  useEffect(() => {
    let alive = true
    fetchHealth()
      .then((health) => {
        if (!alive) return
        setMode('real')
        if (health.loggedIn) {
          setLoginPhase('logged_in')
          setUser({ nickname: health.nickname ?? '', unb: health.unb ?? '' })
        }
      })
      .catch(() => {
        if (!alive) return
        setMode('mock')
        setNotice('未检测到本地后端（http://127.0.0.1:5190），已切到 MOCK 演示模式')
      })
    return () => {
      alive = false
    }
  }, [])

  // real：页面加载时恢复后端已有的采集结果（避免重复采集）
  useEffect(() => {
    if (mode !== 'real') return
    let alive = true
    fetchCollectStatus()
      .then((status) => {
        if (!alive) return
        if (status.status === 'done') {
          setFetched(status.fetched)
          setTotal(status.total)
          setCollectStatus('done')
          setCollectWarning(status.warning ?? null)
          if (status.items) setItems(mapApiItems(status.items))
        } else if (status.status === 'collecting') {
          setFetched(status.fetched)
          setTotal(status.total)
          setCollectStatus('collecting')
        }
      })
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [mode])

  // mock：登录状态自动流转
  useEffect(() => {
    if (mode !== 'mock') return
    if (loginPhase !== 'qr_pending' && loginPhase !== 'scanned' && loginPhase !== 'confirmed') {
      return
    }
    const timer = window.setTimeout(
      () => {
        if (loginPhase === 'qr_pending') setLoginPhase('scanned')
        else if (loginPhase === 'scanned') setLoginPhase('confirmed')
        else {
          setLoginPhase('logged_in')
          setUser(MOCK_USER)
        }
      },
      loginPhase === 'confirmed' ? 700 : 2200,
    )
    return () => window.clearTimeout(timer)
  }, [loginPhase, mode])

  // real：轮询扫码状态
  useEffect(() => {
    if (mode !== 'real') return
    if (loginPhase !== 'qr_pending' && loginPhase !== 'scanned') return
    const timer = window.setInterval(() => {
      fetchLoginStatus()
        .then((status) => {
          if (status.phase === 'logged_in') {
            setLoginPhase('logged_in')
            setUser({ nickname: status.nickname ?? '', unb: '' })
            setQrContent(null)
          } else if (status.phase === 'scanned') {
            setLoginPhase('scanned')
          } else if (status.phase === 'expired') {
            setLoginPhase('logged_out')
            setQrContent(null)
            setNotice('二维码已过期，请重新生成')
          }
        })
        .catch(() => undefined)
    }, 1500)
    return () => window.clearInterval(timer)
  }, [loginPhase, mode])

  const startLogin = useCallback(() => {
    setNotice(null)
    if (mode === 'mock') {
      setQrSeed((prev) => prev + 1)
      setQrContent(null)
      setLoginPhase('qr_pending')
      return
    }
    apiStartLogin()
      .then((result) => {
        setQrContent(result.codeContent)
        setLoginPhase('qr_pending')
      })
      .catch((error: Error) => setNotice(`生成二维码失败：${error.message}`))
  }, [mode])

  const simulateScanned = useCallback(() => {
    if (mode !== 'mock') return
    setLoginPhase((prev) => (prev === 'logged_out' ? prev : 'scanned'))
  }, [mode])

  const logout = useCallback(() => {
    cancelledRef.current = true
    if (mode === 'real') logoutApi().catch(() => undefined)
    resetLocalState()
  }, [mode, resetLocalState])

  // mock：采集进度
  useEffect(() => {
    if (mode !== 'mock' || collectStatus !== 'collecting') return
    const timer = window.setInterval(() => {
      setFetched((prev) => Math.min(MOCK_TOTAL_ITEMS, prev + 40 + Math.floor(Math.random() * 90)))
    }, 70)
    return () => window.clearInterval(timer)
  }, [collectStatus, mode])

  useEffect(() => {
    if (mode !== 'mock') return
    if (collectStatus !== 'collecting' || fetched < MOCK_TOTAL_ITEMS) return
    setCollectStatus('done')
    setItems(buildMockItems())
  }, [collectStatus, fetched, mode])

  // real：轮询采集进度
  useEffect(() => {
    if (mode !== 'real' || collectStatus !== 'collecting') return
    const timer = window.setInterval(() => {
      fetchCollectStatus()
        .then((status) => {
          setFetched(status.fetched)
          if (status.total) setTotal(status.total)
          if (status.warning) setCollectWarning(status.warning)
          if (status.status === 'done') {
            setCollectStatus('done')
            if (status.items) setItems(mapApiItems(status.items))
          } else if (status.status === 'error') {
            setCollectStatus('idle')
            setNotice(`采集失败：${status.error ?? '未知错误'}`)
          }
        })
        .catch(() => undefined)
    }, 800)
    return () => window.clearInterval(timer)
  }, [collectStatus, mode])

  const startCollect = useCallback(
    (profileUrl: string) => {
      setNotice(null)
      setCollectWarning(null)
      setCollectStatus('collecting')
      setFetched(0)
      setTotal(0)
      setItems([])
      setSelectedKeys(new Set())
      setPageState(1)
      setPublishStatus('idle')
      setPublishOrder([])
      setResults({})
      if (mode === 'mock') {
        setTotal(MOCK_TOTAL_ITEMS)
        return
      }
      apiStartCollect(profileUrl).catch((error: Error) => {
        setCollectStatus('idle')
        setNotice(`采集失败：${error.message}`)
      })
    },
    [mode],
  )

  const stopCollect = useCallback(() => {
    if (mode !== 'mock' || collectStatus !== 'collecting') return
    setCollectStatus('done')
    setItems((prev) => (prev.length > 0 ? prev : buildMockItems()))
  }, [collectStatus, mode])

  const filteredItems = useMemo(() => {
    const needle = keyword.trim().toLowerCase()
    if (!needle) return items
    return items.filter(
      (item) =>
        item.title.toLowerCase().includes(needle) ||
        item.sourceItemId.includes(needle),
    )
  }, [items, keyword])

  const sortedItems = useMemo(
    () => sortItems(filteredItems, sortRules),
    [filteredItems, sortRules],
  )

  const pageTotal = pageCount(sortedItems.length)
  const safePage = clampPage(page, sortedItems.length)
  const pageItems = useMemo(
    () => pageSlice(sortedItems, safePage),
    [sortedItems, safePage],
  )
  const pageNumbers = useMemo(() => buildPageNumbers(safePage, pageTotal), [safePage, pageTotal])
  const pageAllSelected =
    pageItems.length > 0 && pageItems.every((item) => selectedKeys.has(item.key))

  const setKeyword = useCallback((value: string) => {
    setKeywordState(value)
    setPageState(1)
  }, [])

  const setPage = useCallback(
    (next: number) => setPageState(clampPage(next, sortedItems.length)),
    [sortedItems.length],
  )

  const toggleSort = useCallback((key: SortKey, append: boolean) => {
    setSortRules((prev) => cycleSortRule(prev, key, { append }))
    setPageState(1)
  }, [])

  const removeSort = useCallback((key: SortKey) => {
    setSortRules((prev) => removeSortRule(prev, key))
    setPageState(1)
  }, [])

  const clearSort = useCallback(() => {
    setSortRules([])
    setPageState(1)
  }, [])

  const toggleItem = useCallback((key: string) => {
    setSelectedKeys((prev) => toggleKey(prev, key))
  }, [])

  const togglePage = useCallback(() => {
    setSelectedKeys((prev) => togglePageAll(prev, pageItems.map((item) => item.key)))
  }, [pageItems])

  const clearSelection = useCallback(() => setSelectedKeys(new Set()), [])

  const previewItem = useMemo(
    () => items.find((item) => item.key === previewKey) ?? null,
    [items, previewKey],
  )
  const previewDetail = useMemo(
    () => (previewItem ? buildMockDetail(previewItem) : null),
    [previewItem],
  )
  const openPreview = useCallback((key: string) => setPreviewKey(key), [])
  const closePreview = useCallback(() => setPreviewKey(null), [])

  const requestPublish = useCallback(() => {
    if (selectedKeys.size === 0 || loginPhase !== 'logged_in') return
    setConfirmOpen(true)
  }, [loginPhase, selectedKeys.size])

  const cancelPublish = useCallback(() => setConfirmOpen(false), [])

  const startPublish = useCallback(() => {
    setConfirmOpen(false)
    const selected = items.filter((item) => selectedKeysRef.current.has(item.key))
    if (selected.length === 0) return
    const order = selected.map((item) => item.key)
    const initial: Record<string, PublishResult> = {}
    for (const item of selected) {
      initial[item.key] = { key: item.key, title: item.title, status: 'queued' }
    }
    cancelledRef.current = false
    setResults(initial)
    setPublishOrder(order)
    setPublishStatus('running')
    setPageState(1)
    if (mode === 'real') {
      const payloadItems = selected.map((item) => ({
        key: item.key,
        sourceItemId: item.sourceItemId,
        title: item.title,
        priceYuan: item.priceYuan,
        statusLabel: item.statusLabel,
      }))
      apiStartPublish(payloadItems, REAL_PUBLISH_INTERVAL_SECONDS).catch((error: Error) => {
        setPublishStatus('idle')
        setNotice(`发布失败：${error.message}`)
      })
    }
  }, [items, mode])

  // mock：发布流水线
  useEffect(() => {
    if (mode !== 'mock') return
    if (publishStatus !== 'running' || publishOrder.length === 0) return
    let cancelled = false
    const run = async () => {
      for (let index = 0; index < publishOrder.length; index += 1) {
        const key = publishOrder[index]
        const item = items.find((candidate) => candidate.key === key)
        if (!item) continue
        for (const step of PUBLISH_STEPS) {
          if (cancelled) return
          setResults((prev) => ({ ...prev, [key]: { ...prev[key], status: step.status } }))
          await delay(step.delayMs)
        }
        if (cancelled) return
        const outcome = mockOutcome(index)
        if (outcome === 'published') {
          setResults((prev) => ({
            ...prev,
            [key]: { ...prev[key], status: 'published', itemId: buildMockItemId(index) },
          }))
        } else if (outcome === 'rolled_back') {
          setResults((prev) => ({
            ...prev,
            [key]: {
              ...prev[key],
              status: 'rolled_back',
              itemId: buildMockItemId(index),
              error: '发布后自检失败：标题被平台改写 / 商品状态变为已下架，已自动下架回滚',
            },
          }))
        } else {
          setResults((prev) => ({
            ...prev,
            [key]: {
              ...prev[key],
              status: 'failed',
              error: '发布接口返回 FAIL_BIZ_FORBIDDEN（mock）：内容或类目受限',
            },
          }))
        }
      }
      if (!cancelled) setPublishStatus('done')
    }
    void run()
    return () => {
      cancelled = true
    }
  }, [items, mode, publishOrder, publishStatus])

  // real：页面刷新后恢复正在进行的发布任务（50 条要跑十几分钟，刷新不丢进度）
  useEffect(() => {
    if (mode !== 'real') return
    let alive = true
    fetchPublishStatus()
      .then((status) => {
        if (!alive || status.status === 'idle') return
        setPublishOrder(status.order)
        setResults(mapPublishResults(status.results))
        if (status.status === 'running') setPublishStatus('running')
        else if (status.status === 'done') setPublishStatus('done')
      })
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [mode])

  // real：轮询发布进度
  useEffect(() => {
    if (mode !== 'real' || publishStatus !== 'running') return
    const timer = window.setInterval(() => {
      fetchPublishStatus()
        .then((status) => {
          if (status.order.length > 0) setPublishOrder(status.order)
          setResults(mapPublishResults(status.results))
          if (status.status === 'done') {
            setPublishStatus('done')
          } else if (status.status === 'error') {
            setPublishStatus('idle')
            setNotice(`发布任务异常：${status.error ?? '未知错误'}`)
          }
        })
        .catch(() => undefined)
    }, 800)
    return () => window.clearInterval(timer)
  }, [mode, publishStatus])

  useEffect(() => () => {
    cancelledRef.current = true
  }, [])

  const summary = useMemo<ReportSummary>(() => {
    const list = Object.values(results)
    return {
      total: publishOrder.length,
      published: list.filter((entry) => entry.status === 'published').length,
      rolledBack: list.filter((entry) => entry.status === 'rolled_back').length,
      failed: list.filter((entry) => entry.status === 'failed').length,
    }
  }, [publishOrder.length, results])

  const finishedCount = summary.published + summary.rolledBack + summary.failed
  const publishProgress =
    summary.total === 0 ? 0 : Math.round((finishedCount / summary.total) * 100)

  const exportReport = useCallback(() => {
    const report = {
      batch: mode === 'real' ? 'real-batch' : 'mock-batch-20261115',
      mode,
      exportedAt: new Date().toISOString(),
      summary,
      items: publishOrder.map((key) => results[key]).filter(Boolean),
    }
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: 'application/json;charset=utf-8',
    })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'publish_report.json'
    anchor.click()
    URL.revokeObjectURL(url)
  }, [mode, publishOrder, results, summary])

  const clearNotice = useCallback(() => setNotice(null), [])

  return {
    mode,
    notice,
    clearNotice,

    loginPhase,
    user,
    qrCells,
    qrContent,
    startLogin,
    simulateScanned,
    logout,

    collectStatus,
    fetched,
    total,
    canStopCollect: mode === 'mock',
    collectWarning,
    items,
    visibleItems: sortedItems,
    keyword,
    setKeyword,
    startCollect,
    stopCollect,

    page: safePage,
    pageTotal,
    pageItems,
    pageNumbers,
    setPage,
    sortRules,
    toggleSort,
    removeSort,
    clearSort,
    selectedKeys,
    selectedCount: selectedKeys.size,
    toggleItem,
    togglePage,
    clearSelection,
    pageAllSelected,

    previewItem,
    previewDetail,
    openPreview,
    closePreview,

    confirmOpen,
    requestPublish,
    cancelPublish,
    startPublish,

    publishStatus,
    publishOrder,
    results,
    summary,
    publishProgress,
    exportReport,
  }
}

export { PAGE_SIZE }
