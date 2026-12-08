import type { LoginPhase, LoginUser } from '../types'
import type { ApiMode } from '../hooks/useWorkbench'

interface Props {
  loginPhase: LoginPhase
  user: LoginUser | null
  mode: ApiMode
  onLogout: () => void
}

const PHASE_TEXT: Record<LoginPhase, string> = {
  logged_out: '未登录',
  qr_pending: '等待扫码',
  scanned: '已扫码，待手机确认',
  confirmed: '已确认，同步登录态',
  logged_in: '已登录',
}

export function TopBar({ loginPhase, user, mode, onLogout }: Props) {
  const loggedIn = loginPhase === 'logged_in'
  const modeChip =
    mode === 'real' ? (
      <span className="chip chip-ok">真实后端</span>
    ) : mode === 'mock' ? (
      <span className="chip chip-mock">MOCK 数据</span>
    ) : (
      <span className="chip chip-muted">连接中…</span>
    )

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <span className="brand-mark" aria-hidden="true">
          鱼
        </span>
        <div>
          <div className="brand-title">闲鱼搬运工作台</div>
          <div className="brand-sub">主页采集搬运 · 本地 PDF 资料上架</div>
        </div>
      </div>

      <div className="topbar-right">
        {modeChip}
        <span className={`chip ${loggedIn ? 'chip-ok' : 'chip-muted'}`}>
          <span className={`dot ${loggedIn ? 'dot-ok' : 'dot-muted'}`} />
          {loggedIn && user ? `已登录：${user.nickname}` : PHASE_TEXT[loginPhase]}
        </span>
        {loggedIn && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={onLogout}>
            退出
          </button>
        )}
      </div>
    </header>
  )
}
