import { createRoot } from 'react-dom/client'
import { Library } from './Library'
import { Editor } from './Editor'
import { Reader } from './Reader'
import { getGuide, type Guide } from './api'
import { useEffect, useState } from 'react'
import './style.css'

function App() {
  const params = new URLSearchParams(location.search)
  const id = params.get('guide')
  const edit = params.has('edit')
  const [guide, setGuide] = useState<Guide>()
  const [error, setError] = useState(false)
  useEffect(() => {
    if (id)
      getGuide(id)
        .then(setGuide)
        .catch(() => setError(true))
  }, [id])
  function content() {
    if (error) return 'Guide unavailable.'
    if (id && !guide) return 'Loading…'
    if (edit) return <Editor current={guide} />
    return guide ? <Reader guide={guide} onChange={setGuide} /> : <Library />
  }
  return (
    <>
      <header>
        <nav>
          <a className="brand" href="/">
            <i>///</i> Matbook
          </a>
          <span>Personal archive</span>
        </nav>
      </header>
      <main>{content()}</main>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
