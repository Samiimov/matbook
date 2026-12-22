import { useEffect, useState } from 'react'
import { aiNames, useAi, type Ai } from './AiChoice'
import { request, send, url } from './api'

type Side = {
  id: string
  name: string
  groupId: string | null
  versionCount: number
  instructor: string
}
type Suggestion = {
  id: string
  a: Side
  b: Side
  score: number
  verdict: 'same' | 'different' | null
  reason: string | null
  asking: boolean
  ai?: Ai | null
}

function Name({ side }: { side: Side }) {
  return (
    <a href={url({ view: '', guide: side.id })}>
      {side.name}
      <small>
        {side.versionCount > 1
          ? ` · ${side.versionCount} versions`
          : side.instructor
            ? ` · ${side.instructor}`
            : ''}
      </small>
    </a>
  )
}

export function Duplicates() {
  const [items, setItems] = useState<Suggestion[]>()
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const [busy, setBusy] = useState(false)
  const { ai } = useAi()
  useEffect(() => {
    request<Suggestion[]>('/api/suggestions')
      .then(setItems)
      .catch(() => setError('Cannot load suggestions.'))
  }, [tick])
  useEffect(() => {
    if (!items?.some((s) => s.asking)) return
    const timer = setTimeout(() => setTick((t) => t + 1), 2000)
    return () => clearTimeout(timer)
  }, [items])
  async function act(path: string, body?: object) {
    setBusy(true)
    setError('')
    try {
      await send(path, 'POST', body)
    } catch {
      setError('Not saved. Try again.')
    }
    setBusy(false)
    setTick((t) => t + 1)
  }
  return (
    <>
      <h1>Duplicates</h1>
      <p>
        Techniques with the same name are grouped automatically. These look
        similar: decide whether they are the same technique. Nothing is grouped
        without you.
      </p>
      <button disabled={busy} onClick={() => act('/api/suggestions/find')}>
        Find duplicates
      </button>
      {error && <p role="alert">{error}</p>}
      <p data-testid="duplicates-status">
        {!items
          ? 'Loading…'
          : items.length
            ? `${items.length} ${items.length === 1 ? 'suggestion' : 'suggestions'}`
            : 'No suggestions right now.'}
      </p>
      {items?.map((s) => (
        <article key={s.id} data-testid="suggestion">
          <p>
            <Name side={s.a} /> looks like <Name side={s.b} />
          </p>
          {s.asking && (
            <p className="live">Asking {aiNames[s.ai ?? 'codex']}…</p>
          )}
          {s.verdict && (
            <p className={s.verdict === 'same' ? '' : 'problem'}>
              {aiNames[s.ai ?? 'codex']}:{' '}
              {s.verdict === 'same' ? 'same technique' : 'different techniques'}
              {s.reason ? ` · ${s.reason}` : ''}
            </p>
          )}
          <div className="row">
            <button
              className="dark"
              disabled={busy}
              onClick={() => act(`/api/suggestions/${s.id}/same`)}
            >
              Same technique
            </button>
            <button
              disabled={busy}
              onClick={() => act(`/api/suggestions/${s.id}/different`)}
            >
              Different
            </button>
            {!s.verdict && !s.asking && (
              <button
                disabled={busy}
                onClick={() => act(`/api/suggestions/${s.id}/ask`, { ai })}
              >
                Ask {aiNames[ai]}
              </button>
            )}
          </div>
        </article>
      ))}
    </>
  )
}
