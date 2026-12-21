import { useState } from 'react'
import { formatWon } from '../lib/labels'
import type { Inventory } from '../types'

type Props = {
  inventory: Inventory | null
  onAdjust: (id: string, delta: number) => void
  onCreate: (name: string, price: number, stock: number) => void
}

export function ProductsView({ inventory, onAdjust, onCreate }: Props) {
  const [name, setName] = useState('')
  const [price, setPrice] = useState('')
  const [stock, setStock] = useState('')
  const [showForm, setShowForm] = useState(false)

  if (!inventory) {
    return (
      <main>
        <div className="panel">
          <h3>상품 내역</h3>
          <p>불러오는 중…</p>
        </div>
      </main>
    )
  }

  const products = inventory.products

  return (
    <main>
      <div className="panel products-panel">
        <div className="panel-toolbar">
          <div className="orders-summary compact">
            <div className="stat">
              <span className="stat-label">전체</span>
              <strong>{products.length}</strong>
            </div>
            <div className="stat status-shipped">
              <span className="stat-label">재고 부족</span>
              <strong>{inventory.low_stock.length}</strong>
            </div>
            <div className="stat status-cancelled">
              <span className="stat-label">품절</span>
              <strong>{inventory.out_of_stock.length}</strong>
            </div>
          </div>
          <button type="button" className="primary" onClick={() => setShowForm((v) => !v)}>
            {showForm ? '닫기' : '상품 등록'}
          </button>
        </div>

        {showForm ? (
          <div className="inline-form">
            <input
              className="field-pill"
              placeholder="상품명"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <input
              className="field-pill"
              placeholder="가격"
              type="number"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
            <input
              className="field-pill"
              placeholder="재고"
              type="number"
              value={stock}
              onChange={(e) => setStock(e.target.value)}
            />
            <button
              type="button"
              className="primary"
              onClick={() => {
                if (!name.trim()) return
                onCreate(name, Number(price) || 0, Number(stock) || 0)
                setName('')
                setPrice('')
                setStock('')
                setShowForm(false)
              }}
            >
              등록
            </button>
          </div>
        ) : null}

        <p className="source-hint">한판 즐겨봐 샵 API · 실시간</p>
        {products.length === 0 ? (
          <p className="empty-hint">등록된 상품이 없습니다.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>상품명</th>
                <th>카테고리</th>
                <th>가격</th>
                <th>재고</th>
                <th>조정</th>
              </tr>
            </thead>
            <tbody>
              {products.map((p) => (
                <tr key={p.id} className={p.stock === 0 ? 'row-warn' : undefined}>
                  <td>
                    <strong>{p.name}</strong>
                    <div className="mono muted">{p.id.slice(0, 8)}</div>
                  </td>
                  <td>{p.category || '—'}</td>
                  <td>{formatWon(p.price)}</td>
                  <td>
                    <span className={p.stock <= 5 ? 'badge status-shipped' : 'badge status-paid'}>
                      {p.stock}개
                    </span>
                  </td>
                  <td className="row-actions">
                    <button type="button" onClick={() => onAdjust(p.id, 1)}>
                      +1
                    </button>
                    <button type="button" onClick={() => onAdjust(p.id, -1)}>
                      −1
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </main>
  )
}
