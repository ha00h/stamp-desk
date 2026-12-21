import { useMemo, useState } from 'react'
import type { ShopInquiry } from '../types'

type Filter = 'all' | 'open' | 'answered'

type Props = {
  inquiries: ShopInquiry[] | null
  onGoAgent?: (inquiry: ShopInquiry) => void
}

const STATUS_LABEL: Record<string, string> = {
  open: '대기',
  answered: '답변완료',
}

function isAnswered(row: ShopInquiry) {
  if (row.answer && String(row.answer).trim()) return true
  return String(row.status || '').toLowerCase() === 'answered'
}

export function InquiriesView({ inquiries, onGoAgent }: Props) {
  const [filter, setFilter] = useState<Filter>('all')
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const filtered = useMemo(() => {
    if (!inquiries) return []
    if (filter === 'open') return inquiries.filter((r) => !isAnswered(r))
    if (filter === 'answered') return inquiries.filter((r) => isAnswered(r))
    return inquiries
  }, [inquiries, filter])

  const selected =
    filtered.find((r) => r.id === selectedId) ||
    inquiries?.find((r) => r.id === selectedId) ||
    null

  if (!inquiries) {
    return (
      <main>
        <div className="panel">
          <h3>문의 게시판</h3>
          <p>불러오는 중…</p>
        </div>
      </main>
    )
  }

  const openCount = inquiries.filter((r) => !isAnswered(r)).length
  const answeredCount = inquiries.filter((r) => isAnswered(r)).length

  return (
    <main>
      <div className="panel inquiries-panel">
        <div className="orders-summary">
          <div className="stat">
            <span className="stat-label">전체</span>
            <strong>{inquiries.length}</strong>
          </div>
          <div className="stat status-shipped">
            <span className="stat-label">대기</span>
            <strong>{openCount}</strong>
          </div>
          <div className="stat status-paid">
            <span className="stat-label">답변완료</span>
            <strong>{answeredCount}</strong>
          </div>
        </div>

        <div className="filter-tabs">
          {(
            [
              ['all', '전체'],
              ['open', '대기'],
              ['answered', '답변완료'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={filter === id ? 'active' : undefined}
              onClick={() => {
                setFilter(id)
                setSelectedId(null)
              }}
            >
              {label}
            </button>
          ))}
        </div>

        <p className="source-hint">한판 즐겨봐 샵 API · 고객 문의 (승인 인박스와 별개)</p>

        <div className="inquiry-board">
          <div className="inquiry-list">
            {filtered.length === 0 ? (
              <p className="empty-hint">해당 문의가 없습니다.</p>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>상태</th>
                    <th>제목</th>
                    <th>고객</th>
                    <th>일시</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((row) => {
                    const answered = isAnswered(row)
                    return (
                      <tr
                        key={row.id}
                        className={selectedId === row.id ? 'row-selected' : undefined}
                        onClick={() => setSelectedId(row.id)}
                      >
                        <td>
                          <span className={`badge ${answered ? 'status-paid' : 'status-shipped'}`}>
                            {answered ? '답변완료' : STATUS_LABEL[row.status] || '대기'}
                          </span>
                        </td>
                        <td>
                          <strong>{row.title || '(제목 없음)'}</strong>
                          <div className="muted clamp-1">{row.body}</div>
                        </td>
                        <td>{row.customer_ref || '—'}</td>
                        <td className="muted">{formatDate(row.created_at)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
          </div>

          <aside className="inquiry-detail">
            {selected ? (
              <>
                <header>
                  <span className={`badge ${isAnswered(selected) ? 'status-paid' : 'status-shipped'}`}>
                    {isAnswered(selected) ? '답변완료' : '대기'}
                  </span>
                  <h3>{selected.title || '(제목 없음)'}</h3>
                  <p className="muted">
                    {selected.customer_ref || '고객'} · {formatDate(selected.created_at)}
                    {selected.channel ? ` · ${selected.channel}` : ''}
                  </p>
                </header>
                <section>
                  <h4>문의 내용</h4>
                  <div className="inquiry-body">{selected.body || '—'}</div>
                </section>
                <section>
                  <h4>답변</h4>
                  {selected.answer ? (
                    <div className="inquiry-answer">{selected.answer}</div>
                  ) : (
                    <p className="empty-hint">아직 답변이 없습니다.</p>
                  )}
                </section>
                {!isAnswered(selected) && onGoAgent ? (
                  <button
                    type="button"
                    className="primary"
                    onClick={() => onGoAgent(selected)}
                  >
                    에이전트에서 답변
                  </button>
                ) : null}
              </>
            ) : (
              <p className="empty-hint">왼쪽에서 문의를 선택하세요.</p>
            )}
          </aside>
        </div>
      </div>
    </main>
  )
}

function formatDate(iso: string | null | undefined) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso
    return d.toLocaleString('ko-KR', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}
