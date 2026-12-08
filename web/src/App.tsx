import { useMemo, useState } from 'react'
import { useWorkbench } from './hooks/useWorkbench'
import { useLocalLibrary } from './hooks/useLocalLibrary'
import { TopBar } from './components/TopBar'
import { LoginCard } from './components/LoginCard'
import { CollectPanel } from './components/CollectPanel'
import { ItemTable } from './components/ItemTable'
import { ItemDrawer } from './components/ItemDrawer'
import { ConfirmDialog } from './components/ConfirmDialog'
import { PublishPanel } from './components/PublishPanel'
import { LocalPanel } from './components/LocalPanel'

type WorkbenchTab = 'collect' | 'local'

export default function App() {
  const wb = useWorkbench()
  const local = useLocalLibrary(wb.mode === 'real')
  const [tab, setTab] = useState<WorkbenchTab>('collect')

  const selectedItems = useMemo(
    () => wb.items.filter((item) => wb.selectedKeys.has(item.key)),
    [wb.items, wb.selectedKeys],
  )

  return (
    <div className="app">
      <TopBar
        loginPhase={wb.loginPhase}
        user={wb.user}
        mode={wb.mode}
        onLogout={wb.logout}
      />

      {wb.notice && (
        <div className="notice">
          <span>{wb.notice}</span>
          <button type="button" className="notice-close" onClick={wb.clearNotice}>
            ×
          </button>
        </div>
      )}

      {wb.loginPhase !== 'logged_in' ? (
        <LoginCard
          loginPhase={wb.loginPhase}
          qrCells={wb.qrCells}
          qrContent={wb.qrContent}
          mode={wb.mode}
          onStartLogin={wb.startLogin}
          onSimulateScanned={wb.simulateScanned}
        />
      ) : (
        <main className="stack">
          <div className="mode-tabs">
            <button
              type="button"
              className={`mode-tab ${tab === 'collect' ? 'mode-tab-active' : ''}`}
              onClick={() => setTab('collect')}
            >
              主页采集搬运
            </button>
            <button
              type="button"
              className={`mode-tab ${tab === 'local' ? 'mode-tab-active' : ''}`}
              onClick={() => setTab('local')}
            >
              本地资料上架
            </button>
          </div>

          {tab === 'collect' ? (
            <>
              <CollectPanel
                collecting={wb.collectStatus === 'collecting'}
                fetched={wb.fetched}
                total={wb.total}
                disabled={wb.collectStatus === 'collecting'}
                canStopCollect={wb.canStopCollect}
                collectWarning={wb.collectWarning}
                onStartCollect={wb.startCollect}
                onStopCollect={wb.stopCollect}
              />
              <ItemTable {...wb} />
              {(wb.publishStatus !== 'idle' || wb.publishOrder.length > 0) && (
                <PublishPanel {...wb} />
              )}
            </>
          ) : (
            <LocalPanel library={local} />
          )}
        </main>
      )}

      <ItemDrawer
        previewItem={wb.previewItem}
        previewDetail={wb.previewDetail}
        closePreview={wb.closePreview}
      />
      <ConfirmDialog
        open={wb.confirmOpen}
        items={selectedItems}
        onCancel={wb.cancelPublish}
        onConfirm={wb.startPublish}
      />

      <footer className="foot muted small">
        {wb.mode === 'real'
          ? '当前连接本地后端（localhost:5190），数据与操作真实作用于闲鱼账号；发布前请确认勾选内容。'
          : 'MOCK 演示模式：未检测到本地后端，数据全部为模拟，不会请求闲鱼。'}
      </footer>
    </div>
  )
}
