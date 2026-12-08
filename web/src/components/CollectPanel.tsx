import { useState } from 'react'

interface Props {
  collecting: boolean
  fetched: number
  total: number
  disabled: boolean
  canStopCollect: boolean
  collectWarning: string | null
  onStartCollect: (profileUrl: string) => void
  onStopCollect: () => void
}

export function CollectPanel({
  collecting,
  fetched,
  total,
  disabled,
  canStopCollect,
  collectWarning,
  onStartCollect,
  onStopCollect,
}: Props) {
  const [profileUrl, setProfileUrl] = useState(
    'https://www.goofish.com/personal?spm=a21ybx.item.itemHeader.1&userId=2221071104035',
  )
  const percent = total === 0 ? 0 : Math.min(100, Math.round((fetched / total) * 100))

  return (
    <section className="card">
      <div className="section-head">
        <h2 className="card-title">② 采集</h2>
        <span className="muted">列表全量采集（卡片信息），详情在发布前按需拉取</span>
      </div>

      <div className="form-row">
        <label className="field grow">
          <span className="field-label">目标用户主页</span>
          <input
            className="input"
            value={profileUrl}
            onChange={(event) => setProfileUrl(event.target.value)}
            placeholder="https://www.goofish.com/personal?userId=..."
            disabled={collecting}
          />
        </label>
        <div className="form-actions">
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onStartCollect(profileUrl)}
            disabled={disabled || collecting}
          >
            {collecting ? '采集中…' : '开始采集'}
          </button>
          {collecting && canStopCollect && (
            <button type="button" className="btn btn-ghost" onClick={onStopCollect}>
              停止
            </button>
          )}
        </div>
      </div>

      {collecting && (
        <div className="progress-block">
          <div className="progress-head">
            <span>
              正在采集列表：已获取 <strong>{fetched.toLocaleString('zh-CN')}</strong> 条
              {total > 0 && <> / 平台声明 {total.toLocaleString('zh-CN')} 条</>}
            </span>
            <span className="muted">{percent}%</span>
          </div>
          <div className="progress">
            <div className="progress-bar" style={{ width: `${percent}%` }} />
          </div>
          <div className="muted small">
            列表接口分页拉取（每页 20 条）；受平台「最大可查看页数」限制，通常会停在 700–1000 条附近。
          </div>
        </div>
      )}

      {collectWarning && !collecting && (
        <div className="warning-block">⚠ {collectWarning}</div>
      )}
    </section>
  )
}
