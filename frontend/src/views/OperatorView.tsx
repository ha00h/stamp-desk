import { useState } from 'react'
import { api, jsonBody } from '../api'
import { formatWon } from '../lib/labels'

type Preview = {
  planId: string
  channel: string
  name: string
  price: number
  stock: number
  category: string
  description: string
}

type Props = {
  onDecide: (planId: string, decision: 'approve' | 'reject' | 'edit') => Promise<void>
}

export function OperatorView({ onDecide }: Props) {
  const [name, setName] = useState('')
  const [price, setPrice] = useState('')
  const [stock, setStock] = useState('10')
  const [category, setCategory] = useState('가족')
  const [description, setDescription] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [result, setResult] = useState('')

  async function submit() {
    const r = await api<{
      plan: { id: string }
      preview: {
        channel: string
        name: string
        price: number
        stock: number
        category: string
        description: string
      }
    }>(
      '/operator/requests',
      jsonBody({
        name,
        price: Number(price),
        stock: Number(stock),
        category,
        description,
      }),
    )
    setPreview({
      planId: r.plan.id,
      ...r.preview,
    })
    setResult('')
  }

  return (
    <div className="panel" style={{ maxWidth: 760, margin: '0 auto' }}>
      <h3>운영자 요청 — 자료를 던지면 승인 직전까지 작성합니다</h3>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <label>
          상품명
          <input className="field" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          가격(원)
          <input
            className="field"
            type="number"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
          />
        </label>
        <label>
          재고
          <input
            className="field"
            type="number"
            value={stock}
            onChange={(e) => setStock(e.target.value)}
          />
        </label>
        <label>
          카테고리
          <input
            className="field"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          />
        </label>
      </div>
      <label style={{ display: 'block', marginTop: 10 }}>
        설명
        <textarea
          className="field"
          rows={3}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </label>
      <button className="primary" style={{ marginTop: 12 }} onClick={submit}>
        등록해줘
      </button>

      {preview && (
        <div style={{ border: '2px solid var(--line)', borderRadius: 14, padding: 16, marginTop: 16 }}>
          <b>승인 직전 페이지</b>{' '}
          <span style={{ color: '#b7791f' }}>● 승인 대기</span>
          <table style={{ marginTop: 10 }}>
            <tbody>
              <tr>
                <td>채널</td>
                <td>{preview.channel}</td>
              </tr>
              <tr>
                <td>상품명</td>
                <td>{preview.name}</td>
              </tr>
              <tr>
                <td>가격</td>
                <td>
                  <b>{formatWon(preview.price)}</b>
                </td>
              </tr>
              <tr>
                <td>재고</td>
                <td>
                  <b>{preview.stock}개</b>
                </td>
              </tr>
              <tr>
                <td>카테고리</td>
                <td>{preview.category}</td>
              </tr>
              <tr>
                <td>설명</td>
                <td>{preview.description || '-'}</td>
              </tr>
            </tbody>
          </table>
          <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
            <button
              className="primary"
              onClick={async () => {
                await onDecide(preview.planId, 'approve')
                setResult('승인 완료. 한판 즐겨봐 쇼핑몰에 반영됐습니다.')
              }}
            >
              승인하고 등록
            </button>
            <button
              onClick={async () => {
                await onDecide(preview.planId, 'reject')
                setResult('반려했습니다. 쇼핑몰에 반영되지 않았습니다.')
              }}
            >
              반려
            </button>
          </div>
          {result && <div style={{ marginTop: 10 }}>{result}</div>}
        </div>
      )}
    </div>
  )
}
