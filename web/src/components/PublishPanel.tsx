import { PUBLISH_STATUS_LABEL } from '../types'
import type { PublishStatus } from '../types'
import type { Workbench } from '../hooks/useWorkbench'

type Props = Pick<
  Workbench,
  'publishStatus' | 'publishOrder' | 'results' | 'summary' | 'publishProgress' | 'exportReport'
>

const RUNNING_STATUSES: PublishStatus[] = [
  'fetching_detail',
  'downloading_images',
  'uploading',
  'publishing',
  'verifying',
]

function statusChipClass(status: PublishStatus): string {
  if (status === 'published') return 'chip chip-ok'
  if (status === 'rolled_back') return 'chip chip-warn'
  if (status === 'failed') return 'chip chip-danger'
  if (RUNNING_STATUSES.includes(status)) return 'chip chip-running'
  return 'chip chip-muted'
}

export function PublishPanel(props: Props) {
  const { publishStatus, publishOrder, results, summary, publishProgress, exportReport } = props
  const done = publishStatus === 'done'

  return (
    <section className="card">
      <div className="section-head">
        <h2 className="card-title">④ 发布与报告</h2>
        <span className={`chip ${done ? 'chip-ok' : 'chip-running'}`}>
          {done ? '执行完成' : '执行中'}
        </span>
      </div>

      <div className="progress-block">
        <div className="progress-head">
          <span>
            进度 {summary.published + summary.rolledBack + summary.failed} / {summary.total}
          </span>
          <span className="muted">{publishProgress}%</span>
        </div>
        <div className="progress">
          <div className="progress-bar" style={{ width: `${publishProgress}%` }} />
        </div>
      </div>

      {done && (
        <div className="stat-grid">
          <div className="stat stat-ok">
            <div className="stat-value">{summary.published}</div>
            <div className="stat-label">已发布</div>
          </div>
          <div className="stat stat-warn">
            <div className="stat-value">{summary.rolledBack}</div>
            <div className="stat-label">已回滚（自动下架）</div>
          </div>
          <div className="stat stat-danger">
            <div className="stat-value">{summary.failed}</div>
            <div className="stat-label">失败</div>
          </div>
          <div className="stat">
            <div className="stat-value">{summary.total}</div>
            <div className="stat-label">本次提交</div>
          </div>
        </div>
      )}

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
            {publishOrder.map((key) => {
              const entry = results[key]
              if (!entry) return null
              return (
                <tr key={key}>
                  <td>
                    <span className={statusChipClass(entry.status)}>
                      {RUNNING_STATUSES.includes(entry.status) && <span className="spinner" />}
                      {PUBLISH_STATUS_LABEL[entry.status]}
                    </span>
                  </td>
                  <td>
                    <div className="cell-title" title={entry.title}>
                      {entry.title}
                    </div>
                  </td>
                  <td className="col-price">¥3.99</td>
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
          onClick={exportReport}
          disabled={!done || summary.total === 0}
        >
          导出报告 JSON
        </button>
      </div>
    </section>
  )
}
