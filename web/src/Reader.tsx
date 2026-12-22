import { useEffect, useState } from 'react'
import { GroupPanel, GroupWith } from './Group'
import { VideoPreview } from './VideoPreview'
import {
  type Excerpt,
  request,
  type Guide,
  type Step,
  labels,
  url,
  review,
} from './api'

function Media({ step, index }: { step: Step; index: number }) {
  const [playing, play] = useState<'loop' | 'source' | null>(null)
  const [missing, fail] = useState(false)
  const [broken, hide] = useState(false)
  const local = step.excerptId ? '/api/excerpts/' + step.excerptId : null
  const [meta, setMeta] = useState<Excerpt>()
  useEffect(() => {
    if (local)
      request<Excerpt>(local)
        .then(setMeta)
        .catch(() => setMeta(undefined))
  }, [local])
  if (!local && !step.stillId && !step.clipId) return null
  return (
    <div>
      {playing === 'source' && meta?.originalAvailable ? (
        <VideoPreview
          key={meta.id}
          videoId={meta.videoId}
          startMs={meta.startMs}
          controls
          playsInline
          autoPlay
        />
      ) : playing === 'loop' ? (
        <video
          autoPlay
          muted
          loop
          playsInline
          src={local ? local + '/clip' : '/api/sample/' + step.clipId}
          onError={() => {
            play(null)
            fail(true)
          }}
        />
      ) : (local || step.stillId) && !broken ? (
        <img
          alt={`Step ${index + 1} illustration`}
          src={local ? local + '/still' : '/api/sample/' + step.stillId}
          onError={() => hide(true)}
        />
      ) : (
        <p>Still unavailable</p>
      )}
      <div className="row">
        {missing ? (
          <small>Clip unavailable</small>
        ) : (
          (local || step.clipId) && (
            <button
              className="chip"
              onClick={() => play(playing === 'loop' ? null : 'loop')}
            >
              {playing === 'loop' ? 'Pause loop' : 'Play loop'}
            </button>
          )
        )}
        {!local ? (
          <small>Sample media · 4s</small>
        ) : meta?.originalAvailable === false ? (
          <small>Original unavailable</small>
        ) : meta ? (
          <>
            <button
              className="chip"
              onClick={() => play(playing === 'source' ? null : 'source')}
            >
              {playing === 'source'
                ? 'Close source'
                : `Play source · ${time(meta.startMs)}`}
            </button>
            <small>
              {meta.name} · {time(meta.startMs)}–{time(meta.endMs)}
            </small>
            <a
              className="original"
              target="_blank"
              rel="noreferrer"
              href={`${local}/original#t=${meta.startMs / 1000}`}
            >
              Open original file ↗
            </a>
          </>
        ) : (
          <small>Local excerpt</small>
        )}
      </div>
    </div>
  )
}

/** The instructionals this guide belongs to. Silent when there are none or the lookup fails. */
function From({ id }: { id: string }) {
  const [found, setFound] = useState<{ id: string; name: string }[]>([])
  useEffect(() => {
    request<{ id: string; name: string }[]>(
      '/api/instructionals/by-guide/' + id,
    )
      .then(setFound)
      .catch(() => setFound([]))
  }, [id])
  if (!found.length) return null
  return (
    <p data-testid="from">
      <small>From: </small>
      {found.map((i, n) => (
        <span key={i.id}>
          {n > 0 && ', '}
          <a
            href={url({
              view: 'instructionals',
              instructional: i.id,
              guide: '',
            })}
          >
            {i.name}
          </a>
        </span>
      ))}
    </p>
  )
}

function time(ms: number) {
  return `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
}

export function Reader({
  guide: g,
  onChange,
}: {
  guide: Guide
  onChange: (guide: Guide) => void
}) {
  const [busy, setBusy] = useState(false)
  const [pendingTested, setPendingTested] = useState<boolean>()
  const [error, setError] = useState('')
  async function mark(change: Parameters<typeof review>[1]) {
    setPendingTested(change.tested)
    setBusy(true)
    setError('')
    try {
      onChange(await review(g, change))
    } catch (e) {
      setError(
        e instanceof Error && e.message === '409'
          ? 'A newer guide exists. Reload to review it.'
          : 'Review not saved. Try again.',
      )
    } finally {
      setBusy(false)
      setPendingTested(undefined)
    }
  }
  const p = new URLSearchParams(location.search)
  // Set when the guide was opened from an instructional's chart. Only a plain id is trusted.
  const chartParam = p.get('chart')
  const chart =
    chartParam && /^[A-Za-z0-9-]{1,64}$/.test(chartParam) ? chartParam : ''
  const initial = Number(p.get('step'))
  const [index, setIndex] = useState(g.steps[initial] ? initial : 0)
  const [deep, setDeep] = useState(p.get('mode') === 'study')
  function move(i: number, study = deep) {
    history.replaceState(
      null,
      '',
      url({ step: String(i), mode: study ? 'study' : '' }),
    )
    setIndex(i)
    setDeep(study)
  }
  return (
    <>
      {chart && (
        <p>
          <a
            href={
              url({
                view: 'instructionals',
                instructional: chart,
                guide: '',
                chart: '',
                step: '',
                mode: '',
              }) + '#chart'
            }
          >
            ← Back to chart
          </a>
        </p>
      )}
      <div className="row spread">
        <a
          aria-label="Library"
          className="back"
          href={url({
            view: 'techniques',
            guide: '',
            step: '',
            mode: '',
            chart: '',
          })}
        >
          Library
        </a>
        <small>
          {g.position} · {g.role}
        </small>
      </div>
      <h1>{g.name}</h1>
      <small data-testid="status">{labels[g.status]}</small> ·{' '}
      <small>{g.tags.map((t) => '#' + t).join(' ')}</small>
      <From id={g.id} />
      {g.groupId ? (
        <GroupPanel guide={g} />
      ) : (
        g.kind !== 'combined' && <GroupWith guide={g} />
      )}
      <section className="row">
        <button aria-pressed={!deep} onClick={() => move(index, false)}>
          Quick review
        </button>
        <button aria-pressed={deep} onClick={() => move(index, true)}>
          Detailed study
        </button>
      </section>
      {g.steps.map(
        (step, i) =>
          (deep || index === i) && (
            <article
              key={`${deep}-${i}`}
              data-testid="step"
              className={step.stillId || step.excerptId ? 'split' : ''}
            >
              <Media step={step} index={i} />
              <div aria-live="polite">
                <b>
                  Step {i + 1} of {g.steps.length}
                </b>
                <h2>{step.cue}</h2>
                {!!step.teachers?.length && (
                  <div className="teachers" data-testid="teachers">
                    {step.teachers.map((t) => (
                      <span key={t}>{t}</span>
                    ))}
                  </div>
                )}
                <p>{step.detail}</p>
                {!!step.variations?.length && (
                  <ul className="variations">
                    {step.variations.map((v, k) => (
                      <li key={k} data-testid="variation">
                        <b>{v.label}</b> {v.text}
                        {v.excerptId && (
                          <Media
                            step={{
                              cue: v.text,
                              detail: '',
                              stillId: null,
                              clipId: null,
                              citations: [],
                              excerptId: v.excerptId,
                            }}
                            index={i}
                          />
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                {!!step.uncertain?.length && (
                  <div className="check">
                    <b>Check in video:</b>
                    <ul>
                      {step.uncertain.map((q, k) => (
                        <li key={k}>{q}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {step.citations.length ? (
                  step.citations.map((c, j) => (
                    <small className="cite" key={j}>
                      {g.sources.find((s) => s.id === c.sourceId)?.title} ·{' '}
                      {time(c.startMs)}–{time(c.endMs)}
                    </small>
                  ))
                ) : (
                  <small>Manual step</small>
                )}
                {!deep && (
                  <div className="row controls">
                    <button disabled={!index} onClick={() => move(index - 1)}>
                      Back step
                    </button>
                    <button
                      className="dark"
                      disabled={index === g.steps.length - 1}
                      onClick={() => move(index + 1)}
                    >
                      Next step
                    </button>
                  </div>
                )}
              </div>
            </article>
          ),
      )}
      {g.sources.length > 0 && (
        <details open={deep}>
          <summary>Instructor notes & sources ({g.sources.length})</summary>
          {g.sources.map((s) => (
            <article data-testid="source" key={s.id}>
              <b>{s.instructor}</b>
              <h2>{s.title}</h2>
              <p>{s.notes}</p>
            </article>
          ))}
        </details>
      )}
      <section className="row">
        {busy ? (
          <span>Saving…</span>
        ) : (
          <a className="btn dark" href={url({ edit: '1' })}>
            Edit guide
          </a>
        )}
        {g.status !== 'verified' && (
          <button disabled={busy} onClick={() => mark({ status: 'verified' })}>
            Verify
          </button>
        )}
        {g.status !== 'needs-correction' && (
          <button
            disabled={busy}
            onClick={() => mark({ status: 'needs-correction' })}
          >
            Flag for correction
          </button>
        )}
        <label className="row">
          <input
            type="checkbox"
            checked={pendingTested ?? g.tested}
            disabled={busy}
            onChange={(e) => mark({ tested: e.target.checked })}
          />
          Personally tested
        </label>
      </section>
      {error && <p role="alert">{error}</p>}
    </>
  )
}
