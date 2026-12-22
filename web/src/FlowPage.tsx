import { lazy, Suspense, useEffect, useState } from 'react'
import { request, url } from './api'
import { useChart } from './chart'

const FlowCanvas = lazy(() => import('./FlowCanvas'))

/** One instructional's flow chart on a page of its own, as large as the window. */
export function FlowPage() {
  const id = new URLSearchParams(location.search).get('instructional') ?? ''
  const { chart, error, act } = useChart(id)
  const [name, setName] = useState('Flow chart')
  useEffect(() => {
    request<{ name: string }>('/api/instructionals/' + id)
      .then((i) => {
        setName(i.name)
        document.title = `${i.name} · Flow chart`
      })
      .catch(() => undefined) // The chart is still useful without its name.
  }, [id])
  return (
    <div className="flow-page">
      <div className="row spread">
        <h1>{name}</h1>
        <a
          className="original"
          href={url({ view: 'instructionals' }) + '#chart'}
        >
          Back to the instructional
        </a>
      </div>
      {error && <p role="alert">{error}</p>}
      {!chart && !error && <p>Loading…</p>}
      {chart && !chart.boxes.length && (
        <p>This flow chart is empty. Add boxes on the instructional's page.</p>
      )}
      {chart && !!chart.boxes.length && (
        <Suspense fallback={<p>Loading chart…</p>}>
          <FlowCanvas chart={chart} act={act} instructional={id} alone />
        </Suspense>
      )}
    </div>
  )
}
