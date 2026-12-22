import { useEffect, useRef, useState } from 'react'
import { explain, request, url } from './api'

type State = {
  active: boolean
  done: number
  total: number
  failed: number
  canceled: number
  error: string | null
}
type Item = { id: string; name: string; reason: string | null }
type Preview = {
  calls: number
  maxCalls: number
  words: number
  parts: (Item & { title: string })[]
  guides: Item[]
  digest: string
}
const count = (n: number, word: string) =>
  `${n.toLocaleString('en')} ${word}${n === 1 ? '' : 's'}`

async function post<T>(path: string, body: object) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok)
    throw new Error(
      await explain(response, 'Suggestions could not be started. Try again.'),
    )
  return (response.status === 204 ? undefined : await response.json()) as T
}

function Review({
  endpoint,
  close,
  queued,
}: {
  endpoint: string
  close: () => void
  queued: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [includeOwn, setIncludeOwn] = useState(false)
  const [preview, setPreview] = useState<Preview>()
  const [runner, setRunner] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    request<{ lastSeen: string | null }>('/api/runner-status')
      .then(({ lastSeen }) =>
        setRunner(!!lastSeen && Date.now() - Date.parse(lastSeen) < 120000),
      )
      .catch(() => setRunner(false))
    return () => modal.close()
  }, [])
  useEffect(() => {
    let live = true
    // What was shown no longer matches the choice, so it cannot be confirmed.
    setPreview(undefined)
    post<Preview>(endpoint + '/preview', { includeOwn })
      .then((p) => live && setPreview(p))
      .catch((e) => live && setError((e as Error).message))
    return () => {
      live = false
    }
  }, [endpoint, includeOwn])
  async function confirm() {
    if (!preview || busy) return
    setBusy(true)
    setError('')
    try {
      await post(endpoint, { includeOwn, digest: preview.digest })
      queued()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  const sent = preview?.parts.filter((p) => !p.reason) ?? []
  const guides = preview?.guides.filter((g) => !g.reason) ?? []
  const left = preview
    ? [
        ...preview.parts
          .filter((p) => p.reason)
          .map((p) => ({ ...p, label: p.title, part: true })),
        ...preview.guides
          .filter((g) => g.reason)
          .map((g) => ({ ...g, label: g.name, part: false })),
      ]
    : []
  const tooMany = !!preview && preview.calls > preview.maxCalls
  return (
    <dialog
      ref={dialog}
      aria-label="Suggest links"
      onCancel={(e) => {
        if (busy) e.preventDefault()
        else close()
      }}
    >
      <fieldset disabled={busy}>
        <h2>Suggest links</h2>
        <p>
          Codex reads the text of this instructional and suggests boxes and
          arrows. Nothing you added or changed is touched, and you review every
          suggestion.
        </p>
        <label className="row">
          <input
            type="checkbox"
            checked={includeOwn}
            onChange={(e) => setIncludeOwn(e.target.checked)}
          />
          Include my own guides
        </label>
        {!preview && !error && <p>Checking what can be sent…</p>}
        {preview && (
          <>
            <p>
              <strong>{count(preview.calls, 'Codex call')}</strong> ·{' '}
              {count(sent.length, 'part')} · {count(preview.words, 'word')} of
              transcript · {count(guides.length, 'guide')}
            </p>
            {!!left.length && (
              <>
                <h3>Not sent</h3>
                <ul>
                  {left.map((item) => (
                    <li key={item.id} className="chart-text">
                      {item.label}: {item.reason}
                      {item.reason === 'not analyzed yet' && item.part && (
                        <>
                          {' · '}
                          <a
                            href={url({
                              view: 'chapters',
                              instructional: '',
                              folder: item.name
                                .split('/')
                                .slice(0, -1)
                                .join('/'),
                            })}
                          >
                            Analyze first
                          </a>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {preview.calls > 0 && (
              <p className="disclosure">
                Sent to OpenAI through your Codex subscription: the
                instructional's name and instructor, the titles and transcripts
                of those parts, the names, positions and cues of its guides, and
                the labels of boxes already in the chart. No video, stills or
                audio.
              </p>
            )}
            {!preview.calls && (
              <p>
                No part has a transcript that may be sent. Analyze a part first.
              </p>
            )}
            {tooMany && (
              <p>
                That is more than {preview.maxCalls} calls. Remove some parts
                first.
              </p>
            )}
            {!runner && (
              <p className="notice">
                No runner seen recently. The suggestions will wait for it.
              </p>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button
            className="dark"
            disabled={!preview?.calls || tooMany}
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

/** Starts a run, follows it, and offers to accept or reject everything it suggested. */
export function SuggestLinks({
  id,
  waiting,
  changed,
  review,
}: {
  id: string
  waiting: number
  changed: () => void
  review: (action: 'accept' | 'reject') => Promise<boolean>
}) {
  const endpoint = `/api/instructionals/${id}/suggest`
  const [state, setState] = useState<State>()
  const [tick, setTick] = useState(0)
  const [asking, setAsking] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [error, setError] = useState('')
  const finished = useRef<number>(undefined)
  useEffect(() => {
    let live = true
    request<State>(endpoint)
      .then((next) => {
        if (!live) return
        // Show each call's suggestions as soon as it ends.
        if (finished.current !== undefined && next.done > finished.current)
          changed()
        finished.current = next.done
        setState(next)
      })
      .catch(() => undefined) // The chart itself still works.
    return () => {
      live = false
    }
  }, [endpoint, tick])
  useEffect(() => {
    if (!state?.active) return
    const timer = setInterval(() => setTick((t) => t + 1), 2000)
    return () => clearInterval(timer)
  }, [state?.active])
  async function stop() {
    try {
      await post(endpoint + '/cancel', {})
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
    setTick((t) => t + 1)
  }
  return (
    <div>
      <div className="row">
        <button
          className="dark"
          disabled={state?.active}
          onClick={() => setAsking(true)}
        >
          Suggest links
        </button>
        {state?.active && (
          <>
            <span className="live" role="status">
              Codex is reading the text…{' '}
              {state.total > 1 && `${state.done} of ${state.total} calls done`}
            </span>
            <button className="chip" onClick={stop}>
              Stop suggesting
            </button>
          </>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {state && !state.active && state.error && (
        <p className={state.failed ? 'problem' : ''}>
          {state.failed > 0 && 'Some suggestions could not be written: '}
          {state.error}
        </p>
      )}
      {waiting > 0 && (
        <div className="row check">
          <strong>{count(waiting, 'suggestion')} to review</strong>
          {rejecting ? (
            <>
              <span>Rejected items will not be suggested again.</span>
              <button
                className="dark"
                onClick={async () => {
                  if (await review('reject')) setRejecting(false)
                }}
              >
                Confirm reject
              </button>
              <button onClick={() => setRejecting(false)}>Keep them</button>
            </>
          ) : (
            <>
              <button className="chip" onClick={() => review('accept')}>
                Accept all
              </button>
              <button className="chip" onClick={() => setRejecting(true)}>
                Reject all
              </button>
            </>
          )}
        </div>
      )}
      {asking && (
        <Review
          endpoint={endpoint}
          close={() => setAsking(false)}
          queued={() => {
            setAsking(false)
            finished.current = 0
            setTick((t) => t + 1)
          }}
        />
      )}
    </div>
  )
}
