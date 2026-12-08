import type { CollectedItem, LoginUser } from '../types'

export const MOCK_TOTAL_ITEMS = 2971
export const MOCK_USER: LoginUser = { nickname: 'xy693055875601', unb: '2215340037460' }
export const MOCK_QR_HINT = 'https://passport.goofish.com/newlogin/qrcode/...（mock，不会真生成）'

const TITLE_BASES = [
  '我不过被动的人生',
  '心灵交易的秘密',
  '学术期刊论文写作技巧与实战',
  '被讨厌的勇气',
  '认知觉醒',
  '人间清醒',
  '底层逻辑',
  '纳瓦尔宝典',
  '蛤蟆先生去看心理医生',
  '非暴力沟通',
  '当下的力量',
  '思考，快与慢',
  '穷查理宝典',
  '原则',
  '反脆弱',
  '心流',
  '掌控习惯',
  '社会性动物',
  '窗边的小豆豆',
  '活着',
]

const PALETTE = ['#FFD400', '#8ECAE6', '#FFB4A2', '#B5E48C', '#CDB4DB', '#FDE2E4', '#A8DADC']

function mulberry32(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let t = state
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

export function buildCoverSvg(index: number): string {
  const color = PALETTE[index % PALETTE.length]
  const label = String(index + 1).padStart(4, '0')
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">
  <rect width="96" height="96" fill="${color}"/>
  <rect x="18" y="14" width="60" height="68" rx="4" fill="#ffffff" stroke="#1f2937" stroke-width="2"/>
  <rect x="26" y="24" width="44" height="6" fill="#1f2937" opacity="0.75"/>
  <rect x="26" y="36" width="34" height="6" fill="#1f2937" opacity="0.45"/>
  <rect x="26" y="48" width="40" height="6" fill="#1f2937" opacity="0.3"/>
  <text x="48" y="76" font-family="monospace" font-size="10" fill="#111827" text-anchor="middle">${label}</text>
</svg>`
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}

export function buildMockItems(): CollectedItem[] {
  const random = mulberry32(20261115)
  const items: CollectedItem[] = []
  for (let index = 0; index < MOCK_TOTAL_ITEMS; index += 1) {
    const base = TITLE_BASES[index % TITLE_BASES.length]
    const itemId = String(1088000000000 + index * 7919)
    const longSuffix = index % 7 === 3 ? '（附赠全套笔记与思维导图合集）' : ''
    items.push({
      key: `src-${itemId}`,
      sourceItemId: itemId,
      title: `${base}（第 ${Math.floor(index / TITLE_BASES.length) + 1} 版）${longSuffix}`,
      priceYuan: '3.99',
      picUrl: buildCoverSvg(index),
      statusLabel: '在售',
      wantCount: Math.floor(random() * 120),
      publishedAt: `2026-${String(1 + (index % 11)).padStart(2, '0')}-${String(1 + (index % 27)).padStart(2, '0')}`,
    })
  }
  return items
}

export function buildQrCells(seed: number, size = 25): boolean[][] {
  const random = mulberry32(seed)
  const cells: boolean[][] = Array.from({ length: size }, () =>
    Array.from({ length: size }, () => random() > 0.5),
  )
  const stamp = (top: number, left: number) => {
    for (let r = 0; r < 7; r += 1) {
      for (let c = 0; c < 7; c += 1) {
        const edge = r === 0 || r === 6 || c === 0 || c === 6
        const core = r >= 2 && r <= 4 && c >= 2 && c <= 4
        cells[top + r][left + c] = edge || core
      }
    }
    for (let r = -1; r <= 7; r += 1) {
      for (let c = -1; c <= 7; c += 1) {
        const rr = top + r
        const cc = left + c
        if (rr < 0 || cc < 0 || rr >= size || cc >= size) continue
        if (r === -1 || r === 7 || c === -1 || c === 7) cells[rr][cc] = false
      }
    }
  }
  stamp(1, 1)
  stamp(1, size - 8)
  stamp(size - 8, 1)
  for (let i = 8; i < size - 8; i += 2) {
    cells[6][i] = i % 4 === 0
    cells[i][6] = i % 4 === 0
  }
  return cells
}

export interface MockDetail {
  description: string
  images: string[]
  category: string
  priceYuan: string
  warnings: string[]
}

export function buildMockDetail(item: CollectedItem): MockDetail {
  const warning =
    item.title.length > 30 ? ['标题超过 30 字符，发布前会被截断'] : []
  return {
    description: `名字：${item.title}\n作者：示例作者\n时间：2022\n格式：PDF / EPUB（mock）\n说明：这是一条 mock 详情，用于演示「发布前按需拉取详情」这一步。`,
    images: [buildCoverSvg(Number(item.sourceItemId.slice(-4))), buildCoverSvg(7), buildCoverSvg(13)],
    category: '电子资料 (50023914)',
    priceYuan: item.priceYuan,
    warnings: warning,
  }
}

export type MockOutcome = 'published' | 'rolled_back' | 'failed'

export function mockOutcome(index: number): MockOutcome {
  const ordinal = index + 1
  if (ordinal % 23 === 0) return 'failed'
  if (ordinal % 17 === 0) return 'rolled_back'
  return 'published'
}

export function buildMockItemId(index: number): string {
  return String(1098348379834 + index * 7)
}
