import { useState } from 'react'
import { clock, url } from './api'
import type { Evidence } from './chart'
import { VideoPreview } from './VideoPreview'

/** The moments and guides a text or suggestion was based on, so it can be checked. */
export function Sources({
  evidence,
  instructional,
}: {
  evidence: Evidence[]
  /** Adds a way back to this instructional's chart. */
  instructional?: string
}) {
  const [playing, setPlaying] = useState<number>()
  if (!evidence.length) return null
  const shown = playing === undefined ? undefined : evidence[playing]
  return (
    <div className="chart-sources">
      <small>Based on:</small>
      {evidence.map((e, i) => {
        const name = e.name.split('/').pop()
        return 'videoId' in e ? (
          <button
            key={i}
            className="chip"
            aria-label={`Play ${name} at ${clock(e.startMs)}`}
            aria-expanded={playing === i}
            title={e.name}
            onClick={() => setPlaying(playing === i ? undefined : i)}
          >
            ▶ {clock(e.startMs)}
          </button>
        ) : (
          <a
            key={i}
            href={url({
              view: '',
              instructional: '',
              guide: e.techniqueId,
              chart: instructional ?? '',
            })}
          >
            {name}
          </a>
        )
      })}
      {shown && 'videoId' in shown && (
        <VideoPreview
          key={playing}
          videoId={shown.videoId}
          startMs={shown.startMs}
          controls
          playsInline
          autoPlay
        />
      )}
    </div>
  )
}
