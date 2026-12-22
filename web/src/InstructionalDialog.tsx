import { useEffect, useRef, useState } from 'react'
import { clock, explain, request } from './api'

export type NewPart = {
  videoId: string
  startMs: number
  endMs: number
  title: string
  name: string
}
type Existing = { id: string; name: string; instructor: string }
const endpoint = '/api/instructionals'
const count = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

/** The folder shared by every part, used as the suggested name. */
function suggestedName(parts: NewPart[]) {
  const folders = new Set(
    parts.map((p) => p.name.split('/').slice(0, -1).pop()),
  )
  const [only] = [...folders]
  return folders.size === 1 && only ? only : ''
}

export function InstructionalDialog({
  parts,
  close,
  done,
}: {
  parts: NewPart[]
  close: () => void
  done: (id: string) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [name, setName] = useState(() => suggestedName(parts))
  const [instructor, setInstructor] = useState('')
  const [target, setTarget] = useState('')
  const [existing, setExisting] = useState<Existing[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    request<Existing[]>(endpoint)
      .then(setExisting)
      .catch(() => setExisting([]))
    return () => modal.close()
  }, [])
  const body = parts.map(({ videoId, startMs, endMs, title }) => ({
    videoId,
    startMs,
    endMs,
    title,
  }))
  async function submit() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const response = await fetch(
        target ? `${endpoint}/${target}/parts` : endpoint,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(
            target ? { parts: body } : { name, instructor, parts: body },
          ),
        },
      )
      if (!response.ok)
        throw new Error(
          await explain(
            response,
            'Could not save. Check the chapters and retry.',
          ),
        )
      const saved = (await response.json()) as { id: string }
      done(saved.id)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-label="Create instructional"
      onCancel={(e) => {
        if (busy) e.preventDefault()
        else close()
      }}
    >
      <fieldset disabled={busy}>
        <h2>{target ? 'Add to instructional' : 'Create instructional'}</h2>
        <details open={parts.length <= 6}>
          <summary>
            {count(parts.length, 'chapter')} from{' '}
            {count(new Set(parts.map((p) => p.videoId)).size, 'video')}
          </summary>
          {parts.map((p) => (
            <p key={p.videoId + p.startMs}>
              <strong>{p.title}</strong>
              <br />
              <small>
                {p.name} · {clock(p.startMs)} – {clock(p.endMs)}
              </small>
            </p>
          ))}
        </details>
        {!!existing.length && (
          <label>
            Add to existing
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">New instructional</option>
              {existing.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Name
          <input
            maxLength={200}
            disabled={!!target}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Instructor
          <input
            maxLength={200}
            disabled={!!target}
            value={instructor}
            onChange={(e) => setInstructor(e.target.value)}
          />
        </label>
        <p className="disclosure">
          Nothing is analyzed or sent. This only collects the parts you chose.
        </p>
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button
            className="dark"
            disabled={!target && !name.trim()}
            onClick={submit}
          >
            {target ? 'Add' : 'Create'}
          </button>
          <button onClick={close}>Cancel</button>
        </div>
      </fieldset>
    </dialog>
  )
}
