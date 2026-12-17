import type { Metrics } from '../types'

type Props = { metrics: Metrics | null }

export function MetricsView({ metrics }: Props) {
  if (!metrics) {
    return (
      <div className="panel">
        <h3>오늘 지표</h3>
        <p>불러오는 중…</p>
      </div>
    )
  }

  return (
    <div className="panel">
      <h3>오늘 지표</h3>
      <p>
        문의 {metrics.total_inquiries}건 · 자동 처리 {Math.round(metrics.auto_rate * 100)}% ·
        사람 넘김 {Math.round(metrics.escalation_rate * 100)}% · 평균 {metrics.avg_latency_ms}ms
      </p>
      <p>
        분류별:{' '}
        {Object.entries(metrics.by_category)
          .map(([k, v]) => `${k} ${v}건`)
          .join(' · ') || '없음'}
      </p>
    </div>
  )
}
