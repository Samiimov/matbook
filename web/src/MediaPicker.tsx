import { useEffect, useRef, useState } from 'react'
import { type Excerpt, request } from './api'
import { VideoPreview } from './VideoPreview'

type Video = { id: string; name: string }
type Props = { value?: string | null; onChange: (id: string | null) => void }

export function MediaPicker({ value, onChange }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <section>
      {value && (
        <img
          className="thumbnail"
          src={`/api/excerpts/${value}/still`}
          alt="Attached frame"
        />
      )}
      <button className="chip" type="button" onClick={() => setOpen(true)}>
        {value ? 'Replace video' : 'Choose video'}
      </button>
      {value && (
        <button type="button" onClick={() => onChange(null)}>
          Detach video
        </button>
      )}
      {open && <Picker close={() => setOpen(false)} attach={onChange} />}
    </section>
  )
}

function Picker({
  close,
  attach,
}: {
  close: () => void
  attach: (id: string) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const player = useRef<HTMLVideoElement>(null)
  const [videos, list] = useState<Video[]>()
  const [videoId, select] = useState('')
  const [start, setStart] = useState('0')
  const [length, setLength] = useState(4)
  const [offset, setOffset] = useState('')
  const [job, setJob] = useState<Excerpt>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const working = job?.status === 'running' || job?.status === 'queued'
  const ready = job?.status === 'completed'

  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    request<Video[]>('/api/media')
      .then(list)
      .catch(() => setError('Cannot load local videos.'))
    return () => modal.close()
  }, [])
  useEffect(() => {
    if (!job || !working || busy) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      request<Excerpt>('/api/excerpts/' + job.id, { signal: controller.signal })
        .then((result) => {
          if (!controller.signal.aborted) {
            setJob(result)
            setError('')
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setError('Connection interrupted. Checking again…')
            setJob({ ...job })
          }
        })
    }, 750)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [job, working, busy])

  async function extract() {
    const startMs = Math.round(Number(start) * 1000),
      endMs = startMs + length * 1000
    const frameMs =
      startMs + Math.round((offset === '' ? length / 2 : Number(offset)) * 1000)
    if (!start || startMs < 0 || frameMs < startMs || frameMs >= endMs) {
      setError('Choose a nonnegative start and a still inside the loop.')
      return
    }
    player.current?.pause()
    setBusy(true)
    setError('')
    setJob(undefined)
    try {
      setJob(
        await request<Excerpt>('/api/excerpts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ videoId, startMs, endMs, frameMs }),
        }),
      )
    } catch {
      setError('Cannot queue extraction. Check the source and time range.')
    } finally {
      setBusy(false)
    }
  }
  async function cancel() {
    setBusy(true)
    try {
      setJob(
        await request<Excerpt>('/api/excerpts/' + job!.id, {
          method: 'DELETE',
        }),
      )
    } catch {
      setError('Cancellation not confirmed. Try again.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-label="Choose a moment"
      onCancel={close}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && e.target instanceof HTMLInputElement)
          e.preventDefault()
      }}
    >
      <div className="row spread">
        <b>Local only</b>
        <button type="button" onClick={close}>
          Close picker
        </button>
      </div>
      <h2>Choose a moment</h2>
      {!videos && !error && <p>Loading videos…</p>}
      {videos?.length === 0 && (
        <p>
          No videos found. Mount your video folder as described in the README.
        </p>
      )}
      {!!videos?.length && (
        <fieldset disabled={busy || working || ready}>
          <label>
            Local video
            <select
              value={videoId}
              onChange={(e) => {
                select(e.target.value)
                setStart('0')
                setJob(undefined)
                setError('')
              }}
            >
              <option value="">Select a file</option>
              {videos.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </label>
          {videoId && !ready && (
            <>
              <VideoPreview
                key={videoId}
                ref={player}
                videoId={videoId}
                controls
                muted
                playsInline
                preload="metadata"
              />
              <button
                type="button"
                className="chip"
                onClick={() =>
                  setStart(
                    String(Number(player.current?.currentTime.toFixed(3))),
                  )
                }
              >
                Use playhead as start
              </button>
              <div className="fields">
                <label>
                  Start (seconds)
                  <input
                    type="number"
                    step="any"
                    value={start}
                    onChange={(e) => setStart(e.target.value)}
                  />
                </label>
                <label>
                  Loop length
                  <select
                    value={length}
                    onChange={(e) => setLength(Number(e.target.value))}
                  >
                    {[3, 4, 5, 6, 7, 8].map((n) => (
                      <option key={n} value={n}>
                        {n}s
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label>
                Still offset (seconds)
                <input
                  type="number"
                  step="any"
                  placeholder={`Midpoint · ${length / 2}s`}
                  value={offset}
                  onChange={(e) => setOffset(e.target.value)}
                />
              </label>
              {!working && (
                <button className="dark" type="button" onClick={extract}>
                  {job ? 'Retry extraction' : 'Extract locally'}
                </button>
              )}
            </>
          )}
        </fieldset>
      )}
      {working && (
        <>
          <p role="status">
            Extraction {job.status}. Closing leaves it running.
          </p>
          <button disabled={busy} type="button" onClick={cancel}>
            Cancel extraction
          </button>
        </>
      )}
      {job?.status === 'canceled' && <small>Extraction canceled.</small>}
      {(error || job?.error) && <p role="alert">{error || job?.error}</p>}
      {ready && (
        <>
          <video
            controls
            muted
            loop
            playsInline
            poster={`/api/excerpts/${job.id}/still`}
            src={`/api/excerpts/${job.id}/clip`}
          />
          <div className="row">
            <button
              type="button"
              className="dark"
              onClick={() => {
                attach(job.id)
                close()
              }}
            >
              Attach to step
            </button>
            <button type="button" onClick={() => setJob(undefined)}>
              Adjust
            </button>
          </div>
        </>
      )}
    </dialog>
  )
}
