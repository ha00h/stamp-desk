import { CAT_LABEL, RISK_LABEL } from '../lib/labels'
import { parseJsonList } from '../api'
import type { InboxCard, RiskLevel } from '../types'

type Props = {
  card: InboxCard
  onDecide?: (planId: string, decision: 'approve' | 'reject' | 'edit') => void
}

function stampKind(card: InboxCard): 'pending' | 'approved' | 'auto' | 'rejected' | 'escalated' {
  if (card.decision === 'approved') return 'approved'
  if (card.decision === 'rejected') return 'rejected'
  if (card.status === 'awaiting_approval') return 'pending'
  if (card.status === 'closed' && card.risk_level === 'green') return 'auto'
  if (card.status === 'escalated') return 'escalated'
  if (card.status === 'closed') return 'approved'
  return 'pending'
}

const STAMP_LABEL = {
  pending: '미승인',
  approved: '승인',
  auto: '자동',
  rejected: '반려',
  escalated: '넘김',
}

export function PlanCard({ card, onDecide }: Props) {
  const reasons = parseJsonList<string>(card.risk_reasons)
  const actions = parseJsonList<{ tool: string }>(card.actions)
  const stamp = stampKind(card)
  const showActions =
    card.risk_level === 'yellow' &&
    card.status === 'awaiting_approval' &&
    onDecide

  return (
    <article className={`card ${card.risk_level} stamp-${stamp}`}>
      <div className={`stamp-mark ${stamp}`} aria-label={STAMP_LABEL[stamp]}>
        {STAMP_LABEL[stamp]}
      </div>
      <div className="meta">
        <span className={`badge ${card.risk_level}`}>
          {RISK_LABEL[card.risk_level as RiskLevel]}
        </span>
        <span className={`stamp-chip ${stamp}`}>{STAMP_LABEL[stamp]}</span>
        <span>{card.channel}</span>
        <span>·</span>
        <span>{CAT_LABEL[card.category || ''] || card.category || ''}</span>
      </div>
      <div className="body">{card.body}</div>
      <div className="reply">{card.reply_draft || ''}</div>
      <div className="reasons">
        {reasons.map((r) => (
          <div key={r}>{r}</div>
        ))}
        <div>실행 계획: {actions.map((a) => a.tool).join(', ') || '없음'}</div>
        <div>
          채널: {card.channel} · 고객: {card.customer_ref}
        </div>
        {card.decision ? (
          <div>
            도장: {card.approver || '—'} · {card.decision}
            {card.decided_at ? ` · ${card.decided_at.slice(0, 19)}` : ''}
          </div>
        ) : null}
      </div>
      {showActions && (
        <div className="actions">
          <button className="approve" onClick={() => onDecide(card.plan_id, 'approve')}>
            도장 찍기
          </button>
          <button onClick={() => onDecide(card.plan_id, 'edit')}>수정</button>
          <button className="reject" onClick={() => onDecide(card.plan_id, 'reject')}>
            반려
          </button>
        </div>
      )}
    </article>
  )
}
