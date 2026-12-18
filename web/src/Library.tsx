import { useEffect, useState } from 'react'
import { type Card, type Filters, list, request, labels, url } from './api'

function Sketch({ role, index }: { role: string; index: number }) {
  return (
    <div className={'sketch tone' + (index % 3)} aria-hidden="true">
      <svg
        viewBox="0 0 300 145"
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <ellipse cx="150" cy="124" rx="113" ry="8" fill="#18413717" />
        <g
          transform={
            role === 'bottom' ? 'translate(300 0) scale(-1 1)' : undefined
          }
          strokeWidth="16"
        >
          <g stroke="#de845c">
            <circle cx="72" cy="104" r="9" />
            <path d="M103 106L154 110" strokeWidth="32" />
            <path d="M116 104L130 75L160 70M151 109L204 69L238 118" />
          </g>
          <g
            stroke="#134847"
            transform={`rotate(${((index % 3) - 1) * 7} 154 94)`}
          >
            <circle cx="104" cy="40" r="10" />
            <path d="M131 58L172 78" strokeWidth="34" />
            <path d="M125 60L98 77L91 117M166 78L212 98L262 115" />
            <path
              stroke="#2b7470"
              d="M138 60L146 96L113 112M174 80L177 119L220 119"
            />
            <path d="M160 53L146 82" stroke="white" strokeWidth="5" />
          </g>
          <path d="M151 112L191 87L216 107" stroke="#f3a277" />
        </g>
      </svg>
    </div>
  )
}

export function Library() {
  const params = new URLSearchParams(location.search)
  const [filters, set] = useState<Filters>({
    q: params.get('q') || '',
    position: params.get('position') || '',
    role: params.get('role') || '',
  })
  const [choices, setChoices] = useState<{
    positions: string[]
    tags: string[]
  }>({ positions: [], tags: [] })
  const [cards, show] = useState<Card[]>([])
  const [state, status] = useState('Loading…')
  const [filtersFailed, setFiltersFailed] = useState(false)
  useEffect(() => {
    request<typeof choices>('/api/filters')
      .then(setChoices)
      .catch(() => setFiltersFailed(true))
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    status('Loading…')
    list(filters, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return
        show(result)
        status(result.length ? '' : 'No matches')
        const y = Number(new URLSearchParams(location.search).get('scroll'))
        if (y) requestAnimationFrame(() => window.scrollTo(0, y))
      })
      .catch(() => {
        if (!controller.signal.aborted)
          status('Library unavailable. Reload to retry.')
      })
    return () => controller.abort()
  }, [filters])
  function update(change: Partial<Filters>) {
    const next = { ...filters, ...change }
    history.replaceState(null, '', url({ ...next, scroll: '' }))
    set(next)
  }
  const words = filters.q.trim().split(/\s+/).filter(Boolean)
  return (
    <>
      <div className="row spread">
        <h1>Technique library</h1>
        <a className="btn dark" href={url({ edit: 'new' })}>
          New technique
        </a>
      </div>
      <div className="search">
        <input
          type="search"
          aria-label="Search techniques"
          placeholder="Search a technique or #tag"
          value={filters.q}
          onChange={(e) => update({ q: e.target.value })}
        />
        <select
          aria-label="Position"
          value={filters.position}
          onChange={(e) => update({ position: e.target.value })}
        >
          <option value="">All positions</option>
          {choices.positions.map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
        <select
          aria-label="Role"
          value={filters.role}
          onChange={(e) => update({ role: e.target.value })}
        >
          <option value="">Both roles</option>
          <option value="top">Top</option>
          <option value="bottom">Bottom</option>
        </select>
      </div>
      <section className="row">
        {choices.tags.map((tag) => {
          const t = '#' + tag,
            active = words.includes(t)
          return (
            <button
              key={tag}
              className="chip"
              aria-pressed={active}
              onClick={() =>
                update({
                  q: (active
                    ? words.filter((w) => w !== t)
                    : [...words, t]
                  ).join(' '),
                })
              }
            >
              {t}
            </button>
          )
        })}
        <button onClick={() => update({ q: '', position: '', role: '' })}>
          Clear
        </button>
      </section>
      {filtersFailed && <p role="alert">Filters unavailable</p>}
      <small role="status">
        {state ||
          `${cards.length} ${cards.length === 1 ? 'technique' : 'techniques'}`}
      </small>
      <div className="grid">
        {!state &&
          cards.map((c, i) => (
            <a
              key={c.id}
              data-testid="card"
              className="card"
              href={url({ guide: c.id })}
              onClick={(e) => {
                e.currentTarget.href = url({
                  guide: c.id,
                  scroll: String(window.scrollY),
                })
              }}
            >
              <Sketch role={c.role} index={i} />
              <b>
                {c.position} / {c.role}
              </b>
              <h2>{c.name} ↗</h2>
              <small>{c.tags.map((t) => '#' + t).join(' ')}</small>
              {(c.versionCount ?? 1) > 1 && (
                <small className="versions">
                  {c.versionCount} versions
                  {c.kind === 'combined' ? ' · Combined guide ✓' : ''}
                </small>
              )}
              <footer>
                {labels[c.status]}
                {c.tested ? ' · Tested' : ''}
              </footer>
            </a>
          ))}
      </div>
    </>
  )
}
