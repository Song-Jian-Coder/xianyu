export type LoginPhase =
  | 'logged_out'
  | 'qr_pending'
  | 'scanned'
  | 'confirmed'
  | 'logged_in'

export interface LoginUser {
  nickname: string
  unb: string
}

export interface CollectedItem {
  key: string
  sourceItemId: string
  title: string
  priceYuan: string
  picUrl: string
  statusLabel: string
  wantCount: number | null
  publishedAt: string | null
}

export type PublishStatus =
  | 'queued'
  | 'fetching_detail'
  | 'downloading_images'
  | 'uploading'
  | 'publishing'
  | 'verifying'
  | 'published'
  | 'rolled_back'
  | 'failed'

export interface PublishResult {
  key: string
  title: string
  status: PublishStatus
  itemId?: string
  error?: string
  note?: string
}

export interface ReportSummary {
  total: number
  published: number
  rolledBack: number
  failed: number
}

export interface LocalDraft {
  key: string
  file: string
  bookTitle: string
  author: string
  wordcount: string
  listPrice: string
  title: string
  desc: string
  priceYuan: string
  images: string[]
  imageUrls: string[]
  warnings: string[]
  ready: boolean
}

export interface LocalConfig {
  templateItemId: string
  defaultPrice: string
  intervalSeconds: number
  titleSuffix: string
  descTemplate: string
}

export interface LocalScanResult {
  ok: boolean
  folder: string
  pdfCount: number
  hasReport: boolean
  extractDir: string
  drafts: LocalDraft[]
  config: LocalConfig
}

export interface LocalExtractStatus {
  status: 'idle' | 'running' | 'done' | 'error'
  folder: string
  lines: string[]
  error: string
  progress: string
}

export interface LocalTemplate {
  itemId: string
  title: string
  priceYuan: string
  picUrl?: string
  statusLabel?: string
}

export interface LocalPreflightCheck {
  key: string
  title: string
  priceYuan: string
  status: 'ok' | 'invalid'
  problems: string[]
}

export interface LocalPreflightResult {
  ok: boolean
  templateError: string
  checks: LocalPreflightCheck[]
  count: number
}

export interface LocalPublishResult extends PublishResult {
  priceYuan?: string
}

export const PUBLISH_STATUS_LABEL: Record<PublishStatus, string> = {
  queued: '排队中',
  fetching_detail: '拉取详情',
  downloading_images: '下载图片',
  uploading: '上传图片',
  publishing: '发布中',
  verifying: '自检中',
  published: '已发布',
  rolled_back: '已回滚',
  failed: '失败',
}
