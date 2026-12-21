import { useState, type ReactNode } from 'react'
import type { ConsoleView } from '../types'
import { NAV_ICONS, IconPlus, IconShop } from './NavIcons'

const NAV: { id: ConsoleView; label: string }[] = [
  { id: 'chat', label: '에이전트' },
  { id: 'inbox', label: '인박스' },
  { id: 'orders', label: '주문내역' },
  { id: 'products', label: '상품내역' },
  { id: 'inquiries', label: '문의' },
  { id: 'operator', label: '운영안' },
]

const CHANNELS = [
  { id: 'hanpan', label: '한판즐겨봐', connected: true },
]

const CONNECTABLE = [
  { id: 'naver', label: '네이버' },
  { id: 'coupang', label: '쿠팡' },
  { id: 'kakao', label: '카카오' },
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
  orders: {
    title: '주문 내역',
    subtitle: '결제·배송 상태를 한곳에서 정리해 봅니다.',
  },
  products: {
    title: '상품 내역',
    subtitle: '등록된 상품과 재고 현황을 확인합니다.',
  },
  inquiries: {
    title: '문의 게시판',
    subtitle: '고객 문의를 확인하고 대기·답변을 정리합니다.',
  },
  operator: {
    title: '운영안',
    subtitle: '쇼핑몰 자동 처리·승인·사람 넘김 규칙을 정리합니다.',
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
  const [showConnect, setShowConnect] = useState(false)

  return (
    <div className="layout">
      <aside className="app-nav">
        <div className="nav-brand">
          <img
            src={`${import.meta.env.BASE_URL}stamp-mark.jpg`}
            alt=""
            className="nav-logo"
            width={40}
            height={40}
          />
          <div className="nav-brand-text">
            <strong>Stamp</strong>
            <span>Desk</span>
          </div>
        </div>

        <nav className="nav-main">
          {NAV.map((item) => {
            const Icon = NAV_ICONS[item.id]
            return (
              <button
                key={item.id}
                type="button"
                className={view === item.id ? 'active' : undefined}
                onClick={() => onChangeView(item.id)}
              >
                <Icon className="ico" />
                <span className="nav-label">{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="nav-channels">
          <div className="nav-section-label">쇼핑몰</div>
          {CHANNELS.map((ch) => (
            <button
              key={ch.id}
              type="button"
              className="nav-channel connected"
              onClick={() => window.open('https://shop.hyeheaglab.com', '_blank')}
              title={`${ch.label} 열기`}
            >
              <IconShop className="ico" />
              <span className="nav-label">{ch.label}</span>
              <span className="channel-dot" aria-hidden />
            </button>
          ))}
          <button
            type="button"
            className="nav-channel add"
            onClick={() => setShowConnect((v) => !v)}
            aria-expanded={showConnect}
          >
            <IconPlus className="ico" />
            <span className="nav-label">채널 추가</span>
          </button>
          {showConnect ? (
            <div className="nav-connect-menu">
              <p>연결할 채널</p>
              {CONNECTABLE.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className="nav-connect-item"
                  onClick={() => {
                    setShowConnect(false)
                    window.alert(`${c.label} 연동은 준비 중입니다.`)
                  }}
                >
                  {c.label}
                </button>
              ))}
            </div>
          ) : null}
        </div>

        <div className="nav-footer">
          <button
            type="button"
            className={view === 'admin' ? 'active' : undefined}
            onClick={() => onChangeView('admin')}
          >
            <NAV_ICONS.admin className="ico" />
            <span className="nav-label">설정</span>
          </button>
        </div>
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
