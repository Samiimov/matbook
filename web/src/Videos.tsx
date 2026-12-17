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
        Choose what may be sent to OpenAI for each folder or video. A video uses
        the nearest setting above it; without one, transcript + stills. Audio
        always stays on your computer.
      </p>
      {error && <p role="alert">{error}</p>}
      {!videos && !error && <p>Loading…</p>}
      {videos?.length === 0 && (
        <p>
          No videos found. Mount your video folder as described in the README.
        </p>
      )}
      {!!videos?.length && (
        <>
          {folders(videos).length > 0 && <h2>Folders</h2>}
          {folders(videos).map((f) => (
            <article key={f} className="row spread setting">
              <b>{f}</b>
              <ModeSelect
                path={f}
                value={explicit(f)}
                onChange={(m) => change(f, m)}
              />
            </article>
          ))}
          <h2>Videos</h2>
          {videos.map((v) => (
            <article key={v.id} data-testid="video" className="setting">
              <h3>{v.name}</h3>
              <div className="row spread">
                <small>
                  {modeLabels[v.mode]}
                  {v.modeFrom && v.modeFrom !== v.name
                    ? ' · from ' + v.modeFrom
                    : v.modeFrom
                      ? ' · set for this video'
                      : ' · default'}
                </small>
                <ModeSelect
                  path={v.name}
                  value={explicit(v.name)}
                  onChange={(m) => change(v.name, m)}
                />
              </div>
              {v.mode === 'local-only' && (
                <small>
                  Local only: nothing can be sent, so it cannot be analyzed.
                </small>
              )}
              <button
                className="dark"
                disabled={v.mode === 'local-only'}
                onClick={() => setAnalyzing(v)}
              >
                Analyze
              </button>
            </article>
          ))}
        </>
      )}
      {analyzing && (
        <Analyze video={analyzing} close={() => setAnalyzing(undefined)} />
      )}
    </>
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
