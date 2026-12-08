import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { PAGE_SIZE, buildPageNumbers, clampPage, pageCount, pageSlice } from '../lib/pagination'
import { PUBLISH_STATUS_LABEL } from '../types'
import type { LocalDraft, PublishStatus } from '../types'
import type { LocalLibrary } from '../hooks/useLocalLibrary'

function statusLabel(status: string): string {
  return PUBLISH_STATUS_LABEL[status as PublishStatus] ?? status
}

function statusChipClass(status: string): string {
  if (status === 'published') return 'chip chip-ok'
  if (status === 'rolled_back') return 'chip chip-warn'
  if (status === 'failed' || status === 'error') return 'chip chip-danger'
  if (status === 'queued') return 'chip chip-muted'
  return 'chip chip-running'
}

function autoStatusLabel(status: string): string {
  return (
    { sent: '已发送', failed: '发送失败', dry_run: '仅记录', no_link: '缺链接' }[status] ??
    status
  )
}

function autoStatusChip(status: string): string {
  if (status === 'sent') return 'chip chip-ok'
  if (status === 'failed') return 'chip chip-danger'
  if (status === 'no_link') return 'chip chip-warn'
  return 'chip chip-muted'
}

function Cover({ draft }: { draft: LocalDraft }) {
  if (draft.imageUrls.length === 0) {
    return <div className="thumb local-thumb local-thumb-empty">无图</div>
  }
  return <img className="thumb local-thumb" src={draft.imageUrls[0]} alt="" loading="lazy" />
}

export function LocalPanel({ library }: { library: LocalLibrary }) {
  const lib = library
  const [keyword, setKeyword] = useState('')
  const [page, setPage] = useState(1)
  const [batchPrice, setBatchPrice] = useState(lib.config.defaultPrice)
  const [expandedKey, setExpandedKey] = useState<string | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const csvInputRef = useRef<HTMLInputElement>(null)
  const [preflightOpen, setPreflightOpen] = useState(false)
  const [form, setForm] = useState({
    templateItemId: lib.config.templateItemId,
    defaultPrice: lib.config.defaultPrice,
    intervalSeconds: String(lib.config.intervalSeconds),
    titleSuffix: lib.config.titleSuffix,
  })

  useEffect(() => {
    setForm({
      templateItemId: lib.config.templateItemId,
      defaultPrice: lib.config.defaultPrice,
      intervalSeconds: String(lib.config.intervalSeconds),
      titleSuffix: lib.config.titleSuffix,
    })
  }, [lib.config])

  const filtered = useMemo(() => {
    const needle = keyword.trim().toLowerCase()
    if (!needle) return lib.drafts
    return lib.drafts.filter(
      (draft) =>
        draft.bookTitle.toLowerCase().includes(needle) ||
        draft.title.toLowerCase().includes(needle) ||
        draft.file.toLowerCase().includes(needle),
    )
  }, [keyword, lib.drafts])

  const pageTotal = pageCount(filtered.length)
  const safePage = clampPage(page, filtered.length)
  const pageItems = pageSlice(filtered, safePage)
  const pageNumbers = buildPageNumbers(safePage, pageTotal)
  const selectableItems = pageItems.filter((draft) => draft.ready)
  const pageAllSelected =
    selectableItems.length > 0 &&
    selectableItems.every((draft) => lib.selectedKeys.has(draft.key))
  const currentTemplate = lib.templates.find((item) => item.itemId === form.templateItemId)
  const auto = lib.autoStatus

  if (!lib.enabled) {
    return (
      <section className="card">
        <div className="empty-state">
          <p>本地资料上架需要连接本地后端</p>
          <p className="muted small">
            请先双击 scripts\start_workbench.bat 启动工作台，再刷新本页。
          </p>
        </div>
      </section>
    )
  }

  const handlePreflight = async () => {
    const result = await lib.runPreflight(form.templateItemId)
    if (result) setPreflightOpen(true)
  }

  return (
    <>
      {lib.notice && (
        <div className="notice">
          <span>{lib.notice}</span>
          <button type="button" className="notice-close" onClick={lib.clearNotice}>
            ×
          </button>
        </div>
      )}

      <section className="card">
        <div className="section-head">
          <h2 className="card-title">① 选择资料库</h2>
          <span className="muted small">扫描本地 PDF 文件夹，读取「提取内容」里的书目与封面</span>
        </div>

        <div className="table-toolbar">
          <label className="field grow">
            <span className="field-label">PDF 文件夹路径</span>
            <input
              className="input"
              value={lib.folder}
              placeholder="例如：C:\Users\你\Desktop\J_艺术 - 副本"
              onChange={(event) => lib.setFolder(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') lib.scan()
              }}
            />
          </label>
          <div className="toolbar-actions">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => lib.scan()}
              disabled={lib.scanStatus === 'scanning' || lib.extract.status === 'running'}
            >
              {lib.scanStatus === 'scanning' && <span className="spinner" />}
              扫描
            </button>
          </div>
        </div>

        <div className="local-meta">
          <span className="muted small">
            扫描到 <strong>{lib.pdfCount}</strong> 个 PDF · 提取结果
            {lib.hasReport ? '已找到' : '未找到'}
          </span>
          {lib.scanStatus === 'error' && <span className="error-text">{lib.scanError}</span>}
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={lib.startExtract}
            disabled={lib.extract.status === 'running' || !lib.folder.trim()}
          >
            {lib.extract.status === 'running' ? '提取中…' : '一键提取书目与封面'}
          </button>
          {lib.extract.progress && (
            <span className="muted small">{lib.extract.progress}</span>
          )}
        </div>

        {lib.extract.lines.length > 0 && (
          <pre className="log-box">{lib.extract.lines.slice(-12).join('\n')}</pre>
        )}
        {lib.extract.status === 'error' && (
          <p className="error-text">{lib.extract.error}</p>
        )}
      </section>

      <section className="card">
        <div className="section-head">
          <h2 className="card-title">② 发布设置</h2>
          <span className="muted small">模板决定类目、属性、地址与运费</span>
        </div>

        <div className="form-row local-settings">
          <label className="field grow">
            <span className="field-label">模板商品（选你已成功发布的虚拟资料）</span>
            <select
              className="input"
              value={form.templateItemId}
              onChange={(event) => {
                setForm((prev) => ({ ...prev, templateItemId: event.target.value }))
                lib.saveSettings({ templateItemId: event.target.value })
              }}
            >
              <option value="">请选择模板商品</option>
              {lib.templates.map((item) => (
                <option key={item.itemId} value={item.itemId}>
                  {item.title} · ¥{item.priceYuan} · {item.itemId}
                </option>
              ))}
              {form.templateItemId &&
                !lib.templates.some((item) => item.itemId === form.templateItemId) && (
                  <option value={form.templateItemId}>
                    当前模板 {form.templateItemId}
                  </option>
                )}
            </select>
          </label>

          <label className="field">
            <span className="field-label">模板商品 ID（可手动粘贴）</span>
            <input
              className="input"
              value={form.templateItemId}
              placeholder="例如 1100167609679"
              onChange={(event) =>
                setForm((prev) => ({ ...prev, templateItemId: event.target.value.trim() }))
              }
              onBlur={(event) =>
                lib.saveSettings({ templateItemId: event.target.value.trim() })
              }
            />
          </label>

          <label className="field local-price-field">
            <span className="field-label">默认价格（元）</span>
            <input
              className="input"
              value={form.defaultPrice}
              inputMode="decimal"
              onChange={(event) =>
                setForm((prev) => ({ ...prev, defaultPrice: event.target.value }))
              }
              onBlur={(event) => lib.saveSettings({ defaultPrice: event.target.value.trim() })}
            />
          </label>

          <label className="field local-interval-field">
            <span className="field-label">发布间隔（秒）</span>
            <input
              className="input"
              value={form.intervalSeconds}
              inputMode="numeric"
              onChange={(event) =>
                setForm((prev) => ({ ...prev, intervalSeconds: event.target.value }))
              }
              onBlur={(event) =>
                lib.saveSettings({ intervalSeconds: Number(event.target.value) || 6 })
              }
            />
          </label>

          <label className="field">
            <span className="field-label">标题后缀</span>
            <input
              className="input"
              value={form.titleSuffix}
              placeholder="留空则只用书名"
              onChange={(event) =>
                setForm((prev) => ({ ...prev, titleSuffix: event.target.value }))
              }
              onBlur={(event) => lib.saveSettings({ titleSuffix: event.target.value.trim() })}
            />
          </label>

          <div className="toolbar-actions">
            <button type="button" className="btn btn-ghost" onClick={lib.refreshTemplates}>
              刷新商品列表
            </button>
          </div>
        </div>

        {lib.templatesError && <p className="error-text">读取商品列表失败：{lib.templatesError}</p>}
        {currentTemplate && (
          <p className="muted small">
            当前模板：{currentTemplate.title} · ¥{currentTemplate.priceYuan}
          </p>
        )}
        <p className="muted small">
          修改设置后自动保存。默认价格只影响新扫描的草稿，已扫描的条目可在下方逐条改价。
        </p>
      </section>

      <section className="card">
        <div className="section-head">
          <h2 className="card-title">自动发货</h2>
          <span className="muted small">买家付款后，按商品自动发送对应的网盘链接</span>
        </div>

        {auto ? (
          <>
            <div className="local-meta">
              <span className={`chip ${auto.enabled ? 'chip-ok' : 'chip-muted'}`}>
                {auto.enabled ? '已开启' : '未开启'}
              </span>
              {auto.running && (
                <span className="chip chip-running">
                  <span className="spinner" />
                  运行中
                </span>
              )}
              <span className="muted small">
                链接 {auto.linkCount} 个 · 已关联商品 {auto.mappedItems} 个 · 已处理订单{' '}
                {auto.processedOrders} 单
              </span>
              <span className="muted small">上次检查：{auto.lastPollAt || '—'}</span>
              <button type="button" className="btn btn-link btn-sm" onClick={lib.refreshAutoStatus}>
                刷新状态
              </button>
            </div>

            {lib.autoNotice && (
              <div className="local-auto-notice">
                <span>{lib.autoNotice}</span>
                <button type="button" className="notice-close" onClick={lib.clearAutoNotice}>
                  ×
                </button>
              </div>
            )}

            {lib.importResult && lib.importResult.problems.length > 0 && (
              <details className="local-import-problems">
                <summary>
                  有 {lib.importResult.problems.length} 行没导入（点开看原因）
                </summary>
                <ul>
                  {lib.importResult.problems.map((problem) => (
                    <li key={problem.row}>
                      第 {problem.row} 行{problem.name ? ' · ' + problem.name : ''}：
                      {problem.reason}
                    </li>
                  ))}
                </ul>
              </details>
            )}

            <div className="form-row local-auto-actions">
              <button
                type="button"
                className={`btn ${auto.enabled ? 'btn-ghost' : 'btn-primary'}`}
                disabled={lib.autoBusy}
                onClick={() => lib.setAutoEnabled(!auto.enabled)}
              >
                {lib.autoBusy && <span className="spinner" />}
                {auto.enabled ? '关闭自动发货' : '开启自动发货'}
              </button>
              <button
                type="button"
                className="btn btn-ghost"
                disabled={lib.autoBusy}
                onClick={() => lib.checkAuto(true)}
              >
                检查（不发送）
              </button>
              <button
                type="button"
                className="btn btn-ghost"
                disabled={lib.autoBusy || !auto.enabled}
                onClick={() => lib.checkAuto(false)}
              >
                立即检查并发送
              </button>
              <input
                ref={csvInputRef}
                type="file"
                accept=".csv,text/csv"
                style={{ display: 'none' }}
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  event.target.value = ''
                  if (file) lib.importLinks(file)
                }}
              />
              <button
                type="button"
                className="btn btn-ghost"
                disabled={lib.autoBusy}
                onClick={() => csvInputRef.current?.click()}
              >
                {lib.autoBusy && <span className="spinner" />}
                导入分享 CSV
              </button>
              <label className="field local-interval-field">
                <span className="field-label">检查间隔（秒）</span>
                <input
                  className="input"
                  defaultValue={auto.intervalSeconds}
                  onBlur={(event) => lib.changeAutoInterval(Number(event.target.value) || 10)}
                />
              </label>
            </div>

            <p className="muted small">
              只对 data/delivery_links.json 里已配置链接的商品发送；没配链接的订单记为「缺链接」，不会乱发。新链接用「导入分享 CSV」批量加（夸克网盘「分享结果导出」的 CSV，直接选文件即可）。建议先用小号下一单确认。
            </p>
            {auto.lastError && <p className="error-text">上次错误：{auto.lastError}</p>}

            {auto.recent.length > 0 ? (
              <div className="table-wrap local-auto-table">
                <table className="table">
                  <thead>
                    <tr>
                      <th>时间</th>
                      <th>商品</th>
                      <th>买家</th>
                      <th>状态</th>
                      <th>说明</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auto.recent.map((order) => (
                      <tr key={`${order.orderId}-${order.at}`}>
                        <td className="muted small">{order.at}</td>
                        <td>
                          <div className="cell-title" title={order.itemTitle}>
                            {order.itemTitle || '—'}
                          </div>
                          <div className="cell-sub">{order.orderId}</div>
                        </td>
                        <td>{order.buyerNick || order.buyerId || '—'}</td>
                        <td>
                          <span className={autoStatusChip(order.status)}>
                            {autoStatusLabel(order.status)}
                          </span>
                        </td>
                        <td>
                          {order.error ? (
                            <span className="error-text">{order.error}</span>
                          ) : order.note ? (
                            <span className="muted small">{order.note}</span>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty-state local-auto-empty">
                <p className="muted small">暂无处理记录。开启后，买家付款会自动出现在这里。</p>
              </div>
            )}
          </>
        ) : (
          <p className="muted">正在读取自动发货状态…</p>
        )}
      </section>

      <section className="card">
        <div className="section-head">
          <h2 className="card-title">③ 资料清单</h2>
          <span className="muted">
            共 {lib.drafts.length} 条 · 已选 <strong>{lib.selectedCount}</strong> 条 · 每页 {PAGE_SIZE} 条
          </span>
        </div>

        <div className="table-toolbar">
          <label className="field grow">
            <span className="field-label">筛选（书名 / 标题 / 文件名）</span>
            <input
              className="input"
              value={keyword}
              placeholder="例如：游戏原画"
              onChange={(event) => {
                setKeyword(event.target.value)
                setPage(1)
              }}
            />
          </label>
          <div className="toolbar-actions">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => lib.toggleAll(selectableItems.map((draft) => draft.key))}
              disabled={selectableItems.length === 0}
            >
              {pageAllSelected ? '取消本页全选' : '全选本页'}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={lib.clearSelection}
              disabled={lib.selectedCount === 0}
            >
              清空选择
            </button>
          </div>
        </div>

        <div className="local-batch-row">
          <span className="field-label">统一改价</span>
          <input
            className="input input-compact local-batch-input"
            value={batchPrice}
            inputMode="decimal"
            placeholder="3.90"
            onChange={(event) => setBatchPrice(event.target.value)}
          />
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => lib.setAllPrices(batchPrice)}
            disabled={lib.drafts.length === 0}
          >
            应用到全部 {lib.drafts.length} 条
          </button>
          <span className="muted small">只改当前清单，不影响「默认价格」</span>
        </div>

        {lib.drafts.length === 0 ? (
          <div className="empty-state">
            <p>还没有扫描结果</p>
            <p className="muted small">填写 PDF 文件夹路径后点「扫描」。</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table local-table">
              <thead>
                <tr>
                  <th className="col-check">
                    <input
                      type="checkbox"
                      checked={pageAllSelected}
                      disabled={selectableItems.length === 0}
                      onChange={() => lib.toggleAll(selectableItems.map((draft) => draft.key))}
                      aria-label="全选本页"
                    />
                  </th>
                  <th className="col-thumb">封面</th>
                  <th>书名 / 文件</th>
                  <th>标题（≤30 字）</th>
                  <th className="col-price">价格</th>
                  <th className="col-status">状态</th>
                </tr>
              </thead>
              <tbody>
                {pageItems.map((draft) => {
                  const selected = lib.selectedKeys.has(draft.key)
                  return (
                    <Fragment key={draft.key}>
                      <tr className={selected ? 'row-selected' : undefined}>
                        <td className="col-check">
                          <input
                            type="checkbox"
                            checked={selected}
                            disabled={!draft.ready}
                            onChange={() => lib.toggleItem(draft.key)}
                            aria-label={`选择 ${draft.bookTitle}`}
                          />
                        </td>
                        <td className="col-thumb">
                          <Cover draft={draft} />
                        </td>
                        <td>
                          <div className="cell-title" title={draft.bookTitle}>
                            {draft.bookTitle}
                          </div>
                          <div className="cell-sub">{draft.file}</div>
                          <button
                            type="button"
                            className="btn btn-link btn-sm"
                            onClick={() =>
                              setExpandedKey(expandedKey === draft.key ? null : draft.key)
                            }
                          >
                            {expandedKey === draft.key ? '收起描述' : '编辑描述'}
                          </button>
                        </td>
                        <td>
                          <input
                            className="input input-compact"
                            value={draft.title}
                            maxLength={30}
                            onChange={(event) =>
                              lib.updateDraft(draft.key, { title: event.target.value })
                            }
                          />
                          <div className="cell-sub">{draft.title.length}/30</div>
                        </td>
                        <td className="col-price">
                          <input
                            className="input input-compact local-price-input"
                            value={draft.priceYuan}
                            inputMode="decimal"
                            onChange={(event) =>
                              lib.updateDraft(draft.key, { priceYuan: event.target.value })
                            }
                          />
                        </td>
                        <td className="col-status">
                          {draft.ready ? (
                            <span className="chip chip-ok">可发布</span>
                          ) : (
                            <span className="chip chip-danger">缺图/异常</span>
                          )}
                          {draft.warnings.length > 0 && (
                            <div className="local-warning" title={draft.warnings.join('\n')}>
                              {draft.warnings[0]}
                              {draft.warnings.length > 1 ? ` +${draft.warnings.length - 1}` : ''}
                            </div>
                          )}
                        </td>
                      </tr>
                      {expandedKey === draft.key && (
                        <tr className="local-desc-row">
                          <td colSpan={6}>
                            <label className="field">
                              <span className="field-label">
                                商品描述（发布时会和标题一起提交，最多 2000 字）
                              </span>
                              <textarea
                                className="input local-desc"
                                rows={6}
                                maxLength={2000}
                                value={draft.desc}
                                onChange={(event) =>
                                  lib.updateDraft(draft.key, { desc: event.target.value })
                                }
                              />
                            </label>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {pageTotal > 1 && (
          <div className="pagination">
            <span className="pagination-info">
              第 {safePage} / {pageTotal} 页
            </span>
            <div className="pagination-buttons">
              {pageNumbers.map((entry, index) =>
                entry === '...' ? (
                  <span key={`gap-${index}`} className="page-gap">
                    …
                  </span>
                ) : (
                  <button
                    key={entry}
                    type="button"
                    className={`page-btn ${entry === safePage ? 'page-btn-active' : ''}`}
                    onClick={() => setPage(entry)}
                  >
                    {entry}
                  </button>
                ),
              )}
            </div>
          </div>
        )}

        <div className="publish-foot">
          <span className="muted small">
            已选 <strong>{lib.selectedCount}</strong> 条；单批最多 50 条，发布前建议先预检。
          </span>
          <div className="toolbar-actions">
            <button
              type="button"
              className="btn btn-ghost"
              onClick={handlePreflight}
              disabled={lib.selectedCount === 0 || lib.preflightLoading}
            >
              {lib.preflightLoading && <span className="spinner" />}
              预检
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setConfirmOpen(true)}
              disabled={
                lib.selectedCount === 0 ||
                lib.selectedCount > 50 ||
                lib.publishStatus === 'running' ||
                !form.templateItemId
              }
            >
              发布 {lib.selectedCount > 0 ? lib.selectedCount : ''} 条
            </button>
          </div>
        </div>
      </section>

      {lib.publishOrder.length > 0 && (
        <section className="card">
          <div className="section-head">
            <h2 className="card-title">④ 发布与报告</h2>
            <span
              className={`chip ${
                lib.publishStatus === 'done'
                  ? 'chip-ok'
                  : lib.publishStatus === 'error'
                    ? 'chip-danger'
                    : 'chip-running'
              }`}
            >
              {lib.publishStatus === 'done'
                ? '执行完成'
                : lib.publishStatus === 'error'
                  ? '任务异常'
                  : '执行中'}
            </span>
          </div>

          <div className="progress-block">
            <div className="progress-head">
              <span>
                进度 {lib.summary.published + lib.summary.rolledBack + lib.summary.failed} /{' '}
                {lib.summary.total}
              </span>
              <span className="muted">{lib.publishProgress}%</span>
            </div>
            <div className="progress">
              <div className="progress-bar" style={{ width: `${lib.publishProgress}%` }} />
            </div>
          </div>

          {lib.publishStatus === 'done' && (
            <div className="stat-grid">
              <div className="stat stat-ok">
                <div className="stat-value">{lib.summary.published}</div>
                <div className="stat-label">已发布</div>
              </div>
              <div className="stat stat-warn">
                <div className="stat-value">{lib.summary.rolledBack}</div>
                <div className="stat-label">已回滚（自动下架）</div>
              </div>
              <div className="stat stat-danger">
                <div className="stat-value">{lib.summary.failed}</div>
                <div className="stat-label">失败</div>
              </div>
              <div className="stat">
                <div className="stat-value">{lib.summary.total}</div>
                <div className="stat-label">本次提交</div>
              </div>
            </div>
          )}

          {lib.publishError && <p className="error-text">{lib.publishError}</p>}

          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>状态</th>
                  <th>标题</th>
                  <th className="col-price">价格</th>
                  <th>商品 ID</th>
                  <th>说明</th>
                </tr>
              </thead>
              <tbody>
                {lib.publishOrder.map((key) => {
                  const entry = lib.results[key]
                  if (!entry) return null
                  return (
                    <tr key={key}>
                      <td>
                        <span className={statusChipClass(entry.status)}>
                          {entry.status !== 'published' &&
                            entry.status !== 'failed' &&
                            entry.status !== 'rolled_back' && <span className="spinner" />}
                          {statusLabel(entry.status)}
                        </span>
                      </td>
                      <td>
                        <div className="cell-title" title={entry.title}>
                          {entry.title}
                        </div>
                      </td>
                      <td className="col-price">¥{entry.priceYuan ?? '—'}</td>
                      <td>
                        {entry.itemId ? (
                          <a
                            className="link"
                            href={`https://www.goofish.com/item?id=${entry.itemId}`}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {entry.itemId}
                          </a>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td>
                        {entry.error ? (
                          <span className="error-text">{entry.error}</span>
                        ) : entry.note ? (
                          <span className="muted small">{entry.note}</span>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="publish-foot">
            <span className="muted small">
              回滚条目会留在「已下架」列表，真实环境需到 App 内手动删除（平台无删除接口）。
            </span>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={lib.exportReport}
              disabled={lib.publishStatus !== 'done'}
            >
              导出报告 JSON
            </button>
          </div>
        </section>
      )}

      {preflightOpen && lib.preflightResult && (
        <div className="overlay" onClick={() => setPreflightOpen(false)}>
          <div className="dialog" onClick={(event) => event.stopPropagation()}>
            <h3 className="dialog-title">发布预检</h3>
            {lib.preflightResult.templateError ? (
              <p className="error-text">模板：{lib.preflightResult.templateError}</p>
            ) : (
              <p className="muted small">
                模板：{currentTemplate?.title ?? form.templateItemId}
              </p>
            )}
            <ul className="dialog-list">
              {lib.preflightResult.checks.map((check) => (
                <li key={check.key}>
                  <span className="dialog-item-title">{check.title}</span>
                  <span className={check.status === 'ok' ? 'chip chip-ok' : 'chip chip-danger'}>
                    {check.status === 'ok' ? '通过' : check.problems.join('；')}
                  </span>
                </li>
              ))}
            </ul>
            <div className="dialog-actions">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setPreflightOpen(false)}
              >
                关闭
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!lib.preflightResult.ok}
                onClick={() => {
                  setPreflightOpen(false)
                  setConfirmOpen(true)
                }}
              >
                继续发布
              </button>
            </div>
          </div>
        </div>
      )}

      {confirmOpen && (
        <div className="overlay" onClick={() => setConfirmOpen(false)}>
          <div className="dialog" onClick={(event) => event.stopPropagation()}>
            <h3 className="dialog-title">确认发布</h3>
            <p>
              将发布 <strong>{lib.selectedCount}</strong> 条资料到你的闲鱼店铺。
            </p>
            <p className="muted small">
              模板：{currentTemplate?.title ?? (form.templateItemId || '未选择')}
            </p>
            <p className="muted small">
              发布后自动自检；标题被平台改写或商品被下架时会自动回滚。
            </p>
            <div className="dialog-actions">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setConfirmOpen(false)}
              >
                取消
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  setConfirmOpen(false)
                  lib.startPublish({
                    templateItemId: form.templateItemId,
                    intervalSeconds:
                      Number(form.intervalSeconds) || lib.config.intervalSeconds,
                  })
                }}
              >
                确认发布
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
