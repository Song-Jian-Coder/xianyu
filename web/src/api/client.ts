/** 工作台后端 API 客户端：所有请求走 Vite 代理的 /api。 */
import type {
  LocalConfig,
  LocalDraft,
  LocalExtractStatus,
  LocalPreflightResult,
  LocalPublishResult,
  LocalScanResult,
  LocalTemplate,
} from '../types'

export interface ApiHealth {
  ok: boolean
  loggedIn: boolean
  nickname?: string
  unb?: string
}

export interface ApiLoginStatus {
  phase: 'logged_out' | 'qr_pending' | 'scanned' | 'confirmed' | 'logged_in' | 'expired'
  nickname?: string
}

export interface ApiItem {
  key: string
  sourceItemId: string
  title: string
  priceYuan: string
  picUrl: string
  statusLabel: string
  wantCount: number | null
  publishedAt: string | null
}

export interface ApiCollectStatus {
  status: 'idle' | 'collecting' | 'done' | 'error'
  fetched: number
  total: number
  error?: string
  warning?: string
  items?: ApiItem[]
}

export interface ApiPublishResult {
  key: string
  title: string
  status: string
  itemId?: string
  error?: string
  note?: string
}

export interface ApiPublishStatus {
  status: 'idle' | 'running' | 'done' | 'error'
  order: string[]
  results: Record<string, ApiPublishResult>
  summary: { total: number; published: number; rolledBack: number; failed: number }
  error?: string
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!response.ok) {
    let message = `HTTP ${response.status}`
    try {
      const body = (await response.json()) as { error?: string }
      if (body.error) message = body.error
    } catch {
      /* ignore */
    }
    throw new Error(message)
  }
  return (await response.json()) as T
}

export const fetchHealth = () => request<ApiHealth>('/health')
export const startLogin = () => request<{ codeContent: string; phase: string }>('/login/qr', { method: 'POST' })
export const fetchLoginStatus = () => request<ApiLoginStatus>('/login/status')
export const logoutApi = () => request<{ ok: boolean }>('/logout', { method: 'POST' })
export const startCollect = (profileUrl: string) =>
  request<{ started: boolean; userId: string }>('/collect', {
    method: 'POST',
    body: JSON.stringify({ profileUrl }),
  })
export const fetchCollectStatus = () => request<ApiCollectStatus>('/collect/status')
export interface PublishItemInput {
  key: string
  sourceItemId: string
  title: string
  priceYuan: string
  statusLabel: string
}

export async function startPublish(items: PublishItemInput[], intervalSeconds: number) {
  return request<{ started: boolean; count: number }>('/publish', {
    method: 'POST',
    body: JSON.stringify({ items, intervalSeconds }),
  })
}
export const fetchPublishStatus = () => request<ApiPublishStatus>('/publish/status')

/* ---------- 本地资料上架 ---------- */

export interface ApiLocalPublishStatus {
  status: 'idle' | 'running' | 'done' | 'error'
  order: string[]
  results: Record<string, LocalPublishResult>
  summary: { total: number; published: number; rolledBack: number; failed: number }
  error?: string
}

export interface ApiLocalStatus {
  folder: string
  drafts: LocalDraft[]
  warning: string
  config: LocalConfig
  extract: LocalExtractStatus
  publish: ApiLocalPublishStatus
}

export interface LocalItemInput {
  key: string
  title: string
  desc: string
  priceYuan: string
}

export const scanLocalLibrary = (folder: string) =>
  request<LocalScanResult>('/local/scan', {
    method: 'POST',
    body: JSON.stringify({ folder }),
  })

export const fetchLocalStatus = () => request<ApiLocalStatus>('/local/status')

export const fetchLocalConfig = () => request<{ config: LocalConfig }>('/local/config')

export const saveLocalConfig = (config: Partial<LocalConfig>) =>
  request<{ config: LocalConfig }>('/local/config', {
    method: 'POST',
    body: JSON.stringify({ config }),
  })

export const fetchLocalTemplates = () =>
  request<{ items: LocalTemplate[] }>('/local/templates')

export const startLocalExtract = (folder: string) =>
  request<{ started: boolean; folder: string }>('/local/extract', {
    method: 'POST',
    body: JSON.stringify({ folder }),
  })

export const fetchLocalExtractStatus = () =>
  request<LocalExtractStatus>('/local/extract/status')

export const preflightLocal = (items: LocalItemInput[], templateItemId: string) =>
  request<LocalPreflightResult>('/local/preflight', {
    method: 'POST',
    body: JSON.stringify({ items, templateItemId }),
  })

export const startLocalPublish = (
  items: LocalItemInput[],
  templateItemId: string,
  intervalSeconds: number,
) =>
  request<{ started: boolean; count: number }>('/local/publish', {
    method: 'POST',
    body: JSON.stringify({ items, templateItemId, intervalSeconds }),
  })

export const fetchLocalPublishStatus = () =>
  request<ApiLocalPublishStatus>('/local/publish/status')

/* ---------- 自动发货 ---------- */

export interface ApiAutoOrder {
  at: string
  orderId: string
  itemId: string
  itemTitle: string
  buyerId: string
  buyerNick: string
  paySuccessTime?: string
  status: 'sent' | 'failed' | 'dry_run' | 'no_link'
  error?: string
  note?: string
  message?: string
  cid?: string
  messageId?: string
}

export interface ApiAutoStatus {
  enabled: boolean
  running: boolean
  lastPollAt: string
  lastError: string
  sent: number
  failed: number
  skipped: number
  linkCount: number
  mappedItems: number
  processedOrders: number
  intervalSeconds: number
  recent: ApiAutoOrder[]
}

export const fetchAutoStatus = () => request<ApiAutoStatus>('/auto/status')

export const toggleAutoDelivery = (enabled: boolean) =>
  request<ApiAutoStatus>('/auto/toggle', {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  })

export const checkAutoDelivery = (dryRun: boolean) =>
  request<{
    result: { checked: number; sent: number; failed: number; skipped: number; dryRun: boolean }
    status: ApiAutoStatus
  }>('/auto/check', {
    method: 'POST',
    body: JSON.stringify({ dryRun }),
  })

export const setAutoInterval = (seconds: number) =>
  request<ApiAutoStatus>('/auto/interval', {
    method: 'POST',
    body: JSON.stringify({ seconds }),
  })

export interface ApiAutoImportProblem {
  row: number
  name: string
  reason: string
}

export interface ApiAutoImportResult {
  ok: boolean
  source: string
  added: number
  updated: number
  skipped: number
  total: number
  linkCount: number
  problems: ApiAutoImportProblem[]
}

export const importDeliveryCsv = (name: string, text: string) =>
  request<ApiAutoImportResult>('/auto/import', {
    method: 'POST',
    body: JSON.stringify({ name, text }),
  })
