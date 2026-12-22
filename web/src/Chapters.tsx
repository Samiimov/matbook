import { useEffect, useRef, useState } from 'react'
import {
  activeAnalysis,
  analysisLabels,
  request,
  send,
  url,
  type Video,
} from './api'
import {
  ChapterAnalysis,
  stamp,
  useChapterHistory,
  type Selection,
} from './ChapterAnalysis'

import { CleanTitles, TitleReview, useTitles } from './CleanTitles'
import { aiNames } from './AiChoice'
import { VideoPreview } from './VideoPreview'
import { InstructionalDialog, type NewPart } from './InstructionalDialog'

const endpoint = '/api/indexing'
type Chapter = {
  title: string
  startMs: number
  origin: string
  cardMs?: number
  contentMs?: number
  raw?: string
  image?: boolean
}
type Entry = {
  id: string
  name: string
  revision: number
  durationMs: number
  status: string
  stage: string
  error: string | null
  chapters: Chapter[]
  candidates: Chapter[]
  edited: boolean
  review: boolean
  profile: string | null
}
type Profile = { name: string; version: number; count: number }
const active = ['queued', 'running', 'paused']
const OPEN_KEY = 'matbook.chapters.open'
function savedOpen() {
  try {
    const value = JSON.parse(localStorage.getItem(OPEN_KEY) ?? '[]')
    return new Set<string>(Array.isArray(value) ? value : [])
  } catch {
    return new Set<string>()
  }
}
const folderOf = (name: string) => name.split('/').slice(0, -1).join('/')
const inside = (name: string, folder: string) =>
  !folder || name.startsWith(folder + '/')
function folderOptions(items: Entry[]) {
  const counts = new Map<string, number>()
  for (const item of items) {
    const parts = folderOf(item.name).split('/').filter(Boolean)
    for (let i = 1; i <= parts.length; i++) {
      const path = parts.slice(0, i).join('/')
      counts.set(path, (counts.get(path) ?? 0) + 1)
    }
  }
  return [...counts]
    .sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }))
    .map(([path, count]) => ({ path, count }))
}
const actions: Record<string, string[]> = {
  queued: ['Pause', 'Cancel'],
  running: ['Pause', 'Cancel'],
  paused: ['Resume', 'Cancel'],
  failed: ['Retry'],
  blocked: ['Retry'],
  canceled: ['Retry'],
}

export function IndexPreview({
  videos,
  close,
  reindex = false,
}: {
  videos: Pick<Video, 'id' | 'name'>[]
  close: () => void
  reindex?: boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [existing, setExisting] = useState<Entry[]>()
  const [profiles, setProfiles] = useState<Profile[]>([])
  const [profile, setProfile] = useState('')
  const [again, setAgain] = useState(reindex)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    dialog.current?.showModal()
    Promise.all([
      request<Entry[]>(endpoint),
      request<Profile[]>(endpoint + '/profiles'),
    ])
      .then(([items, options]) => {
        setExisting(items)
        setProfiles(options)
      })
      .catch(() => setError('Cannot load the queue. Close and try again.'))
  }, [])
  const byId = new Map(existing?.map((item) => [item.id, item]))
  const selection = videos.map((video) => {
    const item = byId.get(video.id)
    const skip =
      item && active.includes(item.status)
        ? 'Already queued'
        : item?.revision && !again
          ? 'Already indexed'
          : ''
    return { ...video, skip }
  })
  const ids = selection.filter((item) => !item.skip).map((item) => item.id)
  async function queue() {
    setBusy(true)
    try {
      await send(endpoint, 'POST', {
        ids,
        again,
        profile: profile || null,
        version: profiles.find((p) => p.name === profile)?.version,
      })
      location.href = '/?view=chapters'
    } catch {
      setError(
        'Could not queue these videos. Reload to check for changed sources or profiles.',
      )
      setBusy(false)
    }
  }
  return (
    <dialog ref={dialog} onCancel={close} aria-label="Index videos">
      <h2>Basic indexing</h2>
      <p>
        Find chapters, read title cards and cache thumbnails locally. Nothing
        leaves this computer. No transcription or AI analysis.
      </p>
      {!existing && !error && <p>Checking the queue…</p>}
      {existing && (
        <>
          <label>
            Detection profile
            <select
              value={profile}
              onChange={(e) => setProfile(e.target.value)}
            >
              <option value="">Automatic · learn per video</option>
              {profiles.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.name} · v{p.version} · {p.count} examples
                </option>
              ))}
            </select>
          </label>
          {selection.some((v) => byId.get(v.id)?.revision) && (
            <label className="row">
              <input
                type="checkbox"
                checked={again}
                onChange={(e) => setAgain(e.target.checked)}
              />
              Reindex completed videos · keep my edits
            </label>
          )}
          <p>
            {ids.length} selected · {videos.length - ids.length} skipped
          </p>
          <ul className="index-list">
            {selection.map((v) => (
              <li key={v.id}>
                {v.name} {v.skip && <strong>· {v.skip}</strong>}
              </li>
            ))}
          </ul>
          <small>
            Allow roughly {(ids.length * 0.5).toFixed(1)} MB for {ids.length}{' '}
            one-hour videos with ten chapters each. Actual storage varies. Only
            thumbnails and index data are saved.
          </small>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="row">
        <button
          disabled={!existing || !ids.length || busy}
          className="dark"
          onClick={queue}
        >
          Queue {ids.length} video{ids.length === 1 ? '' : 's'}
        </button>
        <button onClick={close}>Cancel</button>
      </div>
    </dialog>
  )
}

function parse(value: string) {
  if (!/^\d+:[0-5]\d(\.\d{1,3})?$/.test(value)) return NaN
  const [minutes, seconds] = value.split(':').map(Number)
  return minutes * 60000 + Math.round(seconds * 1000)
}

function ChapterEditor({
  item,
  close,
  saved,
}: {
  item: Entry
  close: () => void
  saved: () => void
}) {
  const rows = (items: Chapter[]) =>
    items.map((c) => ({ title: c.title, time: stamp(c.startMs) }))
  const [draft, setDraft] = useState(() => rows(item.chapters))
  const [message, setMessage] = useState('')
  const [profile, setProfile] = useState(item.profile ?? '')
  const [sample, setSample] = useState('0:00')
  const [busy, setBusy] = useState(false)
  const player = useRef<HTMLVideoElement>(null)
  const markers = draft.map((row) => ({
    title: row.title.trim(),
    startMs: parse(row.time),
  }))
  const valid = markers.every(
    ({ title, startMs }, i) =>
      title &&
      startMs < item.durationMs &&
      (i === 0 ? startMs === 0 : startMs > markers[i - 1].startMs),
  )
  function update(i: number, patch: Partial<(typeof draft)[number]>) {
    setDraft(draft.map((row, j) => (i === j ? { ...row, ...patch } : row)))
  }
  async function save() {
    setBusy(true)
    try {
      await send(endpoint + '/' + item.id, 'PUT', {
        revision: item.revision,
        chapters: markers,
      })
      saved()
    } catch {
      setMessage(
        'Not saved. The index may have changed. Reopen it before trying again.',
      )
    } finally {
      setBusy(false)
    }
  }
  async function train(positive: boolean) {
    setBusy(true)
    try {
      await send(endpoint + '/profiles/' + item.id, 'POST', {
        name: profile.trim(),
        startMs: parse(sample),
        positive,
        revision: item.revision,
      })
      setMessage(
        'Example saved. Select this profile when indexing a video or folder.',
      )
    } catch {
      setMessage('Example not saved. Check the time and index revision.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <article className="chapter-editor">
      <h2>{item.name}</h2>
      <p>
        Starts are minutes:seconds, optionally with milliseconds. Each chapter
        ends at the next start. The last ends at {stamp(item.durationMs)}.
      </p>
      {item.review && (
        <section className="notice">
          <h3>Rescan ready · your edits are still active</h3>
          <ol>
            {item.candidates.map((c) => (
              <li key={c.startMs}>
                {stamp(c.startMs)} · {c.title}
              </li>
            ))}
          </ol>
          <button
            className="chip"
            onClick={() => setDraft(rows(item.candidates))}
          >
            Preview replacing with rescan
          </button>
          <button onClick={() => setDraft(rows(item.chapters))}>
            Restore my edits
          </button>
        </section>
      )}
      <details>
        <summary>Teach a detection profile</summary>
        <p>
          Pause on a title card or a false match. Use an existing profile name
          to update it. Examples stay local.
        </p>
        <VideoPreview
          ref={player}
          videoId={item.id}
          preload="none"
          controls
          playsInline
        />
        <label>
          Profile name
          <input
            maxLength={120}
            value={profile}
            onChange={(e) => setProfile(e.target.value)}
          />
        </label>
        <label>
          Example time
          <input value={sample} onChange={(e) => setSample(e.target.value)} />
        </label>
        <button
          onClick={() =>
            setSample(
              stamp(Math.round((player.current?.currentTime ?? 0) * 1000)),
            )
          }
        >
          Use playhead
        </button>
        {[true, false].map((positive) => (
          <button
            key={String(positive)}
            className="chip"
            disabled={
              busy || !profile.trim() || !(parse(sample) < item.durationMs)
            }
            onClick={() => train(positive)}
          >
            {positive ? 'Title card' : 'False match'}
          </button>
        ))}
      </details>
      {draft.map((row, i) => {
        const middle = Math.floor(
          (markers[i].startMs + (markers[i + 1]?.startMs ?? item.durationMs)) /
            2,
        )
        return (
          <section key={i}>
            <div className="fields">
              <label>
                Start {i + 1}
                <input
                  disabled={!i}
                  value={row.time}
                  onChange={(e) => update(i, { time: e.target.value })}
                />
              </label>
              <label>
                Title {i + 1}
                <input
                  maxLength={500}
                  value={row.title}
                  onChange={(e) => update(i, { title: e.target.value })}
                />
              </label>
            </div>
            <button
              disabled={!valid || middle <= markers[i].startMs}
              onClick={() =>
                setDraft([
                  ...draft.slice(0, i + 1),
                  { title: 'New chapter', time: stamp(middle) },
                  ...draft.slice(i + 1),
                ])
              }
            >
              Split
            </button>
            {i > 0 && (
              <button onClick={() => setDraft(draft.filter((_, n) => n !== i))}>
                Merge into previous
              </button>
            )}
          </section>
        )
      })}
      {!valid && (
        <p role="alert">
          Name every chapter and enter increasing times within the video, for
          example 3:15.5.
        </p>
      )}
      {message && <p role="status">{message}</p>}
      <button className="dark" disabled={busy || !valid} onClick={save}>
        Save chapters
      </button>
      <button onClick={close}>Cancel</button>
    </article>
  )
}

/** A checkbox for several chapters at once; half-filled while only some are selected. */
function PickAll({
  label,
  name,
  picked,
  total,
  onChange,
}: {
  label: string
  /** Tells the checkboxes of different videos apart for screen readers. */
  name?: string
  picked: number
  total: number
  onChange: (value: boolean) => void
}) {
  const some = picked > 0 && picked < total
  return (
    <label className="row pick-all">
      <input
        type="checkbox"
        aria-label={name && `${label}: ${name}`}
        disabled={!total}
        checked={!!total && picked === total}
        ref={(box) => {
          if (box) box.indeterminate = some
        }}
        onChange={(e) => onChange(e.target.checked)}
      />
      {label}
      {some && <small>{picked} selected</small>}
    </label>
  )
}

export function Chapters() {
  const [items, setItems] = useState<Entry[]>()
  const [available, setAvailable] = useState<Map<string, Video>>()
  const { history, failed, refresh } = useChapterHistory()
  const [checked, setChecked] = useState<Record<string, number[]>>({})
  const [selection, setSelection] = useState<Selection>()
  const [queued, setQueued] = useState(false)
  // Chapters picked for an instructional, by video, across every card.
  const [picked, setPicked] = useState<Record<string, number[]>>({})
  const [building, setBuilding] = useState<NewPart[]>()
  function review(item: Entry, starts: number[], again = false) {
    const video = available?.get(item.id)
    if (video)
      setSelection({
        videoId: item.id,
        revision: item.revision,
        starts,
        mode: video.mode,
        again,
      })
  }
  const missing = (item: Entry) => !!available && !available.has(item.id)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [editing, setEditing] = useState<Entry>()
  const [preview, setPreview] = useState<Entry>()
  const [playing, setPlaying] = useState('')
  const [open, setOpen] = useState(savedOpen)
  const [folder, setFolder] = useState(
    () => new URLSearchParams(location.search).get('folder') ?? '',
  )
  function remember(next: Set<string>) {
    setOpen(next)
    try {
      localStorage.setItem(OPEN_KEY, JSON.stringify([...next]))
    } catch {
      // Private browsing: the choice just lasts until the page is closed.
    }
  }
  function chooseFolder(path: string) {
    setFolder(path)
    window.history.replaceState(null, '', url({ folder: path }))
  }
  async function load() {
    try {
      setItems(await request<Entry[]>(endpoint))
      setError('')
    } catch {
      setError('Could not refresh the chapter catalog.')
    }
  }
  const titles = useTitles(load)
  const [cleaning, setCleaning] = useState<string[]>()
  useEffect(() => {
    load()
    request<Video[]>('/api/videos')
      .then((videos) => setAvailable(new Map(videos.map((v) => [v.id, v]))))
      .catch(() => undefined)
  }, [])
  useEffect(() => {
    if (!items?.some((item) => ['running', 'queued'].includes(item.status)))
      return
    const timer = setTimeout(load, 2000)
    return () => clearTimeout(timer)
  }, [items])
  async function control(targets: Entry[], action: string) {
    try {
      await send(`${endpoint}/queue/${action.toLowerCase()}`, 'POST', {
        ids: targets.map((i) => i.id),
      })
      await load()
    } catch {
      setError('Queue state changed. Refresh to try again.')
    }
  }
  if (editing)
    return (
      <ChapterEditor
        item={editing}
        close={() => setEditing(undefined)}
        saved={() => {
          setEditing(undefined)
          load()
        }}
      />
    )
  const list = items ?? []
  const term = query.trim().toLowerCase()
  const matches = (text: string) => text.toLowerCase().includes(term)
  const inFolder = list.filter((item) => inside(item.name, folder))
  const filtered = inFolder.filter(
    (item) => matches(item.name) || item.chapters.some((c) => matches(c.title)),
  )
  const folders = folderOptions(list)
  // Parts follow the video and the time, so a chapter list that has since changed drops out here.
  const pickedParts: NewPart[] = list
    .flatMap((item) =>
      (picked[item.id] ?? []).flatMap((startMs) => {
        const i = item.chapters.findIndex((c) => c.startMs === startMs)
        if (i < 0) return []
        return [
          {
            videoId: item.id,
            name: item.name,
            title: item.chapters[i].title,
            startMs,
            endMs: item.chapters[i + 1]?.startMs ?? item.durationMs,
          },
        ]
      }),
    )
    .sort(
      (a, b) =>
        a.name.localeCompare(b.name, undefined, { numeric: true }) ||
        a.startMs - b.startMs,
    )
  // "All" means what is listed now: a search narrows it to the matching chapters.
  const pickable = (item: Entry) =>
    missing(item)
      ? []
      : item.chapters
          .filter((c) => matches(item.name) || matches(c.title))
          .map((c) => c.startMs)
  const pickedOf = (item: Entry) => {
    const now = new Set(picked[item.id])
    return pickable(item).filter((start) => now.has(start)).length
  }
  // Not analyzed yet, not in progress and long enough: what its own checkbox would allow.
  const analyzable = (item: Entry) =>
    pickable(item).filter((start) => {
      const i = item.chapters.findIndex((c) => c.startMs === start)
      const end = item.chapters[i + 1]?.startMs ?? item.durationMs
      const status = history?.get(`${item.id}:${start}:${end}`)?.status
      return (
        end - start >= 10000 &&
        status !== 'done' &&
        !(status && activeAnalysis.includes(status))
      )
    })
  function pickAll(items: Entry[], value: boolean) {
    const next = { ...picked }
    for (const item of items) {
      const shown = new Set(pickable(item))
      const others = (next[item.id] ?? []).filter((start) => !shown.has(start))
      next[item.id] = value ? [...others, ...shown] : others
    }
    setPicked(next)
  }
  const choosable = filtered.filter((item) => pickable(item).length)
  const shownChapters = choosable.reduce((n, i) => n + pickable(i).length, 0)
  const shownPicked = choosable.reduce((n, i) => n + pickedOf(i), 0)
  const pickedVideos = new Set(pickedParts.map((part) => part.videoId)).size
  // Searching shows matching chapters without changing what you collapsed.
  const expanded = (item: Entry) => open.has(item.id) || !!term
  function setAll(ids: string[], value: boolean) {
    const next = new Set(open)
    for (const id of ids) value ? next.add(id) : next.delete(id)
    remember(next)
  }
  return (
    <>
      <h1>Chapters</h1>
      <div className="row spread chapter-heading">
        <p>
          {list.filter((i) => i.revision && !missing(i)).length} indexed
          {available && ` · ${available.size} available videos`} ·{' '}
          {list.filter((i) => active.includes(i.status)).length} in queue
        </p>
        <a className="btn dark" href="/?view=videos">
          Index videos
        </a>
      </div>
      <input
        type="search"
        aria-label="Search chapters"
        placeholder="Search chapter titles, videos or folders…"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <div className="row chapter-filter">
        <label>
          Folder
          <select value={folder} onChange={(e) => chooseFolder(e.target.value)}>
            <option value="">All folders ({list.length})</option>
            {folder && !folders.some((f) => f.path === folder) && (
              <option value={folder}>{folder} (0)</option>
            )}
            {folders.map(({ path, count }) => (
              <option key={path} value={path}>
                {'\u00a0\u00a0'.repeat(path.split('/').length - 1)}
                {path.split('/').pop()} ({count})
              </option>
            ))}
          </select>
        </label>
        <button
          className="chip"
          disabled={!filtered.length}
          onClick={() =>
            setAll(
              filtered.map((i) => i.id),
              true,
            )
          }
        >
          Expand all
        </button>
        <button
          className="chip"
          disabled={!filtered.length}
          onClick={() =>
            setAll(
              filtered.map((i) => i.id),
              false,
            )
          }
        >
          Collapse all
        </button>
        <button
          className="chip"
          disabled={!filtered.some((i) => i.revision)}
          onClick={() =>
            setCleaning(filtered.filter((i) => i.revision).map((i) => i.id))
          }
        >
          Clean all titles shown
        </button>
        <small>
          Showing {filtered.length} of {list.length} videos
        </small>
      </div>
      <div className="row instructional-bar">
        <PickAll
          label={`Select all ${choosable.length === 1 ? 'chapters' : `${choosable.length} videos`} shown`}
          picked={shownPicked}
          total={shownChapters}
          onChange={(value) => pickAll(choosable, value)}
        />
        <strong>
          {pickedParts.length} chapter{pickedParts.length === 1 ? '' : 's'}{' '}
          selected
          {pickedVideos > 1 && ` from ${pickedVideos} videos`}
        </strong>
        <button
          className="dark"
          disabled={!pickedParts.length}
          onClick={() => setBuilding(pickedParts)}
        >
          Create instructional
        </button>
        <button disabled={!pickedParts.length} onClick={() => setPicked({})}>
          Clear all
        </button>
      </div>
      <div className="row">
        {['Pause', 'Resume', 'Cancel', 'Retry'].map((action) => {
          const group = filtered.filter((item) =>
            actions[item.status]?.includes(action),
          )
          return (
            group.length > 1 && (
              <button
                className="chip"
                key={action}
                onClick={() => control(group, action)}
              >
                {action} {group.length} matching jobs
              </button>
            )
          )
        })}
      </div>
      {error && (
        <p role="alert">
          {error} <button onClick={load}>Refresh</button>
        </p>
      )}
      {!items && !error && <p>Loading…</p>}
      {items && !filtered.length && (
        <p>
          {term
            ? 'No matching chapters.'
            : folder
              ? 'No videos in this folder.'
              : 'Choose a video or folder in Videos to build a local index.'}
        </p>
      )}
      {failed && (
        <p role="alert">
          Could not refresh analysis status.{' '}
          <button onClick={refresh}>Retry</button>
        </p>
      )}
      {queued && (
        <p role="status">
          Chapter analysis queued. <a href="/?view=analyses">View analyses</a>
        </p>
      )}
      {filtered.map((item) => {
        const key = item.id + ':' + item.revision
        const selected = checked[key] ?? []
        const video = available?.get(item.id)
        const allowed =
          video && video.mode !== 'local-only' && history && !failed
        return (
          <article className="setting" key={item.id}>
            <h3>
              <button
                className="collapse"
                aria-expanded={expanded(item)}
                aria-controls={'chapters-' + item.id}
                disabled={!!term}
                onClick={() => setAll([item.id], !open.has(item.id))}
              >
                <span aria-hidden="true">
                  {expanded(item) ? '\u25be' : '\u25b8'}
                </span>{' '}
                {item.name}
              </button>
            </h3>
            <small>
              {item.status} · {item.stage || `${item.chapters.length} chapters`}
              {item.profile && ` · ${item.profile}`}
            </small>
            {titles.jobs
              .filter((j) => j.videoId === item.id)
              .map((job) =>
                job.active ? (
                  <p className="live" role="status" key="titles">
                    {aiNames[job.ai]} is cleaning the titles…
                  </p>
                ) : (
                  job.error && <p key="titles">Titles: {job.error}</p>
                ),
              )}
            {titles.proposals
              .filter((p) => p.videoId === item.id)
              .map((proposal) => (
                <TitleReview
                  key="review"
                  proposal={proposal}
                  settled={titles.settled}
                />
              ))}
            {(!!item.revision || !!pickable(item).length) && (
              <div className="row">
                {!!item.revision && (
                  <button
                    className="chip"
                    aria-label={`Clean titles: ${item.name}`}
                    disabled={
                      missing(item) ||
                      titles.jobs.some((j) => j.videoId === item.id && j.active)
                    }
                    onClick={() => setCleaning([item.id])}
                  >
                    Clean titles
                  </button>
                )}
                {!!pickable(item).length && (
                  <PickAll
                    label={`Add all ${pickable(item).length} chapters to instructional`}
                    name={item.name}
                    picked={pickedOf(item)}
                    total={pickable(item).length}
                    onChange={(value) => pickAll([item], value)}
                  />
                )}
              </div>
            )}
            {item.error && <p role="alert">{item.error}</p>}
            {missing(item) && (
              <p className="notice">
                Source unavailable or changed. Cached chapters are still
                readable.
              </p>
            )}
            {item.review && (
              <p className="notice">
                Rescan ready for review. Your edits are unchanged.
              </p>
            )}
            <div className="row">
              {(actions[item.status] ?? []).map((action) => (
                <button
                  className="chip"
                  key={action}
                  onClick={() => control([item], action)}
                >
                  {action}
                </button>
              ))}
            </div>
            {expanded(item) && (
              <div id={'chapters-' + item.id}>
                <div className="row">
                  {!!item.revision && (
                    <button onClick={() => setEditing(item)}>
                      Edit chapters
                    </button>
                  )}
                  {!!item.revision &&
                    !missing(item) &&
                    !active.includes(item.status) && (
                      <button onClick={() => setPreview(item)}>Reindex</button>
                    )}
                </div>
                {video?.mode === 'local-only' && (
                  <small>Local only · Analysis disabled</small>
                )}
                {allowed && item.chapters.length > 0 && (
                  <div className="row chapter-selection">
                    <button
                      className="dark"
                      disabled={!selected.length}
                      onClick={() => review(item, selected)}
                    >
                      Analyze selected ({selected.length})
                    </button>
                    <button
                      disabled={!analyzable(item).length}
                      onClick={() =>
                        setChecked({ ...checked, [key]: analyzable(item) })
                      }
                    >
                      Select all to analyze ({analyzable(item).length})
                    </button>
                    <button
                      disabled={!selected.length}
                      onClick={() => setChecked({ ...checked, [key]: [] })}
                    >
                      Clear selection
                    </button>
                  </div>
                )}
                {item.chapters.map((chapter, i) => {
                  if (!matches(item.name) && !matches(chapter.title))
                    return null
                  const id = item.id + ':' + chapter.startMs
                  const end = item.chapters[i + 1]?.startMs ?? item.durationMs
                  const result = history?.get(id + ':' + end)
                  const done = result?.status === 'done'
                  const busy = result && activeAnalysis.includes(result.status)
                  return (
                    <div key={id}>
                      <button
                        className="chapter-link"
                        disabled={missing(item)}
                        onClick={() => setPlaying(playing === id ? '' : id)}
                      >
                        {chapter.image && (
                          <img
                            alt=""
                            loading="lazy"
                            src={`${endpoint}/${item.id}/image/${chapter.startMs}?v=${item.revision}`}
                          />
                        )}
                        <span>
                          <strong>{chapter.title}</strong>
                          <br />
                          <small>
                            ▶ {stamp(chapter.startMs)} – {stamp(end)} ·{' '}
                            {chapter.origin === 'Card'
                              ? 'Card · check OCR'
                              : chapter.origin}
                          </small>
                        </span>
                      </button>
                      <div className="row chapter-actions">
                        {!missing(item) && (
                          <label className="row">
                            <input
                              type="checkbox"
                              aria-label={`Add ${chapter.title} to instructional`}
                              checked={(picked[item.id] ?? []).includes(
                                chapter.startMs,
                              )}
                              onChange={(e) => {
                                const now = picked[item.id] ?? []
                                setPicked({
                                  ...picked,
                                  [item.id]: e.target.checked
                                    ? [...now, chapter.startMs]
                                    : now.filter((s) => s !== chapter.startMs),
                                })
                              }}
                            />
                            Add to instructional
                          </label>
                        )}
                        {allowed &&
                          !busy &&
                          (end - chapter.startMs < 10000 ? (
                            <small>
                              Under 10 seconds · Too short to analyze
                            </small>
                          ) : (
                            <>
                              {!done && (
                                <label className="row">
                                  <input
                                    type="checkbox"
                                    aria-label={'Select ' + chapter.title}
                                    checked={selected.includes(chapter.startMs)}
                                    onChange={(e) =>
                                      setChecked({
                                        ...checked,
                                        [key]: e.target.checked
                                          ? [...selected, chapter.startMs]
                                          : selected.filter(
                                              (s) => s !== chapter.startMs,
                                            ),
                                      })
                                    }
                                  />
                                  Select
                                </label>
                              )}
                              <button
                                className="chip"
                                onClick={() =>
                                  review(item, [chapter.startMs], done)
                                }
                              >
                                {done ? 'Analyze again' : 'Analyze chapter'}
                              </button>
                            </>
                          ))}
                        {result && (
                          <a href="/?view=analyses">
                            {analysisLabels[result.status]}
                          </a>
                        )}
                        {done && !result?.drafts.length && (
                          <small>No drafts found</small>
                        )}
                        {!!result?.drafts.length && (
                          <ul
                            className="chapter-techniques"
                            aria-label={'Techniques in ' + chapter.title}
                          >
                            {result.drafts.map((d) => (
                              <li key={d.id}>
                                <a href={url({ view: '', guide: d.id })}>
                                  {d.name} <span aria-hidden="true">→</span>
                                </a>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                      {playing === id && (
                        <VideoPreview
                          videoId={item.id}
                          startMs={chapter.startMs}
                          controls
                          playsInline
                          autoPlay
                        />
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </article>
        )
      })}
      {cleaning && (
        <CleanTitles
          ids={cleaning.slice(0, 50)}
          close={() => setCleaning(undefined)}
          queued={() => {
            setCleaning(undefined)
            titles.refresh()
          }}
        />
      )}
      {building && (
        <InstructionalDialog
          parts={building}
          close={() => setBuilding(undefined)}
          done={(id) => {
            location.href = url({
              view: 'instructionals',
              instructional: id,
              folder: '',
            })
          }}
        />
      )}
      {selection && (
        <ChapterAnalysis
          selection={selection}
          name={available!.get(selection.videoId)!.name}
          close={() => setSelection(undefined)}
          queued={() => {
            const key = selection.videoId + ':' + selection.revision
            setChecked({
              ...checked,
              [key]: (checked[key] ?? []).filter(
                (s) => !selection.starts.includes(s),
              ),
            })
            setSelection(undefined)
            setQueued(true)
            refresh()
          }}
        />
      )}
      {preview && (
        <IndexPreview
          videos={[preview]}
          reindex
          close={() => setPreview(undefined)}
        />
      )}
    </>
  )
}
