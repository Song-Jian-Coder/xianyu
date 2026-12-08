import type { CollectedItem } from '../types'
import { formatNumber, PAGE_SIZE } from '../lib/pagination'
import { SORT_LABEL, describeSortRule, type SortKey, type SortRule } from '../lib/sorting'
import type { Workbench } from '../hooks/useWorkbench'

type Props = Pick<
  Workbench,
  | 'items'
  | 'visibleItems'
  | 'sortRules'
  | 'toggleSort'
  | 'removeSort'
  | 'clearSort'
  | 'keyword'
  | 'setKeyword'
  | 'page'
  | 'pageTotal'
  | 'pageItems'
  | 'pageNumbers'
  | 'setPage'
  | 'selectedKeys'
  | 'selectedCount'
  | 'toggleItem'
  | 'togglePage'
  | 'clearSelection'
  | 'pageAllSelected'
  | 'openPreview'
  | 'requestPublish'
  | 'publishStatus'
  | 'loginPhase'
>

function StatusPill({ item }: { item: CollectedItem }) {
  return <span className="chip chip-ok">{item.statusLabel}</span>
}

interface SortHeaderProps {
  sortKey: SortKey
  className?: string
  rules: SortRule[]
  onSort: (key: SortKey, append: boolean) => void
}

function SortHeader({ sortKey, className, rules, onSort }: SortHeaderProps) {
  const index = rules.findIndex((rule) => rule.key === sortKey)
  const rule = index >= 0 ? rules[index] : null
  const ariaSort: 'ascending' | 'descending' | 'none' = !rule
    ? 'none'
    : rule.direction === 'asc'
      ? 'ascending'
      : 'descending'
  return (
    <th className={className} aria-sort={ariaSort}>
      <button
        type="button"
        className={`th-sort ${rule ? 'th-sort-active' : ''}`}
        onClick={(event) => onSort(sortKey, event.shiftKey)}
        title="单击切换排序；Shift + 单击追加为次级排序"
      >
        {SORT_LABEL[sortKey]}
        {rule && (
          <span className="sort-indicator">
            {rule.direction === 'asc' ? '↑' : '↓'}
            {rules.length > 1 && <em>{index + 1}</em>}
          </span>
        )}
      </button>
    </th>
  )
}

export function ItemTable(props: Props) {
  const {
    items,
    visibleItems,
    sortRules,
    toggleSort,
    removeSort,
    clearSort,
    keyword,
    setKeyword,
    page,
    pageTotal,
    pageItems,
    pageNumbers,
    setPage,
    selectedKeys,
    selectedCount,
    toggleItem,
    togglePage,
    clearSelection,
    pageAllSelected,
    openPreview,
    requestPublish,
    publishStatus,
    loginPhase,
  } = props

  const publishDisabled =
    selectedCount === 0 ||
    selectedCount > 50 ||
    publishStatus === 'running' ||
    loginPhase !== 'logged_in'

  return (
    <section className="card">
      <div className="section-head">
        <h2 className="card-title">③ 采集结果</h2>
        <span className="muted">
          共 {formatNumber(items.length)} 条 · 已选 <strong>{selectedCount}</strong> 条 · 每页 {PAGE_SIZE} 条
        </span>
      </div>

      <div className="table-toolbar">
        <label className="field grow">
          <span className="field-label">筛选（标题 / 商品 ID）</span>
          <input
            className="input"
            value={keyword}
            placeholder="例如：人生 / 10880"
            onChange={(event) => setKeyword(event.target.value)}
          />
        </label>
        <div className="toolbar-actions">
          <button type="button" className="btn btn-ghost btn-sm" onClick={togglePage} disabled={pageItems.length === 0}>
            {pageAllSelected ? '取消本页全选' : '全选本页'}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={clearSelection}
            disabled={selectedCount === 0}
          >
            清空选择
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={requestPublish}
            disabled={publishDisabled}
            title={publishDisabled ? '需登录、勾选 1–50 条（单批上限 50 条）' : undefined}
          >
            发布选中（{selectedCount}）
          </button>
        </div>
      </div>

      {selectedCount > 10 && (
        <div className="warning-block">
          本批已选 {selectedCount} 条（上限 50）：按每条约 15–20 秒估算，预计需要{' '}
          {Math.ceil((selectedCount * 15) / 60)}–{Math.ceil((selectedCount * 20) / 60)} 分钟，
          期间请保持后端运行。
        </div>
      )}

      {sortRules.length > 0 && (
        <div className="sort-bar">
          <span className="muted small">排序：</span>
          {sortRules.map((rule, index) => (
            <span key={rule.key} className="sort-chip">
              {describeSortRule(rule, index + 1)}
              <button
                type="button"
                className="sort-chip-x"
                aria-label={`移除排序 ${SORT_LABEL[rule.key]}`}
                onClick={() => removeSort(rule.key)}
              >
                ×
              </button>
            </span>
          ))}
          <button type="button" className="btn btn-link" onClick={clearSort}>
            清空排序
          </button>
          <span className="muted small">Shift + 点击列头可追加次级排序</span>
        </div>
      )}

      {items.length === 0 ? (
        <div className="empty-state">
          <p>还没有采集结果</p>
          <p className="muted">先点上方「开始采集」，列表全量拉取后在这里逐条或全选。</p>
        </div>
      ) : visibleItems.length === 0 ? (
        <div className="empty-state">
          <p>没有匹配「{keyword}」的条目</p>
          <p className="muted">换个关键词或清空筛选。</p>
        </div>
      ) : (
        <>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th className="col-check">
                    <input
                      type="checkbox"
                      checked={pageAllSelected}
                      onChange={togglePage}
                      aria-label="全选本页"
                    />
                  </th>
                  <th className="col-thumb">封面</th>
                  <th>标题 / 来源商品</th>
                  <th className="col-price">价格</th>
                  <SortHeader sortKey="wantCount" className="col-want" rules={sortRules} onSort={toggleSort} />
                  <SortHeader sortKey="publishedAt" className="col-date" rules={sortRules} onSort={toggleSort} />
                  <th className="col-status">状态</th>
                  <th className="col-action">操作</th>
                </tr>
              </thead>
              <tbody>
                {pageItems.map((item) => (
                  <tr key={item.key} className={selectedKeys.has(item.key) ? 'row-selected' : undefined}>
                    <td className="col-check">
                      <input
                        type="checkbox"
                        checked={selectedKeys.has(item.key)}
                        onChange={() => toggleItem(item.key)}
                        aria-label={`选择 ${item.title}`}
                      />
                    </td>
                    <td className="col-thumb">
                      <img className="thumb" src={item.picUrl} alt="" loading="lazy" />
                    </td>
                    <td>
                      <div className="cell-title" title={item.title}>
                        {item.title}
                      </div>
                      <div className="cell-sub">
                        源 {item.sourceItemId} · {item.statusLabel}
                      </div>
                    </td>
                    <td className="col-price">¥{item.priceYuan}</td>
                    <td className="col-want">{item.wantCount ?? '—'}</td>
                    <td className="col-date">{item.publishedAt}</td>
                    <td className="col-status">
                      <StatusPill item={item} />
                    </td>
                    <td className="col-action">
                      <button type="button" className="btn btn-link" onClick={() => openPreview(item.key)}>
                        预览
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pagination">
            <div className="pagination-info">
              第 {page} / {pageTotal} 页 · 本页 {pageItems.length} 条
            </div>
            <div className="pagination-buttons">
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setPage(page - 1)}
                disabled={page <= 1}
              >
                上一页
              </button>
              {pageNumbers.map((number, index) =>
                number === '...' ? (
                  <span key={`gap-${index}`} className="page-gap">
                    …
                  </span>
                ) : (
                  <button
                    key={number}
                    type="button"
                    className={`page-btn ${number === page ? 'page-btn-active' : ''}`}
                    onClick={() => setPage(number)}
                  >
                    {number}
                  </button>
                ),
              )}
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setPage(page + 1)}
                disabled={page >= pageTotal}
              >
                下一页
              </button>
              <input
                className="input page-jump"
                type="number"
                min={1}
                max={pageTotal}
                placeholder="页码"
                aria-label="跳转页码"
                onKeyDown={(event) => {
                  if (event.key !== 'Enter') return
                  const target = Number((event.target as HTMLInputElement).value)
                  if (Number.isFinite(target)) setPage(target)
                }}
              />
            </div>
          </div>
        </>
      )}
    </section>
  )
}
