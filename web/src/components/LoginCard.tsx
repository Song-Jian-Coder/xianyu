import { useEffect, useState } from 'react'
import QRCode from 'qrcode'
import type { LoginPhase } from '../types'
import type { ApiMode } from '../hooks/useWorkbench'

interface Props {
  loginPhase: LoginPhase
  qrCells: boolean[][]
  qrContent: string | null
  mode: ApiMode
  onStartLogin: () => void
  onSimulateScanned: () => void
}

const STATUS_TEXT: Partial<Record<LoginPhase, string>> = {
  qr_pending: '请用闲鱼 App「扫一扫」扫码，并在手机上确认登录',
  scanned: '已扫码，请在手机上点击「确认登录」',
  confirmed: '已确认，正在同步登录态…',
}

export function LoginCard({
  loginPhase,
  qrCells,
  qrContent,
  mode,
  onStartLogin,
  onSimulateScanned,
}: Props) {
  const showQr = loginPhase !== 'logged_out'
  const [qrDataUrl, setQrDataUrl] = useState<string | null>(null)

  useEffect(() => {
    if (!qrContent) {
      setQrDataUrl(null)
      return
    }
    let alive = true
    QRCode.toDataURL(qrContent, { width: 220, margin: 1 })
      .then((url) => {
        if (alive) setQrDataUrl(url)
      })
      .catch(() => {
        if (alive) setQrDataUrl(null)
      })
    return () => {
      alive = false
    }
  }, [qrContent])

  return (
    <section className="card login-card">
      <div className="login-copy">
        <h2 className="card-title">① 登录闲鱼</h2>
        <p className="muted">
          后端调用 passport 生成二维码 → 前端渲染 → 轮询扫码状态 → 换取登录 Cookie 并落盘。
          {mode === 'real' ? '当前已连接真实后端。' : '当前为 MOCK 演示（未连接后端）。'}
        </p>
        <ul className="login-steps">
          <li>生成二维码（`newlogin/qrcode/generate.do`）</li>
          <li>轮询状态：等待扫码 → 已扫码 → 已确认 → 过期</li>
          <li>确认后换取登录态，拿到昵称与 <code>unb</code></li>
        </ul>
        <div className="login-actions">
          <button
            type="button"
            className="btn btn-primary"
            onClick={onStartLogin}
            disabled={loginPhase !== 'logged_out' && loginPhase !== 'confirmed'}
          >
            {loginPhase === 'logged_out' ? '生成登录二维码' : '重新生成二维码'}
          </button>
          {showQr && mode === 'mock' && (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={onSimulateScanned}
              disabled={loginPhase !== 'qr_pending'}
            >
              模拟「已扫码」
            </button>
          )}
        </div>
        {showQr && <p className="login-status">{STATUS_TEXT[loginPhase] ?? ''}</p>}
      </div>

      <div className="login-qr">
        {showQr ? (
          <div className="qr-frame">
            {qrDataUrl ? (
              <img className="qr-image" src={qrDataUrl} alt="闲鱼登录二维码" />
            ) : (
              <div
                className="qr-grid"
                style={{ gridTemplateColumns: `repeat(${qrCells.length}, 1fr)` }}
              >
                {qrCells.flatMap((row, rowIndex) =>
                  row.map((filled, colIndex) => (
                    <span
                      key={`${rowIndex}-${colIndex}`}
                      className={filled ? 'qr-cell qr-on' : 'qr-cell'}
                    />
                  )),
                )}
              </div>
            )}
            <span className="qr-hint">
              {qrDataUrl ? '打开闲鱼 App 扫码登录（约 2 分钟有效）' : '示例二维码 · 等待后端返回'}
            </span>
          </div>
        ) : (
          <div className="qr-placeholder">
            <span>二维码区域</span>
            <span className="muted">点击左侧按钮生成</span>
          </div>
        )}
      </div>
    </section>
  )
}
