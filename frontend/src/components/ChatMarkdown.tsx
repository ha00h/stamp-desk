import type { ReactNode } from 'react'

/** Remove leftover md markers so users never see raw ** or * */
function stripMarkers(text: string): string {
  return text
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/(^|[^*\w])\*([^*\n]+)\*(?!\*)/g, '$1$2')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*/g, '')
    .replace(/(^|\s)\*(?=\s|$)/g, '$1')
}

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g
  let last = 0
  let m: RegExpExecArray | null
  let i = 0
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) {
      nodes.push(stripMarkers(text.slice(last, m.index)))
    }
    const token = m[0]
    if (token.startsWith('**') && token.endsWith('**')) {
      nodes.push(<strong key={`${keyPrefix}-b${i++}`}>{token.slice(2, -2)}</strong>)
    } else if (token.startsWith('*') && token.endsWith('*')) {
      nodes.push(<em key={`${keyPrefix}-i${i++}`}>{token.slice(1, -1)}</em>)
    } else if (token.startsWith('`') && token.endsWith('`')) {
      nodes.push(<code key={`${keyPrefix}-c${i++}`}>{token.slice(1, -1)}</code>)
    } else {
      nodes.push(stripMarkers(token))
    }
    last = m.index + token.length
  }
  if (last < text.length) nodes.push(stripMarkers(text.slice(last)))
  return nodes.length ? nodes : [stripMarkers(text)]
}

/** Turn jammed "- **a** - **b**" one-liners into real list lines. */
function normalizeChatText(text: string): string {
  let t = (text || '').replace(/\r\n/g, '\n').trim()
  // " - **" or ' - "' often means a new bullet jammed on one line
  t = t.replace(/\s+-\s+(?=\*\*|["“])/g, '\n- ')
  // Leading lonely "-" with space then content already ok
  return t
}

/**
 * Chat text renderer: lists, bold/italic when present; always strips raw md markers.
 */
export function ChatMarkdown({ text }: { text: string }) {
  const raw = normalizeChatText(text)
  if (!raw) return null

  const lines = raw.split('\n')
  const blocks: ReactNode[] = []
  let listItems: string[] = []
  let para: string[] = []
  let bi = 0

  const flushPara = () => {
    if (!para.length) return
    const body = para.join(' ').trim()
    para = []
    if (!body) return
    blocks.push(
      <p key={`p${bi++}`} className="chat-md-p">
        {renderInline(body, `p${bi}`)}
      </p>,
    )
  }

  const flushList = () => {
    if (!listItems.length) return
    const items = listItems
    listItems = []
    blocks.push(
      <ul key={`ul${bi++}`} className="chat-md-ul">
        {items.map((item, idx) => (
          <li key={idx}>{renderInline(item.trim(), `li${bi}-${idx}`)}</li>
        ))}
      </ul>,
    )
  }

  for (const line of lines) {
    const bullet = line.match(/^\s*[-*•]\s+(.+)$/)
    if (bullet) {
      flushPara()
      listItems.push(bullet[1])
      continue
    }
    if (!line.trim()) {
      flushList()
      flushPara()
      continue
    }
    flushList()
    para.push(line.trim())
  }
  flushList()
  flushPara()

  return <div className="chat-md">{blocks}</div>
}
