import { useEffect, useRef, useState } from 'react'
import {
  type Mode,
  type Setting,
  type Video,
  clock,
  explain,
  modeLabels,
  request,
  send,
  stillCount,
  url,
} from './api'

const modes = Object.keys(modeLabels) as Mode[]

function ModeSelect({
  path,
  value,
  onChange,
}: {
  path: string
  value: Mode | ''
  onChange: (mode: Mode | null) => void
}) {
  return (
    <select
      aria-label={'Privacy for ' + path}
      value={value}
      onChange={(e) => onChange((e.target.value || null) as Mode | null)}
    >
      <option value="">Inherit</option>
      {modes.map((m) => (
        <option key={m} value={m}>
          {modeLabels[m]}
        </option>
      ))}
    </select>
  )
}

function folders(videos: Video[]) {
  const all = new Set<string>()
  for (const v of videos) {
    const parts = v.folder ? v.folder.split('/') : []
    parts.forEach((_, i) => all.add(parts.slice(0, i + 1).join('/')))
  }
  return [...all].sort()
}

export function Videos() {
  const [videos, setVideos] = useState<Video[]>()
  const [settings, setSettings] = useState<Setting[]>([])
  const [error, setError] = useState('')
  const [analyzing, setAnalyzing] = useState<Video>()
  const [target, setTarget] = useState<string>()

  async function load() {
    try {
      const [v, s] = await Promise.all([
        request<Video[]>('/api/videos'),
        request<Setting[]>('/api/privacy'),
      ])
      setVideos(v)
      setSettings(s)
    } catch {
      setError('Cannot load videos. Reload to retry.')
    }
  }
  useEffect(() => {
    load()
  }, [])
  async function change(path: string, mode: Mode | null) {
    setError('')
    try {
      await send('/api/privacy', 'PUT', { path, mode })
      await load()
    } catch {
      setError('Privacy setting not saved. Try again.')
    }
  }
  const explicit = (path: string) =>
    settings.find((s) => s.path === path)?.mode ?? ''
  return (
    <>
      <h1>Videos</h1>
      <p>
        Analyze a whole folder or video: Matbook transcribes each video on your
        computer, splits it into sections and drafts the techniques with Codex.
      </p>
      {error && <p role="alert">{error}</p>}
      {!videos && !error && <p>Loading…</p>}
      {videos?.length === 0 && (
        <p>
          No videos found. Set the video folder or share in matbook.env as
          described in the README.
        </p>
      )}
      {!!videos?.length && (
        <>
          {folders(videos).length > 0 && <h2>Folders</h2>}
          {folders(videos).map((f) => (
            <article
              key={f}
              data-testid="folder"
              className="row spread setting"
            >
              <b>{f}</b>
              <button className="dark" onClick={() => setTarget(f)}>
                Analyze
              </button>
            </article>
          ))}
          <h2>Videos</h2>
          {videos.map((v) => (
            <article key={v.id} data-testid="video" className="setting">
              <h3>{v.name}</h3>
              {v.mode === 'local-only' && (
                <small>
                  Local only: nothing can be sent, so it cannot be analyzed.
                </small>
              )}
              <div className="row">
                <button
                  className="dark"
                  disabled={v.mode === 'local-only'}
                  onClick={() => setTarget(v.name)}
                >
                  Analyze
                </button>
                <button
                  disabled={v.mode === 'local-only'}
                  onClick={() => setAnalyzing(v)}
                >
                  Analyze part…
                </button>
              </div>
            </article>
          ))}
          <details className="advanced">
            <summary>Advanced: what may be sent</summary>
            <p>
              <b>Transcript + stills</b> (default) sends the transcript and up
              to 24 stills per section. <b>Transcript only</b> sends text only.{' '}
              <b>Local only</b> sends nothing and blocks analysis. A video uses
              the nearest setting above it. Audio always stays on your computer.
            </p>
            {[...folders(videos), ...videos.map((v) => v.name)].map((path) => {
              const video = videos.find((v) => v.name === path)
              return (
                <div
                  key={path}
                  data-testid="privacy"
                  className="row spread setting"
                >
                  <span>
                    {path}
                    {video && (
                      <small>
                        {' '}
                        · {modeLabels[video.mode]}
                        {video.modeFrom && video.modeFrom !== video.name
                          ? ' · from ' + video.modeFrom
                          : video.modeFrom
                            ? ' · set for this video'
                            : ' · default'}
                      </small>
                    )}
                  </span>
                  <ModeSelect
                    path={path}
                    value={explicit(path)}
                    onChange={(m) => change(path, m)}
                  />
                </div>
              )
            })}
          </details>
        </>
      )}
      {analyzing && (
        <Analyze video={analyzing} close={() => setAnalyzing(undefined)} />
      )}
      {target && (
        <AnalyzeAll path={target} close={() => setTarget(undefined)} />
      )}
    </>
  )
}

type Preview = {
  videos: { name: string; durationMs: number | null; skip: string | null }[]
  totalMs: number
  sections: number
  sends: Mode
}

const skipLabels: Record<string, string> = {
  analyzed: 'already analyzed',
  'local-only': 'set to local only',
  queued: 'already in an analysis',
  'too-long': 'longer than 6 hours',
  unreadable: 'cannot be read',
}

function hours(ms: number) {
  const minutes = Math.round(ms / 60000)
  return minutes < 60
    ? `${Math.max(minutes, ms ? 1 : 0)} min`
    : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

function AnalyzeAll({ path, close }: { path: string; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [again, setAgain] = useState(false)
  const [preview, setPreview] = useState<Preview>()
  const [instructor, setInstructor] = useState('')
  const [focus, setFocus] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    return () => modal.close()
  }, [])
  useEffect(() => {
    setPreview(undefined)
    send<Preview>('/api/requests/preview', 'POST', { path, again })
      .then(setPreview)
      .catch(() =>
        setError('Cannot list the videos. Check that the share is reachable.'),
      )
  }, [path, again])
  const included = preview?.videos.filter((v) => !v.skip) ?? []
  const skipped = preview?.videos.filter((v) => v.skip) ?? []
  async function confirm() {
    setBusy(true)
    setError('')
    const response = await fetch('/api/requests', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, again, instructor, focus }),
    }).catch(() => null)
    if (response?.ok) {
      location.assign(url({ view: 'analyses' }))
      return
    }
    setError(
      response
        ? await explain(response, 'Analysis not started.')
        : 'Analysis not started. Check your connection.',
    )
    setBusy(false)
  }
  return (
    <dialog ref={dialog} aria-label={'Analyze ' + path} onCancel={close}>
      <div className="row spread">
        <b>Analyze</b>
        <button type="button" onClick={close}>
          Close
        </button>
      </div>
      <h2>{path}</h2>
      {!preview && !error && <p>Checking the videos…</p>}
      {preview && (
        <>
          <p className="disclosure" data-testid="summary">
            {included.length} {included.length === 1 ? 'video' : 'videos'} ·{' '}
            {hours(preview.totalMs)} · about {preview.sections} Codex{' '}
            {preview.sections === 1 ? 'call' : 'calls'}.{' '}
            {preview.sends === 'transcript-stills'
              ? 'Transcripts and up to 24 stills per section'
              : 'Transcripts'}{' '}
            are sent to OpenAI through your Codex subscription
            {focus.trim() ? ', with your focus notes' : ''}. Audio stays on your
            computer.
          </p>
          {skipped.length > 0 && (
            <details>
              <summary>{skipped.length} skipped</summary>
              <ul>
                {skipped.map((v) => (
                  <li key={v.name}>
                    {v.name}: {skipLabels[v.skip!] ?? v.skip}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
      <fieldset disabled={busy}>
        <label className="row">
          <input
            type="checkbox"
            checked={again}
            onChange={(e) => setAgain(e.target.checked)}
          />
          Analyze again (replaces earlier drafts you haven't touched)
        </label>
        <label>
          Instructor
          <input
            maxLength={200}
            value={instructor}
            onChange={(e) => setInstructor(e.target.value)}
          />
        </label>
        <label>
          Focus notes
          <textarea
            maxLength={1000}
            placeholder="Only passing. Skip the intro talk."
            value={focus}
            onChange={(e) => setFocus(e.target.value)}
          />
        </label>
        <small>{focus.length}/1000</small>
        {preview && included.length === 0 && (
          <p>
            Nothing to analyze here. Tick “Analyze again” to include analyzed
            videos.
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <button
          className="dark"
          type="button"
          disabled={!preview || included.length === 0}
          onClick={confirm}
        >
          Confirm
        </button>
      </fieldset>
    </dialog>
  )
}

function Analyze({ video, close }: { video: Video; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const player = useRef<HTMLVideoElement>(null)
  const [start, setStart] = useState('0')
  const [end, setEnd] = useState('')
  const [instructor, setInstructor] = useState('')
  const [focus, setFocus] = useState('')
  const [lastSeen, setLastSeen] = useState<string | null>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    request<{ lastSeen: string | null }>('/api/runner-status')
      .then((s) => setLastSeen(s.lastSeen))
      .catch(() => setLastSeen(null))
    return () => modal.close()
  }, [])
  const startMs = Math.round(Number(start) * 1000)
  const endMs = Math.round(Number(end) * 1000)
  const lengthMs = endMs - startMs
  const valid =
    start !== '' &&
    end !== '' &&
    startMs >= 0 &&
    lengthMs >= 10000 &&
    lengthMs <= 1200000
  const stills = video.mode === 'transcript-stills' ? stillCount(lengthMs) : 0
  const active = lastSeen && Date.now() - Date.parse(lastSeen) < 120000
  async function confirm() {
    setBusy(true)
    setError('')
    const response = await fetch('/api/analyses', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        videoId: video.id,
        startMs,
        endMs,
        instructor,
        focus,
        mode: video.mode,
      }),
    }).catch(() => null)
    if (response?.ok) {
      location.assign(url({ view: 'analyses' }))
      return
    }
    setError(
      response
        ? await explain(response, 'Analysis not started. Check the section.')
        : 'Analysis not started. Check your connection.',
    )
    setBusy(false)
  }
  return (
    <dialog ref={dialog} aria-label={'Analyze ' + video.name} onCancel={close}>
      <div className="row spread">
        <b>Analyze</b>
        <button type="button" onClick={close}>
          Close
        </button>
      </div>
      <h2>{video.name}</h2>
      <video
        ref={player}
        src={'/api/media/' + video.id}
        controls
        muted
        playsInline
        preload="metadata"
        onLoadedMetadata={(e) => {
          if (end === '')
            setEnd(String(Math.floor(Math.min(e.currentTarget.duration, 1200))))
        }}
      />
      <fieldset disabled={busy}>
        <div className="fields">
          <label>
            Start (seconds)
            <input
              type="number"
              min="0"
              step="any"
              value={start}
              onChange={(e) => setStart(e.target.value)}
            />
          </label>
          <label>
            End (seconds)
            <input
              type="number"
              min="0"
              step="any"
              value={end}
              onChange={(e) => setEnd(e.target.value)}
            />
          </label>
        </div>
        <div className="row">
          <button
            type="button"
            className="chip"
            onClick={() =>
              setStart(String(Number(player.current?.currentTime.toFixed(1))))
            }
          >
            Playhead as start
          </button>
          <button
            type="button"
            className="chip"
            onClick={() =>
              setEnd(String(Number(player.current?.currentTime.toFixed(1))))
            }
          >
            Playhead as end
          </button>
        </div>
        <label>
          Instructor
          <input
            maxLength={200}
            value={instructor}
            onChange={(e) => setInstructor(e.target.value)}
          />
        </label>
        <label>
          Focus notes
          <textarea
            maxLength={1000}
            placeholder="Knee cut and backstep from half guard. Skip the takedowns."
            value={focus}
            onChange={(e) => setFocus(e.target.value)}
          />
        </label>
        <small>{focus.length}/1000</small>
        {!valid && <p>Choose a section of 10 seconds to 20 minutes.</p>}
        {valid && (
          <p className="disclosure">
            Transcript of {clock(lengthMs)} (made on your computer)
            {stills ? ` and up to ${stills} stills` : ''} will be sent to OpenAI
            through your Codex subscription
            {focus.trim() ? ', together with your focus notes' : ''}. Audio
            stays on your computer.
          </p>
        )}
        <small>
          Privacy: {modeLabels[video.mode]}
          {video.modeFrom ? ' (from ' + video.modeFrom + ')' : ' (default)'}.
          Changing it later cannot recall data already sent.
        </small>
        <p>
          {lastSeen === undefined
            ? 'Checking for your computer…'
            : active
              ? 'Your computer is ready to analyze.'
              : 'No runner seen recently. Start it on your computer: uv run --project runner matbook-analyze --watch'}
        </p>
        {error && <p role="alert">{error}</p>}
        <button
          className="dark"
          type="button"
          disabled={!valid}
          onClick={confirm}
        >
          Confirm
        </button>
      </fieldset>
    </dialog>
  )
}
