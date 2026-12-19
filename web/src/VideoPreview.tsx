import { useEffect, useState, type ComponentPropsWithRef } from 'react'
import { request, send } from './api'

type Props = Omit<ComponentPropsWithRef<'video'>, 'src'> & {
  videoId: string
  startMs?: number
}
type Status = 'original' | 'prepare' | 'queued' | 'running' | 'ready' | 'failed'

// Don't reopen a large SMB original for every chapter after a codec failure.
const needsPreview = new Set<string>()

/** Some browsers play the AAC track of an HEVC file without raising a media error. */
export function VideoPreview({
  videoId,
  startMs = 0,
  onLoadedMetadata,
  ...props
}: Props) {
  const [status, setStatus] = useState<Status>(() =>
    needsPreview.has(videoId) ? 'prepare' : 'original',
  )
  const endpoint = '/api/previews/' + videoId
  useEffect(() => {
    if (!['prepare', 'queued', 'running'].includes(status)) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    async function check(first: boolean) {
      try {
        const result = first
          ? await send<{ status: Status }>(endpoint, 'POST')
          : await request<{ status: Status }>(endpoint)
        if (stopped) return
        if (result.status !== status) setStatus(result.status)
        else timer = setTimeout(() => check(false), 2000)
      } catch {
        if (!stopped) setStatus('failed')
      }
    }
    check(status === 'prepare')
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [status, endpoint])

  if (status === 'failed')
    return (
      <p role="alert">
        Could not play this preview. Check the original video and available disk
        space.{' '}
        <button
          type="button"
          className="chip"
          onClick={() => setStatus('prepare')}
        >
          Retry preview
        </button>
      </p>
    )
  if (status !== 'ready' && status !== 'original')
    return (
      <p role="status" className="notice">
        Your browser can’t show the original video.{' '}
        {status === 'running'
          ? 'Making a compatible preview locally…'
          : 'Waiting for a compatible preview…'}{' '}
        The first preview may take a few minutes.
      </p>
    )
  const src =
    status === 'original' ? '/api/media/' + videoId : endpoint + '/video'
  function fallback(player: HTMLVideoElement) {
    player.pause()
    if (
      status === 'original' &&
      player.error?.code !== MediaError.MEDIA_ERR_NETWORK
    )
      needsPreview.add(videoId)
    setStatus(status === 'original' ? 'prepare' : 'failed')
  }
  return (
    <video
      {...props}
      key={src}
      src={src + (startMs ? `#t=${startMs / 1000}` : '')}
      onLoadedMetadata={(event) => {
        if (!event.currentTarget.videoWidth) fallback(event.currentTarget)
        else onLoadedMetadata?.(event)
      }}
      onError={(event) => fallback(event.currentTarget)}
    />
  )
}
