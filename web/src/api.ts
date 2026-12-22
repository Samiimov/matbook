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
  videoId: string
  originalAvailable?: boolean
  id: string
  status: 'queued' | 'running' | 'failed' | 'blocked' | 'completed' | 'canceled'
  error: string | null
  name: string
  startMs: number
  endMs: number
}
export type Ref = { techniqueId: string; revision: number; stepIndex: number }
export type Variation = {
  label: string
  text: string
  basedOn: Ref[]
  excerptId: string | null
}
export type Step = {
  basedOn?: Ref[]
  teachers?: string[]
  variations?: Variation[]
  excerptId?: string | null
  uncertain?: string[]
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
  kind?: 'version' | 'combined'
  groupId?: string | null
  versionCount?: number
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

export type Mode = 'local-only' | 'transcript-only' | 'transcript-stills'
export const modeLabels: Record<Mode, string> = {
  'transcript-stills': 'Transcript + stills',
  'transcript-only': 'Transcript only',
  'local-only': 'Local only',
}
export type Video = {
  id: string
  name: string
  folder: string
  mode: Mode
  modeFrom: string | null
  status: 'analyzed' | 'active' | null
}
export type Setting = { path: string; mode: Mode }
export type AnalysisStatus =
  | 'preparing'
  | 'waiting'
  | 'transcribing'
  | 'analyzing'
  | 'creating-media'
  | 'done'
  | 'failed'
  | 'blocked'
  | 'canceled'
export const analysisLabels: Record<AnalysisStatus, string> = {
  preparing: 'Preparing',
  waiting: 'Waiting for your computer',
  transcribing: 'Transcribing',
  analyzing: 'Analyzing',
  'creating-media': 'Creating media',
  done: 'Done',
  failed: 'Failed',
  blocked: 'Blocked',
  canceled: 'Canceled',
}
export const activeAnalysis: AnalysisStatus[] = [
  'preparing',
  'waiting',
  'transcribing',
  'analyzing',
  'creating-media',
]
export type Analysis = {
  id: string
  ai?: 'codex' | 'claude'
  kind?:
    'section' | 'chart' | 'essay' | 'question' | 'titles' | 'pick' | 'search'
  targetId?: string | null
  name: string
  startMs: number
  endMs: number
  instructor: string
  focus: string
  mode: Mode
  status: AnalysisStatus
  error: string | null
  drafts: string[]
  createdAt: string
}
export function send<T>(url: string, method: string, body?: object) {
  return request<T>(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}
/** Error message from a failed request, preferring the server's explanation. */
export async function explain(response: Response, fallback: string) {
  try {
    const body = await response.json()
    return typeof body.detail === 'string' ? body.detail : fallback
  } catch {
    return fallback
  }
}
export function clock(ms: number) {
  return `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
}
/** Same sampling rule as the server: every max(10 s, length/24), at most 24. */
export function stillCount(lengthMs: number) {
  const step = Math.max(10000, Math.ceil(lengthMs / 24))
  return Math.min(24, Math.ceil(lengthMs / step))
}

export type Group = {
  id: string
  name: string
  role: Role
  versions: Guide[]
  combined: Guide | null
  stale: boolean
  newVersions: number
  writing: boolean
  lastError: string | null
  notes: string | null
}
/** Instructor (or video) per version; repeated instructors get their video added. */
export function teacherLabels(versions: Guide[]) {
  const base = versions.map((v) => {
    const s = v.sources[0]
    return {
      id: v.id,
      label: s?.instructor?.trim() || s?.title || 'Your guide',
      title: s?.title ?? '',
    }
  })
  const counts = new Map<string, number>()
  base.forEach((b) => counts.set(b.label, (counts.get(b.label) ?? 0) + 1))
  return new Map(
    base.map((b) => [
      b.id,
      (counts.get(b.label) ?? 0) > 1 && b.title
        ? `${b.label} · ${b.title}`
        : b.label,
    ]),
  )
}
