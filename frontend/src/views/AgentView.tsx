import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react'
import { api, jsonBody, parseJsonList } from '../api'
import { formatWon } from '../lib/labels'
import type { InboxCard, OperatorChatResult, OperatorProductRow } from '../types'

type Bubble = {
  id: string
  align: 'left' | 'right'
  html: ReactNode
  pending?: boolean
}

type Props = {
  onDecide: (planId: string, decision: 'approve' | 'reject' | 'edit') => Promise<void>
  onRefresh: () => void
}

const MODEL_LABEL = 'Qwen3.5-4B'
const EXAMPLES = [
  '상품 리스트 가져와',
  '재고 현황 보여줘',
  '윙스팬 55000원 재고 10개로 등록해줘',
  '승인 대기 가져와줘',
]

function ProductTable({
  products,
  highlight,
}: {
  products: OperatorProductRow[]
  highlight?: 'low' | 'out'
}) {
  return (
    <table className="agent-product-table">
      <thead>
        <tr>
          <th>상품</th>
          <th>가격</th>
          <th>재고</th>
          <th>카테고리</th>
        </tr>
      </thead>
      <tbody>
        {products.map((p) => {
          const tone =
            highlight === 'out' && p.stock === 0
              ? 'out'
              : highlight === 'low' && p.stock > 0 && p.stock <= 5
                ? 'low'
                : p.stock === 0
                  ? 'out'
                  : ''
          return (
            <tr key={p.id} className={tone}>
              <td>{p.name}</td>
              <td>{formatWon(p.price)}</td>
              <td>{p.stock}개</td>
              <td>{p.category}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function TraceLine({ trace }: { trace?: OperatorChatResult['trace'] }) {
  if (!trace) return null
  return (
    <div className="agent-trace">
      분기 {trace.branch} · intent {trace.intent} · {trace.source}
    </div>
  )
}

export function AgentView({ onDecide, onRefresh }: Props) {
  const [log, setLog] = useState<Bubble[]>([])
  const [text, setText] = useState('')
  const [imageUrl, setImageUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const queueRef = useRef<InboxCard[]>([])
  const draftRef = useRef('')
  const idRef = useRef(0)
  const fileRef = useRef<HTMLInputElement>(null)
  const logEndRef = useRef<HTMLDivElement>(null)
  const taRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [log])

  useEffect(() => {
    focusComposer()
  }, [])

  function focusComposer() {
    requestAnimationFrame(() => {
      const el = taRef.current
      if (!el) return
      el.focus()
      const len = el.value.length
      el.setSelectionRange(len, len)
    })
  }

  function add(html: ReactNode, align: 'left' | 'right' = 'left', pending = false) {
    const id = String(++idRef.current)
    setLog((prev) => [...prev, { id, align, html, pending }])
    return id
  }

  function replace(id: string, html: ReactNode, align: 'left' | 'right' = 'left') {
    setLog((prev) =>
      prev.map((b) => (b.id === id ? { ...b, html, align, pending: false } : b)),
    )
  }

  async function fetchQueue(risk: 'yellow' | 'red', echo = true) {
    if (busy) return
    setBusy(true)
    try {
      if (echo) {
        add(
          risk === 'yellow' ? '승인 대기 건을 가져와줘' : '담당자 확인 건을 가져와줘',
          'right',
        )
      }
      const loadingId = add('가져오는 중입니다…', 'left', true)
      const cards = await api<InboxCard[]>(`/inbox?risk=${risk}`)
      queueRef.current = cards.filter(
        (c) => risk === 'red' || c.status === 'awaiting_approval',
      )
      if (!queueRef.current.length) {
        replace(loadingId, '처리할 건이 없습니다.')
        return
      }
      replace(
        loadingId,
        `${queueRef.current.length}건이 있습니다. 하나씩 보여드릴게요.`,
      )
      showNext(risk)
    } finally {
      setBusy(false)
    }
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
    if (!file || busy) return
    setBusy(true)
    try {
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
    } finally {
      setBusy(false)
    }
  }

  async function send(raw?: string) {
    const value = (raw ?? text).trim()
    if (!value || busy) return
    setText('')
    if (taRef.current) taRef.current.style.height = 'auto'
    focusComposer()
    add(value, 'right')

    if (value.includes('승인 대기')) {
      await fetchQueue('yellow', false)
      focusComposer()
      return
    }
    if (value.includes('담당자 확인')) {
      await fetchQueue('red', false)
      focusComposer()
      return
    }

    setBusy(true)
    const loadingId = add('운영 요청을 해석하는 중입니다…', 'left', true)
    const payload = draftRef.current ? `${draftRef.current}\n${value}` : value
    try {
      const r = await api<OperatorChatResult>(
        '/operator/chat',
        jsonBody({ text: payload, image_url: imageUrl }),
      )

      if (r.mode === 'read' && r.ok) {
        draftRef.current = ''
        replace(
          loadingId,
          <div>
            {r.message}
            <TraceLine trace={r.trace} />
            {r.products?.length ? (
              <ProductTable
                products={r.products}
                highlight={r.intent === 'inventory' ? 'low' : undefined}
              />
            ) : null}
          </div>,
        )
        return
      }

      if (r.mode === 'ask' || !r.ok) {
        draftRef.current = payload
        replace(
          loadingId,
          <div>
            {r.message || '요청을 이해하지 못했습니다. 이어서 말씀해 주세요.'}
            <TraceLine trace={r.trace} />
          </div>,
        )
        return
      }

      if (r.mode === 'write' && r.args && r.plan_id) {
        draftRef.current = ''
        setImageUrl('')
        const a = r.args
        const planId = r.plan_id
        replace(
          loadingId,
          <div>
            <b>승인 직전 페이지</b>
            <TraceLine trace={r.trace} />
            <br />
            도구: {r.tool || r.intent}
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
                <img
                  src={a.image_url}
                  alt=""
                  style={{ width: '100%', borderRadius: 12, marginTop: 8 }}
                />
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
        return
      }

      draftRef.current = payload
      replace(loadingId, r.message || '요청을 처리하지 못했습니다.')
    } catch (err) {
      replace(
        loadingId,
        err instanceof Error ? `요청에 실패했습니다: ${err.message}` : '요청에 실패했습니다.',
      )
    } finally {
      setBusy(false)
      focusComposer()
    }
  }

  function onTextarea(e: ChangeEvent<HTMLTextAreaElement>) {
    setText(e.target.value)
    const el = e.target
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }

  const empty = log.length === 0

  return (
    <div className="agent-shell">
      <div className="agent-log">
        <div className="agent-log-inner">
          {empty ? (
            <div className="agent-empty">
              <div className="agent-empty-title">무엇을 처리할까요?</div>
              <div className="agent-empty-sub">
                조회는 바로 보여주고, 등록·재고 변경은 승인 직전 카드까지 만듭니다.
              </div>
            </div>
          ) : (
            log.map((b) => (
              <div
                key={b.id}
                className={`chat-bubble ${b.align}${b.pending ? ' pending' : ''}`}
              >
                {b.html}
              </div>
            ))
          )}
          <div ref={logEndRef} />
        </div>
      </div>

      <div className="agent-composer-wrap">
        <div className="agent-examples">
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              className="agent-chip"
              disabled={busy}
              onClick={() => void send(ex)}
            >
              {ex}
            </button>
          ))}
        </div>

        {imageUrl ? (
          <div className="agent-attach-preview">
            <img src={imageUrl} alt="" />
            <button type="button" onClick={() => setImageUrl('')}>
              사진 제거
            </button>
          </div>
        ) : null}

        <div className="agent-composer">
          <textarea
            ref={taRef}
            rows={1}
            placeholder="에이전트에게 말하기…"
            value={text}
            onChange={onTextarea}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                void send()
              }
            }}
          />
          <div className="agent-composer-bar">
            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              hidden
              disabled={busy}
              onChange={(e) => void attach(e.target.files?.[0] || null)}
            />
            <button
              type="button"
              className="agent-icon-btn"
              disabled={busy}
              title="사진 첨부"
              onClick={() => fileRef.current?.click()}
            >
              +
            </button>
            <div className="agent-composer-right">
              <span className="agent-model" title="로컬 structured output">
                {MODEL_LABEL}
                <span className="agent-model-tag">local</span>
              </span>
              <button
                type="button"
                className="agent-send"
                disabled={busy || !text.trim()}
                title="보내기"
                onClick={() => void send()}
              >
                ↑
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
