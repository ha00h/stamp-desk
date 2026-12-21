/** Inline SVG nav icons — currentColor inherits from button. */
type IconProps = { className?: string }

export function IconInbox({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M4 8.5 12 3l8 5.5V19a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8.5Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M4 10h5.2a2.8 2.8 0 0 0 5.6 0H20" stroke="currentColor" strokeWidth="1.7" />
    </svg>
  )
}

export function IconAgent({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M4.5 7.2A3.2 3.2 0 0 1 7.7 4h8.6A3.2 3.2 0 0 1 19.5 7.2v6.1a3.2 3.2 0 0 1-3.2 3.2h-4.1L7.6 20.1a.7.7 0 0 1-1.15-.55v-3.05H7.7A3.2 3.2 0 0 1 4.5 13.3V7.2Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path
        d="M8.4 9.2h7.2M8.4 12.2h4.8"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
    </svg>
  )
}

export function IconOrders({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M7 4h10l1.2 14.2a1.5 1.5 0 0 1-1.5 1.6H7.3a1.5 1.5 0 0 1-1.5-1.6L7 4Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M9 8h6M9 12h6M9 16h4" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

export function IconProducts({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M4.5 8.5 12 4l7.5 4.5v9L12 22l-7.5-4.5v-9Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M12 12v10M4.5 8.5 12 12l7.5-3.5" stroke="currentColor" strokeWidth="1.7" />
    </svg>
  )
}

export function IconPlaybook({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M6 4.5h10.5A2.5 2.5 0 0 1 19 7v12.5H8A2 2 0 0 0 6 21.5v-17Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M6 4.5A2 2 0 0 0 4 6.5v13A2 2 0 0 1 6 17.5" stroke="currentColor" strokeWidth="1.7" />
      <path d="M9.5 9h6M9.5 12.5h6M9.5 16h4" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

export function IconShop({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M4 9.5 5.5 5h13L20 9.5M5 9.5V19a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M9.5 20v-5.5h5V20" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
    </svg>
  )
}

export function IconSettings({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="3" stroke="currentColor" strokeWidth="1.7" />
      <path
        d="M12 3.5v2.2M12 18.3v2.2M4.8 6.5l1.6 1.5M17.6 16l1.6 1.5M3.5 12h2.2M18.3 12h2.2M4.8 17.5l1.6-1.5M17.6 8l1.6-1.5"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
    </svg>
  )
}

export function IconPlus({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="8.5" stroke="currentColor" strokeWidth="1.7" strokeDasharray="3 2.5" />
      <path d="M12 8.5v7M8.5 12h7" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

export function IconInquiries({ className }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M5 6.5A2.5 2.5 0 0 1 7.5 4h9A2.5 2.5 0 0 1 19 6.5v7a2.5 2.5 0 0 1-2.5 2.5H10l-3.8 3.2a.6.6 0 0 1-1 .46V16H7.5A2.5 2.5 0 0 1 5 13.5v-7Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M8.5 9h7M8.5 12h4.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  )
}

export const NAV_ICONS = {
  inbox: IconInbox,
  chat: IconAgent,
  orders: IconOrders,
  products: IconProducts,
  inquiries: IconInquiries,
  operator: IconPlaybook,
  admin: IconSettings,
  shop: IconShop,
  plus: IconPlus,
} as const
