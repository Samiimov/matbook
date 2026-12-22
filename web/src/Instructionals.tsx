import { useEffect, useState } from 'react'
import {
  clock,
  explain,
  labels,
  list,
  request,
  send,
  url,
  type Card,
} from './api'
import { VideoPreview } from './VideoPreview'
import { ChartEditor } from './ChartEditor'
import { Builds } from './Builds'
import { Essay } from './Essay'
import { Questions } from './Questions'
import { Section } from './Section'

const endpoint = '/api/instructionals'
type Summary = {
  id: string
  name: string
  instructor: string
  parts: number
  guides: number
}
type Part = {
  id: string
  videoId: string
  name: string
  title: string
  startMs: number
  endMs: number
  available: boolean
  analysis: 'none' | 'active' | 'done'
}
type Guide = {
  id: string
  name: string
  position: string
  role: string
  status: keyof typeof labels
  partTitle: string | null
  origin: 'auto' | 'manual'
}
type Detail = {
  id: string
  name: string
  instructor: string
  summary: string
  parts: Part[]
  guides: Guide[]
}
const analysisLabels = {
  none: 'Not analyzed',
  active: 'Analyzing',
  done: 'Analyzed',
}
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
const home = () => url({ view: 'instructionals', instructional: '' })

function List() {
  const [items, setItems] = useState<Summary[]>()
  const [error, setError] = useState(false)
  function load() {
    request<Summary[]>(endpoint)
      .then(setItems)
      .catch(() => setError(true))
  }
  useEffect(load, [])
  return (
    <>
      <h1>Instructionals</h1>
      {error && <p role="alert">Could not load the instructionals.</p>}
      {!items && !error && <p>Loading…</p>}
      <Builds changed={load} />
      {items && !items.length && (
        <p>
          Nothing here yet. Open a folder in{' '}
          <a href={url({ view: 'videos' })}>Videos</a> and choose{' '}
          <strong>Turn into instructional</strong>, or tick chapters in{' '}
          <a href={url({ view: 'chapters' })}>Chapters</a> and choose{' '}
          <strong>Create instructional</strong>.
        </p>
      )}
      {items?.map((i) => (
        <article className="setting" key={i.id}>
          <h3>
            <a href={url({ view: 'instructionals', instructional: i.id })}>
              {i.name}
            </a>
          </h3>
          <small>
            {i.instructor && `${i.instructor} · `}
            {plural(i.parts, 'part')} · {plural(i.guides, 'technique')}
          </small>
        </article>
      ))}
    </>
  )
}

function Thumbnail({ part }: { part: Part }) {
  const [hidden, hide] = useState(false)
  if (hidden) return null
  return (
    <img
      alt=""
      loading="lazy"
      src={`/api/indexing/${part.videoId}/image/${part.startMs}`}
      onError={() => hide(true)}
    />
  )
}

function Attach({ id, saved }: { id: string; saved: (d: Detail) => void }) {
  const [term, setTerm] = useState('')
  const [found, setFound] = useState<Card[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    if (!term.trim()) return setFound([])
    const controller = new AbortController()
    const timer = setTimeout(
      () =>
        list({ q: term, position: '', role: '' }, controller.signal)
          .then(setFound)
          .catch(() => undefined),
      250,
    )
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [term])
  async function attach(card: Card) {
    try {
      saved(await send<Detail>(`${endpoint}/${id}/guides/${card.id}`, 'PUT'))
      setTerm('')
      setError('')
    } catch {
      setError('Could not attach that technique. Try again.')
    }
  }
  return (
    <div>
      <label>
        Find a technique to attach
        <input
          type="search"
          value={term}
          onChange={(e) => setTerm(e.target.value)}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      {found.slice(0, 8).map((card) => (
        <div className="row" key={card.id}>
          <span>
            {card.name} <small>{card.position}</small>
          </span>
          <button
            className="chip"
            aria-label={`Attach ${card.name}`}
            onClick={() => attach(card)}
          >
            Attach
          </button>
        </div>
      ))}
    </div>
  )
}

function Page({ id }: { id: string }) {
  const [data, setData] = useState<Detail>()
  const [error, setError] = useState('')
  const [form, setForm] = useState({ name: '', instructor: '', summary: '' })
  const [playing, setPlaying] = useState('')
  const [confirming, setConfirming] = useState(false)
  // The part being renamed and its draft title.
  const [renaming, setRenaming] = useState<{ id: string; title: string }>()
  function show(next: Detail) {
    setData(next)
    setForm({
      name: next.name,
      instructor: next.instructor,
      summary: next.summary,
    })
  }
  async function load() {
    try {
      show(await request<Detail>(`${endpoint}/${id}`))
      setError('')
    } catch {
      setError('This instructional could not be loaded.')
    }
  }
  useEffect(() => {
    load()
  }, [id])
  useEffect(() => {
    if (!data?.parts.some((p) => p.analysis === 'active')) return
    const timer = setTimeout(load, 4000)
    return () => clearTimeout(timer)
  }, [data])
  async function change(method: string, path: string, body?: object) {
    try {
      const response = await fetch(`${endpoint}/${id}${path}`, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: body && JSON.stringify(body),
      })
      if (!response.ok)
        throw new Error(await explain(response, 'Could not save that change.'))
      if (response.status === 204) return true
      show((await response.json()) as Detail)
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }
  if (error && !data)
    return (
      <>
        <p role="alert">{error}</p>
        <a href={home()}>All instructionals</a>
      </>
    )
  if (!data) return <p>Loading…</p>
  const analyzing = data.parts.filter((p) => p.analysis === 'active').length
  const dirty =
    form.name !== data.name ||
    form.instructor !== data.instructor ||
    form.summary !== data.summary
  return (
    <>
      <a href={home()}>← All instructionals</a>
      <h1>{data.name}</h1>
      {error && <p role="alert">{error}</p>}
      <form
        className="instructional-details"
        onSubmit={(e) => {
          e.preventDefault()
          change('PATCH', '', form)
        }}
      >
        <label>
          Name
          <input
            maxLength={200}
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
          />
        </label>
        <label>
          Instructor
          <input
            maxLength={200}
            value={form.instructor}
            onChange={(e) => setForm({ ...form, instructor: e.target.value })}
          />
        </label>
        <label>
          Summary
          <textarea
            maxLength={5000}
            value={form.summary}
            onChange={(e) => setForm({ ...form, summary: e.target.value })}
          />
        </label>
        <button className="dark" disabled={!dirty || !form.name.trim()}>
          Save details
        </button>
      </form>
      {analyzing > 0 && (
        <div className="row check">
          <span className="live" role="status">
            Analyzing: {data.parts.filter((p) => p.analysis === 'done').length}{' '}
            of {data.parts.length} parts done, {analyzing} to go. Techniques
            appear as each part finishes.
          </span>
          <button
            className="chip"
            onClick={() => change('POST', '/analyses/cancel')}
          >
            Stop analyzing
          </button>
        </div>
      )}
      <Section id="essay" title="Essay">
        <Essay id={id} />
      </Section>
      <Section id="question" title="Questions">
        <Questions id={id} />
      </Section>
      <Section id="parts" title={`Parts (${data.parts.length})`}>
        {data.parts.map((part) => (
          <article className="setting" data-testid="part" key={part.id}>
            <div className="chapter-link">
              {part.available && <Thumbnail part={part} />}
              <span>
                {renaming?.id === part.id ? (
                  <span className="row">
                    <label>
                      Part title
                      <input
                        maxLength={500}
                        value={renaming.title}
                        onChange={(e) =>
                          setRenaming({ id: part.id, title: e.target.value })
                        }
                      />
                    </label>
                    <button
                      className="dark"
                      disabled={!renaming.title.trim()}
                      onClick={async () => {
                        await change('PATCH', `/parts/${part.id}`, {
                          title: renaming.title.trim(),
                        })
                        setRenaming(undefined)
                      }}
                    >
                      Save title
                    </button>
                    <button onClick={() => setRenaming(undefined)}>
                      Cancel
                    </button>
                  </span>
                ) : (
                  <strong>{part.title}</strong>
                )}
                <br />
                <small>
                  {part.name} · {clock(part.startMs)} – {clock(part.endMs)}
                </small>
              </span>
            </div>
            <div className="row">
              <small>{analysisLabels[part.analysis]}</small>
              {part.analysis === 'none' && part.available && (
                <a
                  href={url({
                    view: 'chapters',
                    folder: part.name.split('/').slice(0, -1).join('/'),
                  })}
                >
                  Analyze in Chapters
                </a>
              )}
              {part.available ? (
                <button
                  className="chip"
                  onClick={() => setPlaying(playing === part.id ? '' : part.id)}
                >
                  {playing === part.id ? 'Close' : 'Play'}
                </button>
              ) : (
                <small className="notice">
                  Unavailable: the video was moved or changed.
                </small>
              )}
              <button
                className="chip"
                onClick={() => setRenaming({ id: part.id, title: part.title })}
              >
                Rename
              </button>
              <button
                className="chip"
                onClick={() => change('DELETE', `/parts/${part.id}`)}
              >
                Remove part
              </button>
            </div>
            {playing === part.id && (
              <VideoPreview
                videoId={part.videoId}
                startMs={part.startMs}
                controls
                playsInline
                autoPlay
              />
            )}
          </article>
        ))}
      </Section>
      <Section id="guides" title={`Techniques (${data.guides.length})`}>
        {!data.guides.length && <p>No techniques attached yet.</p>}
        {data.guides.map((g) => (
          <article className="setting" data-testid="guide" key={g.id}>
            <a href={url({ view: '', guide: g.id, instructional: '' })}>
              {g.name}
            </a>
            <br />
            <small>
              {g.position} · {g.role} · {labels[g.status]}
              {g.partTitle && ` · ${g.partTitle}`}
              {g.origin === 'manual' && ' · attached by you'}
            </small>
            <div className="row">
              <button
                className="chip"
                onClick={() => change('DELETE', `/guides/${g.id}`)}
              >
                Detach
              </button>
            </div>
          </article>
        ))}
        <Attach id={id} saved={show} />
      </Section>
      <Section id="chart" title="Flow chart">
        <ChartEditor id={id} guides={data.guides} />
      </Section>
      <h2>Delete</h2>
      {confirming ? (
        <div className="row">
          <p>Delete this instructional? Techniques and videos are kept.</p>
          <button
            className="dark"
            onClick={async () => {
              if (await change('DELETE', '')) location.href = home()
            }}
          >
            Confirm delete
          </button>
          <button onClick={() => setConfirming(false)}>Keep</button>
        </div>
      ) : (
        <button onClick={() => setConfirming(true)}>
          Delete instructional
        </button>
      )}
    </>
  )
}

export function Instructionals() {
  const id = new URLSearchParams(location.search).get('instructional')
  return id ? <Page id={id} /> : <List />
}
