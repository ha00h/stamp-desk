export type RiskLevel = 'green' | 'yellow' | 'red'

export type InboxCard = {
  id: string
  channel: string
  customer_ref: string
  body: string
  category: string | null
  status: string
  plan_id: string
  risk_level: RiskLevel
  risk_reasons: string
  reply_draft: string
  actions: string
  decision?: string | null
  approver?: string | null
  decided_at?: string | null
}

export type Metrics = {
  total_inquiries: number
  by_risk: Record<string, number>
  decisions: Record<string, number>
  auto_rate: number
  approval_rate: number
  edit_rate: number
  escalation_rate: number
  guardrail_block_rate: number
  avg_latency_ms: number
  by_model: Record<string, number>
  by_category: Record<string, number>
}

export type Product = {
  id: string
  name: string
  price: number
  stock: number
  players_min?: number
  players_max?: number
  play_time?: number
  weight?: number
  category: string
}

export type Inventory = {
  products: Product[]
  low_stock: Product[]
  out_of_stock: Product[]
}

export type OperatorProductRow = {
  id: string
  name?: string
  price?: number
  stock?: number
  category?: string
  visible?: number
}

export type OperatorChange = {
  field: string
  label: string
  before: string | number | null
  after: string | number | null
}

export type OperatorDiff = {
  product: string
  action: string
  changes: OperatorChange[]
  warning?: string
}

export type OperatorPending = {
  intent: string
  slots: Record<string, unknown>
  draft?: boolean
  suggest?: { query?: string; candidates?: string[] }
}

export type DraftField = {
  key: string
  label: string
  type: 'text' | 'number' | string
  required?: boolean
  placeholder?: string
  hint?: string
}

export type InquiryDraftContext = {
  id?: string
  title?: string
  customer_ref?: string
  created_at?: string
  body?: string
  status?: string
  answer?: string
}

export type OperatorDraft = {
  intent: string
  slots: Record<string, unknown>
  missing: string[]
  fields: DraftField[]
  inquiry?: InquiryDraftContext | null
}

export type OperatorRequestBody = {
  name: string
  price: number
  stock: number
  category?: string
  description?: string
  channel?: string
}

export type OperatorRequestResult = {
  inquiry_id: string | null
  plan: {
    id: string
    reply_draft: string
    risk_level: RiskLevel
    risk_reasons: string
    actions: string
  }
  preview: Record<string, unknown>
  result?: OperatorChatResult
}

export type WriteDraftBody = {
  intent: string
  args: Record<string, unknown>
  text?: string
}

export type OperatorChatResult = {
  ok: boolean
  mode?: 'read' | 'write' | 'ask' | 'help'
  intent?: string
  topic?: string
  message?: string
  tool?: string
  args?: {
    name: string
    product_name?: string
    price?: number
    stock?: number
    delta?: number
    category?: string
    description?: string
    image_url?: string
    new_name?: string
  }
  plan_id?: string
  risk_level?: RiskLevel
  domain?: string
  products?: OperatorProductRow[]
  rows?: Record<string, unknown>[]
  columns?: string[]
  low_stock?: OperatorProductRow[]
  out_of_stock?: OperatorProductRow[]
  diff?: OperatorDiff
  missing_slots?: string[]
  draft?: OperatorDraft | null
  pending?: OperatorPending | null
  think?: string[]
  trace?: {
    branch: string
    intent: string
    source: string
    decision?: string
    domain?: string
  }
}

export type ChatHistoryTurn = {
  role: 'user' | 'assistant'
  content: string
}

export type ConsoleView =
  | 'inbox'
  | 'chat'
  | 'orders'
  | 'products'
  | 'inquiries'
  | 'operator'
  | 'admin'

export type ShopOrder = {
  id: string
  customer_ref: string
  product_id: string | null
  product_name?: string | null
  amount: number
  status: string
  tracking_no: string | null
  ordered_at: string | null
}

export type ShopInquiry = {
  id: string
  customer_ref: string
  title: string
  body: string
  status: string
  answer: string | null
  created_at: string | null
  channel?: string | null
}
