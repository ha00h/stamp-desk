import type { RiskLevel } from '../types'

export const RISK_LABEL: Record<RiskLevel, string> = {
  green: '자동 처리',
  yellow: '승인 대기',
  red: '담당자 확인',
}

export const CAT_LABEL: Record<string, string> = {
  delivery: '배송',
  exchange: '교환',
  refund: '환불',
  product: '상품',
  other: '기타',
}

export function formatWon(n: number) {
  return `${n.toLocaleString()}원`
}
