import type { ReactNode } from 'react'
import type { ConsoleView } from '../types'

const NAV: { id: ConsoleView; icon: string; label: string }[] = [
  { id: 'inbox', icon: '✓', label: '인박스' },
  { id: 'chat', icon: '✦', label: '에이전트' },
  { id: 'metrics', icon: '◔', label: '지표' },
  { id: 'products', icon: '▦', label: '상품' },
  { id: 'operator', icon: '✎', label: '운영 요청' },
  { id: 'admin', icon: '⚙', label: '설정' },
]

type Props = {
  view: ConsoleView
  summary: string
  onChangeView: (view: ConsoleView) => void
  children: ReactNode
}

export function Layout({ view, summary, onChangeView, children }: Props) {
  return (
    <div className="layout">
      <aside>
        <h1>Stamp Desk</h1>
        <nav>
          {NAV.filter((n) => n.id !== 'admin').map((item) => (
            <button
              key={item.id}
              className={view === item.id ? 'active' : undefined}
              onClick={() => onChangeView(item.id)}
            >
              <span className="ico">{item.icon}</span>
              {item.label}
            </button>
          ))}
          <button type="button" onClick={() => window.open('/shop', '_blank')}>
            <span className="ico">⌂</span>
            쇼핑몰
          </button>
          <div style={{ flex: 1 }} />
          <button
            className={view === 'admin' ? 'active' : undefined}
            onClick={() => onChangeView('admin')}
          >
            <span className="ico">⚙</span>
            설정
          </button>
        </nav>
      </aside>
      <div className="content">
        <header className="console-header">
          <div>
            <h1>
              승인 인박스<span className="stamp">승인</span>
            </h1>
            <p>밤사이 쌓인 처리안을 신호등으로 보고 도장만 찍으세요.</p>
          </div>
          <div className="summary">{summary}</div>
        </header>
        {children}
      </div>
    </div>
  )
}
