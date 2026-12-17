import { useEffect, useState } from 'react'
import { api, jsonBody } from '../api'

type Props = {
  onInboxRefresh: () => void
}

export function AdminView({ onInboxRefresh }: Props) {
  const [info, setInfo] = useState('불러오는 중…')

  async function load() {
    const [tenant, channels, audit, policy] = await Promise.all([
      api('/admin/tenant'),
      api('/admin/channels'),
      api<Array<{ created_at: string; actor: string; event: string }>>('/admin/audit'),
      api('/admin/policy'),
    ])
    setInfo(
      [
        '테넌트',
        JSON.stringify(tenant, null, 2),
        '',
        '채널 연결 상태',
        JSON.stringify(channels, null, 2),
        '',
        '정책',
        JSON.stringify(policy, null, 2),
        '',
        '감사 로그',
        audit
          .slice(0, 20)
          .map((a) => `${a.created_at} ${a.actor} ${a.event}`)
          .join('\n'),
      ].join('\n'),
    )
  }

  useEffect(() => {
    void load()
  }, [])

  async function burst(n: number) {
    await api('/simulator/burst', jsonBody({ count: n }))
    await api('/pipeline/run?limit=200', { method: 'POST' })
    onInboxRefresh()
  }

  async function demoPrepare() {
    await api('/demo/prepare', { method: 'POST' })
    onInboxRefresh()
  }

  async function runPipeline() {
    await api('/pipeline/run?limit=200', { method: 'POST' })
    onInboxRefresh()
  }

  return (
    <>
      <div className="panel">
        <h3>데모 도구</h3>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className="primary" onClick={() => burst(12)}>
            밤사이 문의 받기 (12건)
          </button>
          <button onClick={() => burst(100)}>폭주 모드 (100건)</button>
          <button onClick={runPipeline}>AI 처리안 만들기</button>
          <button onClick={demoPrepare}>데모 준비 (초기화+카드 생성)</button>
        </div>
      </div>
      <div className="panel">
        <pre style={{ whiteSpace: 'pre-wrap', margin: 0, fontSize: 13 }}>{info}</pre>
      </div>
    </>
  )
}
