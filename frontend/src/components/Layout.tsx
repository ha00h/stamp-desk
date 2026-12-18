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

const HEADER: Record<
  ConsoleView,
  { title: string; stamp?: string; subtitle: string; showSummary?: boolean }
> = {
  inbox: {
    title: '승인 인박스',
    stamp: '승인',
    subtitle: '밤사이 쌓인 처리안을 신호등으로 보고 승인만 하세요.',
    showSummary: true,
  },
  chat: {
    title: '에이전트',
    subtitle: '자연어로 요청하면 승인 직전 처리안까지 만들어 드립니다.',
  },
  metrics: {
    title: '지표',
    subtitle: '자동 처리율·승인·넘김을 한눈에 봅니다.',
    showSummary: true,
  },
  products: {
    title: '상품',
    subtitle: '재고를 확인하고 바로 조정합니다.',
  },
  operator: {
    title: '운영 요청',
    subtitle: '자료를 던지면 승인 직전 카드까지 작성합니다.',
  },
  admin: {
    title: '설정',
    subtitle: '데모 도구·테넌트·채널·감사 로그를 확인합니다.',
  },
}

type Props = {
  view: ConsoleView
  summary: string
  onChangeView: (view: ConsoleView) => void
  children: ReactNode
}

export function Layout({ view, summary, onChangeView, children }: Props) {
  const header = HEADER[view]
  return (
    <div className="layout">
      <aside className="app-nav">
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
              {header.title}
              {header.stamp ? <span className="stamp">{header.stamp}</span> : null}
            </h1>
            <p>{header.subtitle}</p>
          </div>
          {header.showSummary ? <div className="summary">{summary}</div> : null}
        </header>
        {children}
      </div>
    </div>
  )
}
