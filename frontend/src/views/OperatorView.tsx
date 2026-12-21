import { useEffect, useState } from 'react'
import { api, jsonBody } from '../api'

type Policy = {
  version: number
  auto_refund_limit: number
  exchange_window_days: number
  coupon_max_amount: number
  escalate_keywords: string[]
  require_evidence: number
  effective_from?: string
}

type PolicyForm = {
  auto_refund_limit: string
  exchange_window_days: string
  coupon_max_amount: string
  escalate_keywords: string
  require_evidence: boolean
}

const STATIC_SECTIONS = [
  {
    id: 'auto',
    title: '자동 처리 (초록)',
    lead: '위험도가 낮고 근거가 있으면 사람 승인 없이 바로 실행합니다.',
    rules: [
      {
        title: '배송 조회·재고 확인',
        body: '운송장 조회, 재고 확인처럼 읽기만 하는 요청은 근거 문서가 있으면 자동 답변·처리합니다.',
      },
      {
        title: '상품 추천',
        body: '인원·플레이 시간·장르에 맞는 추천은 샵 데이터를 읽고 답만 합니다. DB를 바꾸지 않습니다.',
      },
      {
        title: '정책 안내',
        body: '교환·환불·배송 정책 문서에 있는 내용만 안내합니다. 문서에 없는 약속은 만들지 않습니다.',
      },
    ],
  },
  {
    id: 'approve',
    title: '승인 후 처리 (노랑)',
    lead: '돈·재고·주문이 바뀌는 요청은 처리안을 만든 뒤 사람이 승인해야 반영됩니다.',
    rules: [
      {
        title: '환불·교환·쿠폰',
        body: '환불 생성, 교환, 쿠폰 발급은 승인 인박스(노란 카드)로 올라갑니다. 자동 한도를 넘으면 사유가 함께 표시됩니다.',
      },
      {
        title: '주소 변경·출고 전',
        body: '출고 전 주소 변경은 승인 후 반영합니다. 이미 출고된 건은 자동 처리하지 않고 담당자에게 넘깁니다.',
      },
      {
        title: '재고·상품 변경',
        body: '재고 조정, 상품 등록·수정·비공개·삭제는 승인 카드 확인 후에만 샵에 반영됩니다.',
      },
    ],
  },
  {
    id: 'escalate',
    title: '사람 넘김 (빨강)',
    lead: '정책 밖이거나 분쟁·위협 소지가 있으면 AI 답변을 막고 담당자가 직접 응대합니다.',
    rules: [
      {
        title: '교환 기간 초과',
        body: '수령 후 교환 가능 일수를 넘긴 것으로 보이면(한 달 전·작년 등) 자동 교환하지 않습니다.',
      },
      {
        title: '위험 키워드',
        body: '위에 저장한 에스컬레이션 키워드가 본문에 있으면 즉시 사람에게 넘깁니다.',
      },
      {
        title: '한도·근거 없음',
        body: '자동 환불 한도의 3배를 넘거나, 돈·재고를 움직이는데 근거 문서가 없으면 차단합니다.',
      },
      {
        title: '분류 밖 문의',
        body: '환불·교환·배송·재고·추천 범위 밖 문의는 자동 답변하지 않습니다.',
      },
    ],
  },
  {
    id: 'shop',
    title: '쇼핑몰 운영 기준',
    lead: '한판 즐겨봐 샵에 적용하는 고객 응대·물류 규칙입니다. 아래 문구는 안내용이며, 자동 판정은 상단 한도·키워드만 사용합니다.',
    rules: [
      {
        title: '교환·환불',
        body: '수령 후 교환·환불 가능 기간 안에만 진행. 구성품 누락·파손은 사진 확인 후 교환 또는 부분 환불.',
      },
      {
        title: '배송',
        body: '평일 오후 2시 이전 주문은 당일 출고 목표. 배송 조회는 운송장으로. 주소 변경은 출고 전에만.',
      },
      {
        title: '쿠폰',
        body: '쿠폰 발급은 정책 상한 이내에서만. 한도를 넘는 요청은 승인 또는 사람 확인.',
      },
      {
        title: '채널',
        body: '톡톡·카카오·쿠팡 등 채널 말투는 달라도, 환불·교환·자동/승인/넘김 기준은 동일하게 적용합니다.',
      },
    ],
  },
]

function toForm(p: Policy): PolicyForm {
  return {
    auto_refund_limit: String(p.auto_refund_limit ?? 0),
    exchange_window_days: String(p.exchange_window_days ?? 0),
    coupon_max_amount: String(p.coupon_max_amount ?? 0),
    escalate_keywords: (p.escalate_keywords || []).join(', '),
    require_evidence: Boolean(p.require_evidence),
  }
}

export function OperatorView() {
  const [policy, setPolicy] = useState<Policy | null>(null)
  const [form, setForm] = useState<PolicyForm | null>(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    void api<Policy>('/admin/policy')
      .then((p) => {
        setPolicy(p)
        setForm(toForm(p))
      })
      .catch((e: Error) => setError(e.message || '정책을 불러오지 못했습니다.'))
  }, [])

  async function save() {
    if (!form) return
    setSaving(true)
    setError('')
    setSaved('')
    try {
      const keywords = form.escalate_keywords
        .split(/[,，\n]/)
        .map((k) => k.trim())
        .filter(Boolean)
      const next = await api<Policy>(
        '/admin/policy',
        jsonBody({
          auto_refund_limit: Number(form.auto_refund_limit) || 0,
          exchange_window_days: Number(form.exchange_window_days) || 0,
          coupon_max_amount: Number(form.coupon_max_amount) || 0,
          escalate_keywords: keywords,
          require_evidence: form.require_evidence,
        }),
      )
      setPolicy(next)
      setForm(toForm(next))
      setSaved('저장했습니다. 다음 문의 처리부터 guardrail에 적용됩니다.')
    } catch (e) {
      setError(e instanceof Error ? e.message : '저장에 실패했습니다.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <main>
      <div className="panel playbook-policy">
        <div className="panel-toolbar">
          <h3 style={{ margin: 0 }}>자동 처리 한도 (저장 시 백엔드 반영)</h3>
          {policy ? <span className="badge status-paid">v{policy.version}</span> : null}
        </div>
        {error ? <p className="empty-hint" style={{ color: 'var(--red)' }}>{error}</p> : null}
        {saved ? <p className="save-ok">{saved}</p> : null}
        {!form && !error ? <p className="empty-hint">불러오는 중…</p> : null}
        {form ? (
          <div className="policy-form">
            <label>
              자동 환불 한도 (원)
              <input
                className="field"
                type="number"
                min={0}
                value={form.auto_refund_limit}
                onChange={(e) => setForm({ ...form, auto_refund_limit: e.target.value })}
              />
            </label>
            <label>
              교환 가능 기간 (일)
              <input
                className="field"
                type="number"
                min={0}
                value={form.exchange_window_days}
                onChange={(e) => setForm({ ...form, exchange_window_days: e.target.value })}
              />
            </label>
            <label>
              쿠폰 상한 (원)
              <input
                className="field"
                type="number"
                min={0}
                value={form.coupon_max_amount}
                onChange={(e) => setForm({ ...form, coupon_max_amount: e.target.value })}
              />
            </label>
            <label className="policy-form-wide">
              사람 넘김 키워드 (쉼표 구분)
              <input
                className="field"
                value={form.escalate_keywords}
                onChange={(e) => setForm({ ...form, escalate_keywords: e.target.value })}
                placeholder="보상, 신고, 법적"
              />
            </label>
            <label className="policy-check">
              <input
                type="checkbox"
                checked={form.require_evidence}
                onChange={(e) => setForm({ ...form, require_evidence: e.target.checked })}
              />
              돈·재고 처리 시 근거 문서 필수
            </label>
            <div className="policy-form-actions">
              <button type="button" className="primary" disabled={saving} onClick={() => void save()}>
                {saving ? '저장 중…' : '정책 저장'}
              </button>
            </div>
          </div>
        ) : null}
        <p className="source-hint">
          저장하면 policy 버전이 올라가고, 이후 문의 플랜의 초록/노랑/빨강 판정에 바로 쓰입니다.
        </p>
      </div>

      <div className="playbook">
        {STATIC_SECTIONS.map((section) => (
          <section key={section.id} className="playbook-section">
            <header>
              <h3>{section.title}</h3>
              <p>{section.lead}</p>
            </header>
            <ul className="playbook-rules">
              {section.rules.map((rule) => (
                <li key={rule.title}>
                  <strong>{rule.title}</strong>
                  <span>{rule.body}</span>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </main>
  )
}
