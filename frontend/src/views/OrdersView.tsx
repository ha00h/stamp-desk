import { formatWon } from '../lib/labels'
import type { ShopOrder } from '../types'

const STATUS_LABEL: Record<string, string> = {
  paid: '결제완료',
  shipped: '배송중',
  delivered: '배송완료',
  cancelled: '취소',
}

type Props = { orders: ShopOrder[] | null }

export function OrdersView({ orders }: Props) {
  if (!orders) {
    return (
      <main>
        <div className="panel">
          <h3>주문 내역</h3>
          <p>불러오는 중…</p>
        </div>
      </main>
    )
  }

  const byStatus = orders.reduce<Record<string, number>>((acc, o) => {
    const k = o.status || 'unknown'
    acc[k] = (acc[k] || 0) + 1
    return acc
  }, {})

  return (
    <main>
      <div className="panel orders-panel">
        <div className="orders-summary">
          <div className="stat">
            <span className="stat-label">전체</span>
            <strong>{orders.length}</strong>
          </div>
          {Object.entries(STATUS_LABEL).map(([key, label]) => (
            <div key={key} className={`stat status-${key}`}>
              <span className="stat-label">{label}</span>
              <strong>{byStatus[key] || 0}</strong>
            </div>
          ))}
        </div>

        <p className="source-hint">한판 즐겨봐 샵 API · 실시간</p>
        {orders.length === 0 ? (
          <p className="empty-hint">아직 주문이 없습니다.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>주문</th>
                <th>고객</th>
                <th>상품</th>
                <th>금액</th>
                <th>상태</th>
                <th>운송장</th>
                <th>일시</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((o) => (
                <tr key={o.id}>
                  <td className="mono" title={o.id}>{o.id.slice(0, 8)}</td>
                  <td>{o.customer_ref || '—'}</td>
                  <td>{o.product_name || o.product_id || '—'}</td>
                  <td>{formatWon(o.amount)}</td>
                  <td>
                    <span className={`badge status-${o.status}`}>
                      {STATUS_LABEL[o.status] || o.status}
                    </span>
                  </td>
                  <td className="mono">{o.tracking_no || '—'}</td>
                  <td className="muted">{formatDate(o.ordered_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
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
