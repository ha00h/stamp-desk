import { PlanCard } from '../components/PlanCard'
import type { InboxCard } from '../types'

type Props = {
  cards: InboxCard[]
  onDecide: (planId: string, decision: 'approve' | 'reject' | 'edit') => void
}

export function InboxView({ cards, onDecide }: Props) {
  const cols: [string, InboxCard[]][] = [
    ['승인 대기', cards.filter((c) => c.status === 'awaiting_approval')],
    ['담당자 확인', cards.filter((c) => c.status === 'escalated')],
    ['처리 완료', cards.filter((c) => c.status === 'closed')],
  ]

  if (!cards.length) {
    return (
      <main>
        <section className="cards">
          <div className="empty">밤사이 문의를 받아보세요.</div>
        </section>
      </main>
    )
  }

  return (
    <main>
      <section className="cards">
        {cols.map(([title, list]) => (
          <section className="col" key={title}>
            <h3>
              {title} ({list.length})
            </h3>
            <div className="stack">
              {list.length ? (
                list.map((c) => (
                  <PlanCard key={c.plan_id} card={c} onDecide={onDecide} />
                ))
              ) : (
                <div className="empty">없음</div>
              )}
            </div>
          </section>
        ))}
      </section>
    </main>
  )
}
