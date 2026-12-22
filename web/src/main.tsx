import { createRoot } from 'react-dom/client'
import { Home } from './Home'
import { Library } from './Library'
import { Editor } from './Editor'
import { Reader } from './Reader'
import { Videos } from './Videos'
import { Watch } from './Watch'
import { Chapters } from './Chapters'
import { Instructionals } from './Instructionals'
import { FlowPage } from './FlowPage'
import { Analyses } from './Analyses'
import { Duplicates } from './Duplicates'
import { getGuide, request, type Guide } from './api'
import { useEffect, useState } from 'react'
import './style.css'

function App() {
  const params = new URLSearchParams(location.search)
  const id = params.get('guide')
  const edit = params.has('edit')
  const view = params.get('view')
  const [openSuggestions, setOpenSuggestions] = useState(0)
  useEffect(() => {
    // How many duplicate suggestions wait for an answer, shown in the menu.
    request<unknown[]>('/api/suggestions')
      .then((list) => setOpenSuggestions(list.length))
      .catch(() => undefined)
  }, [])
  const [guide, setGuide] = useState<Guide>()
  const [error, setError] = useState(false)
  useEffect(() => {
    if (id)
      getGuide(id)
        .then(setGuide)
        .catch(() => setError(true))
  }, [id])
  function content() {
    if (view === 'videos') return <Videos />
    if (view === 'watch') return <Watch />
    if (view === 'chapters') return <Chapters />
    if (view === 'instructionals') return <Instructionals />
    if (view === 'flowchart') return <FlowPage />
    if (view === 'analyses') return <Analyses />
    if (view === 'duplicates') return <Duplicates />
    if (error) return 'Guide unavailable.'
    if (id && !guide) return 'Loading…'
    if (edit) return <Editor current={guide} />
    if (guide) return <Reader guide={guide} onChange={setGuide} />
    // Addresses with a search or filter have always opened the technique list.
    const listed =
      view === 'techniques' ||
      ['q', 'position', 'role'].some((key) => params.get(key))
    return listed ? <Library /> : <Home />
  }
  return (
    <>
      <header>
        <nav>
          <a className="brand" href="/">
            <i>///</i> Matbook
          </a>
          <div className="links">
            <a href="/">Find help</a>
            <a href="/?view=techniques">Techniques</a>
            <a href="/?view=videos">Videos</a>
            <a href="/?view=chapters">Chapters</a>
            <a href="/?view=instructionals">Instructionals</a>
            <a href="/?view=analyses">Analyses</a>
            <a href="/?view=duplicates">
              Duplicates
              {openSuggestions > 0 && (
                <span className="count" aria-label={`${openSuggestions} open`}>
                  {openSuggestions}
                </span>
              )}
            </a>
          </div>
        </nav>
      </header>
      <main>{content()}</main>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
