import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AiChoice, aiNames, recipient, useAi, type Ai } from './AiChoice'
import { explain, request, url } from './api'

export type JobState = {
  active: boolean
  done: number
  total: number
  failed: number
  canceled: number
  error: string | null
  ai?: Ai | null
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
export const count = (n: number, word: string) =>
  `${n.toLocaleString('en')} ${word}${n === 1 ? '' : 's'}`

export async function post<T>(path: string, body: object) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok)
    throw new Error(
      await explain(response, 'That could not be started. Try again.'),
    )
  return (response.status === 204 ? undefined : await response.json()) as T
}

/** Shows exactly what would go to the AI, and what would not. Nothing is sent before Confirm. */
export function SendReview({
  title,
  intro,
  sends,
  what = "the instructional's name and instructor, the titles and transcripts of those parts",
  unit = 'part',
  offerOwn = false,
  extra,
  endpoint,
  close,
  queued,
}: {
  title: string
  intro: ReactNode
  sends: string
  /** The material itself, named before the rest of what is sent. */
  what?: string
  unit?: string
  offerOwn?: boolean
  /** Sent along when confirming. */
  extra?: object
  endpoint: string
  close: () => void
  queued: (digest: string, ai: Ai) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const choice = useAi()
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
    post<Preview>(endpoint + '/preview', offerOwn ? { includeOwn } : {})
      .then((p) => live && setPreview(p))
      .catch((e) => live && setError((e as Error).message))
    return () => {
      live = false
    }
  }, [endpoint, offerOwn, includeOwn])
  async function confirm() {
    if (!preview || busy) return
    setBusy(true)
    setError('')
    try {
      await post(endpoint, {
        ...extra,
        ...(offerOwn && { includeOwn }),
        digest: preview.digest,
        ai: choice.ai,
      })
      queued(preview.digest, choice.ai)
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
      aria-label={title}
      onCancel={(e) => {
        if (busy) e.preventDefault()
        else close()
      }}
    >
      <fieldset disabled={busy}>
        <h2>{title}</h2>
        <p>{intro}</p>
        <AiChoice state={choice} />
        {offerOwn && (
          <label className="row">
            <input
              type="checkbox"
              checked={includeOwn}
              onChange={(e) => setIncludeOwn(e.target.checked)}
            />
            Include techniques I wrote myself
          </label>
        )}
        {!preview && !error && <p>Checking what can be sent…</p>}
        {preview && (
          <>
            <p>
              <strong>
                {count(preview.calls, aiNames[choice.ai] + ' call')}
              </strong>{' '}
              · {count(sent.length, unit)} · {count(preview.words, 'word')} of
              transcript · {count(guides.length, 'technique')}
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
                Sent to {recipient(choice.ai)}: {what}, {sends}. No video,
                stills or audio.
              </p>
            )}
            {!preview.calls && (
              <p>
                No {unit} has a transcript that may be sent. Analyze one first.
              </p>
            )}
            {tooMany && (
              <p>That is too much text to send. Remove some parts first.</p>
            )}
            {!runner && (
              <p className="notice">
                No runner seen recently. This will wait for it.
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
