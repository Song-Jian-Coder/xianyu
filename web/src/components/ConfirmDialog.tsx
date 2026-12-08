import type { CollectedItem } from '../types'

interface Props {
  open: boolean
  items: CollectedItem[]
  onCancel: () => void
  onConfirm: () => void
}

export function ConfirmDialog({ open, items, onCancel, onConfirm }: Props) {
  if (!open) return null
  const preview = items.slice(0, 5)
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label="确认发布">
      <div className="dialog">
        <h3 className="dialog-title">确认发布 {items.length} 条商品？</h3>
        <p className="muted">
          将逐条执行：拉取详情 → 下载图片 → 上传图片 → 发布 → 自检。
          任一条自检失败会自动下架回滚，并记入报告。
        </p>
        <ul className="dialog-list">
          {preview.map((item) => (
            <li key={item.key}>
              <span className="dialog-item-title">{item.title}</span>
              <span className="muted"> ¥{item.priceYuan}</span>
            </li>
          ))}
          {items.length > preview.length && (
            <li className="muted">…以及另外 {items.length - preview.length} 条</li>
          )}
        </ul>
        {items.length > 10 && (
          <p className="muted small">
            本批共 {items.length} 条，按每条约 15–20 秒估算，预计需要{' '}
            {Math.ceil((items.length * 15) / 60)}–{Math.ceil((items.length * 20) / 60)} 分钟，
            期间不要关闭后端服务。
          </p>
        )}
        <div className="dialog-actions">
          <button type="button" className="btn btn-ghost" onClick={onCancel}>
            取消
          </button>
          <button type="button" className="btn btn-primary" onClick={onConfirm}>
            确认发布
          </button>
        </div>
      </div>
    </div>
  )
}
