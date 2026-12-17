import { useRef, useState, type ReactNode } from 'react'
import { api, jsonBody, parseJsonList } from '../api'
import { formatWon } from '../lib/labels'
import type { InboxCard, OperatorChatResult } from '../types'

type Bubble = {
  id: string
  align: 'left' | 'right'
  html: ReactNode
}

type Props = {
  onDecide: (planId: string, decision: 'approve' | 'reject' | 'edit') => Promise<void>
  onRefresh: () => void
}

export function AgentView({ onDecide, onRefresh }: Props) {
  const [log, setLog] = useState<Bubble[]>([])
  const [text, setText] = useState('')
  const [imageUrl, setImageUrl] = useState('')
  const queueRef = useRef<InboxCard[]>([])
  const idRef = useRef(0)

  function add(html: ReactNode, align: 'left' | 'right' = 'left') {
    const id = String(++idRef.current)
    setLog((prev) => [...prev, { id, align, html }])
    return id
  }

  async function fetchQueue(risk: 'yellow' | 'red', echo = true) {
    if (echo) {
      add(
        risk === 'yellow' ? '승인 대기 건을 가져와줘' : '담당자 확인 건을 가져와줘',
        'right',
      )
    }
    const cards = await api<InboxCard[]>(`/inbox?risk=${risk}`)
    queueRef.current = cards.filter(
      (c) => risk === 'red' || c.status === 'awaiting_approval',
    )
    if (!queueRef.current.length) {
      add('처리할 건이 없습니다.')
      return
    }
    add(`${queueRef.current.length}건이 있습니다. 하나씩 보여드릴게요.`)
    showNext(risk)
  }

  function showNext(risk: 'yellow' | 'red') {
    const c = queueRef.current.shift()
    if (!c) {
      add('모두 처리했습니다.')
      onRefresh()
      return
    }
    const reasons = parseJsonList<string>(c.risk_reasons)
    const actions = parseJsonList<{ tool: string }>(c.actions)
    const guide =
      risk === 'yellow'
        ? '돈·재고가 움직이는 처리라 승인이 필요합니다. 처리안을 확인하고 도장을 찍어주세요.'
        : '정책 밖이거나 위험한 건이라 직접 확인이 필요합니다. 아래 가이드를 보고 처리 방향을 정해주세요.'

    add(
      <div>
        <b>{c.body}</b>
        <br />
        <br />
        {c.reply_draft || ''}
        <br />
        <br />
        <span style={{ color: '#6f6a63', fontSize: 13 }}>
          {reasons.map((r) => (
            <div key={r}>{r}</div>
          ))}
          실행 계획: {actions.map((a) => a.tool).join(', ') || '없음'}
          <br />
          {guide}
        </span>
        <div className="actions">
          {risk === 'yellow' ? (
            <>
              <button
                className="approve"
                onClick={async () => {
                  await onDecide(c.plan_id, 'approve')
                  add('승인했습니다. 실행했어요.')
                  showNext(risk)
                }}
              >
                도장 찍기
              </button>
              <button
                onClick={async () => {
                  await onDecide(c.plan_id, 'edit')
                  add('수정 요청으로 기록했습니다.')
                  showNext(risk)
                }}
              >
                수정
              </button>
              <button
                className="reject"
                onClick={async () => {
                  await onDecide(c.plan_id, 'reject')
                  add('반려했습니다. 담당자 확인으로 넘겼어요.')
                  showNext(risk)
                }}
              >
                반려
              </button>
            </>
          ) : (
            <button className="primary" style={{ flex: 1 }} onClick={() => showNext(risk)}>
              확인했어요, 다음
            </button>
          )}
        </div>
      </div>,
    )
  }

  async function attach(file: File | null) {
    if (!file) return
    const data = await new Promise<string>((resolve) => {
      const fr = new FileReader()
      fr.onload = () => resolve(String(fr.result))
      fr.readAsDataURL(file)
    })
    const res = await fetch('https://shop.hyeheaglab.com/adapter/images', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ data, ext: file.name.split('.').pop() }),
    })
    const j = (await res.json()) as { url: string }
    setImageUrl(j.url)
    add(
      <div>
        사진을 붙였습니다.
        <br />
        <img src={j.url} alt="" style={{ width: 220, borderRadius: 12, marginTop: 6 }} />
      </div>,
      'right',
    )
  }

  async function send() {
    const value = text.trim()
    if (!value) return
    setText('')
    add(value, 'right')
    if (value.includes('승인 대기')) {
      await fetchQueue('yellow', false)
      return
    }
    if (value.includes('담당자 확인')) {
      await fetchQueue('red', false)
      return
    }
    add('처리안을 만드는 중입니다…')
    const r = await api<OperatorChatResult>(
      '/operator/chat',
      jsonBody({ text: value, image_url: imageUrl }),
    )
    if (!r.ok || !r.args || !r.plan_id) {
      add(r.message || '요청을 이해하지 못했습니다.')
      return
    }
    const a = r.args
    const planId = r.plan_id
    add(
      <div>
        <b>승인 직전 페이지</b>
        <br />
        도구: {r.tool}
        <br />
        상품: {a.name}
        {a.price ? (
          <>
            <br />
            가격: <b>{formatWon(a.price)}</b>
          </>
        ) : null}
        {a.stock !== undefined && r.tool === 'register_product' ? (
          <>
            <br />
            재고: <b>{a.stock}개</b>
          </>
        ) : null}
        {a.delta !== undefined && r.tool === 'adjust_stock' ? (
          <>
            <br />
            재고 변경:{' '}
            <b>
              {a.delta > 0 ? '+' : ''}
              {a.delta}
            </b>
          </>
        ) : null}
        {a.description ? (
          <>
            <br />
            설명: {a.description}
          </>
        ) : null}
        {a.image_url ? (
          <>
            <br />
            <img src={a.image_url} alt="" style={{ width: '100%', borderRadius: 12, marginTop: 8 }} />
          </>
        ) : null}
        <br />
        <span style={{ color: '#6f6a63', fontSize: 13 }}>
          승인하면 한판 즐겨봐에 바로 반영됩니다.
        </span>
        <div className="actions">
          <button
            className="approve"
            onClick={async () => {
              await onDecide(planId, 'approve')
              add('승인했습니다. 쇼핑몰에 반영했어요.')
              onRefresh()
            }}
          >
            도장 찍기
          </button>
          <button
            className="reject"
            onClick={async () => {
              await onDecide(planId, 'reject')
              add('반려했습니다. 반영하지 않았어요.')
            }}
          >
            반려
          </button>
        </div>
      </div>,
    )
  }

  return (
    <div className="chat-shell">
      <div className="chat-log">
        {log.map((b) => (
          <div key={b.id} className={`chat-bubble ${b.align}`}>
            {b.html}
          </div>
        ))}
      </div>
      <div className="chat-input-row">
        <button className="primary" onClick={() => fetchQueue('yellow')}>
          승인 대기 가져오기
        </button>
        <button onClick={() => fetchQueue('red')}>담당자 확인 가져오기</button>
        <label className="field-pill" style={{ cursor: 'pointer' }}>
          사진
          <input
            type="file"
            accept="image/*"
            style={{ display: 'none' }}
            onChange={(e) => attach(e.target.files?.[0] || null)}
          />
        </label>
        <input
          className="field-pill"
          style={{ flex: 1, minWidth: 180 }}
          placeholder="에이전트에게 말하기"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') void send()
          }}
        />
        <button onClick={() => void send()}>보내기</button>
      </div>
    </div>
  )
}
