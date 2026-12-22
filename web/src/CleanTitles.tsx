import { useEffect, useRef, useState } from 'react'
import { AiChoice, aiNames, recipient, useAi, type Ai } from './AiChoice'
import { clock, request, type Mode } from './api'
import { count, post } from './SendReview'

const endpoint = '/api/chapter-titles'
type Title = { startMs: number; old: string; new: string }
export type Proposal = { videoId: string; ai: Ai; titles: Title[] }
type Job = { videoId: string; active: boolean; error: string | null; ai: Ai }
type State = { jobs: Job[]; proposals: Proposal[] }

/** Title cleaning for all videos: what is running and what waits for the owner. */
export function useTitles(changed: () => void) {
  const [state, setState] = useState<State>({ jobs: [], proposals: [] })
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let live = true
    request<State>(endpoint)
      .then((next) => {
        if (live && Array.isArray(next.jobs) && Array.isArray(next.proposals))
          setState(next)
      })
      .catch(() => undefined) // The chapters themselves still work.
    return () => {
      live = false
    }
  }, [tick])
  const active = state.jobs.some((j) => j.active)
  const refresh = () => setTick((t) => t + 1)
  useEffect(() => {
    if (!active) return
    const timer = setInterval(refresh, 2000)
    return () => clearInterval(timer)
  }, [active])
  return {
    ...state,
    refresh,
    settled: () => {
      refresh()
      changed()
    },
  }
}

type Item = {
  id: string
  name: string
  chapters: number
  mode: Mode
  reason: string | null
}

export function CleanTitles({
  ids,
  close,
  queued,
}: {
  ids: string[]
  close: () => void
  queued: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const choice = useAi()
  const [items, setItems] = useState<Item[]>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    let live = true
    post<Item[]>(endpoint + '/preview', { ids })
      .then((found) => live && setItems(found))
      .catch((e) => live && setError((e as Error).message))
    return () => {
      live = false
      modal.close()
    }
  }, [])
  const included = items?.filter((v) => !v.reason) ?? []
  const left = items?.filter((v) => v.reason) ?? []
  const pictures = included.some((v) => v.mode === 'transcript-stills')
  async function confirm() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await post(endpoint, {
        videos: included.map(({ id, mode }) => ({ id, mode })),
        ai: choice.ai,
      })
      queued()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-label="Clean titles"
      onCancel={(e) => {
        if (busy) e.preventDefault()
        else close()
      }}
    >
      <fieldset disabled={busy}>
        <h2>Clean titles</h2>
        <p>
          The AI suggests readable titles for chapters whose title was read from
          the picture. You choose which ones to use. Titles you wrote are left
          alone.
        </p>
        <AiChoice state={choice} />
        {!items && !error && <p>Checking the chapters…</p>}
        {items && (
          <>
            <p>
              <strong>
                {count(included.length, aiNames[choice.ai] + ' call')}
              </strong>{' '}
              ·{' '}
              {count(
                included.reduce((n, v) => n + v.chapters, 0),
                'title',
              )}{' '}
              in {count(included.length, 'video')}
            </p>
            {!!left.length && (
              <details>
                <summary>{count(left.length, 'video')} left out</summary>
                <ul>
                  {left.map((v) => (
                    <li key={v.id} className="chart-text">
                      {v.name.split('/').at(-1)}: {v.reason}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {!!included.length && (
              <p className="disclosure">
                Sent to {recipient(choice.ai)}: for each of these chapters, the
                recognized text, the start of its transcript, the names of its
                techniques
                {pictures && ' and its small chapter picture'}. No audio or
                video, and no file names.
              </p>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button
            className="dark"
            disabled={!included.length}
            onClick={confirm}
          >
            Confirm
          </button>
          <button onClick={close}>Cancel</button>
        </div>
      </fieldset>
    </dialog>
  )
}

/** Old and new titles of one video; nothing changes until the owner uses them. */
export function TitleReview({
  proposal,
  settled,
}: {
  proposal: Proposal
  settled: () => void
}) {
  const [off, setOff] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const url = `${endpoint}/${proposal.videoId}`
  const starts = proposal.titles
    .map((t) => t.startMs)
    .filter((at) => !off.has(at))
  async function act(work: () => Promise<unknown>) {
    setBusy(true)
    try {
      await work()
      setError('')
      settled()
    } catch (e) {
      setError((e as Error).message || 'Could not save that. Try again.')
    }
    setBusy(false)
  }
  return (
    <div className="check title-review" data-testid="title-review">
      <strong>
        {aiNames[proposal.ai]} suggests{' '}
        {count(proposal.titles.length, 'better title')}
      </strong>
      {proposal.titles.map((t) => (
        <label className="row" key={t.startMs}>
          <input
            type="checkbox"
            aria-label={`Use ${t.new}`}
            checked={!off.has(t.startMs)}
            onChange={(e) => {
              const next = new Set(off)
              if (e.target.checked) next.delete(t.startMs)
              else next.add(t.startMs)
              setOff(next)
            }}
          />
          <span className="chart-text">
            {t.new}
            <br />
            <small>
              {clock(t.startMs)} · was “{t.old}”
            </small>
          </span>
        </label>
      ))}
      {error && <p role="alert">{error}</p>}
      <div className="row">
        <button
          className="dark"
          disabled={busy || !starts.length}
          onClick={() => act(() => post(url + '/apply', { starts }))}
        >
          Use {count(starts.length, 'title')}
        </button>
        <button
          disabled={busy}
          onClick={() =>
            act(async () => {
              const response = await fetch(url, { method: 'DELETE' })
              if (!response.ok) throw new Error()
            })
          }
        >
          Keep the old ones
        </button>
      </div>
    </div>
  )
}
