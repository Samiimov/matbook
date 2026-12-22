import { useEffect, useRef, useState } from 'react'
import { AiChoice, aiNames, recipient, useAi } from './AiChoice'
import { clock, request, url, type Mode, type Video } from './api'
import { count, post } from './SendReview'

const endpoint = '/api/instructional-builds'
const MOST_CALLS = 300
type Item = {
  id: string
  name: string
  durationMs: number | null
  mode: Mode
  chapters: number | null
  calls: number
  skip: string | null
}

/** One confirmation for the whole way from a folder to an instructional. */
export function BuildDialog({
  folder,
  videos,
  close,
}: {
  folder: string
  videos: Video[]
  close: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [items, setItems] = useState<Item[]>()
  const [left, setLeft] = useState<Set<string>>(new Set())
  const [name, setName] = useState(folder.split('/').at(-1) ?? '')
  const [instructor, setInstructor] = useState('')
  const [focus, setFocus] = useState('')
  // Follows the estimate until the owner types a limit of their own.
  const [typed, setTyped] = useState<string>()
  const [runner, setRunner] = useState(true)
  const choice = useAi()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    let live = true
    post<Item[]>(endpoint + '/preview', { ids: videos.map((v) => v.id) })
      .then((found) => live && setItems(found))
      .catch((e) => live && setError((e as Error).message))
    request<{ lastSeen: string | null }>('/api/runner-status')
      .then(({ lastSeen }) =>
        setRunner(!!lastSeen && Date.now() - Date.parse(lastSeen) < 120000),
      )
      .catch(() => setRunner(false))
    return () => {
      live = false
      modal.close()
    }
  }, [])
  const chosen = items?.filter((v) => !v.skip && !left.has(v.id)) ?? []
  const calls = chosen.reduce((n, v) => n + v.calls, 0)
  const unindexed = chosen.filter((v) => v.chapters === null)
  const guess = unindexed.reduce((n, v) => n + v.calls, 0)
  const exact = !unindexed.length
  // Room for a guess that turns out low; an exact number needs none.
  const suggested = Math.min(MOST_CALLS, calls + Math.ceil(guess / 2))
  const limit = Number(typed ?? suggested)
  const valid =
    typed !== '' && Number.isInteger(limit) && limit >= 0 && limit <= MOST_CALLS
  const sent = chosen.filter((v) => v.mode !== 'local-only')
  async function confirm() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await post(endpoint, {
        videos: chosen.map(({ id, mode }) => ({ id, mode })),
        name: name.trim(),
        instructor,
        focus,
        maxCalls: limit,
        ai: choice.ai,
      })
      location.href = url({ view: 'instructionals', folder: '' })
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-label="Turn into instructional"
      onCancel={(e) => {
        if (busy) e.preventDefault()
        else close()
      }}
    >
      <fieldset disabled={busy}>
        <h2>Turn into instructional</h2>
        <p>
          Finds the chapters of these videos, analyzes them, and collects
          everything in one instructional. This runs in the background.
        </p>
        {!items && !error && <p>Checking the videos…</p>}
        {items && (
          <>
            <details open={items.length <= 8}>
              <summary>
                {count(chosen.length, 'video')} of {items.length}
              </summary>
              {items.map((v) => (
                <label className="row build-video" key={v.id}>
                  <input
                    type="checkbox"
                    aria-label={`Include ${v.name}`}
                    disabled={!!v.skip}
                    checked={!v.skip && !left.has(v.id)}
                    onChange={(e) => {
                      const next = new Set(left)
                      if (e.target.checked) next.delete(v.id)
                      else next.add(v.id)
                      setLeft(next)
                    }}
                  />
                  <span>
                    {v.name.split('/').at(-1)}
                    <br />
                    <small>
                      {v.skip
                        ? `Left out: ${v.skip}`
                        : [
                            clock(v.durationMs ?? 0),
                            v.chapters === null
                              ? 'chapters not found yet'
                              : count(v.chapters, 'chapter'),
                            v.mode === 'local-only' &&
                              'local only: added, not analyzed',
                            v.chapters !== null &&
                              v.mode !== 'local-only' &&
                              !v.calls &&
                              'already analyzed',
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                    </small>
                  </span>
                </label>
              ))}
            </details>
            <label>
              Name
              <input
                maxLength={200}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label>
              Instructor
              <input
                maxLength={200}
                value={instructor}
                onChange={(e) => setInstructor(e.target.value)}
              />
            </label>
            <label>
              Focus notes
              <textarea
                maxLength={1000}
                placeholder="Optional: what to look for, or skip"
                value={focus}
                onChange={(e) => setFocus(e.target.value)}
              />
            </label>
            <AiChoice state={choice} />
            <label>
              Use at most this many {aiNames[choice.ai]} calls
              <input
                type="number"
                min={0}
                max={MOST_CALLS}
                step={1}
                value={typed ?? suggested}
                onChange={(e) => setTyped(e.target.value)}
              />
            </label>
            <p>
              {exact
                ? `This takes ${count(calls, 'call')}, one per chapter not analyzed yet.`
                : `Probably about ${count(calls, 'call')}, one per chapter. The exact number is known once the chapters are found.`}{' '}
              Chapters past the limit are added but not analyzed.
            </p>
            {!!sent.length && limit > 0 && (
              <p className="disclosure">
                Sent to {recipient(choice.ai)}, without asking again: the
                transcript of each chapter
                {sent.some((v) => v.mode === 'transcript-stills') &&
                  ' with up to 24 stills'}
                , the instructor, your focus notes and your library's tags.
                Audio and video stay on this computer.
              </p>
            )}
            {!runner && (
              <p className="notice">
                No runner seen recently. Chapters are found without it, but the
                analyses will wait for it.
              </p>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button
            className="dark"
            disabled={!chosen.length || !name.trim() || !valid}
            onClick={confirm}
          >
            Start
          </button>
          <button onClick={close}>Cancel</button>
        </div>
      </fieldset>
    </dialog>
  )
}
