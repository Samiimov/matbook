import { useEffect, useState } from 'react'
import { aiNames, type Ai } from './AiChoice'
import { clock, list, request, url, type Card } from './api'
import type { Evidence } from './chart'
import { post, SendReview } from './SendReview'
import { Sources } from './Sources'
import { VideoPreview } from './VideoPreview'

const endpoint = '/api/find'
type Moment = {
  kind: 'chapter' | 'said'
  text: string
  videoId: string
  name: string
  startMs: number
}
type Search = {
  id: string
  problem: string
  status: 'active' | 'done' | 'failed' | 'canceled'
  error: string | null
  ai: Ai | null
  answered: boolean | null
  meaning: string
  other: string
  paragraphs: { text: string; evidence: Evidence[] }[]
  techniques: { id: string; name: string; position: string; reason: string }[]
}

/** What matches the typed words, on this computer only. For when you know the name. */
function Quick({ text }: { text: string }) {
  const [cards, setCards] = useState<Card[]>([])
  const [moments, setMoments] = useState<Moment[]>([])
  const [playing, setPlaying] = useState('')
  const words = text.trim()
  useEffect(() => {
    setPlaying('')
    if (words.length < 3) {
      setCards([])
      setMoments([])
      return
    }
    const controller = new AbortController()
    const timer = setTimeout(() => {
      list({ q: words, position: '', role: '' }, controller.signal)
        .then((found) => setCards(found.slice(0, 6)))
        .catch(() => undefined)
      request<Moment[]>(
        endpoint + '/quick?' + new URLSearchParams({ q: words }),
        { signal: controller.signal },
      )
        .then((found) => !controller.signal.aborted && setMoments(found))
        .catch(() => undefined)
    }, 250)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [words])
  if (!cards.length && !moments.length) return null
  return (
    <div className="quick" data-testid="quick">
      {!!cards.length && (
        <>
          <h2>Techniques with these words</h2>
          <ul>
            {cards.map((c) => (
              <li key={c.id}>
                <a href={url({ guide: c.id })}>{c.name}</a>{' '}
                <small>{c.position}</small>
              </li>
            ))}
          </ul>
        </>
      )}
      {!!moments.length && (
        <>
          <h2>Moments with these words</h2>
          <ul>
            {moments.map((m) => {
              const key = m.kind + m.videoId + m.startMs
              const file = m.name.split('/').at(-1)
              return (
                <li key={key}>
                  <button
                    className="chip"
                    aria-label={`Play ${file} at ${clock(m.startMs)}`}
                    aria-expanded={playing === key}
                    onClick={() => setPlaying(playing === key ? '' : key)}
                  >
                    ▶ {clock(m.startMs)}
                  </button>{' '}
                  {m.kind === 'chapter' ? <b>{m.text}</b> : `“${m.text}”`}
                  <br />
                  <small>{file}</small>
                  {playing === key && (
                    <VideoPreview
                      videoId={m.videoId}
                      startMs={m.startMs}
                      controls
                      playsInline
                      autoPlay
                    />
                  )}
                </li>
              )
            })}
          </ul>
        </>
      )}
    </div>
  )
}

function Result({
  item,
  ask,
  remove,
}: {
  item: Search
  ask: (problem: string) => void
  remove: () => void
}) {
  const [confirming, setConfirming] = useState(false)
  const ai = aiNames[item.ai ?? 'codex']
  return (
    <>
      {item.status === 'active' && (
        <p className="live" role="status">
          {ai} is looking through your library…
        </p>
      )}
      {item.status === 'failed' && (
        <p className="problem">
          No answer: {item.error ?? 'something went wrong'}
        </p>
      )}
      {item.status === 'canceled' && <p>Stopped before it was answered.</p>}
      {item.status === 'done' && (item.meaning || item.other) && (
        <div className="row meaning">
          {item.meaning && <small>Understood as: {item.meaning}.</small>}
          {item.other && (
            <button className="chip" onClick={() => ask(item.other)}>
              I meant: {item.other}
            </button>
          )}
        </div>
      )}
      {item.answered === false && (
        <p>
          <strong>Your library has no help with this yet.</strong>
          {!!item.paragraphs.length && ' The closest it comes:'}
        </p>
      )}
      {item.paragraphs.map((p, i) => (
        <div key={i}>
          <p className="essay-text">{p.text}</p>
          <Sources evidence={p.evidence} />
        </div>
      ))}
      {!!item.techniques.length && (
        <>
          <h3>Techniques to work on</h3>
          <ul className="help-techniques">
            {item.techniques.map((t) => (
              <li key={t.id}>
                <a href={url({ guide: t.id })}>{t.name}</a>{' '}
                <small>{t.position}</small>
                {t.reason && (
                  <>
                    <br />
                    {t.reason}
                  </>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="row">
        {item.status === 'done' && <small>Answered by {ai}</small>}
        {confirming ? (
          <>
            <button className="dark" onClick={remove}>
              Delete search
            </button>
            <button onClick={() => setConfirming(false)}>Keep</button>
          </>
        ) : (
          <button className="chip" onClick={() => setConfirming(true)}>
            Delete
          </button>
        )}
      </div>
    </>
  )
}

/** The start page: describe a problem, and get help from your own library. */
export function Home() {
  const [items, setItems] = useState<Search[]>([])
  const [tick, setTick] = useState(0)
  const [text, setText] = useState('')
  // The problem waiting for a look at what is sent.
  const [asking, setAsking] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // What the owner agreed to send, and to whom. The server refuses it once it changes.
  const [agreed, setAgreed] = useState<{ digest: string; ai: Ai }>()
  const refresh = () => setTick((t) => t + 1)
  useEffect(() => {
    let live = true
    request<Search[]>(endpoint)
      .then((next) => live && Array.isArray(next) && setItems(next))
      .catch(() => live && setError('Earlier searches could not be loaded.'))
    return () => {
      live = false
    }
  }, [tick])
  const active = items.some((s) => s.status === 'active')
  useEffect(() => {
    if (!active) return
    const timer = setInterval(refresh, 2000)
    return () => clearInterval(timer)
  }, [active])
  function sent() {
    setText('')
    setAsking('')
    setError('')
    refresh()
  }
  async function ask(words: string) {
    const problem = words.trim()
    if (!problem || busy) return
    if (!agreed) return setAsking(problem)
    setBusy(true)
    try {
      await post(endpoint, { problem, ...agreed })
      sent()
    } catch (e) {
      const reason = (e as Error).message
      if (reason.includes('has changed')) {
        setAgreed(undefined)
        setAsking(problem)
      } else setError(reason)
    } finally {
      setBusy(false)
    }
  }
  async function remove(id: string) {
    try {
      const response = await fetch(`${endpoint}/${id}`, { method: 'DELETE' })
      if (!response.ok && response.status !== 404) throw new Error()
      setError('')
    } catch {
      setError('Could not delete that search. Try again.')
    }
    refresh()
  }
  return (
    <div className="essay home">
      <h1>What are you struggling with?</h1>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          ask(text)
        }}
      >
        <textarea
          rows={2}
          maxLength={500}
          aria-label="Describe your problem"
          placeholder="They keep passing me on the outside"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            // Enter searches, Shift+Enter starts a new line; never while composing text.
            if (
              e.key === 'Enter' &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault()
              ask(text)
            }
          }}
        />
        <div className="row">
          <button className="dark" disabled={busy || !text.trim()}>
            Find help
          </button>
          {agreed ? (
            <>
              <small>{aiNames[agreed.ai]} answers.</small>
              <button
                type="button"
                className="chip"
                onClick={() => setAgreed(undefined)}
              >
                Choose again
              </button>
            </>
          ) : (
            <small>
              Asks an AI to search your library. Matches show while you type.
            </small>
          )}
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
      <Quick text={text} />
      {items.map((item, i) => (
        <details
          className="page-section"
          data-testid="search"
          key={item.id}
          open={i === 0}
        >
          <summary>
            <h2>{item.problem}</h2>
          </summary>
          <Result item={item} ask={ask} remove={() => remove(item.id)} />
        </details>
      ))}
      {asking && (
        <SendReview
          title="Find help"
          intro="The AI reads your library and answers from it alone. Your next searches go straight through while its contents stay the same."
          unit="video"
          what="your problem, the chapter titles and transcripts of those videos"
          sends="and the names, positions and cues of your techniques. No file names"
          extra={{ problem: asking }}
          endpoint={endpoint}
          close={() => setAsking('')}
          queued={(digest, ai) => {
            setAgreed({ digest, ai })
            sent()
          }}
        />
      )}
    </div>
  )
}
