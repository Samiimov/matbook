import { useEffect, useRef, useState } from 'react'
import { aiNames } from './AiChoice'
import { request } from './api'
import { count, post, SendReview, type JobState } from './SendReview'

/** Starts a run, follows it, and offers to accept or reject everything it suggested. */
export function SuggestLinks({
  id,
  waiting,
  changed,
  review,
}: {
  id: string
  waiting: number
  changed: () => void
  review: (action: 'accept' | 'reject') => Promise<boolean>
}) {
  const endpoint = `/api/instructionals/${id}/suggest`
  const [state, setState] = useState<JobState>()
  const [tick, setTick] = useState(0)
  const [asking, setAsking] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [error, setError] = useState('')
  const finished = useRef<number>(undefined)
  useEffect(() => {
    let live = true
    request<JobState>(endpoint)
      .then((next) => {
        if (!live) return
        // Show each call's suggestions as soon as it ends.
        if (finished.current !== undefined && next.done > finished.current)
          changed()
        finished.current = next.done
        setState(next)
      })
      .catch(() => undefined) // The chart itself still works.
    return () => {
      live = false
    }
  }, [endpoint, tick])
  useEffect(() => {
    if (!state?.active) return
    const timer = setInterval(() => setTick((t) => t + 1), 2000)
    return () => clearInterval(timer)
  }, [state?.active])
  async function stop() {
    try {
      await post(endpoint + '/cancel', {})
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
    setTick((t) => t + 1)
  }
  return (
    <div>
      <div className="row">
        <button
          className="dark"
          disabled={state?.active}
          onClick={() => setAsking(true)}
        >
          Suggest links
        </button>
        {state?.active && (
          <>
            <span className="live" role="status">
              {aiNames[state.ai ?? 'codex']} is reading the text…{' '}
              {state.total > 1 && `${state.done} of ${state.total} calls done`}
            </span>
            <button className="chip" onClick={stop}>
              Stop suggesting
            </button>
          </>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {state && !state.active && state.error && (
        <p className={state.failed ? 'problem' : ''}>
          {state.failed > 0 && 'Some suggestions could not be written: '}
          {state.error}
        </p>
      )}
      {waiting > 0 && (
        <div className="row check">
          <strong>{count(waiting, 'suggestion')} to review</strong>
          {rejecting ? (
            <>
              <span>Rejected items will not be suggested again.</span>
              <button
                className="dark"
                onClick={async () => {
                  if (await review('reject')) setRejecting(false)
                }}
              >
                Confirm reject
              </button>
              <button onClick={() => setRejecting(false)}>Keep them</button>
            </>
          ) : (
            <>
              <button className="chip" onClick={() => review('accept')}>
                Accept all
              </button>
              <button className="chip" onClick={() => setRejecting(true)}>
                Reject all
              </button>
            </>
          )}
        </div>
      )}
      {asking && (
        <SendReview
          title="Suggest links"
          intro="The AI reads the text of this instructional and suggests boxes and arrows. Nothing you added or changed is touched, and you review every suggestion."
          sends="the names, positions and cues of its techniques, and the labels of boxes already in the chart"
          offerOwn
          endpoint={endpoint}
          close={() => setAsking(false)}
          queued={() => {
            setAsking(false)
            finished.current = 0
            setTick((t) => t + 1)
          }}
        />
      )}
    </div>
  )
}
