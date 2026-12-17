import { useCallback, useEffect, useState } from 'react'
import { api, jsonBody } from '../api'
import { Layout } from '../components/Layout'
import { AdminView } from '../views/AdminView'
import { AgentView } from '../views/AgentView'
import { InboxView } from '../views/InboxView'
import { MetricsView } from '../views/MetricsView'
import { OperatorView } from '../views/OperatorView'
import { ProductsView } from '../views/ProductsView'
import type { ConsoleView, InboxCard, Inventory, Metrics } from '../types'

export function ConsolePage() {
  const [view, setView] = useState<ConsoleView>('inbox')
  const [summary, setSummary] = useState('')
  const [cards, setCards] = useState<InboxCard[]>([])
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [inventory, setInventory] = useState<Inventory | null>(null)

  const refreshInbox = useCallback(async () => {
    const [list, s] = await Promise.all([
      api<InboxCard[]>('/inbox'),
      api<{ summary: string }>('/metrics/summary'),
    ])
    setCards(list)
    setSummary(s.summary)
  }, [])

  const refreshProducts = useCallback(async () => {
    setInventory(await api<Inventory>('/admin/inventory'))
  }, [])

  const refreshMetrics = useCallback(async () => {
    setMetrics(await api<Metrics>('/metrics/daily'))
  }, [])

  useEffect(() => {
    void refreshInbox()
  }, [refreshInbox])

  useEffect(() => {
    if (view === 'metrics') void refreshMetrics()
    if (view === 'products') void refreshProducts()
  }, [view, refreshMetrics, refreshProducts])

  async function decide(planId: string, decision: 'approve' | 'reject' | 'edit') {
    await api(
      `/plans/${planId}/${decision}`,
      jsonBody({
        approver: '상담원',
        idempotency_key: `${planId}-${decision}-${Date.now()}`,
        edit_note: decision === 'edit' ? '상담원 수정' : null,
      }),
    )
    await refreshInbox()
  }

  return (
    <Layout view={view} summary={summary} onChangeView={setView}>
      {view === 'inbox' && <InboxView cards={cards} onDecide={decide} />}
      {view === 'chat' && <AgentView onDecide={decide} onRefresh={refreshInbox} />}
      {view === 'metrics' && <MetricsView metrics={metrics} />}
      {view === 'products' && (
        <ProductsView
          inventory={inventory}
          onAdjust={async (id, delta) => {
            await api(`/admin/products/${id}/stock`, jsonBody({ delta }))
            await refreshProducts()
          }}
          onCreate={async (name, price, stock) => {
            await api('/admin/products', jsonBody({ name, price, stock }))
            await refreshProducts()
          }}
        />
      )}
      {view === 'operator' && <OperatorView onDecide={decide} />}
      {view === 'admin' && <AdminView onInboxRefresh={refreshInbox} />}
    </Layout>
  )
}
