import { useEffect, useState } from 'react'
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

export function Analyses() {
  const [items, setItems] = useState<Analysis[]>()
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const busy = items?.some((a) => activeAnalysis.includes(a.status))
  useEffect(() => {
    let live = true
    request<Analysis[]>('/api/analyses')
      .then((list) => {
        if (live) {
          setItems(list)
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
        Start new analyses from <a href={url({ view: 'videos' })}>Videos</a>.
        Analyses run on your computer:{' '}
        <code>uv run --project runner matbook-analyze --watch</code>
      </p>
      {error && <p role="alert">{error}</p>}
      {items?.length === 0 && <p>No analyses yet.</p>}
      {items?.map((a) => (
        <article key={a.id} data-testid="analysis">
          <div className="row spread">
            <b>{analysisLabels[a.status]}</b>
            <small>{modeLabels[a.mode]}</small>
          </div>
          <h2>{a.name}</h2>
          <small>
            {clock(a.startMs)}–{clock(a.endMs)}
            {a.instructor && ' · ' + a.instructor}
          </small>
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
