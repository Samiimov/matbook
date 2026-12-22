import { useEffect, useRef, useState } from 'react'
import { request, url } from './api'
import { count } from './SendReview'

const endpoint = '/api/instructional-builds'
type Build = {
  id: string
  name: string
  status: 'indexing' | 'done' | 'failed'
  note: string | null
  instructionalId: string | null
  videos: number
  settled: number
  paused: boolean
}

/** Instructionals still being made from a folder, and what to know about finished ones. */
export function Builds({ changed }: { changed: () => void }) {
  const [items, setItems] = useState<Build[]>([])
  const [tick, setTick] = useState(0)
  const [error, setError] = useState('')
  const running = useRef(0)
  useEffect(() => {
    let live = true
    request<Build[]>(endpoint)
      .then((next) => {
        if (!live) return
        const now = next.filter((b) => b.status === 'indexing').length
        if (now < running.current) changed() // one was just created
        running.current = now
        setItems(next)
      })
      .catch(() => undefined) // The list below still works.
    return () => {
      live = false
    }
  }, [tick])
  const active = items.some((b) => b.status === 'indexing')
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setTick((t) => t + 1), 3000)
    return () => clearInterval(timer)
  }, [active])
  async function remove(id: string) {
    try {
      const response = await fetch(`${endpoint}/${id}`, { method: 'DELETE' })
      if (!response.ok && response.status !== 404) throw new Error()
      setError('')
      // Not a new instructional, so the list need not reload.
      running.current = 0
    } catch {
      setError('Could not do that. Try again.')
    }
    setTick((t) => t + 1)
  }
  return (
    <>
      {error && <p role="alert">{error}</p>}
      {items.map((b) => (
        <article className="setting" data-testid="build" key={b.id}>
          <h3>
            {b.instructionalId ? (
              <a
                href={url({
                  view: 'instructionals',
                  instructional: b.instructionalId,
                })}
              >
                {b.name}
              </a>
            ) : (
              b.name
            )}
          </h3>
          {b.status === 'indexing' ? (
            <p className="live" role="status">
              Finding chapters: {b.settled} of {count(b.videos, 'video')} done
              {b.paused && ' · paused in Chapters'}
            </p>
          ) : (
            <p className={b.status === 'failed' ? 'problem' : ''}>
              {b.status === 'failed' ? 'Not created. ' : 'Created. '}
              {b.note}
            </p>
          )}
          <div className="row">
            <button className="chip" onClick={() => remove(b.id)}>
              {b.status === 'indexing' ? 'Cancel' : 'Dismiss'}
            </button>
            {b.status !== 'done' && (
              <a className="original" href={url({ view: 'chapters' })}>
                See Chapters
              </a>
            )}
          </div>
        </article>
      ))}
    </>
  )
}
