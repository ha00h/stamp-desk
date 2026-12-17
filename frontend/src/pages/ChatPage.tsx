import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, jsonBody } from '../api'
import './chat.css'

type Msg = { text: string; cls: 'me' | 'shop' | 'status' }

export function ChatPage() {
  const [text, setText] = useState('')
  const [log, setLog] = useState<Msg[]>([
    { text: '안녕하세요, 보드게임샵입니다. 무엇을 도와드릴까요?', cls: 'shop' },
  ])

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    const value = text.trim()
    if (!value) return
    setText('')
    setLog((prev) => [...prev, { text: value, cls: 'me' }, { text: '확인 중입니다…', cls: 'status' }])
    const inq = await api<{ id: string }>(
      '/channels/talktalk/webhook',
      jsonBody({ user_id: 'demo-customer', message: value }),
    )
    await api('/pipeline/run?limit=50', { method: 'POST' })
    const poll = setInterval(async () => {
      const r = await api<{ status: string; reply: string | null }>(
        `/inquiries/${inq.id}/reply`,
      )
      if (r.status === 'closed' || r.status === 'escalated') {
        clearInterval(poll)
        setLog((prev) => {
          const next = prev.filter((m) => m.cls !== 'status')
          return [...next, { text: r.reply || '', cls: 'shop' }]
        })
      } else if (r.status === 'awaiting_approval') {
        setLog((prev) =>
          prev.map((m) =>
            m.cls === 'status'
              ? { ...m, text: '담당자 확인 후 답변드리겠습니다.' }
              : m,
          ),
        )
      }
    }, 1500)
  }

  return (
    <div className="customer-chat">
      <header>
        <div>
          <h1>보드게임샵 상담</h1>
          <p>문의하시면 바로 확인해드립니다.</p>
        </div>
        <Link to="/">운영 콘솔</Link>
      </header>
      <div className="log">
        {log.map((m, i) => (
          <div key={i} className={`msg ${m.cls}`}>
            {m.text}
          </div>
        ))}
      </div>
      <form onSubmit={onSubmit}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="예: 디센트 주문한 거 언제 와요?"
          autoComplete="off"
        />
        <button>보내기</button>
      </form>
    </div>
  )
}
