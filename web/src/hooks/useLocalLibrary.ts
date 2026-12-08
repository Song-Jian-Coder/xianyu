import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  checkAutoDelivery,
  fetchAutoStatus,
  fetchLocalExtractStatus,
  fetchLocalPublishStatus,
  fetchLocalStatus,
  fetchLocalTemplates,
  importDeliveryCsv,
  preflightLocal,
  saveLocalConfig,
  scanLocalLibrary,
  setAutoInterval,
  startLocalExtract,
  startLocalPublish,
  toggleAutoDelivery,
  type ApiAutoImportResult,
  type ApiAutoStatus,
  type LocalItemInput,
} from '../api/client'
import type {
  LocalConfig,
  LocalDraft,
  LocalExtractStatus,
  LocalPreflightResult,
  LocalPublishResult,
  LocalTemplate,
  ReportSummary,
} from '../types'

type ScanStatus = 'idle' | 'scanning' | 'done' | 'error'
type RunStatus = 'idle' | 'running' | 'done' | 'error'

export const EMPTY_LOCAL_CONFIG: LocalConfig = {
  templateItemId: '',
  defaultPrice: '9.90',
  intervalSeconds: 6,
  titleSuffix: 'PDF电子版',
  descTemplate:
    '《{书名}》\n{信息行}\n\n【内容】PDF 电子版资料，含封面、简介与目录，拍下后发网盘下载链接。\n【说明】虚拟资料，售出不退，请确认需要再拍。',
}

const EMPTY_EXTRACT: LocalExtractStatus = {
  status: 'idle',
  folder: '',
  lines: [],
  error: '',
  progress: '',
}

const FOLDER_STORAGE_KEY = 'xianyu.local.folder'

export interface LocalLibrary {
  enabled: boolean

  folder: string
  setFolder: (value: string) => void
  scanStatus: ScanStatus
  scanError: string | null
  pdfCount: number
  hasReport: boolean
  drafts: LocalDraft[]
  scan: (target?: string) => void

  extract: LocalExtractStatus
  startExtract: () => void

  config: LocalConfig
  templates: LocalTemplate[]
  templatesError: string | null
  refreshTemplates: () => void
  saveSettings: (patch: Partial<LocalConfig>) => void

  selectedKeys: Set<string>
  selectedCount: number
  toggleItem: (key: string) => void
  toggleAll: (keys: string[]) => void
  clearSelection: () => void
  updateDraft: (key: string, patch: Partial<Pick<LocalDraft, 'title' | 'desc' | 'priceYuan'>>) => void
  setAllPrices: (price: string) => void

  preflightResult: LocalPreflightResult | null
  preflightLoading: boolean
  runPreflight: (templateItemId?: string) => Promise<LocalPreflightResult | null>
  clearPreflight: () => void

  publishStatus: RunStatus
  publishOrder: string[]
  results: Record<string, LocalPublishResult>
  summary: ReportSummary
  publishProgress: number
  publishError: string | null
  startPublish: (options?: {
    templateItemId?: string
    intervalSeconds?: number
  }) => void
  exportReport: () => void

  autoStatus: ApiAutoStatus | null
  autoBusy: boolean
  autoNotice: string | null
  refreshAutoStatus: () => void
  setAutoEnabled: (enabled: boolean) => void
  checkAuto: (dryRun: boolean) => void
  changeAutoInterval: (seconds: number) => void
  importLinks: (file: File) => void
  importResult: ApiAutoImportResult | null
  clearAutoNotice: () => void

  notice: string | null
  clearNotice: () => void
}

function mapResults(raw: Record<string, LocalPublishResult>): Record<string, LocalPublishResult> {
  return { ...raw }
}

const OLD_DESC_NOTE = '虚拟资料，售出不退，请确认需要再拍。'
const NEW_DESC_NOTE = '虚拟资料，介意勿拍，售出不退'

async function decodeCsvFile(file: File): Promise<string> {
  const buffer = await file.arrayBuffer()
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer)
  } catch {
    // Excel 在中文 Windows 上默认导出 GBK，UTF-8 解不开时回退
    return new TextDecoder('gbk').decode(buffer)
  }
}

function normalizeDrafts(list: LocalDraft[]): LocalDraft[] {
  return list.map((draft) =>
    draft.desc.includes(OLD_DESC_NOTE)
      ? { ...draft, desc: draft.desc.replace(OLD_DESC_NOTE, NEW_DESC_NOTE) }
      : draft,
  )
}

export function useLocalLibrary(enabled: boolean): LocalLibrary {
  const [folder, setFolderState] = useState(
    () => window.localStorage.getItem(FOLDER_STORAGE_KEY) ?? '',
  )
  const [drafts, setDrafts] = useState<LocalDraft[]>([])
  const [scanStatus, setScanStatus] = useState<ScanStatus>('idle')
  const [scanError, setScanError] = useState<string | null>(null)
  const [pdfCount, setPdfCount] = useState(0)
  const [hasReport, setHasReport] = useState(false)
  const [extract, setExtract] = useState<LocalExtractStatus>(EMPTY_EXTRACT)
  const [config, setConfig] = useState<LocalConfig>(EMPTY_LOCAL_CONFIG)
  const [templates, setTemplates] = useState<LocalTemplate[]>([])
  const [templatesError, setTemplatesError] = useState<string | null>(null)
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set())
  const [preflightResult, setPreflightResult] = useState<LocalPreflightResult | null>(null)
  const [preflightLoading, setPreflightLoading] = useState(false)
  const [publishStatus, setPublishStatus] = useState<RunStatus>('idle')
  const [publishOrder, setPublishOrder] = useState<string[]>([])
  const [results, setResults] = useState<Record<string, LocalPublishResult>>({})
  const [publishError, setPublishError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [autoStatus, setAutoStatus] = useState<ApiAutoStatus | null>(null)
  const [autoBusy, setAutoBusy] = useState(false)
  const [autoNotice, setAutoNotice] = useState<string | null>(null)
  const [importResult, setImportResult] = useState<ApiAutoImportResult | null>(null)

  const setFolder = useCallback((value: string) => {
    setFolderState(value)
    window.localStorage.setItem(FOLDER_STORAGE_KEY, value)
  }, [])

  const refreshTemplates = useCallback(() => {
    setTemplatesError(null)
    fetchLocalTemplates()
      .then((body) => setTemplates(body.items))
      .catch((error: Error) => setTemplatesError(error.message))
  }, [])

  // 首次进入：恢复后端已有状态（扫描草稿、配置、发布进度）
  useEffect(() => {
    if (!enabled) return
    let alive = true
    fetchLocalStatus()
      .then((status) => {
        if (!alive) return
        if (status.config) setConfig({ ...EMPTY_LOCAL_CONFIG, ...status.config })
        if (status.folder) {
          setFolderState(status.folder)
          window.localStorage.setItem(FOLDER_STORAGE_KEY, status.folder)
        }
        if (status.drafts?.length) {
          setDrafts(normalizeDrafts(status.drafts))
          setPdfCount(status.drafts.length)
          setHasReport(true)
          setScanStatus('done')
        }
        if (status.extract) setExtract(status.extract)
        if (status.publish) {
          setPublishOrder(status.publish.order)
          setResults(mapResults(status.publish.results))
          setPublishStatus(status.publish.status)
          setPublishError(status.publish.error ?? null)
        }
      })
      .catch(() => undefined)
    refreshTemplates()
    return () => {
      alive = false
    }
  }, [enabled, refreshTemplates])

  // 提取进度轮询；完成后重新拉取草稿
  useEffect(() => {
    if (!enabled || extract.status !== 'running') return
    let alive = true
    const timer = window.setInterval(() => {
      fetchLocalExtractStatus()
        .then((status) => {
          if (!alive) return
          setExtract(status)
          if (status.status === 'done') {
            fetchLocalStatus()
              .then((body) => {
                if (!alive) return
                setDrafts(normalizeDrafts(body.drafts))
                setPdfCount(body.drafts.length)
                setHasReport(true)
                setScanStatus('done')
                setSelectedKeys(new Set())
                setNotice(`提取完成：共 ${body.drafts.length} 条资料`)
              })
              .catch(() => undefined)
          } else if (status.status === 'error') {
            setNotice(`提取失败：${status.error || '请查看日志'}`)
          }
        })
        .catch(() => undefined)
    }, 1000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [enabled, extract.status])

  // 自动发货状态轮询
  useEffect(() => {
    if (!enabled) return
    let alive = true
    const load = () => {
      fetchAutoStatus()
        .then((status) => {
          if (alive) setAutoStatus(status)
        })
        .catch(() => undefined)
    }
    load()
    const timer = window.setInterval(load, 8000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [enabled])

  // 发布进度轮询
  useEffect(() => {
    if (!enabled || publishStatus !== 'running') return
    let alive = true
    const timer = window.setInterval(() => {
      fetchLocalPublishStatus()
        .then((status) => {
          if (!alive) return
          setPublishOrder(status.order)
          setResults(mapResults(status.results))
          if (status.status === 'done') {
            setPublishStatus('done')
          } else if (status.status === 'error') {
            setPublishStatus('error')
            setPublishError(status.error ?? '发布任务异常')
          }
        })
        .catch(() => undefined)
    }, 900)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [enabled, publishStatus])

  const scan = useCallback(
    (target?: string) => {
      const next = (target ?? folder).trim()
      if (!next) {
        setNotice('请填写 PDF 文件夹路径')
        return
      }
      setScanStatus('scanning')
      setScanError(null)
      setNotice(null)
      setPreflightResult(null)
      scanLocalLibrary(next)
        .then((result) => {
          setFolder(next)
          setDrafts(normalizeDrafts(result.drafts))
          setPdfCount(result.pdfCount)
          setHasReport(result.hasReport)
          setConfig({ ...EMPTY_LOCAL_CONFIG, ...result.config })
          setSelectedKeys(new Set())
          setScanStatus('done')
          if (!result.drafts.length) {
            setNotice('该文件夹下没有找到 PDF')
          } else if (!result.hasReport) {
            setNotice('未找到提取结果，可点「一键提取」生成封面与书目信息')
          }
        })
        .catch((error: Error) => {
          setScanStatus('error')
          setScanError(error.message)
        })
    },
    [folder, setFolder],
  )

  const startExtract = useCallback(() => {
    const target = folder.trim()
    if (!target) {
      setNotice('请先填写 PDF 文件夹路径')
      return
    }
    setNotice(null)
    startLocalExtract(target)
      .then(() => {
        setExtract({
          ...EMPTY_EXTRACT,
          status: 'running',
          folder: target,
          progress: '启动中（首次会下载 PDF 依赖，约 1–2 分钟）…',
        })
      })
      .catch((error: Error) => setNotice(`启动提取失败：${error.message}`))
  }, [folder])

  const saveSettings = useCallback(
    (patch: Partial<LocalConfig>) => {
      setConfig((prev) => ({ ...prev, ...patch }))
      saveLocalConfig(patch)
        .then((body) => setConfig({ ...EMPTY_LOCAL_CONFIG, ...body.config }))
        .catch((error: Error) => setNotice(`保存设置失败：${error.message}`))
    },
    [],
  )

  const toggleItem = useCallback((key: string) => {
    setSelectedKeys((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }, [])

  const toggleAll = useCallback((keys: string[]) => {
    setSelectedKeys((prev) => {
      const allSelected = keys.every((key) => prev.has(key))
      const next = new Set(prev)
      for (const key of keys) {
        if (allSelected) next.delete(key)
        else next.add(key)
      }
      return next
    })
  }, [])

  const clearSelection = useCallback(() => setSelectedKeys(new Set()), [])

  const updateDraft = useCallback(
    (key: string, patch: Partial<Pick<LocalDraft, 'title' | 'desc' | 'priceYuan'>>) => {
      setDrafts((prev) =>
        prev.map((draft) => (draft.key === key ? { ...draft, ...patch } : draft)),
      )
    },
    [],
  )

  const setAllPrices = useCallback(
    (price: string) => {
      const raw = price.trim()
      const value = Number(raw)
      if (!raw || !Number.isFinite(value) || value < 0.01 || value > 9999.99) {
        setNotice('价格需在 0.01–9999.99 之间')
        return
      }
      const normalized = value.toFixed(2)
      setDrafts((prev) => prev.map((draft) => ({ ...draft, priceYuan: normalized })))
      setNotice(`已将 ${drafts.length} 条价格统一为 ¥${normalized}`)
    },
    [drafts.length],
  )

  const selectedItems = useMemo<LocalItemInput[]>(
    () =>
      drafts
        .filter((draft) => selectedKeys.has(draft.key))
        .map((draft) => ({
          key: draft.key,
          title: draft.title,
          desc: draft.desc,
          priceYuan: draft.priceYuan,
        })),
    [drafts, selectedKeys],
  )

  const runPreflight = useCallback(
    async (templateItemId?: string): Promise<LocalPreflightResult | null> => {
      if (selectedItems.length === 0) {
        setNotice('请先勾选要上架的资料')
        return null
      }
      setPreflightLoading(true)
      setNotice(null)
      try {
        const result = await preflightLocal(
          selectedItems,
          (templateItemId ?? config.templateItemId).trim(),
        )
        setPreflightResult(result)
        return result
      } catch (error) {
        setNotice(`预检失败：${(error as Error).message}`)
        return null
      } finally {
        setPreflightLoading(false)
      }
    },
    [config.templateItemId, selectedItems],
  )

  const clearPreflight = useCallback(() => setPreflightResult(null), [])

  const startPublish = useCallback(
    (options?: { templateItemId?: string; intervalSeconds?: number }) => {
      if (selectedItems.length === 0) {
        setNotice('请先勾选要上架的资料')
        return
      }
      const templateItemId = (options?.templateItemId ?? config.templateItemId).trim()
      if (!templateItemId) {
        setNotice('请先选择模板商品')
        return
      }
      const intervalSeconds = options?.intervalSeconds ?? config.intervalSeconds
      const order = selectedItems.map((item) => item.key)
      const initial: Record<string, LocalPublishResult> = {}
      for (const item of selectedItems) {
        initial[item.key] = {
          key: item.key,
          title: item.title,
          priceYuan: item.priceYuan,
          status: 'queued',
        }
      }
      setPublishOrder(order)
      setResults(initial)
      setPublishStatus('running')
      setPublishError(null)
      setPreflightResult(null)
      startLocalPublish(selectedItems, templateItemId, intervalSeconds).catch(
        (error: Error) => {
          setPublishStatus('idle')
          setNotice(`发布失败：${error.message}`)
        },
      )
    },
    [config.intervalSeconds, config.templateItemId, selectedItems],
  )

  const summary = useMemo<ReportSummary>(() => {
    const list = Object.values(results)
    return {
      total: publishOrder.length,
      published: list.filter((entry) => entry.status === 'published').length,
      rolledBack: list.filter((entry) => entry.status === 'rolled_back').length,
      failed: list.filter((entry) => entry.status === 'failed').length,
    }
  }, [publishOrder.length, results])

  const finished = summary.published + summary.rolledBack + summary.failed
  const publishProgress = summary.total === 0 ? 0 : Math.round((finished / summary.total) * 100)

  const exportReport = useCallback(() => {
    const report = {
      batch: 'local-library',
      exportedAt: new Date().toISOString(),
      folder,
      summary,
      items: publishOrder.map((key) => results[key]).filter(Boolean),
    }
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: 'application/json;charset=utf-8',
    })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'local_publish_report.json'
    anchor.click()
    URL.revokeObjectURL(url)
  }, [folder, publishOrder, results, summary])

  const refreshAutoStatus = useCallback(() => {
    fetchAutoStatus()
      .then(setAutoStatus)
      .catch(() => undefined)
  }, [])

  const setAutoEnabled = useCallback((next: boolean) => {
    setAutoBusy(true)
    setAutoNotice(null)
    toggleAutoDelivery(next)
      .then((status) => {
        setAutoStatus(status)
        setAutoNotice(next ? '自动发货已开启' : '自动发货已关闭')
      })
      .catch((error: Error) => setAutoNotice(`操作失败：${error.message}`))
      .finally(() => setAutoBusy(false))
  }, [])

  const checkAuto = useCallback((dryRun: boolean) => {
    setAutoBusy(true)
    setAutoNotice(null)
    checkAutoDelivery(dryRun)
      .then(({ result, status }) => {
        setAutoStatus(status)
        setAutoNotice(
          `检查 ${result.checked} 单：发送 ${result.sent}，失败 ${result.failed}，跳过 ${result.skipped}`,
        )
      })
      .catch((error: Error) => setAutoNotice(`检查失败：${error.message}`))
      .finally(() => setAutoBusy(false))
  }, [])

  const changeAutoInterval = useCallback((seconds: number) => {
    setAutoInterval(seconds)
      .then(setAutoStatus)
      .catch(() => undefined)
  }, [])

  const importLinks = useCallback(
    (file: File) => {
      setAutoBusy(true)
      setAutoNotice(null)
      setImportResult(null)
      decodeCsvFile(file)
        .then((text) => importDeliveryCsv(file.name, text))
        .then((result) => {
          setImportResult(result)
          setAutoNotice(
            '导入 ' + result.source + '：新增 ' + result.added + '，更新 ' + result.updated +
              '，跳过 ' + result.skipped + '，现共 ' + result.linkCount + ' 条链接',
          )
          refreshAutoStatus()
        })
        .catch((error: Error) => setAutoNotice('导入失败：' + error.message))
        .finally(() => setAutoBusy(false))
    },
    [refreshAutoStatus],
  )

  const clearAutoNotice = useCallback(() => setAutoNotice(null), [])

  const clearNotice = useCallback(() => setNotice(null), [])

  return {
    enabled,
    folder,
    setFolder,
    scanStatus,
    scanError,
    pdfCount,
    hasReport,
    drafts,
    scan,
    extract,
    startExtract,
    config,
    templates,
    templatesError,
    refreshTemplates,
    saveSettings,
    selectedKeys,
    selectedCount: selectedKeys.size,
    toggleItem,
    toggleAll,
    clearSelection,
    updateDraft,
    setAllPrices,
    preflightResult,
    preflightLoading,
    runPreflight,
    clearPreflight,
    publishStatus,
    publishOrder,
    results,
    summary,
    publishProgress,
    publishError,
    startPublish,
    exportReport,
    autoStatus,
    autoBusy,
    autoNotice,
    refreshAutoStatus,
    setAutoEnabled,
    checkAuto,
    changeAutoInterval,
    importLinks,
    importResult,
    clearAutoNotice,
    notice,
    clearNotice,
  }
}
