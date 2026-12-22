import { useEffect, useId, useState } from 'react'
import { request, send } from './api'

export type Ai = 'codex' | 'claude'
export const aiNames: Record<Ai, string> = { codex: 'Codex', claude: 'Claude' }
const companies: Record<Ai, string> = { codex: 'OpenAI', claude: 'Anthropic' }
/** Who receives the text, for every "what is sent" note. */
export const recipient = (ai: Ai) =>
  `${companies[ai]} through your ${aiNames[ai]} subscription`

type Settings = { default: Ai; ready: Ai[] }

/** The AI for one job. It starts at the owner's default and never changes by itself. */
export function useAi() {
  const [settings, setSettings] = useState<Settings>()
  const [chosen, setChosen] = useState<Ai>()
  useEffect(() => {
    let live = true
    request<Settings>('/api/ai')
      .then((s) => live && s.default in aiNames && setSettings(s))
      .catch(() => undefined) // Codex stays the choice, and is named as such.
    return () => {
      live = false
    }
  }, [])
  return {
    ai: chosen ?? settings?.default ?? 'codex',
    choose: setChosen,
    settings,
    setSettings,
  }
}

export function AiChoice({ state }: { state: ReturnType<typeof useAi> }) {
  const { ai, choose, settings, setSettings } = state
  const name = useId()
  const [error, setError] = useState('')
  async function makeDefault() {
    try {
      setSettings(await send<Settings>('/api/ai', 'PUT', { default: ai }))
      setError('')
    } catch {
      setError('Could not save that. Try again.')
    }
  }
  return (
    <div className="ai-choice" role="radiogroup" aria-label="AI to use">
      <div className="row">
        {(Object.keys(aiNames) as Ai[]).map((key) => (
          <label className="row" key={key}>
            <input
              type="radio"
              name={name}
              checked={ai === key}
              onChange={() => choose(key)}
            />
            {aiNames[key]}
          </label>
        ))}
        {settings && settings.default !== ai && (
          <button type="button" className="chip" onClick={makeDefault}>
            Make {aiNames[ai]} the default
          </button>
        )}
      </div>
      {!!settings?.ready && !settings.ready.includes(ai) && (
        <p className="notice">
          The runner is not signed in to {aiNames[ai]}, so this would wait. Run{' '}
          <code>./matbook {ai}-login</code> once.
        </p>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
