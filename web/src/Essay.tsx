import { useEffect, useState } from 'react'
import { aiNames, type Ai } from './AiChoice'
import { explain, request } from './api'
import type { Evidence } from './chart'
import { post, SendReview, type JobState } from './SendReview'
import { Sources } from './Sources'

type Paragraph = { text: string; evidence: Evidence[] }
type Data = {
  essay: {
    paragraphs: Paragraph[]
    edited: boolean
    canRestore: boolean
    parts: number
    writtenAt: string
    ai?: Ai
  } | null
  job: JobState
}

/** A short readable text about the instructional: written by an AI, edited by the owner. */
export function Essay({ id }: { id: string }) {
  const endpoint = `/api/instructionals/${id}/essay`
  const [data, setData] = useState<Data>()
  const [tick, setTick] = useState(0)
  const [asking, setAsking] = useState(false)
  const [draft, setDraft] = useState<string>()
  const [sources, setSources] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const refresh = () => setTick((t) => t + 1)
  useEffect(() => {
    let live = true
    request<Data>(endpoint)
      .then((next) => live && setData(next))
      .catch(() => live && setError('The essay could not be loaded.'))
    return () => {
      live = false
    }
  }, [endpoint, tick])
  const active = !!data?.job.active
  useEffect(() => {
    if (!active) return
    const timer = setInterval(refresh, 2000)
    return () => clearInterval(timer)
  }, [active])
  async function change(method: string, path: string, body?: object) {
    setBusy(true)
    try {
      const response = await fetch(endpoint + path, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: body && JSON.stringify(body),
      })
      if (!response.ok)
        throw new Error(await explain(response, 'Could not save. Try again.'))
      setData((await response.json()) as Data)
      setError('')
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setBusy(false)
    }
  }
  const essay = data?.essay
  const text = essay?.paragraphs.map((p) => p.text).join('\n\n') ?? ''
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setNote('Copied')
    } catch {
      setNote('Could not copy. Select the text instead.')
    }
  }
  if (!data) return error ? <p role="alert">{error}</p> : <p>Loading…</p>
  return (
    <div className="essay" data-testid="essay">
      {error && <p role="alert">{error}</p>}
      {active && (
        <div className="row">
          <span className="live" role="status">
            {aiNames[data.job.ai ?? 'codex']} is writing the essay…
          </span>
          <button
            className="chip"
            onClick={async () => {
              try {
                await post(endpoint + '/cancel', {})
              } catch (e) {
                setError((e as Error).message)
              }
              refresh()
            }}
          >
            Stop writing
          </button>
        </div>
      )}
      {!active && data.job.error && (
        <p className={data.job.failed ? 'problem' : ''}>
          {data.job.failed > 0 && 'The essay could not be written: '}
          {data.job.error}
        </p>
      )}
      {!essay && !active && (
        <p>
          A short text about what this instructional teaches, written by an AI
          from the transcripts of its analyzed parts.
        </p>
      )}
      {essay && draft === undefined && (
        <>
          {essay.paragraphs.map((p, i) => (
            <div key={i}>
              <p className="essay-text">{p.text}</p>
              {sources && <Sources evidence={p.evidence} />}
            </div>
          ))}
          <small>
            Written by {aiNames[essay.ai ?? 'codex']} from {essay.parts}{' '}
            {essay.parts === 1 ? 'part' : 'parts'} on{' '}
            {new Date(essay.writtenAt).toLocaleDateString()}
            {essay.edited && ' · Edited by you'}
          </small>
        </>
      )}
      {draft !== undefined && (
        <form
          onSubmit={async (e) => {
            e.preventDefault()
            if (await change('PUT', '', { text: draft })) setDraft(undefined)
          }}
        >
          <label>
            Essay text
            <textarea
              rows={16}
              maxLength={20000}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
          </label>
          <small>Leave an empty line between paragraphs.</small>
          <div className="row">
            <button className="dark" disabled={busy || !draft.trim()}>
              Save essay
            </button>
            <button type="button" onClick={() => setDraft(undefined)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {draft === undefined && (
        <div className="row essay-actions">
          <button
            className={essay ? 'chip' : 'dark'}
            disabled={active}
            onClick={() => setAsking(true)}
          >
            {essay ? 'Write again' : 'Write essay'}
          </button>
          {essay && (
            <>
              <button className="chip" onClick={() => setDraft(text)}>
                Edit
              </button>
              <button
                className="chip"
                aria-pressed={sources}
                onClick={() => setSources(!sources)}
              >
                {sources ? 'Hide sources' : 'Show sources'}
              </button>
              <button className="chip" onClick={copy}>
                Copy text
              </button>
              {essay.canRestore && (
                <button
                  className="chip"
                  disabled={busy || active}
                  onClick={() => change('POST', '/restore')}
                >
                  Switch to the other version
                </button>
              )}
              {note && <small role="status">{note}</small>}
            </>
          )}
        </div>
      )}
      {asking && (
        <SendReview
          title={essay ? 'Write the essay again' : 'Write essay'}
          intro={
            'The AI reads the transcripts and writes a concise text about what is taught.' +
            (essay
              ? ' The current version is kept, so you can switch back.'
              : '')
          }
          sends="and the names, positions and cues of its techniques"
          endpoint={endpoint}
          close={() => setAsking(false)}
          queued={() => {
            setAsking(false)
            setNote('')
            refresh()
          }}
        />
      )}
    </div>
  )
}
