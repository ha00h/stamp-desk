import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type CompositionEvent,
  type KeyboardEvent,
  type MutableRefObject,
  type ReactNode,
} from 'react'
import { api, apiSse, operatorRequest, parseJsonList } from '../api'
import { ChatMarkdown } from '../components/ChatMarkdown'
import { formatWon } from '../lib/labels'
import type {
  ChatHistoryTurn,
  InboxCard,
  OperatorChatResult,
  OperatorDiff,
  OperatorPending,
  OperatorProductRow,
} from '../types'

type RegisterDraft = {
  name: string
  price: string
  stock: string
  category: string
}

function draftFromRegisterAsk(r: OperatorChatResult): RegisterDraft {
  const slots = (r.pending?.slots || {}) as Record<string, unknown>
  const args = (r.args || {}) as Record<string, unknown>
  const missing = new Set(r.missing_slots || [])
  const pick = (key: string) => {
    if (missing.has(key)) return ''
    const v = args[key] ?? slots[key]
    if (v === undefined || v === null || v === '') return ''
    return String(v)
  }
  return {
    name: pick('name') || (missing.has('name') ? '' : pick('product_name')),
    price: pick('price'),
    stock: pick('stock'),
    category: pick('category') || '가족',
  }
}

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

const MODEL_LABEL = 'Qwen3.5-9B'
const HISTORY_MAX = 12
const EXAMPLES = [
  '상품 등록하는 방법 알려줘',
  '상품 리스트 가져와',
  '재고가 10개 미만인 상품의 이름만 알려줘',
  '윙스팬 55000원 재고 10개로 등록해줘',
]

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms))
}

const COL_LABELS: Record<string, string> = {
  name: '상품',
  price: '가격',
  stock: '재고',
  category: '카테고리',
}

function ProductTable({
  products,
  columns,
  highlight,
}: {
  products: OperatorProductRow[]
  columns?: string[]
  highlight?: 'low' | 'out'
}) {
  const cols =
    columns?.filter((c) => c !== 'id' && c !== 'visible') ??
    (['name', 'price', 'stock', 'category'] as const).filter((c) =>
      products.some((p) => (p as Record<string, unknown>)[c] !== undefined),
    )
  const viewCols = cols.length ? cols : ['name', 'price', 'stock', 'category']

  return (
    <table className="agent-product-table">
      <thead>
        <tr>
          {viewCols.map((c) => (
            <th key={c}>{COL_LABELS[c] || c}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {products.map((p) => {
          const stock = p.stock ?? 0
          const tone =
            highlight === 'out' && stock === 0
              ? 'out'
              : highlight === 'low' && stock > 0 && stock <= 5
                ? 'low'
                : viewCols.includes('stock') && stock === 0
                  ? 'out'
                  : ''
          return (
            <tr key={p.id} className={tone}>
              {viewCols.map((c) => {
                if (c === 'price')
                  return <td key={c}>{p.price != null ? formatWon(p.price) : '—'}</td>
                if (c === 'stock')
                  return <td key={c}>{p.stock != null ? `${p.stock}개` : '—'}</td>
                if (c === 'name') return <td key={c}>{p.name || '—'}</td>
                if (c === 'category') return <td key={c}>{p.category || '—'}</td>
                return <td key={c}>{String((p as Record<string, unknown>)[c] ?? '—')}</td>
              })}
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function formatChangeValue(field: string, value: string | number | null) {
  if (value === null || value === undefined) return '—'
  if (field === 'price' && typeof value === 'number') return formatWon(value)
  if (field === 'stock' && typeof value === 'number') return `${value}개`
  if (field === 'delta' && typeof value === 'number')
    return `${value > 0 ? '+' : ''}${value}`
  return String(value)
}

function ChangeDiff({ diff }: { diff: OperatorDiff }) {
  return (
    <div className="agent-diff">
      <div className="agent-diff-head">
        <b>{diff.action}</b>
        <span>{diff.product}</span>
      </div>
      {diff.warning ? <div className="agent-diff-warn">{diff.warning}</div> : null}
      {diff.changes.length ? (
        <table className="agent-product-table">
          <thead>
            <tr>
              <th>항목</th>
              <th>현재</th>
              <th>변경</th>
            </tr>
          </thead>
          <tbody>
            {diff.changes.map((c) => (
              <tr key={c.field}>
                <td>{c.label}</td>
                <td>{formatChangeValue(c.field, c.before)}</td>
                <td>
                  <b>{formatChangeValue(c.field, c.after)}</b>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="agent-diff-warn">표시할 변경 항목이 없습니다.</div>
      )}
    </div>
  )
}

function AgentApprovalCard({
  planId,
  diff,
  imageUrl,
  think,
  trace,
  decideRef,
  onSettled,
}: {
  planId: string
  diff?: OperatorDiff | null
  imageUrl?: string
  think?: string[]
  trace?: OperatorChatResult['trace']
  decideRef: MutableRefObject<
    (planId: string, decision: 'approve' | 'reject' | 'edit') => Promise<void>
  >
  onSettled: (decision: 'approve' | 'reject') => void
}) {
  const [state, setState] = useState<'pending' | 'approved' | 'rejected'>('pending')
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')

  async function act(decision: 'approve' | 'reject') {
    if (working || state !== 'pending') return
    setWorking(true)
    setError('')
    try {
      await decideRef.current(planId, decision)
      setState(decision === 'approve' ? 'approved' : 'rejected')
      onSettled(decision)
    } catch (err) {
      setError(err instanceof Error ? err.message : '처리에 실패했습니다.')
    } finally {
      setWorking(false)
    }
  }

  return (
    <div
      className={`agent-approval-card${
        state === 'approved' ? ' stamped' : state === 'rejected' ? ' rejected' : ''
      }`}
    >
      <div
        className={`stamp-mark ${
          state === 'pending' ? 'pending' : state === 'approved' ? 'approved' : 'rejected'
        }`}
      >
        {state === 'pending' ? '미승인' : state === 'approved' ? '승인' : '반려'}
      </div>
      <b>승인 직전 — 요청 항목 변경</b>
      <ThinkBlock think={think} trace={trace} />
      {diff ? <ChangeDiff diff={diff} /> : null}
      {imageUrl ? (
        <>
          <br />
          <img
            src={imageUrl}
            alt=""
            style={{ width: '100%', borderRadius: 12, marginTop: 8 }}
          />
        </>
      ) : null}
      <br />
      {state === 'pending' ? (
        <>
          <span style={{ color: '#6f6a63', fontSize: 13 }}>
            위 변경만 승인하면 한판 즐겨봐에 반영됩니다.
          </span>
          {error ? (
            <div className="agent-diff-warn" style={{ marginTop: 8 }}>
              {error}
            </div>
          ) : null}
          <div className="actions">
            <button
              type="button"
              className="approve"
              disabled={working}
              onClick={(e) => {
                e.preventDefault()
                e.stopPropagation()
                void act('approve')
              }}
            >
              {working ? '처리 중…' : '승인'}
            </button>
            <button
              type="button"
              className="reject"
              disabled={working}
              onClick={(e) => {
                e.preventDefault()
                e.stopPropagation()
                void act('reject')
              }}
            >
              반려
            </button>
          </div>
        </>
      ) : (
        <span style={{ color: '#6f6a63', fontSize: 13 }}>
          {state === 'approved'
            ? '승인된 카드입니다. 변경이 반영되었습니다.'
            : '반려된 카드입니다. 변경이 반영되지 않았습니다.'}
        </span>
      )}
    </div>
  )
}

function ThinkBlock({
  think,
  trace,
}: {
  think?: string[]
  trace?: OperatorChatResult['trace']
}) {
  if (!think?.length && !trace) return null
  return (
    <details className="agent-think" open>
      <summary>
        think
        {trace ? (
          <span className="agent-think-summary">
            {trace.branch} · {trace.intent} · {trace.source}
            {trace.decision ? ` → ${trace.decision}` : ''}
          </span>
        ) : null}
      </summary>
      <ol>
        {(think || []).map((step, i) => (
          <li key={i}>{step}</li>
        ))}
      </ol>
    </details>
  )
}

export function AgentView({ onDecide, onRefresh }: Props) {
  const [log, setLog] = useState<Bubble[]>([])
  const [text, setText] = useState('')
  const [imageUrl, setImageUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [registerDraft, setRegisterDraft] = useState<RegisterDraft | null>(null)
  const queueRef = useRef<InboxCard[]>([])
  const idRef = useRef(0)
  const fileRef = useRef<HTMLInputElement>(null)
  const logEndRef = useRef<HTMLDivElement>(null)
  const taRef = useRef<HTMLTextAreaElement>(null)
  const composingRef = useRef(false)
  const clearAfterComposeRef = useRef(false)
  const pendingRef = useRef<OperatorPending | null>(null)
  const historyRef = useRef<ChatHistoryTurn[]>([])
  const onDecideRef = useRef(onDecide)
  onDecideRef.current = onDecide
  const onRefreshRef = useRef(onRefresh)
  onRefreshRef.current = onRefresh
  const addMsgRef = useRef<(msg: string) => void>(() => {})

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [log])

  function pushHistory(role: 'user' | 'assistant', content: string) {
    const text = content.trim()
    if (!text) return
    historyRef.current = [...historyRef.current, { role, content: text }].slice(-HISTORY_MAX)
  }

  async function typewriterInto(
    id: string,
    full: string,
    after?: ReactNode,
    msPerChar = 36,
  ) {
    let shown = ''
    // Reveal in small groups so Korean reads smoothly but not all at once
    const step = 1
    for (let i = 0; i < full.length; i += step) {
      shown = full.slice(0, i + step)
      replace(
        id,
        <div>
          <ChatMarkdown text={shown} />
          <span className="stream-cursor">▍</span>
          {after}
        </div>,
      )
      await sleep(msPerChar)
    }
    replace(
      id,
      <div>
        <ChatMarkdown text={full} />
        {after}
      </div>,
    )
  }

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
  addMsgRef.current = (msg: string) => {
    add(msg)
  }

  function replace(id: string, html: ReactNode, align: 'left' | 'right' = 'left') {
    setLog((prev) =>
      prev.map((b) => (b.id === id ? { ...b, html, align, pending: false } : b)),
    )
  }

  function renderApprovalCard(opts: {
    planId: string
    diff?: OperatorDiff | null
    imageUrl?: string
    think?: string[]
    trace?: OperatorChatResult['trace']
  }) {
    return (
      <AgentApprovalCard
        planId={opts.planId}
        diff={opts.diff}
        imageUrl={opts.imageUrl}
        think={opts.think}
        trace={opts.trace}
        decideRef={onDecideRef}
        onSettled={(decision) => {
          if (decision === 'approve') {
            addMsgRef.current('승인했습니다. 쇼핑몰에 반영했어요.')
            void onRefreshRef.current()
          } else {
            addMsgRef.current('반려했습니다. 반영하지 않았어요.')
          }
        }}
      />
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
        ? '돈·재고가 움직이는 처리라 승인이 필요합니다. 처리안을 확인하고 승인해 주세요.'
        : '정책 밖이거나 위험한 건이라 직접 확인이 필요합니다. 아래 가이드를 보고 처리 방향을 정해주세요.'

    let cardId = ''
    const renderInboxCard = (state: 'pending' | 'approved' | 'rejected') => (
      <div
        className={`agent-approval-card${
          state === 'approved' ? ' stamped' : state === 'rejected' ? ' rejected' : ''
        }`}
      >
        <div
          className={`stamp-mark ${
            state === 'pending' ? 'pending' : state === 'approved' ? 'approved' : 'rejected'
          }`}
        >
          {state === 'pending' ? '미승인' : state === 'approved' ? '승인' : '반려'}
        </div>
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
        {state === 'pending' && risk === 'yellow' ? (
          <div className="actions">
            <button
              className="approve"
              onClick={async () => {
                await onDecide(c.plan_id, 'approve')
                replace(cardId, renderInboxCard('approved'))
                add('승인했습니다. 실행했어요.')
                showNext(risk)
              }}
            >
              승인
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
                replace(cardId, renderInboxCard('rejected'))
                add('반려했습니다. 담당자 확인으로 넘겼어요.')
                showNext(risk)
              }}
            >
              반려
            </button>
          </div>
        ) : state === 'pending' ? (
          <div className="actions">
            <button className="primary" style={{ flex: 1 }} onClick={() => showNext(risk)}>
              확인했어요, 다음
            </button>
          </div>
        ) : (
          <div style={{ marginTop: 10, color: '#6f6a63', fontSize: 13 }}>
            {state === 'approved' ? '승인된 카드입니다.' : '반려된 카드입니다.'}
          </div>
        )}
      </div>
    )

    cardId = add(renderInboxCard('pending'))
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
      const ctrl = new AbortController()
      const timer = window.setTimeout(() => ctrl.abort(), 30_000)
      try {
        const res = await fetch('https://shop.hyeheaglab.com/adapter/images', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ data, ext: file.name.split('.').pop() }),
          signal: ctrl.signal,
        })
        if (!res.ok) throw new Error('사진 업로드에 실패했습니다.')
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
        window.clearTimeout(timer)
      }
    } catch (err) {
      add(
        err instanceof Error ? err.message : '사진 업로드에 실패했습니다.',
        'left',
      )
    } finally {
      setBusy(false)
    }
  }

  function clearComposer() {
    setText('')
    const el = taRef.current
    if (el) {
      el.value = ''
      el.style.height = 'auto'
    }
  }

  function cancelRegisterDraft() {
    setRegisterDraft(null)
    if (pendingRef.current?.intent === 'register_product') {
      pendingRef.current = null
    }
  }

  function showRegisterApproval(opts: {
    planId: string
    name: string
    price: number
    stock: number
    category: string
    imageUrl?: string
    think?: string[]
    trace?: OperatorChatResult['trace']
    replaceId?: string
  }) {
    const { planId, name, price, stock, category, imageUrl: img, think, trace } = opts
    const diff: OperatorDiff = {
      product: name,
      action: '신규 등록',
      changes: [
        { field: 'name', label: '상품명', before: null, after: name },
        { field: 'price', label: '가격', before: null, after: price },
        { field: 'stock', label: '재고', before: null, after: stock },
        { field: 'category', label: '카테고리', before: null, after: category },
      ],
    }
    pushHistory('assistant', `승인 대기: register_product ${name}`)
    const card = renderApprovalCard({
      planId,
      diff,
      imageUrl: img,
      think,
      trace,
    })
    if (opts.replaceId) replace(opts.replaceId, card)
    else add(card)
  }

  async function submitRegisterDraft() {
    if (!registerDraft || busy) return
    const name = registerDraft.name.trim()
    const price = Number(registerDraft.price)
    const stock = Number(registerDraft.stock)
    const category = registerDraft.category.trim() || '가족'
    if (!name || !Number.isFinite(price) || price < 0 || !Number.isFinite(stock) || stock < 0) {
      add('상품명·가격·재고를 모두 입력해 주세요.')
      return
    }
    setBusy(true)
    try {
      const res = await operatorRequest({
        name,
        price: Math.round(price),
        stock: Math.round(stock),
        category,
      })
      pendingRef.current = null
      setRegisterDraft(null)
      setImageUrl('')
      showRegisterApproval({
        planId: res.plan.id,
        name,
        price: Math.round(price),
        stock: Math.round(stock),
        category,
        imageUrl: imageUrl || undefined,
      })
      onRefresh()
    } catch (err) {
      add(err instanceof Error ? err.message : '등록 초안 생성에 실패했습니다.')
    } finally {
      setBusy(false)
      focusComposer()
    }
  }

  async function applyActResult(loadingId: string, r: OperatorChatResult) {
    if (r.mode === 'help') {
      pendingRef.current = r.pending ?? pendingRef.current
      const msg = r.message || ''
      pushHistory('assistant', msg)
      await typewriterInto(
        loadingId,
        msg,
        <ThinkBlock think={r.think} trace={r.trace} />,
        34,
      )
      return
    }

    if (r.mode === 'read' && r.ok) {
      pendingRef.current = null
      const msg = r.message || ''
      const table =
        r.products?.length ? (
          <ProductTable
            products={r.products}
            columns={r.columns}
            highlight={r.intent === 'inventory' ? 'low' : undefined}
          />
        ) : null
      pushHistory(
        'assistant',
        msg + (r.products?.length ? ` (상품 ${r.products.length}건)` : ''),
      )
      await typewriterInto(
        loadingId,
        msg,
        <>
          <ThinkBlock think={r.think} trace={r.trace} />
          {table}
        </>,
        32,
      )
      return
    }

    if (r.mode === 'ask' || !r.ok) {
      pendingRef.current = r.pending ?? null
      if (r.intent === 'register_product') {
        setRegisterDraft(draftFromRegisterAsk(r))
      }
      const msg = r.message || '요청을 이해하지 못했습니다. 다시 말씀해 주세요.'
      pushHistory('assistant', msg)
      await typewriterInto(
        loadingId,
        msg,
        <ThinkBlock think={r.think} trace={r.trace} />,
        34,
      )
      return
    }

    if (r.mode === 'write' && r.args && r.plan_id) {
      pendingRef.current = null
      setRegisterDraft(null)
      setImageUrl('')
      const a = r.args
      const preface = r.message || 'C/U/D 변경안입니다. 승인해야 샵 DB에 반영됩니다.'
      pushHistory(
        'assistant',
        `승인 대기: ${r.intent || 'write'} ${a.name || ''}`.trim(),
      )
      await typewriterInto(loadingId, preface, null, 30)
      replace(
        loadingId,
        renderApprovalCard({
          planId: r.plan_id,
          diff: r.diff,
          imageUrl: a.image_url,
          think: r.think,
          trace: r.trace,
        }),
      )
      return
    }

    if (r.message) {
      pushHistory('assistant', r.message)
      replace(loadingId, <ChatMarkdown text={r.message} />)
    } else {
      replace(loadingId, '요청을 처리하지 못했습니다.')
    }
  }

  async function send(raw?: string) {
    const value = (raw ?? text).trim()
    if (!value || busy) return
    clearAfterComposeRef.current = composingRef.current
    clearComposer()
    focusComposer()
    add(value, 'right')
    pushHistory('user', value)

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
    let streamed = ''
    let displayed = ''
    const tokenQueue: string[] = []
    let paceDone: Promise<void> = Promise.resolve()
    const box: { result: OperatorChatResult | null; mode: string } = {
      result: null,
      mode: '',
    }

    const paceTokens = () => {
      paceDone = paceDone.then(async () => {
        while (tokenQueue.length) {
          const chunk = tokenQueue.shift() || ''
          for (const ch of chunk) {
            displayed += ch
            replace(
              loadingId,
              <div>
                <ChatMarkdown text={displayed} />
                <span className="stream-cursor">▍</span>
              </div>,
            )
            await sleep(32)
          }
        }
      })
      return paceDone
    }

    try {
      await apiSse(
        '/operator/chat/stream',
        {
          text: value,
          image_url: imageUrl,
          pending: pendingRef.current,
          history: historyRef.current.slice(0, -1),
        },
        {
          onEvent: (event, data) => {
            const d = data as Record<string, unknown>
            if (event === 'meta') {
              box.mode = String(d.mode || '')
              if (box.mode === 'help') {
                replace(
                  loadingId,
                  <div>
                    <span className="stream-cursor">▍</span>
                  </div>,
                )
              }
            } else if (event === 'token') {
              const piece = String(d.text || '')
              streamed += piece
              tokenQueue.push(piece)
              void paceTokens()
            } else if (event === 'result' || event === 'done') {
              if (d.result && typeof d.result === 'object') {
                box.result = d.result as OperatorChatResult
              }
            }
          },
        },
        { timeoutMs: 90_000 },
      )

      await paceDone

      const finalResult = box.result
      if ((finalResult && finalResult.mode === 'help') || box.mode === 'help') {
        const r = finalResult
        if (r) {
          pendingRef.current = r.pending ?? pendingRef.current
          const msg = r.message || streamed
          pushHistory('assistant', msg)
          // If network dumped everything before pace finished, typewriter the rest
          if (displayed.length < msg.length) {
            await typewriterInto(
              loadingId,
              msg,
              <ThinkBlock think={r.think} trace={r.trace} />,
              32,
            )
          } else {
            replace(
              loadingId,
              <div>
                <ChatMarkdown text={msg} />
                <ThinkBlock think={r.think} trace={r.trace} />
              </div>,
            )
          }
          return
        }
        pushHistory('assistant', streamed)
        if (streamed) {
          await typewriterInto(loadingId, streamed, undefined, 32)
        } else {
          replace(loadingId, '안내를 가져오지 못했습니다.')
        }
        return
      }

      if (finalResult) {
        await applyActResult(loadingId, finalResult)
        return
      }

      if (streamed) {
        await typewriterInto(loadingId, streamed, undefined, 32)
      } else {
        replace(loadingId, '요청을 처리하지 못했습니다.')
      }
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
    if (clearAfterComposeRef.current && !composingRef.current) {
      clearComposer()
      clearAfterComposeRef.current = false
      return
    }
    setText(e.target.value)
    const el = e.target
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }

  function onComposeStart() {
    composingRef.current = true
  }

  function onComposeEnd(e: CompositionEvent<HTMLTextAreaElement>) {
    composingRef.current = false
    if (clearAfterComposeRef.current) {
      clearAfterComposeRef.current = false
      clearComposer()
      return
    }
    setText(e.currentTarget.value)
  }

  function onComposerKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key !== 'Enter' || e.shiftKey) return
    // 한글 조합 중 Enter는 음절 확정만 — 전송하면 다음 입력에 잔여 음절이 남음
    if (e.nativeEvent.isComposing || e.keyCode === 229 || composingRef.current) return
    e.preventDefault()
    void send()
  }

  const empty = log.length === 0
  const draftReady =
    !!registerDraft &&
    !!registerDraft.name.trim() &&
    registerDraft.price !== '' &&
    Number.isFinite(Number(registerDraft.price)) &&
    registerDraft.stock !== '' &&
    Number.isFinite(Number(registerDraft.stock))

  return (
    <div className={`agent-shell${registerDraft ? ' with-side' : ''}`}>
      <div className="agent-main">
        <div className="agent-log">
          <div className="agent-log-inner">
            {empty ? (
              <div className="agent-empty">
                <div className="agent-empty-title">무엇을 처리할까요?</div>
                <div className="agent-empty-sub">
                  사용법도 물어볼 수 있고, 조회는 바로, 등록·변경은 승인 카드로 진행합니다.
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
              onCompositionStart={onComposeStart}
              onCompositionEnd={onComposeEnd}
              onKeyDown={onComposerKeyDown}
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

      {registerDraft ? (
        <div className="agent-side">
          <div className="agent-register-card">
            <h3>상품 등록</h3>
            <p className="hint">비어 있는 칸을 채운 뒤 생성하면 승인 카드가 열립니다.</p>
            <div className="agent-register-field">
              <label htmlFor="reg-name">상품명</label>
              <input
                id="reg-name"
                className={registerDraft.name ? '' : 'empty'}
                value={registerDraft.name}
                disabled={busy}
                onChange={(e) =>
                  setRegisterDraft({ ...registerDraft, name: e.target.value })
                }
                placeholder="예: 윙스팬"
              />
            </div>
            <div className="agent-register-field">
              <label htmlFor="reg-price">가격 (원)</label>
              <input
                id="reg-price"
                inputMode="numeric"
                className={registerDraft.price ? '' : 'empty'}
                value={registerDraft.price}
                disabled={busy}
                onChange={(e) =>
                  setRegisterDraft({
                    ...registerDraft,
                    price: e.target.value.replace(/[^\d]/g, ''),
                  })
                }
                placeholder="예: 55000"
              />
            </div>
            <div className="agent-register-field">
              <label htmlFor="reg-stock">재고</label>
              <input
                id="reg-stock"
                inputMode="numeric"
                className={registerDraft.stock ? '' : 'empty'}
                value={registerDraft.stock}
                disabled={busy}
                onChange={(e) =>
                  setRegisterDraft({
                    ...registerDraft,
                    stock: e.target.value.replace(/[^\d]/g, ''),
                  })
                }
                placeholder="예: 10"
              />
            </div>
            <div className="agent-register-field">
              <label htmlFor="reg-category">카테고리</label>
              <input
                id="reg-category"
                value={registerDraft.category}
                disabled={busy}
                onChange={(e) =>
                  setRegisterDraft({ ...registerDraft, category: e.target.value })
                }
                placeholder="예: 가족"
              />
            </div>
            <div className="agent-register-actions">
              <button type="button" disabled={busy} onClick={cancelRegisterDraft}>
                취소
              </button>
              <button
                type="button"
                className="create"
                disabled={busy || !draftReady}
                onClick={() => void submitRegisterDraft()}
              >
                생성
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
