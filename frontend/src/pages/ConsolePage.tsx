import { useCallback, useEffect, useState } from 'react'
import { api, jsonBody } from '../api'
import { Layout } from '../components/Layout'
import { AdminView } from '../views/AdminView'
import { AgentView } from '../views/AgentView'
import { InboxView } from '../views/InboxView'
import { InquiriesView } from '../views/InquiriesView'
import { OperatorView } from '../views/OperatorView'
import { OrdersView } from '../views/OrdersView'
import { ProductsView } from '../views/ProductsView'
import type { ConsoleView, InboxCard, Inventory, ShopInquiry, ShopOrder } from '../types'

export function ConsolePage() {
  const [view, setView] = useState<ConsoleView>('inbox')
  const [summary, setSummary] = useState('')
  const [cards, setCards] = useState<InboxCard[]>([])
  const [orders, setOrders] = useState<ShopOrder[] | null>(null)
  const [inventory, setInventory] = useState<Inventory | null>(null)
  const [inquiries, setInquiries] = useState<ShopInquiry[] | null>(null)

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

  const refreshOrders = useCallback(async () => {
    setOrders(await api<ShopOrder[]>('/admin/orders'))
  }, [])

  const refreshInquiries = useCallback(async () => {
    const r = await api<{ inquiries: ShopInquiry[] }>('/admin/inquiries')
    setInquiries(r.inquiries)
  }, [])

  useEffect(() => {
    void refreshInbox()
  }, [refreshInbox])

  useEffect(() => {
    if (view === 'orders') void refreshOrders()
    if (view === 'products') void refreshProducts()
    if (view === 'inquiries') void refreshInquiries()
  }, [view, refreshOrders, refreshProducts, refreshInquiries])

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
      {view === 'orders' && <OrdersView orders={orders} />}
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
      {view === 'inquiries' && (
        <InquiriesView
          inquiries={inquiries}
          onGoAgent={() => setView('chat')}
        />
      )}
      {view === 'operator' && <OperatorView />}
      {view === 'admin' && <AdminView onInboxRefresh={refreshInbox} />}
    </Layout>
  )
}
