import { useEffect, useRef, useState } from 'react'
import { AiChoice, aiNames, recipient, useAi } from './AiChoice'
import {
  type Card,
  type Group,
  type Guide,
  explain,
  request,
  send,
  teacherLabels,
  url,
} from './api'

type PreviewVersion = {
  id: string
  name: string
  teacher: string
  origin: string
  included: boolean
  reason: string | null
}

/** Tabs and actions for a technique that has several versions. */
export function GroupPanel({ guide }: { guide: Guide }) {
  const [group, setGroup] = useState<Group>()
  const [combining, setCombining] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  useEffect(() => {
    if (!guide.groupId) return
    request<Group>(`/api/groups/${guide.groupId}`)
      .then(setGroup)
      .catch(() => setError('Cannot load the other versions.'))
  }, [guide.groupId, tick])
  useEffect(() => {
    if (!group?.writing) return
    const timer = setTimeout(() => setTick((t) => t + 1), 2000)
    return () => clearTimeout(timer)
  }, [group, tick])
  if (!group || (group.versions.length < 2 && !group.combined)) return null
  const labels = teacherLabels(group.versions)
  async function act(path: string, body: object, method = 'POST') {
    setError('')
    try {
      setGroup(await send<Group>(path, method, body))
    } catch {
      setError('Not saved. Try again.')
    }
  }
  const isVersion = guide.kind !== 'combined'
  return (
    <section className="group" aria-label="Versions">
      <nav className="tabs">
        {group.combined && (
          <a
            href={url({
              guide: group.combined.id,
              step: '',
              mode: '',
              edit: '',
            })}
            aria-current={group.combined.id === guide.id ? 'page' : undefined}
          >
            Combined
          </a>
        )}
        {group.versions.map((v) => (
          <a
            key={v.id}
            data-testid="version-tab"
            href={url({ guide: v.id, step: '', mode: '', edit: '' })}
            aria-current={v.id === guide.id ? 'page' : undefined}
          >
            {labels.get(v.id)}
          </a>
        ))}
      </nav>
      {group.writing && <p className="live">Writing the combined guide…</p>}
      {group.lastError && !group.writing && (
        <p className="problem">
          The combined guide could not be written: {group.lastError}
        </p>
      )}
      {!group.writing && !group.combined && group.versions.length >= 2 && (
        <button className="dark" onClick={() => setCombining(true)}>
          Write combined guide
        </button>
      )}
      {!group.writing && group.combined && group.stale && (
        <p className="notice">
          {group.newVersions
            ? `${group.newVersions} new ${group.newVersions === 1 ? 'version' : 'versions'}`
            : 'Versions changed'}{' '}
          since this guide was written ·{' '}
          <button className="link" onClick={() => setCombining(true)}>
            Update guide
          </button>
        </p>
      )}
      <details className="group-box">
        <summary>
          <span className="icon" aria-hidden="true">
            🗂
          </span>
          <span>
            <span className="title">Manage versions</span>
            <small>
              Rename the group, add a technique or remove a version.
            </small>
          </span>
          <span className="chev" aria-hidden="true">
            ›
          </span>
        </summary>
        <div className="row">
          <button onClick={() => setRenaming(!renaming)}>Rename group</button>
          <button onClick={() => setAdding(!adding)}>Add to group…</button>
          {isVersion && group.versions.some((v) => v.id === guide.id) && (
            <button
              onClick={() =>
                act(`/api/groups/${group.id}/split`, { techniqueId: guide.id })
              }
            >
              Remove from group
            </button>
          )}
        </div>
        {renaming && (
          <Rename
            name={group.name}
            save={(name) => {
              setRenaming(false)
              act(`/api/groups/${group.id}`, { name }, 'PATCH')
            }}
          />
        )}
        {adding && (
          <AddVersion
            group={group}
            add={(id) => {
              setAdding(false)
              act('/api/groups/join', {
                techniqueId: id,
                targetId: group.versions[0].id,
              })
            }}
          />
        )}
      </details>
      {error && <p role="alert">{error}</p>}
      {combining && (
        <CombineDialog
          group={group}
          close={() => setCombining(false)}
          queued={() => {
            setCombining(false)
            setTick((t) => t + 1)
          }}
        />
      )}
    </section>
  )
}

function Rename({
  name,
  save,
}: {
  name: string
  save: (name: string) => void
}) {
  const [value, setValue] = useState(name)
  return (
    <div className="row">
      <input
        aria-label="Group name"
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
      <button disabled={!value.trim()} onClick={() => save(value.trim())}>
        Save
      </button>
    </div>
  )
}

/** On a technique without versions: group it with any other technique of the same role. */
export function GroupWith({ guide }: { guide: Guide }) {
  const [error, setError] = useState('')
  async function add(targetId: string) {
    setError('')
    try {
      await send<Group>('/api/groups/join', 'POST', {
        techniqueId: guide.id,
        targetId,
      })
      location.reload()
    } catch {
      setError('Not grouped. Try again.')
    }
  }
  return (
    <details className="group-box">
      <summary>
        <span className="icon" aria-hidden="true">
          🔗
        </span>
        <span>
          <span className="title">Group with another technique</span>
          <small>
            Same move taught elsewhere? Compare versions and write a combined
            guide.
          </small>
        </span>
        <span className="chev" aria-hidden="true">
          ›
        </span>
      </summary>
      <AddVersion excludeId={guide.id} role={guide.role} add={add} />
      {error && <p role="alert">{error}</p>}
    </details>
  )
}

function AddVersion({
  group,
  excludeId,
  role,
  add,
}: {
  group?: Group
  excludeId?: string
  role?: string
  add: (id: string) => void
}) {
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<Card[]>([])
  useEffect(() => {
    if (!query.trim()) return setFound([])
    const controller = new AbortController()
    request<Card[]>(
      '/api/techniques?' +
        new URLSearchParams({ q: query, role: group?.role ?? role ?? '' }),
      { signal: controller.signal },
    )
      .then((cards) =>
        // A group's card may be its combined guide; the server resolves it to the group.
        setFound(
          cards.filter(
            (c) => c.id !== excludeId && (!group || c.groupId !== group.id),
          ),
        ),
      )
      .catch(() => undefined)
    return () => controller.abort()
  }, [query, group, excludeId, role])
  return (
    <div>
      <input
        type="search"
        aria-label="Find a technique to add"
        placeholder="Find a technique…"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {found.map((c) => (
        <button key={c.id} className="chip" onClick={() => add(c.id)}>
          {c.name}
          {(c.versionCount ?? 1) > 1 ? ` (${c.versionCount} versions)` : ''}
        </button>
      ))}
    </div>
  )
}

function CombineDialog({
  group,
  close,
  queued,
}: {
  group: Group
  close: () => void
  queued: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [includeOwn, setIncludeOwn] = useState(false)
  const choice = useAi()
  const [versions, setVersions] = useState<PreviewVersion[]>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    return () => modal.close()
  }, [])
  useEffect(() => {
    send<{ versions: PreviewVersion[] }>(
      `/api/groups/${group.id}/combine/preview`,
      'POST',
      { includeOwn },
    )
      .then((p) => setVersions(p.versions))
      .catch(() => setError('Cannot list the versions.'))
  }, [group.id, includeOwn])
  const included = versions?.filter((v) => v.included) ?? []
  async function confirm() {
    setBusy(true)
    setError('')
    const response = await fetch(`/api/groups/${group.id}/combine`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ includeOwn, ai: choice.ai }),
    }).catch(() => null)
    if (response?.ok) return queued()
    setError(
      response
        ? await explain(response, 'Not started.')
        : 'Not started. Check your connection.',
    )
    setBusy(false)
  }
  return (
    <dialog ref={dialog} aria-label="Write combined guide" onCancel={close}>
      <div className="row spread">
        <b>
          {group.combined ? 'Update combined guide' : 'Write combined guide'}
        </b>
        <button type="button" onClick={close}>
          Close
        </button>
      </div>
      <h2>{group.name}</h2>
      <AiChoice state={choice} />
      {!versions && !error && <p>Checking the versions…</p>}
      {versions && (
        <>
          <ul className="included">
            {versions.map((v) => (
              <li key={v.id} className={v.included ? '' : 'excluded'}>
                {v.included ? '✓' : '–'} {v.teacher}
                {!v.included && v.reason && (
                  <small> · not sent: {v.reason}</small>
                )}
              </li>
            ))}
          </ul>
          <p className="disclosure">
            The text of {included.length}{' '}
            {included.length === 1 ? 'version' : 'versions'} (names, steps and
            details) is sent to {recipient(choice.ai)}: one {aiNames[choice.ai]}{' '}
            call. No transcripts, stills or videos.
            {group.combined
              ? ' The current guide is kept as an earlier revision.'
              : ''}
          </p>
        </>
      )}
      <label className="row">
        <input
          type="checkbox"
          checked={includeOwn}
          onChange={(e) => setIncludeOwn(e.target.checked)}
        />
        Include my own guides
      </label>
      {error && <p role="alert">{error}</p>}
      <button
        className="dark"
        disabled={busy || included.length < 2}
        onClick={confirm}
      >
        Confirm
      </button>
    </dialog>
  )
}
