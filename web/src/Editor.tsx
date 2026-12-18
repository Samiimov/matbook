import { useState, type FormEvent } from 'react'
import { MediaPicker } from './MediaPicker'
import {
  type Guide,
  type Draft,
  type Step,
  type Role,
  type Citation,
  save,
  url,
} from './api'

const blankStep = (): Step => ({
  cue: '',
  detail: '',
  stillId: null,
  clipId: null,
  citations: [],
  uncertain: [],
})
function initial(g?: Guide): Draft {
  if (!g)
    return {
      name: '',
      position: '',
      role: 'top',
      tags: [],
      steps: [blankStep()],
      sources: [],
    }
  const { name, position, role, tags, steps, sources } = g
  return { name, position, role, tags, steps, sources }
}

export function Editor({ current }: { current?: Guide }) {
  const [draft, setDraft] = useState(() => initial(current))
  const [tags, setTags] = useState(draft.tags.join(' '))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const { steps, sources } = draft
  const patch = (changes: Partial<Draft>) => setDraft({ ...draft, ...changes })
  function updateStep(i: number, change: Partial<Step>) {
    patch({ steps: steps.map((s, j) => (j === i ? { ...s, ...change } : s)) })
  }
  function swap(i: number, j: number) {
    const next = steps.slice()
    ;[next[i], next[j]] = [next[j], next[i]]
    patch({ steps: next })
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (steps.some((s) => s.citations.some((c) => c.startMs >= c.endMs))) {
      setError('End must be after start.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const saved = await save(
        {
          ...draft,
          tags: tags.split(/[\s,]+/).filter(Boolean),
          steps: steps.map((s) => ({
            ...s,
            uncertain: (s.uncertain ?? []).map((q) => q.trim()).filter(Boolean),
            variations: (s.variations ?? []).filter((v) => v.text.trim()),
          })),
        },
        current,
      )
      location.replace(url({ guide: saved.id, edit: '', mode: '', step: '' }))
    } catch (e) {
      const code = e instanceof Error ? e.message : ''
      setError(
        code === '409'
          ? 'A newer revision exists. Your draft is still here. Open the guide in another tab to compare.'
          : code === '422'
            ? 'Check the name, tags, position and step cues.'
            : 'Not saved. Try again.',
      )
      setBusy(false)
    }
  }
  return (
    <form onSubmit={submit}>
      <h1>{current ? 'Edit guide' : 'New technique'}</h1>
      <fieldset disabled={busy}>
        <article>
          <label>
            Technique name
            <input
              required
              value={draft.name}
              onChange={(e) => patch({ name: e.target.value })}
            />
          </label>
          <div className="fields">
            <label>
              Position
              <input
                required
                value={draft.position}
                onChange={(e) => patch({ position: e.target.value })}
              />
            </label>
            <label>
              Role
              <select
                value={draft.role}
                onChange={(e) => patch({ role: e.target.value as Role })}
              >
                <option value="top">Top</option>
                <option value="bottom">Bottom</option>
              </select>
            </label>
          </div>
          <label>
            Tags
            <input
              placeholder="#halfguard #passing"
              value={tags}
              onChange={(e) => setTags(e.target.value)}
            />
          </label>
        </article>
        <h2>Sources</h2>
        {sources.map((source, i) => {
          function change(
            field: 'title' | 'instructor' | 'notes',
            value: string,
          ) {
            patch({
              sources: sources.map((s, j) =>
                i === j ? { ...s, [field]: value } : s,
              ),
            })
          }
          const used = steps.some((s) =>
            s.citations.some((c) => c.sourceId === source.id),
          )
          return (
            <article key={source.id}>
              <label>
                Source title
                <input
                  required
                  value={source.title}
                  onChange={(e) => change('title', e.target.value)}
                />
              </label>
              <label>
                Instructor
                <input
                  value={source.instructor}
                  onChange={(e) => change('instructor', e.target.value)}
                />
              </label>
              <label>
                Notes
                <textarea
                  value={source.notes}
                  onChange={(e) => change('notes', e.target.value)}
                />
              </label>
              <button
                type="button"
                disabled={used}
                onClick={() =>
                  patch({ sources: sources.filter((s) => s !== source) })
                }
              >
                Remove source
              </button>
              {used && <small>Remove citations first</small>}
            </article>
          )
        })}
        <button
          type="button"
          className="chip"
          onClick={() =>
            patch({
              sources: [
                ...sources,
                {
                  id: crypto.randomUUID(),
                  title: '',
                  instructor: '',
                  notes: '',
                },
              ],
            })
          }
        >
          Add source
        </button>
        <h2>Steps</h2>
        {steps.map((step, i) => {
          function citation(j: number, change: Partial<Citation>) {
            updateStep(i, {
              citations: step.citations.map((c, k) =>
                j === k ? { ...c, ...change } : c,
              ),
            })
          }
          return (
            <article key={i}>
              <label>
                Cue {i + 1}
                <input
                  required
                  value={step.cue}
                  onChange={(e) => updateStep(i, { cue: e.target.value })}
                />
              </label>
              <label>
                Detail
                <textarea
                  value={step.detail}
                  onChange={(e) => updateStep(i, { detail: e.target.value })}
                />
              </label>
              {!!step.teachers?.length && (
                <small>Taught by {step.teachers.join(', ')}</small>
              )}
              {!!step.variations?.length && (
                <fieldset className="questions">
                  <legend>Variations</legend>
                  {step.variations.map((v, k) => (
                    <div key={k}>
                      <small>{v.label}</small>
                      <div className="row">
                        <textarea
                          aria-label={`Variation ${k + 1} for step ${i + 1}`}
                          maxLength={2000}
                          value={v.text}
                          onChange={(e) =>
                            updateStep(i, {
                              variations: (step.variations ?? []).map((x, n) =>
                                n === k ? { ...x, text: e.target.value } : x,
                              ),
                            })
                          }
                        />
                        <button
                          type="button"
                          onClick={() =>
                            updateStep(i, {
                              variations: (step.variations ?? []).filter(
                                (_, n) => n !== k,
                              ),
                            })
                          }
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  ))}
                </fieldset>
              )}
              <fieldset className="questions">
                <legend>Check in video</legend>
                {(step.uncertain ?? []).map((q, k) => (
                  <div className="row" key={k}>
                    <input
                      aria-label={`Question ${k + 1} for step ${i + 1}`}
                      maxLength={200}
                      value={q}
                      onChange={(e) =>
                        updateStep(i, {
                          uncertain: (step.uncertain ?? []).map((x, n) =>
                            n === k ? e.target.value : x,
                          ),
                        })
                      }
                    />
                    <button
                      type="button"
                      onClick={() =>
                        updateStep(i, {
                          uncertain: (step.uncertain ?? []).filter(
                            (_, n) => n !== k,
                          ),
                        })
                      }
                    >
                      Remove
                    </button>
                  </div>
                ))}
                {(step.uncertain ?? []).length < 10 && (
                  <button
                    type="button"
                    className="chip"
                    onClick={() =>
                      updateStep(i, {
                        uncertain: [...(step.uncertain ?? []), ''],
                      })
                    }
                  >
                    Add question
                  </button>
                )}
              </fieldset>
              <MediaPicker
                value={step.excerptId}
                onChange={(excerptId) =>
                  updateStep(i, { excerptId, stillId: null, clipId: null })
                }
              />
              {step.citations.map((c, j) => (
                <section key={j}>
                  <label>
                    Source
                    <select
                      value={c.sourceId}
                      onChange={(e) =>
                        citation(j, { sourceId: e.target.value })
                      }
                    >
                      {sources.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.title}
                        </option>
                      ))}
                    </select>
                  </label>
                  <div className="fields">
                    {(['startMs', 'endMs'] as const).map((field) => (
                      <label key={field}>
                        {field === 'startMs' ? 'Start' : 'End'} (seconds)
                        <input
                          required
                          type="number"
                          min="0"
                          step="0.001"
                          value={c[field] / 1000}
                          onChange={(e) =>
                            citation(j, {
                              [field]: Math.round(
                                Number(e.target.value) * 1000,
                              ),
                            })
                          }
                        />
                      </label>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      updateStep(i, {
                        citations: step.citations.filter((x) => x !== c),
                      })
                    }
                  >
                    Remove citation
                  </button>
                </section>
              ))}
              <div className="row">
                {sources.length > 0 && (
                  <button
                    type="button"
                    className="chip"
                    onClick={() =>
                      updateStep(i, {
                        citations: [
                          ...step.citations,
                          { sourceId: sources[0].id, startMs: 0, endMs: 4000 },
                        ],
                      })
                    }
                  >
                    Add citation
                  </button>
                )}
                <button
                  type="button"
                  disabled={!i}
                  onClick={() => swap(i, i - 1)}
                >
                  Move up
                </button>
                <button
                  type="button"
                  disabled={i === steps.length - 1}
                  onClick={() => swap(i, i + 1)}
                >
                  Move down
                </button>
                <button
                  type="button"
                  disabled={steps.length === 1}
                  onClick={() =>
                    patch({ steps: steps.filter((s) => s !== step) })
                  }
                >
                  Remove step
                </button>
              </div>
            </article>
          )
        })}
        <button
          type="button"
          className="chip"
          onClick={() => patch({ steps: [...steps, blankStep()] })}
        >
          Add step
        </button>
        <section>
          <small>
            Saved guides require verification. Existing revisions are retained.
          </small>
        </section>
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button className="dark" type="submit">
            Save guide
          </button>
          <a className="btn" href={url({ edit: '' })}>
            Cancel
          </a>
        </div>
      </fieldset>
    </form>
  )
}
