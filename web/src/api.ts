export type Role = 'top' | 'bottom'
export type Status = 'verified' | 'needs-correction' | 'ai-generated'
export const labels = {
  verified: 'Verified',
  'needs-correction': 'Needs correction',
  'ai-generated': 'AI-generated',
}
export type Source = {
  id: string
  title: string
  instructor: string
  notes: string
}
export type Citation = { sourceId: string; startMs: number; endMs: number }
export type Excerpt = {
  originalAvailable?: boolean
  id: string
  status: 'queued' | 'running' | 'failed' | 'blocked' | 'completed' | 'canceled'
  error: string | null
  name: string
  startMs: number
  endMs: number
}
export type Step = {
  excerptId?: string | null
  cue: string
  detail: string
  stillId: string | null
  clipId: string | null
  citations: Citation[]
}
export type Draft = {
  name: string
  position: string
  role: Role
  tags: string[]
  steps: Step[]
  sources: Source[]
}
export type Card = Omit<Draft, 'sources' | 'steps'> & {
  id: string
  revision: number
  status: Status
  tested: boolean
}
export type Guide = Draft & Card
export type Filters = { q: string; position: string; role: string }
export const endpoint = '/api/techniques'
export async function request<T>(
  url: string,
  options?: RequestInit,
): Promise<T> {
  const response = await fetch(url, options)
  if (!response.ok) throw new Error(String(response.status))
  return response.json()
}
export function list(filters: Filters, signal: AbortSignal) {
  const query = new URLSearchParams(filters)
  if (!filters.role) query.delete('role')
  return request<Card[]>(endpoint + '?' + query, { signal })
}
export const getGuide = (id: string) =>
  request<Guide>(endpoint + '/' + encodeURIComponent(id))
function write(path: string, method: string, body: object) {
  return request<Guide>(endpoint + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}
export function save(draft: Draft, current?: Guide) {
  return current
    ? write('/' + current.id, 'PUT', { ...draft, revision: current.revision })
    : write('', 'POST', draft)
}
export function review(
  current: Guide,
  change: { status?: Status; tested?: boolean },
) {
  return write('/' + current.id + '/review', 'PATCH', {
    ...change,
    revision: current.revision,
  })
}
export function url(changes: Record<string, string>) {
  const params = new URLSearchParams(location.search)
  for (const [k, v] of Object.entries(changes))
    v ? params.set(k, v) : params.delete(k)
  return '/' + (params.size ? '?' + params : '')
}
