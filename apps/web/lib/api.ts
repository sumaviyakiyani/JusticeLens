export const API = process.env.NEXT_PUBLIC_API_URL as string
const KEY = 'jl_token'
export const tokenStore = {
  get: () => (typeof window === 'undefined' ? null : localStorage.getItem(KEY)),
  set: (t: string | null) => (t ? localStorage.setItem(KEY, t) : localStorage.removeItem(KEY)),
}
export class ApiError extends Error {
  constructor(public status: number, message: string, public retryAfterSeconds?: number) { super(message) }
}

const retryAfterSeconds = (value: string | null): number | undefined => {
  if (!value) return undefined
  if (/^\d+$/.test(value.trim())) {
    const seconds = Number(value)
    return Number.isSafeInteger(seconds) && seconds <= 86_400 ? seconds : undefined
  }
  const retryAt = Date.parse(value)
  const seconds = Number.isNaN(retryAt) ? undefined : Math.max(0, Math.ceil((retryAt - Date.now()) / 1000))
  return seconds !== undefined && seconds <= 86_400 ? seconds : undefined
}

const detailOf = (d: any): string => {
  if (!d) return 'Something went wrong.'
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d[0]?.msg ?? 'Check the information you entered.'
  if (typeof d === 'object' && typeof d.message === 'string') return d.message
  return 'Something went wrong.'
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; timeoutMs?: number } = {}): Promise<T> {
  const t = tokenStore.get()
  const controller = new AbortController()
  const timeoutMs = opts.timeoutMs ?? 30_000
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const r = await fetch(API + path, { method: opts.method ?? (opts.body ? 'POST' : 'GET'), headers: { ...(opts.body ? { 'Content-Type': 'application/json' } : {}), ...(t ? { Authorization: `Bearer ${t}` } : {}) }, body: opts.body ? JSON.stringify(opts.body) : undefined, signal: controller.signal })
    if (r.status === 204) return undefined as T
    const j = await r.json().catch(() => null)
    if (!r.ok) throw new ApiError(r.status, detailOf(j?.detail), retryAfterSeconds(r.headers.get('Retry-After')))
    return j
  } catch (e) {
    if (e instanceof ApiError) throw e
    if (controller.signal.aborted) throw new ApiError(0, `The request timed out after ${Math.round(timeoutMs / 1000)} seconds. Please try again.`)
    throw new ApiError(0, `Cannot reach the JusticeLens server at ${API}. Is the backend running?`)
  } finally {
    clearTimeout(timeout)
  }
}

export type Doc = { id: string; filename: string; status: string; page_count: number; ocr_used: boolean; warnings: string[]; text_preview: string }

export function uploadDocument(file: File, onProgress: (pct: number) => void): Promise<Doc> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest(), fd = new FormData(); fd.append('file', file)
    x.open('POST', API + '/api/documents/upload')
    const t = tokenStore.get(); if (t) x.setRequestHeader('Authorization', `Bearer ${t}`)
    x.upload.onprogress = e => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100))
    x.onerror = () => reject(new ApiError(0, `Cannot reach the JusticeLens server at ${API}. Is the backend running?`))
    x.onload = () => { let j: any = null; try { j = JSON.parse(x.responseText) } catch {} ; x.status < 300 ? resolve(j) : reject(new ApiError(x.status, detailOf(j?.detail))) }
    x.send(fd)
  })
}

export async function downloadReport(id: string, name: string) {
  const r = await fetch(`${API}/api/reports/${id}`, { headers: { Authorization: `Bearer ${tokenStore.get()}` } })
  if (!r.ok) throw new ApiError(r.status, 'The report could not be downloaded.')
  const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob()); a.download = name; a.click(); URL.revokeObjectURL(a.href)
}

export function saveText(text: string, name: string) {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' })); a.download = name; a.click(); URL.revokeObjectURL(a.href)
}
