import { useEffect, useRef, useState } from 'react'
import { AiChoice, aiNames, recipient, useAi } from './AiChoice'
import {
  activeAnalysis,
  clock,
  explain,
  modeLabels,
  request,
  type AnalysisStatus,
  type Mode,
} from './api'

const endpoint = '/api/chapter-analyses'
type Result = {
  videoId: string
  startMs: number
  endMs: number
  status: AnalysisStatus
  drafts: { id: string; name: string }[]
}
export function useChapterHistory() {
  const [history, setHistory] = useState<Map<string, Result>>()
  const [version, setVersion] = useState(0)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const rows = await request<Result[]>(endpoint)
        if (stopped) return
        setHistory(
          new Map(rows.map((r) => [`${r.videoId}:${r.startMs}:${r.endMs}`, r])),
        )
        setFailed(false)
        if (rows.some((r) => activeAnalysis.includes(r.status)))
          timer = setTimeout(refresh, 3000)
      } catch {
        if (!stopped) setFailed(true)
      }
    }
    refresh()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [version])
  return { history, failed, refresh: () => setVersion((v) => v + 1) }
}

export type Selection = {
  videoId: string
  revision: number
  starts: number[]
  mode: Mode
  again: boolean
}
type Plan = {
  mode: Mode
  calls: number
  stills: number
  durationMs: number
  ranges: { startMs: number; endMs: number; title: string; split: boolean }[]
}

export function stamp(ms: number) {
  return (
    clock(ms) +
    (ms % 1000
      ? '.' +
        String(ms % 1000)
          .padStart(3, '0')
          .replace(/0+$/, '')
      : '')
  )
}

async function submit(path: string, body: Selection) {
  const response = await fetch(endpoint + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok)
    throw new Error(
      await explain(
        response,
        'Could not queue these chapters. Refresh and try again.',
      ),
    )
  return (await response.json()) as Plan
}

export function ChapterAnalysis({
  selection,
  name,
  close,
  queued,
}: {
  selection: Selection
  name: string
  close: () => void
  queued: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [plan, setPlan] = useState<Plan>()
  const choice = useAi()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [runner, setRunner] = useState<boolean>()
  const [instructor, setInstructor] = useState('')
  const [focus, setFocus] = useState('')
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    let stopped = false
    submit('/preview', selection)
      .then((p) => {
        if (!stopped) setPlan(p)
      })
      .catch((e) => {
        if (!stopped) setError(e.message)
      })
    request<{ lastSeen: string | null }>('/api/runner-status')
      .then(({ lastSeen }) =>
        setRunner(!!lastSeen && Date.now() - Date.parse(lastSeen) < 120000),
      )
      .catch(() => setRunner(false))
    return () => {
      stopped = true
      modal.close()
    }
  }, [selection])
  async function confirm() {
    if (!plan || busy) return
    setBusy(true)
    const body = {
      ...selection,
      mode: plan.mode,
      instructor,
      focus,
      approved: plan.ranges.map((r) => [r.startMs, r.endMs]),
      ai: choice.ai,
    }
    try {
      await submit('', body)
      queued()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-label="Review chapter analysis"
      onCancel={(e) => {
        if (busy) e.preventDefault()
        else close()
      }}
    >
      <fieldset disabled={busy}>
        <h2>{selection.again ? 'Analyze again' : 'Analyze chapters'}</h2>
        <p>{name}</p>
        {!plan && !error && <p>Checking chapters…</p>}
        {plan && (
          <>
            {plan.ranges.map((r) => (
              <p key={r.startMs}>
                <strong>{r.title}</strong>
                <br />
                {stamp(r.startMs)} – {stamp(r.endMs)}
                {r.split && ' · Split chapter'}
              </p>
            ))}
            <p>
              <strong>
                {stamp(plan.durationMs)} selected · Estimated {plan.calls}{' '}
                {aiNames[choice.ai]} {plan.calls === 1 ? 'call' : 'calls'}
              </strong>
            </p>
            <p>
              Each part is analyzed separately. No footage between selections is
              included.{' '}
              {selection.again
                ? 'Existing drafts will be kept.'
                : 'Completed parts are skipped.'}
            </p>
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
                value={focus}
                onChange={(e) => setFocus(e.target.value)}
              />
            </label>
            <AiChoice state={choice} />
            <p className="disclosure">
              {modeLabels[plan.mode]}
              {plan.stills > 0 && ` (up to ${plan.stills} stills)`}. The runner
              sends the transcript{plan.stills > 0 ? ' and stills' : ''}, any
              instructor and focus notes, and library tags to{' '}
              {recipient(choice.ai)}. Audio stays local.
            </p>
            {runner === false && (
              <p className="notice">
                No runner seen recently. Analysis will wait for your computer.
              </p>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button className="dark" disabled={!plan} onClick={confirm}>
            Confirm
          </button>
          <button onClick={close}>Cancel</button>
        </div>
      </fieldset>
    </dialog>
  )
}
