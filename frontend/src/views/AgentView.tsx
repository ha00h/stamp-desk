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
import { api, apiSse, parseJsonList, submitWriteDraft } from '../api'
import { ChatMarkdown } from '../components/ChatMarkdown'
import { formatWon } from '../lib/labels'
import type {
  ChatHistoryTurn,
  DraftField,
  InboxCard,
  InquiryDraftContext,
  OperatorChatResult,
  OperatorDiff,
  OperatorDraft,
  OperatorPending,
} from '../types'

type WriteDraftState = {
  intent: string
  values: Record<string, string>
  fields: DraftField[]
  title: string
  inquiry?: InquiryDraftContext | null
}

function inquiryContextFromRow(row: Record<string, unknown>): InquiryDraftContext {
  return {
    id: row.id != null ? String(row.id) : undefined,
    title: row.title != null ? String(row.title) : '',
    customer_ref: row.customer_ref != null ? String(row.customer_ref) : '',
    created_at: row.created_at != null ? String(row.created_at) : '',
    body: row.body != null ? String(row.body) : '',
    status: row.status != null ? String(row.status) : '',
    answer: row.answer != null ? String(row.answer) : '',
  }
}

function canReplyInquiry(row: Record<string, unknown>): boolean {
  const status = String(row.status || '').toLowerCase()
  const answer = row.answer == null ? '' : String(row.answer).trim()
  return status === 'open' && !answer
}

function formatInquiryTime(raw?: string) {
  if (!raw) return '—'
  const d = new Date(raw)
  if (Number.isNaN(d.getTime())) return raw
  return d.toLocaleString('ko-KR', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

const DRAFT_TITLES: Record<string, string> = {
  register_product: '상품 등록',
  update_product: '상품 수정',
  adjust_stock: '재고 조정',
  hide_product: '상품 비공개',
  delete_product: '상품 삭제',
  answer_inquiry: '문의 답변',
  update_order_status: '주문 상태',
  update_inquiry_status: '문의 상태',
}

function slotToString(v: unknown): string {
  if (v === undefined || v === null || v === '') return ''
  return String(v)
}

/** Chat → card: non-empty server slots overwrite; empty keys keep local values. */
function mergeDraftFromServer(
  prev: WriteDraftState | null,
  draft: OperatorDraft,
): WriteDraftState {
  const fields = draft.fields?.length ? draft.fields : prev?.fields || []
  const values: Record<string, string> = { ...(prev?.values || {}) }
  for (const f of fields) {
    if (!(f.key in values)) values[f.key] = ''
  }
  const slots = draft.slots || {}
  for (const [k, v] of Object.entries(slots)) {
    const s = slotToString(v)
    if (s !== '') values[k] = s
  }
  if (draft.intent === 'register_product' && !values.category) {
    values.category = values.category || '가족'
  }
  const inquiry =
    draft.inquiry ||
    (draft.intent === 'answer_inquiry' ? prev?.inquiry : undefined) ||
    null
  return {
    intent: draft.intent,
    values,
    fields,
    title: DRAFT_TITLES[draft.intent] || '쓰기 초안',
    inquiry,
  }
}

function draftArgsFromValues(intent: string, values: Record<string, string>): Record<string, unknown> {
  const args: Record<string, unknown> = {}
  if (intent === 'answer_inquiry') {
    if (values.inquiry_id?.trim()) args.inquiry_id = values.inquiry_id.trim()
    if (values.answer?.trim()) args.answer = values.answer.trim()
    return args
  }
  if (intent === 'update_order_status') {
    if (values.order_id?.trim()) args.order_id = values.order_id.trim()
    if (values.status?.trim()) args.status = values.status.trim()
    return args
  }
  if (intent === 'update_inquiry_status') {
    if (values.inquiry_id?.trim()) args.inquiry_id = values.inquiry_id.trim()
    if (values.status?.trim()) args.status = values.status.trim()
    return args
  }
  const name = (values.name || values.product_name || '').trim()
  if (name) {
    args.name = name
    args.product_name = (values.product_name || name).trim()
  }
  if (intent === 'register_product') {
    if (values.price !== '') args.price = Number(values.price)
    if (values.stock !== '') args.stock = Number(values.stock)
    args.category = (values.category || '가족').trim()
  } else if (intent === 'update_product') {
    if (values.product_name?.trim()) args.product_name = values.product_name.trim()
    else if (name) args.product_name = name
    if (values.price !== '') args.price = Number(values.price)
    if (values.new_name?.trim()) {
      args.new_name = values.new_name.trim()
      args.name = values.new_name.trim()
    } else if (args.product_name) {
      args.name = args.product_name
    }
    if (values.description?.trim()) args.description = values.description.trim()
  } else if (intent === 'adjust_stock') {
    if (values.delta !== '') args.delta = Number(values.delta)
  }
  return args
}

function draftReady(d: WriteDraftState): boolean {
  const reqOk = d.fields.filter((f) => f.required).every((f) => {
    const v = (d.values[f.key] || '').trim()
    if (!v) return false
    if (f.type === 'number') return Number.isFinite(Number(v))
    return true
  })
  if (!reqOk) return false
  if (d.intent === 'update_product') {
    return !!(
      d.values.price?.trim() ||
      d.values.new_name?.trim() ||
      d.values.description?.trim()
    )
  }
  return true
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
  // 도움말
  '뭐 할 수 있어?',
  '상품 등록하는 방법 알려줘',
  '승인 카드는 언제 나와?',
  // 상품 조회
  '상품 리스트 가져와',
  '재고 현황 보여줘',
  '윙스팬 재고 있어?',
  '재고가 10개 미만인 상품 보여줘',
  '재고가 10개 미만인 상품의 이름만 알려줘',
  '비공개 상품 보여줘',
  '전략 카테고리 상품 목록',
  '5만원 이상 상품 보여줘',
  // 상품 쓰기
  '윙스팬 55000원 재고 10개로 등록해줘',
  '캐스캐디아 42000원 재고 8개 가족 카테고리로 등록',
  '글룸헤이븐 가격을 200000원으로 바꿔줘',
  '아줄 재고를 5개 늘려줘',
  '도미니언 재고를 3개 줄여줘',
  '테스트 상품 비공개로 해줘',
  '클릭테스트 상품 삭제해줘',
  // 회원
  '회원 목록 보여줘',
  '문채원의 회원 정보 보여줘',
  'VIP 회원만 보여줘',
  '골드 등급 회원 목록',
  '포인트 2000 이상 회원 보여줘',
  '포인트 500 미만 회원 알려줘',
  '회원 이메일만 보여줘',
  // 주문
  '주문 현황 보여줘',
  '문채원의 주문내역 보여줘',
  '배송중 주문 보여줘',
  '결제완료 주문 목록',
  '배송완료된 주문 보여줘',
  '5만원 이상 주문 보여줘',
  // 문의 조회
  '문의 게시판 보여줘',
  '답변이 필요한 문의 보여줘',
  '대기 문의 보여줘',
  '답변완료 문의 보여줘',
  '정도윤의 문의 보여줘',
  '이서연 문의 글 가져와줘',
  '재입고 관련 문의 있어?',
  // 문의 답글
  '정도윤 문의에 내일 입고 예정입니다 라고 답변해줘',
  '이서연 문의에 단체 할인은 10인 이상부터 가능합니다 라고 답변해줘',
  '오태양 문의에 예약 구매는 어렵습니다 라고 답글 달아줘',
]

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms))
}

const COL_LABELS: Record<string, string> = {
  name: '이름',
  price: '가격',
  stock: '재고',
  category: '카테고리',
  visible: '공개',
  email: '이메일',
  phone: '전화',
  grade: '등급',
  point: '포인트',
  created_at: '생성',
  ordered_at: '주문일',
  tracking_no: '운송장',
  status: '상태',
  customer_ref: '고객',
  total: '합계',
  product_name: '상품',
  title: '제목',
  body: '내용',
  answer: '답글',
  channel: '채널',
  id: 'ID',
}

function colLabel(col: string, domain?: string, columns?: string[]) {
  const memberish =
    domain === 'member' ||
    !!columns?.some((c) => c === 'grade' || c === 'point' || c === 'email')
  const inquiryish =
    domain === 'inquiry' ||
    !!columns?.some((c) => c === 'title' || c === 'body' || c === 'answer')
  if (col === 'name') {
    if (memberish) return '이름'
    if (domain === 'product' || !domain) return '상품'
    return '이름'
  }
  if (col === 'created_at' && memberish) return '가입'
  if (col === 'created_at' && inquiryish) return '문의일'
  return COL_LABELS[col] || col
}

function visibleLabel(v: number | undefined) {
  if (v === 0) return '비공개'
  if (v === 1) return '공개'
  return '—'
}

function cellValue(col: string, row: Record<string, unknown>) {
  const raw = row[col]
  if (raw === null || raw === undefined || raw === '') return '—'
  if (col === 'price' || col === 'total') {
    const n = typeof raw === 'number' ? raw : Number(raw)
    return Number.isFinite(n) ? formatWon(n) : String(raw)
  }
  if (col === 'point') {
    const n = typeof raw === 'number' ? raw : Number(raw)
    return Number.isFinite(n) ? n.toLocaleString('ko-KR') : String(raw)
  }
  if (col === 'status') {
    const s = String(raw)
    if (s === 'open') return '대기'
    if (s === 'answered') return '답변완료'
    if (s === 'paid') return '결제완료'
    if (s === 'shipped') return '배송중'
    if (s === 'delivered') return '배송완료'
    return s
  }
  if (col === 'answer') {
    const s = raw == null ? '' : String(raw).trim()
    return s || '—'
  }
  if (col === 'body') {
    const s = raw == null ? '' : String(raw)
    if (s.length > 80) return s.slice(0, 80) + '…'
    return s || '—'
  }
  if (col === 'stock') return `${raw}개`
  if (col === 'visible') return visibleLabel(typeof raw === 'number' ? raw : Number(raw))
  if (typeof raw === 'object') return JSON.stringify(raw)
  return String(raw)
}

function DomainTable({
  rows,
  columns,
  highlight,
  domain,
  onReplyInquiry,
}: {
  rows: Record<string, unknown>[]
  columns?: string[]
  highlight?: 'low' | 'out'
  domain?: string
  onReplyInquiry?: (row: Record<string, unknown>) => void
}) {
  const cols =
    columns?.filter((c) => c !== 'id') ??
    (rows[0] ? Object.keys(rows[0]).filter((c) => c !== 'id') : [])
  const viewCols = cols.length ? cols : ['name']
  const inquiryish =
    domain === 'inquiry' ||
    !!columns?.some((c) => c === 'title' || c === 'body' || c === 'answer') ||
    (!!rows[0] &&
      ('title' in rows[0] || 'body' in rows[0] || 'answer' in rows[0]))
  // 문의 표에는 처리 열을 항상 노출 (콜백이 오면 버튼, 없으면 자리만)
  const showReplyCol = inquiryish

  return (
    <table className="agent-product-table">
      <thead>
        <tr>
          {viewCols.map((c) => (
            <th key={c}>{colLabel(c, domain, columns)}</th>
          ))}
          {showReplyCol ? <th>처리</th> : null}
        </tr>
      </thead>
      <tbody>
        {rows.map((p, idx) => {
          const stock = Number(p.stock ?? NaN)
          const tone =
            highlight === 'out' && stock === 0
              ? 'out'
              : highlight === 'low' && stock > 0 && stock <= 5
                ? 'low'
                : viewCols.includes('stock') && stock === 0
                  ? 'out'
                  : ''
          const key = String(p.id ?? idx)
          return (
            <tr key={key} className={tone}>
              {viewCols.map((c) => (
                <td key={c}>{cellValue(c, p)}</td>
              ))}
              {showReplyCol ? (
                <td>
                  {canReplyInquiry(p) && onReplyInquiry ? (
                    <button
                      type="button"
                      className="agent-row-action"
                      onClick={() => onReplyInquiry(p)}
                    >
                      답변 달기
                    </button>
                  ) : (
                    '—'
                  )}
                </td>
              ) : null}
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

function isEmptyChangeBefore(value: string | number | null | undefined) {
  if (value === null || value === undefined) return true
  if (typeof value === 'number') return false
  const s = String(value).trim()
  return !s || s === '—' || s === '-' || s === '(없음)' || s === '없음'
}

function ChangeDiff({ diff }: { diff: OperatorDiff }) {
  const changes = diff.changes || []
  // 신규 등록·첫 답글처럼 현재값이 전부 비면 항목·내용만 보여 준다
  const valueOnly =
    changes.length > 0 && changes.every((c) => isEmptyChangeBefore(c.before))

  return (
    <div className="agent-diff">
      <div className="agent-diff-head">
        <b>{diff.action}</b>
        <span>{diff.product}</span>
      </div>
      {diff.warning ? <div className="agent-diff-warn">{diff.warning}</div> : null}
      {changes.length ? (
        <table className="agent-product-table">
          <thead>
            <tr>
              <th>항목</th>
              {valueOnly ? <th>내용</th> : (
                <>
                  <th>현재</th>
                  <th>변경</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {changes.map((c) =>
              valueOnly ? (
                <tr key={c.field}>
                  <td>{c.label}</td>
                  <td>
                    <b>{formatChangeValue(c.field, c.after)}</b>
                  </td>
                </tr>
              ) : (
                <tr key={c.field}>
                  <td>{c.label}</td>
                  <td>
                    {isEmptyChangeBefore(c.before)
                      ? ''
                      : formatChangeValue(c.field, c.before)}
                  </td>
                  <td>
                    <b>{formatChangeValue(c.field, c.after)}</b>
                  </td>
                </tr>
              ),
            )}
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
  live = false,
}: {
  think?: string[]
  trace?: OperatorChatResult['trace']
  live?: boolean
}) {
  const [open, setOpen] = useState(live)
  useEffect(() => {
    setOpen(live)
  }, [live])
  if (!think?.length && !trace) return null
  return (
    <details
      className={`agent-think${live ? ' live' : ''}`}
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        <span className="agent-think-caret" aria-hidden>
          {open ? '▾' : '▸'}
        </span>
        think
        {live ? <span className="agent-think-live">진행 중</span> : null}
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
  const [writeDraft, setWriteDraft] = useState<WriteDraftState | null>(null)
  const [sideMounted, setSideMounted] = useState(false)
  const [sideOpen, setSideOpen] = useState(false)
  const queueRef = useRef<InboxCard[]>([])
  const idRef = useRef(0)
  const fileRef = useRef<HTMLInputElement>(null)
  const logEndRef = useRef<HTMLDivElement>(null)
  const taRef = useRef<HTMLTextAreaElement>(null)
  const shellRef = useRef<HTMLDivElement>(null)
  const composerBoxRef = useRef<HTMLDivElement>(null)
  const composingRef = useRef(false)
  const clearAfterComposeRef = useRef(false)
  const pendingRef = useRef<OperatorPending | null>(null)
  const historyRef = useRef<ChatHistoryTurn[]>([])
  const onDecideRef = useRef(onDecide)
  onDecideRef.current = onDecide
  const onRefreshRef = useRef(onRefresh)
  onRefreshRef.current = onRefresh
  const addMsgRef = useRef<(msg: string) => void>(() => {})
  const sideDraftRef = useRef<WriteDraftState | null>(null)
  const lastInquiryRowsRef = useRef<Record<string, unknown>[]>([])
  const openInquiryReplyRef = useRef<(row: Record<string, unknown>) => void>(() => {})
  if (writeDraft) sideDraftRef.current = writeDraft

  function openInquiryReply(row: Record<string, unknown>, presetAnswer = '') {
    const id = row.id != null ? String(row.id).trim() : ''
    if (!id) {
      add('문의 ID를 찾지 못했습니다.')
      return
    }
    const inquiry = inquiryContextFromRow(row)
    setWriteDraft({
      intent: 'answer_inquiry',
      title: DRAFT_TITLES.answer_inquiry,
      fields: [
        {
          key: 'inquiry_id',
          label: '문의 ID',
          type: 'text',
          required: true,
        },
        {
          key: 'answer',
          label: '답글',
          type: 'textarea',
          required: true,
          placeholder: '고객에게 보낼 답글',
        },
      ],
      values: {
        inquiry_id: id,
        answer: presetAnswer,
      },
      inquiry,
    })
    pendingRef.current = {
      intent: 'answer_inquiry',
      slots: { inquiry_id: id, answer: presetAnswer },
      draft: true,
    }
  }
  openInquiryReplyRef.current = openInquiryReply

  useEffect(() => {
    const end = logEndRef.current
    const scroller = end?.closest('.agent-log') as HTMLElement | null
    if (!scroller) return
    scroller.scrollTop = scroller.scrollHeight
  }, [log])

  useEffect(() => {
    const box = composerBoxRef.current
    const shell = shellRef.current
    if (!box || !shell) return
    const sync = () => {
      shell.style.setProperty('--agent-composer-h', `${Math.ceil(box.getBoundingClientRect().height)}px`)
    }
    sync()
    const ro = new ResizeObserver(sync)
    ro.observe(box)
    return () => ro.disconnect()
  }, [])

  const draftPresent = !!writeDraft
  useEffect(() => {
    if (draftPresent) {
      setSideMounted(true)
      const id = window.requestAnimationFrame(() => {
        window.requestAnimationFrame(() => setSideOpen(true))
      })
      return () => window.cancelAnimationFrame(id)
    }
    setSideOpen(false)
    const t = window.setTimeout(() => {
      setSideMounted(false)
      sideDraftRef.current = null
    }, 560)
    return () => window.clearTimeout(t)
  }, [draftPresent])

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

  function cancelWriteDraft() {
    setWriteDraft(null)
    pendingRef.current = null
  }

  function syncWriteDraft(r: OperatorChatResult) {
    if (r.draft && r.draft.intent) {
      setWriteDraft((prev) => {
        const next = mergeDraftFromServer(prev, r.draft as OperatorDraft)
        if (next.intent === 'answer_inquiry' && !next.inquiry) {
          const iid = (next.values.inquiry_id || '').trim()
          const hit = iid
            ? lastInquiryRowsRef.current.find((row) => String(row.id) === iid)
            : undefined
          if (hit) next.inquiry = inquiryContextFromRow(hit)
        }
        return next
      })
      return
    }
    if (r.mode === 'ask' && r.intent && r.pending?.draft) {
      setWriteDraft((prev) =>
        mergeDraftFromServer(prev, {
          intent: r.intent as string,
          slots: (r.pending?.slots || {}) as Record<string, unknown>,
          missing: r.missing_slots || [],
          fields: prev?.fields || [],
          inquiry: prev?.inquiry,
        }),
      )
    }
  }

  async function submitWriteDraftCard() {
    if (!writeDraft || busy) return
    if (!draftReady(writeDraft)) {
      add('필수 항목을 모두 입력해 주세요.')
      return
    }
    const args = draftArgsFromValues(writeDraft.intent, writeDraft.values)
    setBusy(true)
    try {
      const res = await submitWriteDraft({
        intent: writeDraft.intent,
        args,
        text: `${DRAFT_TITLES[writeDraft.intent] || writeDraft.intent} 초안 제출`,
      })
      pendingRef.current = null
      setWriteDraft(null)
      setImageUrl('')
      const result = res.result
      const planId = res.plan.id
      const diff = (result?.diff as OperatorDiff | undefined) || undefined
      pushHistory('assistant', `승인 대기: ${writeDraft.intent}`)
      add(
        renderApprovalCard({
          planId,
          diff,
          imageUrl: imageUrl || undefined,
          think: result?.think,
          trace: result?.trace,
        }),
      )
      onRefresh()
    } catch (err) {
      add(err instanceof Error ? err.message : '초안 생성에 실패했습니다.')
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
        <ThinkBlock think={r.think} trace={r.trace} live />,
        34,
      )
      replace(
        loadingId,
        <div>
          <ChatMarkdown text={msg} />
          <ThinkBlock think={r.think} trace={r.trace} />
        </div>,
      )
      return
    }

    if (r.mode === 'read' && r.ok) {
      pendingRef.current = null
      setWriteDraft(null)
      const msg = r.message || ''
      const rows =
        (r.rows && r.rows.length
          ? r.rows
          : r.products?.length
            ? (r.products as unknown as Record<string, unknown>[])
            : null)
      const domain =
        r.domain ||
        (r.intent === 'inventory' || r.intent?.includes('product')
          ? 'product'
          : r.intent?.includes('inquir')
            ? 'inquiry'
            : undefined)
      const inquiryTable =
        domain === 'inquiry' ||
        !!r.columns?.some((c) => c === 'title' || c === 'body' || c === 'answer') ||
        (!!rows?.[0] &&
          ('title' in rows[0] || 'body' in rows[0] || 'answer' in rows[0]))
      if (inquiryTable && rows?.length) {
        lastInquiryRowsRef.current = rows
      }
      const table = rows?.length ? (
        <DomainTable
          rows={rows}
          columns={r.columns}
          domain={domain || (inquiryTable ? 'inquiry' : undefined)}
          highlight={r.intent === 'inventory' ? 'low' : undefined}
          onReplyInquiry={
            inquiryTable
              ? (row) => openInquiryReplyRef.current(row)
              : undefined
          }
        />
      ) : null
      const countNote = rows?.length
        ? ` (${domain === 'product' || !domain ? '상품' : domain === 'inquiry' ? '문의' : domain} ${rows.length}건)`
        : ''
      pushHistory('assistant', msg + countNote)
      await typewriterInto(
        loadingId,
        msg,
        <>
          <ThinkBlock think={r.think} trace={r.trace} live />
          {table}
        </>,
        32,
      )
      replace(
        loadingId,
        <div>
          <ChatMarkdown text={msg} />
          <ThinkBlock think={r.think} trace={r.trace} />
          {table}
        </div>,
      )
      return
    }

    if (r.mode === 'ask' || !r.ok) {
      pendingRef.current = r.pending ?? null
      if (r.domain === 'inquiry' && r.rows?.length) {
        lastInquiryRowsRef.current = r.rows
      }
      syncWriteDraft(r)
      const askTable =
        r.domain === 'inquiry' && r.rows?.length ? (
          <DomainTable
            rows={r.rows}
            columns={r.columns}
            domain="inquiry"
            onReplyInquiry={(row) => openInquiryReplyRef.current(row)}
          />
        ) : null
      const msg = r.message || '요청을 이해하지 못했습니다. 다시 말씀해 주세요.'
      pushHistory('assistant', msg)
      await typewriterInto(
        loadingId,
        msg,
        <>
          <ThinkBlock think={r.think} trace={r.trace} live />
          {askTable}
        </>,
        34,
      )
      replace(
        loadingId,
        <div>
          <ChatMarkdown text={msg} />
          <ThinkBlock think={r.think} trace={r.trace} />
          {askTable}
        </div>,
      )
      return
    }

    if (r.mode === 'write' && r.args && r.plan_id) {
      pendingRef.current = null
      setWriteDraft(null)
      setImageUrl('')
      const a = r.args
      const preface = r.message || 'C/U/D 변경안입니다. 승인해야 샵 DB에 반영됩니다.'
      pushHistory(
        'assistant',
        `승인 대기: ${r.intent || 'write'} ${a.name || ''}`.trim(),
      )
      await typewriterInto(
        loadingId,
        preface,
        <ThinkBlock think={r.think} trace={r.trace} live />,
        30,
      )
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
    const box: {
      result: OperatorChatResult | null
      mode: string
      think: string[]
    } = {
      result: null,
      mode: '',
      think: [],
    }

    const showLiveThink = (label: string) => {
      replace(
        loadingId,
        <div>
          {label}
          <ThinkBlock think={box.think} live />
        </div>,
      )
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
                {box.think.length ? <ThinkBlock think={box.think} live /> : null}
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
              if (Array.isArray(d.think)) {
                box.think = d.think.map((step) => String(step))
              }
              if (box.mode === 'help') {
                replace(
                  loadingId,
                  <div>
                    <span className="stream-cursor">▍</span>
                    <ThinkBlock think={box.think} live />
                  </div>,
                )
              } else {
                showLiveThink('운영 요청을 해석하는 중입니다…')
              }
            } else if (event === 'token') {
              const piece = String(d.text || '')
              streamed += piece
              tokenQueue.push(piece)
              void paceTokens()
            } else if (event === 'result' || event === 'done') {
              if (d.result && typeof d.result === 'object') {
                box.result = d.result as OperatorChatResult
                if (Array.isArray(box.result.think)) {
                  box.think = box.result.think
                }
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
              <ThinkBlock think={r.think} trace={r.trace} live />,
              32,
            )
          }
          replace(
            loadingId,
            <div>
              <ChatMarkdown text={msg} />
              <ThinkBlock think={r.think} trace={r.trace} />
            </div>,
          )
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
  const panelDraft = writeDraft || (sideMounted ? sideDraftRef.current : null)
  const canSubmitDraft = !!writeDraft && draftReady(writeDraft)
  const isInquiryDraft = panelDraft?.intent === 'answer_inquiry'
  const inquiryMeta = panelDraft?.inquiry

  return (
    <div
      ref={shellRef}
      className={`agent-shell${sideMounted || sideOpen ? ' with-side' : ''}${
        isInquiryDraft ? ' inquiry-side' : ''
      }`}
    >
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

          <div className="agent-composer" ref={composerBoxRef}>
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

      {sideMounted && panelDraft ? (
        <div
          className={`agent-side${sideOpen ? ' open' : ''}${
            isInquiryDraft ? ' inquiry-mode' : ''
          }`}
          aria-hidden={!sideOpen}
        >
          {isInquiryDraft ? (
            <div className="agent-inquiry-card">
              <h3>문의 답변</h3>
              <div className="agent-inquiry-meta">
                <div className="agent-inquiry-title">
                  {inquiryMeta?.title?.trim() || '제목 없음'}
                </div>
                <div className="agent-inquiry-sub">
                  <span>{inquiryMeta?.customer_ref?.trim() || '이름 없음'}</span>
                  <span>{formatInquiryTime(inquiryMeta?.created_at)}</span>
                </div>
              </div>
              <div className="agent-inquiry-body">
                {inquiryMeta?.body?.trim() || '내용 없음'}
              </div>
              <div className="agent-inquiry-answer">
                <label htmlFor="draft-answer">답변</label>
                <textarea
                  id="draft-answer"
                  className={panelDraft.values.answer ? '' : 'empty'}
                  value={panelDraft.values.answer ?? ''}
                  disabled={busy || !writeDraft}
                  placeholder="고객에게 보낼 답글을 작성하세요"
                  onChange={(e) => {
                    if (!writeDraft) return
                    setWriteDraft({
                      ...writeDraft,
                      values: { ...writeDraft.values, answer: e.target.value },
                    })
                  }}
                />
              </div>
              <div className="agent-register-actions">
                <button type="button" disabled={busy || !writeDraft} onClick={cancelWriteDraft}>
                  취소
                </button>
                <button
                  type="button"
                  className="create"
                  disabled={busy || !canSubmitDraft}
                  onClick={() => void submitWriteDraftCard()}
                >
                  답변달기
                </button>
              </div>
            </div>
          ) : (
            <div className="agent-register-card">
              <h3>{panelDraft.title}</h3>
              <p className="hint">
                채팅으로 말한 값이 카드에 반영됩니다. 빈칸을 채운 뒤 생성하면 승인 카드가 열립니다.
              </p>
              {panelDraft.fields.map((f) => {
                const val = panelDraft.values[f.key] ?? ''
                const isNum = f.type === 'number'
                const isArea = f.type === 'textarea' || f.key === 'answer'
                const onVal = (raw: string) => {
                  if (!writeDraft) return
                  const next = isNum ? raw.replace(/[^\d+-]/g, '') : raw
                  setWriteDraft({
                    ...writeDraft,
                    values: { ...writeDraft.values, [f.key]: next },
                  })
                }
                return (
                  <div className="agent-register-field" key={f.key}>
                    <label htmlFor={`draft-${f.key}`}>
                      {f.label}
                      {f.required ? '' : ' (선택)'}
                    </label>
                    {isArea ? (
                      <textarea
                        id={`draft-${f.key}`}
                        className={val ? '' : 'empty'}
                        rows={4}
                        value={val}
                        disabled={busy || !writeDraft}
                        placeholder={f.placeholder || ''}
                        onChange={(e) => onVal(e.target.value)}
                      />
                    ) : (
                      <input
                        id={`draft-${f.key}`}
                        className={val ? '' : 'empty'}
                        inputMode={isNum ? 'numeric' : undefined}
                        value={val}
                        disabled={busy || !writeDraft}
                        placeholder={f.placeholder || ''}
                        onChange={(e) => onVal(e.target.value)}
                      />
                    )}
                  </div>
                )
              })}
              <div className="agent-register-actions">
                <button type="button" disabled={busy || !writeDraft} onClick={cancelWriteDraft}>
                  취소
                </button>
                <button
                  type="button"
                  className="create"
                  disabled={busy || !canSubmitDraft}
                  onClick={() => void submitWriteDraftCard()}
                >
                  생성
                </button>
              </div>
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}
