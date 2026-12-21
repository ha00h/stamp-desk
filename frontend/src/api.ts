import type { OperatorRequestResult, WriteDraftBody } from './types'

const DEFAULT_TIMEOUT_MS = 60_000
const API_BASE = String(import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

function apiUrl(path: string): string {
  return `${API_BASE}${path}`
}

type ApiOpts = RequestInit & { timeoutMs?: number }

export async function api<T = unknown>(path: string, opts?: ApiOpts): Promise<T> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, signal: outerSignal, ...init } = opts || {}
  const ctrl = new AbortController()
  const onOuterAbort = () => ctrl.abort()
  if (outerSignal) {
    if (outerSignal.aborted) ctrl.abort()
    else outerSignal.addEventListener('abort', onOuterAbort, { once: true })
  }
  const timer = window.setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(apiUrl(path), { ...init, signal: ctrl.signal })
    if (!res.ok) {
      const text = await res.text()
      throw new Error(text || res.statusText)
    }
    return res.json() as Promise<T>
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error(`요청 시간이 초과되었습니다(${Math.round(timeoutMs / 1000)}초). 잠시 후 다시 시도해 주세요.`)
    }
    throw err
  } finally {
    window.clearTimeout(timer)
    outerSignal?.removeEventListener('abort', onOuterAbort)
  }
}

export function jsonBody(data: unknown): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }
}

export function submitWriteDraft(body: WriteDraftBody) {
  return api<OperatorRequestResult>('/operator/write-drafts', jsonBody(body))
}

export type SseHandler = {
  onEvent: (event: string, data: unknown) => void
}

/** POST + SSE reader for /operator/chat/stream */
export async function apiSse(
  path: string,
  body: unknown,
  handler: SseHandler,
  opts?: { timeoutMs?: number; signal?: AbortSignal },
): Promise<void> {
  const timeoutMs = opts?.timeoutMs ?? DEFAULT_TIMEOUT_MS
  const ctrl = new AbortController()
  const onOuterAbort = () => ctrl.abort()
  if (opts?.signal) {
    if (opts.signal.aborted) ctrl.abort()
    else opts.signal.addEventListener('abort', onOuterAbort, { once: true })
  }
  const timer = window.setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(apiUrl(path), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      signal: ctrl.signal,
    })
    if (!res.ok) {
      const text = await res.text()
      throw new Error(text || res.statusText)
    }
    if (!res.body) throw new Error('스트림 응답이 없습니다.')
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''
    let eventName = 'message'
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      const parts = buf.split('\n')
      buf = parts.pop() || ''
      for (const line of parts) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim()
        } else if (line.startsWith('data:')) {
          const raw = line.slice(5).trim()
          try {
            handler.onEvent(eventName, JSON.parse(raw))
          } catch {
            handler.onEvent(eventName, raw)
          }
          eventName = 'message'
        } else if (line === '') {
          eventName = 'message'
        }
      }
    }
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error(
        `요청 시간이 초과되었습니다(${Math.round(timeoutMs / 1000)}초). 잠시 후 다시 시도해 주세요.`,
      )
    }
    throw err
  } finally {
    window.clearTimeout(timer)
    opts?.signal?.removeEventListener('abort', onOuterAbort)
  }
}

export function parseJsonList<T>(raw: string | null | undefined, fallback: T[] = []): T[] {
  if (!raw) return fallback
  try {
    return JSON.parse(raw) as T[]
  } catch {
    return fallback
  }
}
