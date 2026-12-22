import { useEffect, useState } from 'react'
import { aiNames, type Ai } from './AiChoice'
import {
  type Analysis,
  activeAnalysis,
  analysisLabels,
  clock,
  getGuide,
  modeLabels,
  send,
  request,
  url,
} from './api'

function DraftLink({ id }: { id: string }) {
  const [name, setName] = useState('AI draft')
  useEffect(() => {
    getGuide(id)
      .then((g) => setName(g.name))
      .catch(() => setName('Removed draft'))
  }, [id])
  return <a href={url({ view: '', guide: id })}>{name}</a>
}

type Run = {
  id: string
  name: string
  status: string
  error: string | null
  drafts: string[]
  progress: number | null
  sections: number
  settled: number
}
type Job = {
  id: string
  path: string
  focus: string
  status: 'active' | 'paused' | 'done' | 'canceled'
  pausedUntil: string | null
  ai?: Ai
  live: string | null
  liveSince: string | null
  etaMs: number | null
  runs: Run[]
}
type Event = {
  id: number
  at: string
  kind: string
  message: string
  data: { until?: string } | null
  video: string | null
}

const hhmm = (iso: string) =>
  new Date(iso).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })

function elapsed(iso: string) {
  const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

function left(ms: number) {
  const minutes = Math.max(1, Math.round(ms / 60000))
  return minutes < 60
    ? `~${minutes} min left`
    : `~${Math.floor(minutes / 60)} h ${minutes % 60} min left`
}

const problemKinds = ['failed', 'blocked', 'limit', 'retrying']

/** The request's activity, newest first; refreshed while open and active. */
function Activity({ id, active }: { id: string; active: boolean }) {
  const [open, setOpen] = useState(active)
  const [events, setEvents] = useState<Event[]>([])
  const [tick, setTick] = useState(0)
  useEffect(() => {
    if (!open) return
    let live = true
    const after = events[0]?.id
    request<Event[]>(
      `/api/requests/${id}/events` + (after ? `?after=${after}` : ''),
    )
      .then(
        (newer) =>
          live && newer.length && setEvents((old) => [...newer, ...old]),
      )
      .catch(() => undefined)
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, tick, id])
  useEffect(() => {
    if (!open || !active) return
    const timer = setInterval(() => setTick((t) => t + 1), 2000)
    return () => clearInterval(timer)
  }, [open, active])
  return (
    <details
      open={open}
      onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}
      data-testid="activity"
    >
      <summary>Activity</summary>
      {open && events.length === 0 && <p>No activity yet.</p>}
      <ol className="activity">
        {events.map((e, i) => {
          // Name the video whenever it changes, so folder timelines stay readable.
          const video =
            e.video && e.video !== events[i - 1]?.video
              ? e.video.split('/').pop()
              : null
          const [main, ...details] = e.message
            .replace(/waiting until \S+$/, () =>
              e.data?.until ? `waiting until ${hhmm(e.data.until)}` : 'waiting',
            )
            .split(' · ')
          return (
            <li
              key={e.id}
              className={problemKinds.includes(e.kind) ? 'problem' : ''}
            >
              <time dateTime={e.at}>{hhmm(e.at)}</time>
              <span>
                {video && <b className="video">{video}</b>}
                {main}
                {details.map((d) => (
                  <small key={d}>{d}</small>
                ))}
              </span>
            </li>
          )
        })}
      </ol>
    </details>
  )
}
const runLabels: Record<string, string> = {
  queued: 'Queued',
  transcribing: 'Transcribing',
  transcribed: 'Transcribed',
  analyzing: 'Analyzing',
  done: 'Done',
  blocked: 'Blocked',
  failed: 'Failed',
  canceled: 'Canceled',
  skipped: 'Skipped',
}
const finished = ['done', 'blocked', 'failed', 'canceled', 'skipped']

function runDetail(r: Run) {
  if (r.status === 'transcribing') return `Transcribing ${r.progress ?? 0}%`
  if (r.status === 'analyzing') return `Section ${r.settled} of ${r.sections}`
  return runLabels[r.status] ?? r.status
}

function RequestCard({ job, act }: { job: Job; act: (path: string) => void }) {
  const runs = job.runs.filter((r) => r.status !== 'skipped')
  const done = runs.filter((r) => finished.includes(r.status)).length
  const current = runs.find((r) => !finished.includes(r.status))
  const drafts = job.runs.reduce((n, r) => n + r.drafts.length, 0)
  const paused =
    job.status === 'active' &&
    job.pausedUntil &&
    Date.parse(job.pausedUntil) > Date.now()
  const label =
    job.status === 'active'
      ? current
        ? 'Working'
        : 'Finishing'
      : job.status[0].toUpperCase() + job.status.slice(1)
  const failedSections = job.runs.some((r) => r.error?.startsWith('Section'))
  return (
    <article data-testid="request">
      <div className="row spread">
        <b>{label}</b>
        <small>
          {aiNames[job.ai ?? 'codex']} · {drafts}{' '}
          {drafts === 1 ? 'draft' : 'drafts'}
        </small>
      </div>
      <h2>{job.path}</h2>
      <p>
        Video {Math.min(done + (current ? 1 : 0), runs.length)} of {runs.length}
        {current &&
          ` · ${current.name.split('/').pop()}: ${runDetail(current)}`}
      </p>
      {paused && (
        <p className="problem">
          Waiting for the {aiNames[job.ai ?? 'codex']} limit to reset (next try{' '}
          {new Date(job.pausedUntil!).toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit',
          })}
          )
        </p>
      )}
      {job.live && (
        <p className="live" data-testid="live">
          {job.live}
          {job.liveSince && ` (${elapsed(job.liveSince)})`}
          {job.etaMs !== null && <small> · {left(job.etaMs)}</small>}
        </p>
      )}
      {job.focus && <p>Focus: {job.focus}</p>}
      <Activity id={job.id} active={job.status === 'active'} />
      <details>
        <summary>Videos</summary>
        {job.runs.map((r) => (
          <div key={r.id} className="run">
            <b>{runDetail(r)}</b> {r.name}
            {r.error && (
              <small className={r.status === 'done' ? '' : 'problem'}>
                {' '}
                · {r.error}
              </small>
            )}
            {r.drafts.length > 0 && (
              <div className="row">
                {r.drafts.map((d) => (
                  <DraftLink key={d} id={d} />
                ))}
              </div>
            )}
          </div>
        ))}
      </details>
      <div className="row">
        {job.status === 'active' && (
          <button onClick={() => act(`/api/requests/${job.id}/pause`)}>
            Pause
          </button>
        )}
        {job.status === 'paused' && (
          <button onClick={() => act(`/api/requests/${job.id}/resume`)}>
            Resume
          </button>
        )}
        {['active', 'paused'].includes(job.status) && (
          <button onClick={() => act(`/api/requests/${job.id}/cancel`)}>
            Cancel
          </button>
        )}
        {failedSections && (
          <button onClick={() => act(`/api/requests/${job.id}/retry-failed`)}>
            Retry failed sections
          </button>
        )}
      </div>
    </article>
  )
}

export function Analyses() {
  const [items, setItems] = useState<Analysis[]>()
  const [jobs, setJobs] = useState<Job[]>()
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const busy =
    items?.some((a) => activeAnalysis.includes(a.status)) ||
    jobs?.some((j) => j.status === 'active')
  useEffect(() => {
    let live = true
    Promise.all([
      request<Analysis[]>('/api/analyses'),
      request<Job[]>('/api/requests'),
    ])
      .then(([list, requests]) => {
        if (live) {
          setItems(list)
          setJobs(requests)
          setError('')
        }
      })
      .catch(() => live && setError('Cannot load analyses. Retrying…'))
    return () => {
      live = false
    }
  }, [tick])
  useEffect(() => {
    if (!busy && items) return
    const timer = setTimeout(() => setTick((t) => t + 1), 2000)
    return () => clearTimeout(timer)
  }, [busy, items, tick])
  async function post(path: string) {
    try {
      await send(path, 'POST')
    } catch {
      setError('Could not update the analysis. Try again.')
    }
    setTick((t) => t + 1)
  }
  async function act(a: Analysis, action: 'cancel' | 'retry') {
    try {
      await send(`/api/analyses/${a.id}/${action}`, 'POST')
    } catch {
      setError(`Could not ${action}. Try again.`)
    }
    setTick((t) => t + 1)
  }
  return (
    <>
      <h1>Analyses</h1>
      <p>
        Start new analyses from <a href={url({ view: 'videos' })}>Videos</a> or{' '}
        <a href={url({ view: 'chapters' })}>Chapters</a>. Drafts appear when
        each video or selected section is finished. Similar techniques are
        collected under <a href={url({ view: 'duplicates' })}>Duplicates</a>.
      </p>
      {error && <p role="alert">{error}</p>}
      {jobs?.map((job) => (
        <RequestCard key={job.id} job={job} act={post} />
      ))}
      {!!items?.length && <h2>Sections and instructionals</h2>}
      {items?.length === 0 && jobs?.length === 0 && <p>No analyses yet.</p>}
      {items?.map((a) => (
        <article key={a.id} data-testid="analysis">
          <div className="row spread">
            <b>{analysisLabels[a.status]}</b>
            <small>
              {aiNames[a.ai ?? 'codex']} · {modeLabels[a.mode]}
            </small>
          </div>
          <h2>{a.name}</h2>
          {a.kind === 'pick' || a.kind === 'search' ? (
            <a className="original" href="/">
              Open Find help
            </a>
          ) : a.kind === 'titles' ? (
            <a className="original" href={url({ view: 'chapters' })}>
              Open Chapters
            </a>
          ) : a.kind && a.kind !== 'section' ? (
            <a
              className="original"
              href={
                url({
                  view: 'instructionals',
                  instructional: a.targetId ?? '',
                }) +
                ('#' + a.kind)
              }
            >
              {
                {
                  chart: 'Open flow chart',
                  essay: 'Open essay',
                  question: 'Open questions',
                }[a.kind]
              }
            </a>
          ) : (
            <small>
              {clock(a.startMs)}–{clock(a.endMs)}
              {a.instructor && ' · ' + a.instructor}
            </small>
          )}
          {a.focus && <p>Focus: {a.focus}</p>}
          {a.error && (
            <p className={a.status === 'done' ? '' : 'problem'}>
              {a.status === 'done' ? 'Notes: ' : ''}
              {a.error}
            </p>
          )}
          {a.drafts.length > 0 && (
            <div className="row">
              {a.drafts.map((d) => (
                <DraftLink key={d} id={d} />
              ))}
            </div>
          )}
          <div className="row">
            {activeAnalysis.includes(a.status) && (
              <button onClick={() => act(a, 'cancel')}>Cancel</button>
            )}
            {['failed', 'blocked', 'canceled'].includes(a.status) && (
              <button onClick={() => act(a, 'retry')}>Retry</button>
            )}
          </div>
        </article>
      ))}
    </>
  )
}
