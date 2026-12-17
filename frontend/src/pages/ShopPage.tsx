import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, jsonBody } from '../api'
import { formatWon } from '../lib/labels'
import type { Product } from '../types'
import './shop.css'

type CartItem = { product: Product; qty: number }

export function ShopPage() {
  const [list, setList] = useState<Product[]>([])
  const [query, setQuery] = useState('')
  const [filters, setFilters] = useState('')
  const [detail, setDetail] = useState<Product | null>(null)
  const [cart, setCart] = useState<Record<string, CartItem>>({})
  const [chatOpen, setChatOpen] = useState(false)
  const [chatText, setChatText] = useState('')
  const [chatLog, setChatLog] = useState<{ text: string; cls: string }[]>([
    { text: '안녕하세요, 보드게임샵입니다. 무엇을 도와드릴까요?', cls: 'shop' },
  ])

  useEffect(() => {
    void api<Product[]>('/products').then(setList)
  }, [])

  async function ask() {
    const r = await api<{
      filters: {
        players: number | null
        max_time: number | null
        max_weight: number | null
        category: string | null
      }
      products: Product[]
    }>('/recommend', jsonBody({ text: query }))
    const f = r.filters
    const parts: string[] = []
    if (f.players) parts.push(`${f.players}인`)
    if (f.max_time) parts.push(`${f.max_time}분 이내`)
    if (f.max_weight) parts.push(`난이도 ${f.max_weight} 이하`)
    if (f.category) parts.push(f.category)
    setFilters(parts.length ? `적용된 필터: ${parts.join(' · ')}` : '전체 상품')
    setList(r.products)
  }

  function addCart(p: Product) {
    setCart((prev) => {
      const cur = prev[p.id]
      return { ...prev, [p.id]: { product: p, qty: (cur?.qty || 0) + 1 } }
    })
    setDetail(null)
  }

  async function checkout() {
    const items = Object.values(cart).map((i) => ({
      product_id: i.product.id,
      qty: i.qty,
    }))
    const r = await api<{ amount: number }>(
      '/orders',
      jsonBody({ customer_ref: 'shop-visitor', items }),
    )
    alert(`주문이 완료됐습니다. 주문 금액 ${formatWon(r.amount)}`)
    setCart({})
    setList(await api<Product[]>('/products'))
  }

  async function sendChat(e: FormEvent) {
    e.preventDefault()
    const text = chatText.trim()
    if (!text) return
    setChatText('')
    setChatLog((prev) => [...prev, { text, cls: 'me' }, { text: '확인 중입니다…', cls: 'status' }])
    const inq = await api<{ id: string }>(
      '/channels/talktalk/webhook',
      jsonBody({ user_id: 'shop-visitor', message: text }),
    )
    await api('/pipeline/run?limit=50', { method: 'POST' })
    const poll = setInterval(async () => {
      const r = await api<{ status: string; reply: string | null }>(
        `/inquiries/${inq.id}/reply`,
      )
      if (r.status === 'closed' || r.status === 'escalated') {
        clearInterval(poll)
        setChatLog((prev) => {
          const next = prev.filter((m) => m.cls !== 'status')
          return [...next, { text: r.reply || '', cls: 'shop' }]
        })
      } else if (r.status === 'awaiting_approval') {
        setChatLog((prev) =>
          prev.map((m) =>
            m.cls === 'status'
              ? { ...m, text: '담당자 확인 후 답변드리겠습니다.' }
              : m,
          ),
        )
      }
    }, 1500)
  }

  const cartItems = Object.values(cart)
  const total = cartItems.reduce((s, i) => s + i.product.price * i.qty, 0)

  return (
    <div className="shop-page">
      <header className="shop-header">
        <div>
          <h1>보드게임샵</h1>
          <p>원하는 게임을 말하면 에이전트가 골라드립니다.</p>
        </div>
        <Link to="/" className="shop-back">
          운영 콘솔
        </Link>
      </header>
      <div className="ask">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="예: 2인용으로 가볍게 할 게임 추천해줘"
          onKeyDown={(e) => e.key === 'Enter' && void ask()}
        />
        <button onClick={() => void ask()}>추천받기</button>
      </div>
      <div className="filters">{filters}</div>
      <div className="grid">
        {list.map((p) => (
          <button key={p.id} className="product-card" onClick={() => setDetail(p)}>
            <h3>{p.name}</h3>
            <div className="meta">
              {p.category} · {p.players_min}~{p.players_max}인 · 약 {p.play_time}분 · 난이도{' '}
              {p.weight}
            </div>
            <div className="price">
              {formatWon(p.price)}{' '}
              {p.stock ? `· 재고 ${p.stock}` : '· '}
              {!p.stock && <span className="out">품절</span>}
            </div>
          </button>
        ))}
        {!list.length && <p>조건에 맞는 게임이 없어요.</p>}
      </div>

      {detail && (
        <div className="detail" onClick={() => setDetail(null)}>
          <div className="box" onClick={(e) => e.stopPropagation()}>
            <h2>{detail.name}</h2>
            <div className="meta">
              {detail.category} · {detail.players_min}~{detail.players_max}인 · 약{' '}
              {detail.play_time}분 · 난이도 {detail.weight}
            </div>
            <div className="price">
              {formatWon(detail.price)}{' '}
              {detail.stock ? `· 재고 ${detail.stock}` : '· '}
              {!detail.stock && <span className="out">품절</span>}
            </div>
            <div className="detail-actions">
              <button disabled={!detail.stock} onClick={() => addCart(detail)}>
                장바구니 담기
              </button>
              <button className="ghost" onClick={() => setDetail(null)}>
                닫기
              </button>
            </div>
          </div>
        </div>
      )}

      {cartItems.length > 0 && (
        <div className="cart-bar">
          <span>
            {cartItems.map((i) => `${i.product.name} x${i.qty}`).join(', ')} · {formatWon(total)}
          </span>
          <button onClick={() => void checkout()}>주문하기</button>
        </div>
      )}

      <button className="chat-fab" onClick={() => setChatOpen((v) => !v)}>
        상담하기
      </button>
      {chatOpen && (
        <div className="chat-box">
          <header>
            <h2>보드게임샵 상담</h2>
          </header>
          <div className="chat-log">
            {chatLog.map((m, i) => (
              <div key={i} className={`msg ${m.cls}`}>
                {m.text}
              </div>
            ))}
          </div>
          <form className="chat-form" onSubmit={sendChat}>
            <input
              value={chatText}
              onChange={(e) => setChatText(e.target.value)}
              placeholder="문의 내용을 입력하세요"
              autoComplete="off"
            />
            <button>보내기</button>
          </form>
        </div>
      )}
    </div>
  )
}
