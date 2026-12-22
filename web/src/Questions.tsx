import { useEffect, useState } from 'react'
import { aiNames, type Ai } from './AiChoice'
import { request } from './api'
import type { Evidence } from './chart'
import { post, SendReview } from './SendReview'
import { Sources } from './Sources'

type Question = {
  id: string
  question: string
  status: 'active' | 'done' | 'failed' | 'canceled'
  error: string | null
  answered: boolean | null
  ai?: Ai | null
  paragraphs: { text: string; evidence: Evidence[] }[]
}

function Answer({ item, remove }: { item: Question; remove: () => void }) {
  const [confirming, setConfirming] = useState(false)
  return (
    <article data-testid="question">
      <h3>{item.question}</h3>
      {item.status === 'active' && (
        <p className="live" role="status">
          {aiNames[item.ai ?? 'codex']} is looking for the answer…
        </p>
      )}
      {item.status === 'failed' && (
        <p className="problem">
          No answer: {item.error ?? 'something went wrong'}
        </p>
      )}
      {item.status === 'canceled' && <p>Stopped before it was answered.</p>}
      {item.answered === false && (
        <p>
          <strong>This instructional does not answer that.</strong>
          {!!item.paragraphs.length && ' The closest it comes:'}
        </p>
      )}
      {item.paragraphs.map((p, i) => (
        <div key={i}>
          <p className="essay-text">{p.text}</p>
          <Sources evidence={p.evidence} />
        </div>
      ))}
      <div className="row">
        {item.status === 'done' && (
          <small>Answered by {aiNames[item.ai ?? 'codex']}</small>
        )}
        {confirming ? (
          <>
            <button className="dark" onClick={remove}>
              Delete question
            </button>
            <button onClick={() => setConfirming(false)}>Keep</button>
          </>
        ) : (
          <button className="chip" onClick={() => setConfirming(true)}>
            Delete
          </button>
        )}
      </div>
    </article>
  )
}

/** Ask the chosen AI about the instructional; every answer links to the moments it comes from. */
export function Questions({ id }: { id: string }) {
  const endpoint = `/api/instructionals/${id}/questions`
  const [items, setItems] = useState<Question[]>()
  const [tick, setTick] = useState(0)
  const [text, setText] = useState('')
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // What the owner agreed to send, and to whom. The server refuses it once it changes.
  const [agreed, setAgreed] = useState<{ digest: string; ai: Ai }>()
  const refresh = () => setTick((t) => t + 1)
  useEffect(() => {
    let live = true
    request<Question[]>(endpoint)
      .then((next) => live && setItems(next))
      .catch(() => live && setError('The questions could not be loaded.'))
    return () => {
      live = false
    }
  }, [endpoint, tick])
  const active = !!items?.some((q) => q.status === 'active')
  useEffect(() => {
    if (!active) return
    const timer = setInterval(refresh, 2000)
    return () => clearInterval(timer)
  }, [active])
  function sent() {
    setText('')
    setError('')
    refresh()
  }
  async function ask() {
    if (!text.trim() || busy) return
    if (!agreed) return setAsking(true)
    setBusy(true)
    try {
      await post(endpoint, { question: text.trim(), ...agreed })
      sent()
    } catch (e) {
      const reason = (e as Error).message
      if (reason.includes('has changed')) {
        setAgreed(undefined)
        setAsking(true)
      } else setError(reason)
    } finally {
      setBusy(false)
    }
  }
  async function remove(question: string) {
    try {
      const response = await fetch(`${endpoint}/${question}`, {
        method: 'DELETE',
      })
      if (!response.ok && response.status !== 404) throw new Error()
      setError('')
    } catch {
      setError('Could not delete that question. Try again.')
    }
    refresh()
  }
  return (
    <div className="essay" data-testid="questions">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          ask()
        }}
      >
        <label>
          Ask about this instructional
          <textarea
            rows={2}
            maxLength={500}
            placeholder="What should I do when the knee shield is high?"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              // Enter asks, Shift+Enter starts a new line; never while composing text.
              if (
                e.key === 'Enter' &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault()
                ask()
              }
            }}
          />
        </label>
        <div className="row">
          <button className="dark" disabled={busy || !text.trim()}>
            Ask
          </button>
          {agreed ? (
            <>
              <small>
                {aiNames[agreed.ai]} answers, one call per question.
              </small>
              <button
                type="button"
                className="chip"
                onClick={() => setAgreed(undefined)}
              >
                Choose again
              </button>
            </>
          ) : (
            <small>One AI call per question.</small>
          )}
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
      {items?.map((item) => (
        <Answer key={item.id} item={item} remove={() => remove(item.id)} />
      ))}
      {asking && (
        <SendReview
          title="Ask a question"
          intro="The AI answers from this instructional only. Your next questions go straight through while this text stays the same."
          sends="the names, positions and cues of its techniques, and your question"
          extra={{ question: text.trim() }}
          endpoint={endpoint}
          close={() => setAsking(false)}
          queued={(digest, ai) => {
            setAgreed({ digest, ai })
            setAsking(false)
            sent()
          }}
        />
      )}
    </div>
  )
}
