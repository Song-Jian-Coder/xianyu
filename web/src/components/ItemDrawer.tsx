import { useEffect } from 'react'
import type { Workbench } from '../hooks/useWorkbench'
import type { MockDetail } from '../mock/mockData'

type Props = Pick<Workbench, 'previewItem' | 'previewDetail' | 'closePreview'>

function DrawerBody({ detail }: { detail: MockDetail }) {
  return (
    <div className="drawer-body">
      <div className="drawer-section">
        <div className="drawer-label">描述（发布前会按需拉取的详情）</div>
        <pre className="drawer-desc">{detail.description}</pre>
      </div>
      <div className="drawer-section">
        <div className="drawer-label">图片（{detail.images.length}，mock）</div>
        <div className="drawer-images">
          {detail.images.map((url, index) => (
            <img key={index} src={url} alt={`图片 ${index + 1}`} className="drawer-image" />
          ))}
        </div>
      </div>
      <div className="drawer-meta">
        <div>
          <span className="drawer-label">类目</span>
          <span>{detail.category}</span>
        </div>
        <div>
          <span className="drawer-label">价格</span>
          <span>¥{detail.priceYuan}</span>
        </div>
      </div>
      {detail.warnings.length > 0 && (
        <div className="drawer-warning">
          {detail.warnings.map((warning) => (
            <div key={warning}>⚠ {warning}</div>
          ))}
        </div>
      )}
    </div>
  )
}

export function ItemDrawer({ previewItem, previewDetail, closePreview }: Props) {
  useEffect(() => {
    if (!previewItem) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closePreview()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [closePreview, previewItem])

  if (!previewItem || !previewDetail) return null

  return (
    <div className="drawer-overlay" onClick={closePreview} role="presentation">
      <aside
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-label="商品预览"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="drawer-head">
          <div>
            <div className="drawer-title">{previewItem.title}</div>
            <div className="cell-sub">
              源 {previewItem.sourceItemId} · 价格 ¥{previewItem.priceYuan} · 想要 {previewItem.wantCount}
            </div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={closePreview}>
            关闭
          </button>
        </div>
        <DrawerBody detail={previewDetail} />
        <div className="drawer-foot muted small">
          真实实现里，这一步对应「发布前按需调用 mtop.taobao.idle.pc.detail 并下载图片」。
        </div>
      </aside>
    </div>
  )
}
