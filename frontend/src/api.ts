const DEFAULT_TIMEOUT_MS = 60_000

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
    const res = await fetch(path, { ...init, signal: ctrl.signal })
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

export function parseJsonList<T>(raw: string | null | undefined, fallback: T[] = []): T[] {
  if (!raw) return fallback
  try {
    return JSON.parse(raw) as T[]
  } catch {
    return fallback
  }
}
