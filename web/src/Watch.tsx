import { useEffect, useState } from 'react'
import { request, url, type Video } from './api'
import { VideoPreview } from './VideoPreview'

/** One video on a page of its own, with an address that can be kept. */
export function Watch() {
  const id = new URLSearchParams(location.search).get('video') ?? ''
  const [video, setVideo] = useState<Video>()
  const [error, setError] = useState('')
  useEffect(() => {
    request<Video[]>('/api/videos')
      .then((all) => {
        const found = all.find((v) => v.id === id)
        if (found) setVideo(found)
        else
          setError(
            'This video was moved or changed. Find it again under Videos.',
          )
      })
      .catch(() => setError('The video could not be loaded. Reload to retry.'))
  }, [id])
  const title = video?.name.split('/').at(-1)
  useEffect(() => {
    if (title) document.title = title + ' · Matbook'
  }, [title])
  const folder = video?.folder ?? ''
  return (
    <>
      <p>
        <a href={url({ view: 'videos', video: '', folder })}>
          ← {folder.split('/').at(-1) || 'Videos'}
        </a>
      </p>
      {error && <p role="alert">{error}</p>}
      {!video && !error && <p>Loading…</p>}
      {video && (
        <>
          <h1 className="watch-title">{title}</h1>
          <VideoPreview
            className="watch"
            videoId={video.id}
            controls
            playsInline
            autoPlay
          />
        </>
      )}
    </>
  )
}
