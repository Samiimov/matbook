import { useState } from 'react'
import { url } from './api'
import { boxLabels, type Chart } from './chart'
import { chartWords, plainText, sentence } from './chartWords'

/** The chart's logic as readable text, always in step with the chart. */
export function ChartWords({
  chart,
  instructional,
}: {
  chart: Chart
  instructional: string
}) {
  const [note, setNote] = useState('')
  const blocks = chartWords(chart)
  const listed = new Set(blocks.map((b) => b.box.id))
  async function copy() {
    try {
      await navigator.clipboard.writeText(plainText(blocks))
      setNote('Copied')
    } catch {
      setNote('Could not copy. Select the text instead.')
    }
  }
  return (
    <div className="chart-words" data-testid="chart-words">
      <div className="row spread">
        <h3>In words</h3>
        <div className="row">
          {note && <small role="status">{note}</small>}
          <button className="chip" onClick={copy}>
            Copy text
          </button>
        </div>
      </div>
      {blocks.map(({ box, lines }) => (
        <section key={box.id} id={'words-' + box.id}>
          <h4>{box.label}</h4>
          <small>
            {boxLabels[box.kind]}
            {box.guide === 'linked' && box.techniqueId && (
              <>
                {' · '}
                <a
                  href={url({
                    view: '',
                    instructional: '',
                    guide: box.techniqueId,
                    chart: instructional,
                  })}
                >
                  Open guide
                </a>
              </>
            )}
          </small>
          {lines.length ? (
            <ul>
              {lines.map((line, i) => (
                <li key={i}>
                  {sentence(line).map((part, n) =>
                    typeof part === 'string' ? (
                      part
                    ) : listed.has(part.id) ? (
                      <a key={n} href={'#words-' + part.id}>
                        {part.label}
                      </a>
                    ) : (
                      part.label
                    ),
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p>No next step in the chart yet.</p>
          )}
        </section>
      ))}
    </div>
  )
}
