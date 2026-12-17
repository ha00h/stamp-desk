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

  if (!inventory) {
    return (
      <div className="panel">
        <h3>재고 관리</h3>
        <p>불러오는 중…</p>
      </div>
    )
  }

  return (
    <div className="panel">
      <h3>재고 관리</h3>
      <p>
        재고 부족 {inventory.low_stock.length}개 · 품절 {inventory.out_of_stock.length}개
      </p>
      <table>
        <thead>
          <tr>
            <th>상품</th>
            <th>가격</th>
            <th>재고</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {inventory.products.map((p) => (
            <tr key={p.id}>
              <td>{p.name}</td>
              <td>{formatWon(p.price)}</td>
              <td>{p.stock}개</td>
              <td>
                <button onClick={() => onAdjust(p.id, 1)}>+1</button>{' '}
                <button onClick={() => onAdjust(p.id, -1)}>-1</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3 style={{ marginTop: 20 }}>상품 등록</h3>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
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
          className="primary"
          onClick={() => {
            onCreate(name, Number(price), Number(stock))
            setName('')
            setPrice('')
            setStock('')
          }}
        >
          등록
        </button>
      </div>
    </div>
  )
}
