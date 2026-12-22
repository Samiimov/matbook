import {
  lazy,
  Suspense,
  useEffect,
  useId,
  useState,
  type ReactNode,
} from 'react'
import { clock, url } from './api'
import { ChartWords } from './ChartWords'
import { SuggestLinks } from './SuggestLinks'
import { VideoPreview } from './VideoPreview'
import {
  boxLabels,
  kindLabels,
  statusLabels,
  useChart,
  type Arrow,
  type ArrowKind,
  type Box,
  type BoxKind,
  type ChartActions,
  type Evidence,
} from './chart'

// The diagram library is large, so it loads only when a chart with boxes is opened.
const FlowCanvas = lazy(() => import('./FlowCanvas'))
type Guide = { id: string; name: string }
/** A labelled dropdown whose accessible name is only its label, not its options. */
function Choice({
  label,
  value,
  onChange,
  children,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  children: ReactNode
}) {
  const id = useId()
  return (
    <label>
      <span id={id}>{label}</span>
      <select
        aria-labelledby={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {children}
      </select>
    </label>
  )
}
const boxKinds = Object.keys(boxLabels) as BoxKind[]
const arrowKinds = Object.keys(kindLabels) as ArrowKind[]

function Confirm({
  noun,
  onYes,
  onNo,
}: {
  noun: string
  onYes: () => void
  onNo: () => void
}) {
  return (
    <span className="row">
      <button className="dark" onClick={onYes}>
        Delete {noun}
      </button>
      <button onClick={onNo}>Keep</button>
    </span>
  )
}

/** The moments and guides a suggestion was based on, so it can be checked. */
function Sources({
  evidence,
  instructional,
}: {
  evidence: Evidence[]
  instructional: string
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
              chart: instructional,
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

/** One click each: a rejected suggestion can still be added by hand. */
function Decide({ path, act }: { path: string; act: ChartActions }) {
  return (
    <>
      <button
        className="chip"
        onClick={() => act('PATCH', path, { status: 'accepted' })}
      >
        Accept
      </button>
      <button className="chip" onClick={() => act('DELETE', path)}>
        Reject
      </button>
    </>
  )
}

/** A hidden video would keep playing its sound. */
const quiet = (fold: HTMLDetailsElement) => {
  if (!fold.open) fold.querySelectorAll('video').forEach((v) => v.pause())
}
/** A closed list with its count. It opens by itself while something in it needs a review. */
function Folded({
  title,
  items,
  children,
}: {
  title: string
  items: (Box | Arrow)[]
  children: ReactNode
}) {
  const waiting = items.some((item) => item.status === 'suggested')
  const [open, setOpen] = useState(waiting)
  useEffect(() => {
    if (waiting) setOpen(true)
  }, [waiting])
  if (!items.length) return null
  return (
    <details
      className="chart-fold"
      open={open}
      onToggle={(e) => {
        // Lines inside fold too; only this list's own toggle counts.
        if (e.target !== e.currentTarget) return
        setOpen(e.currentTarget.open)
        quiet(e.currentTarget)
      }}
    >
      <summary>
        {title} ({items.length})
      </summary>
      <ul className="chart-list">{children}</ul>
    </details>
  )
}

/** One line that opens to its details; a suggestion can be judged without opening it. */
function Item({
  item,
  path,
  testId,
  title,
  facts,
  act,
  children,
}: {
  item: Box | Arrow
  path: string
  testId: string
  title: ReactNode
  facts: (string | false)[]
  act: ChartActions
  children: ReactNode
}) {
  return (
    <li className="chart-item" data-testid={testId}>
      <details onToggle={(e) => quiet(e.currentTarget)}>
        <summary>
          <span className="chart-text">{title}</span>{' '}
          <small>
            {[...facts, item.status !== 'accepted' && statusLabels[item.status]]
              .filter(Boolean)
              .join(' · ')}
          </small>
        </summary>
        <div className="chart-details">{children}</div>
      </details>
      {item.status === 'suggested' && (
        <span className="row">
          <Decide path={path} act={act} />
        </span>
      )}
    </li>
  )
}

function BoxRow({
  box,
  guides,
  instructional,
  act,
}: {
  box: Box
  guides: Guide[]
  instructional: string
  act: ChartActions
}) {
  const [draft, setDraft] = useState<{
    label: string
    kind: BoxKind
    techniqueId: string
  }>()
  const [confirming, setConfirming] = useState(false)
  async function save() {
    if (!draft) return
    const body: Record<string, unknown> = {}
    if (draft.label.trim() !== box.label) body.label = draft.label.trim()
    if (draft.kind !== box.kind) body.kind = draft.kind
    const linked = draft.kind === 'technique' ? draft.techniqueId || null : null
    if (linked !== box.techniqueId && draft.kind === 'technique')
      body.techniqueId = linked
    if (
      !Object.keys(body).length ||
      (await act('PATCH', `/boxes/${box.id}`, body))
    )
      setDraft(undefined)
  }
  return (
    <Item
      item={box}
      path={`/boxes/${box.id}`}
      testId="box"
      title={box.label}
      facts={[boxLabels[box.kind], box.guide === 'removed' && 'Guide removed']}
      act={act}
    >
      {draft ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            save()
          }}
        >
          <Choice
            label="Kind"
            value={draft.kind}
            onChange={(v) => setDraft({ ...draft, kind: v as BoxKind })}
          >
            {boxKinds.map((k) => (
              <option key={k} value={k}>
                {boxLabels[k]}
              </option>
            ))}
          </Choice>
          <label>
            Label
            <input
              maxLength={200}
              value={draft.label}
              onChange={(e) => setDraft({ ...draft, label: e.target.value })}
            />
          </label>
          {draft.kind === 'technique' && (
            <Choice
              label="Guide"
              value={draft.techniqueId}
              onChange={(v) => setDraft({ ...draft, techniqueId: v })}
            >
              <option value="">No guide</option>
              {guides.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </Choice>
          )}
          <div className="row">
            <button className="dark" disabled={!draft.label.trim()}>
              Save
            </button>
            <button type="button" onClick={() => setDraft(undefined)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <>
          <div className="row">
            {box.guide === 'linked' && box.techniqueId && (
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
            )}
            {confirming ? (
              <Confirm
                noun="box"
                onYes={() => act('DELETE', `/boxes/${box.id}`)}
                onNo={() => setConfirming(false)}
              />
            ) : (
              <>
                <button
                  className="chip"
                  onClick={() =>
                    setDraft({
                      label: box.label,
                      kind: box.kind,
                      techniqueId: box.techniqueId ?? '',
                    })
                  }
                >
                  Edit
                </button>
                {box.status !== 'suggested' && (
                  <button className="chip" onClick={() => setConfirming(true)}>
                    Delete
                  </button>
                )}
              </>
            )}
          </div>
          <Sources
            // Its own guide has a link above already.
            evidence={box.evidence.filter(
              (e) => 'videoId' in e || e.techniqueId !== box.techniqueId,
            )}
            instructional={instructional}
          />
        </>
      )}
    </Item>
  )
}

function ArrowRow({
  arrow,
  names,
  instructional,
  act,
}: {
  arrow: Arrow
  names: Map<string, string>
  instructional: string
  act: ChartActions
}) {
  const [draft, setDraft] = useState<{ label: string; kind: ArrowKind }>()
  const [confirming, setConfirming] = useState(false)
  async function save() {
    if (!draft) return
    const body: Record<string, unknown> = {}
    if (draft.label.trim() !== arrow.label) body.label = draft.label.trim()
    if (draft.kind !== arrow.kind) body.kind = draft.kind
    if (
      !Object.keys(body).length ||
      (await act('PATCH', `/arrows/${arrow.id}`, body))
    )
      setDraft(undefined)
  }
  return (
    <Item
      item={arrow}
      path={`/arrows/${arrow.id}`}
      testId="arrow"
      title={`${names.get(arrow.from)} → ${names.get(arrow.to)}`}
      facts={[kindLabels[arrow.kind], !!arrow.label && `“${arrow.label}”`]}
      act={act}
    >
      {draft ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            save()
          }}
        >
          <Choice
            label="Kind"
            value={draft.kind}
            onChange={(v) => setDraft({ ...draft, kind: v as ArrowKind })}
          >
            {arrowKinds.map((k) => (
              <option key={k} value={k}>
                {kindLabels[k]}
              </option>
            ))}
          </Choice>
          <label>
            Label
            <input
              maxLength={200}
              value={draft.label}
              onChange={(e) => setDraft({ ...draft, label: e.target.value })}
            />
          </label>
          <div className="row">
            <button className="dark">Save</button>
            <button type="button" onClick={() => setDraft(undefined)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <>
          <div className="row">
            {confirming ? (
              <Confirm
                noun="arrow"
                onYes={() => act('DELETE', `/arrows/${arrow.id}`)}
                onNo={() => setConfirming(false)}
              />
            ) : (
              <>
                <button
                  className="chip"
                  onClick={() =>
                    setDraft({ label: arrow.label, kind: arrow.kind })
                  }
                >
                  Edit
                </button>
                {arrow.status !== 'suggested' && (
                  <button className="chip" onClick={() => setConfirming(true)}>
                    Delete
                  </button>
                )}
              </>
            )}
          </div>
          <Sources evidence={arrow.evidence} instructional={instructional} />
        </>
      )}
    </Item>
  )
}

/** A form behind a heading, folded like the lists above it. */
function FoldedForm({
  title,
  start = false,
  children,
}: {
  title: string
  start?: boolean
  children: ReactNode
}) {
  const [open, setOpen] = useState(start)
  return (
    <details
      className="chart-fold"
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>{title}</summary>
      {children}
    </details>
  )
}

export function ChartEditor({ id, guides }: { id: string; guides: Guide[] }) {
  const { chart, error, act, reload } = useChart(id)
  const [kind, setKind] = useState<BoxKind>('position')
  const [label, setLabel] = useState('')
  const [guide, setGuide] = useState('')
  const [pair, setPair] = useState({ from: '', to: '' })
  const [arrowKind, setArrowKind] = useState<ArrowKind>('leads-to')
  const [arrowLabel, setArrowLabel] = useState('')
  const boxes = chart?.boxes ?? []
  const names = new Map(boxes.map((b) => [b.id, b.label]))
  // A choice that points at a deleted box falls back to the first sensible one.
  const from = names.has(pair.from) ? pair.from : (boxes[0]?.id ?? '')
  const to = names.has(pair.to) ? pair.to : (boxes[1]?.id ?? '')
  return (
    <>
      {error && <p role="alert">{error}</p>}
      {!chart && !error && <p>Loading…</p>}
      {chart && (
        <SuggestLinks
          id={id}
          waiting={
            [...chart.boxes, ...chart.arrows].filter(
              (item) => item.status === 'suggested',
            ).length
          }
          changed={reload}
          review={(action) => act('POST', '/suggested', { action })}
        />
      )}
      {chart && !!boxes.length && (
        <Suspense fallback={<p>Loading chart…</p>}>
          <FlowCanvas chart={chart} act={act} instructional={id} />
        </Suspense>
      )}
      {chart && !!boxes.length && (
        <ChartWords chart={chart} instructional={id} />
      )}
      {chart && (
        <div data-testid="outline">
          {!boxes.length && (
            <p>
              No boxes yet. Add a position, a situation or a technique below, or
              let Codex suggest some.
            </p>
          )}
          <Folded title="Boxes" items={boxes}>
            {boxes.map((b) => (
              <BoxRow
                key={b.id}
                box={b}
                guides={guides}
                instructional={id}
                act={act}
              />
            ))}
          </Folded>
          <Folded title="Arrows" items={chart.arrows}>
            {chart.arrows.map((a) => (
              <ArrowRow
                key={a.id}
                arrow={a}
                names={names}
                instructional={id}
                act={act}
              />
            ))}
          </Folded>
        </div>
      )}
      {chart && (
        <>
          <FoldedForm title="Add a box" start={!boxes.length}>
            <form
              onSubmit={async (e) => {
                e.preventDefault()
                if (!label.trim()) return
                const body: Record<string, unknown> = {
                  kind,
                  label: label.trim(),
                }
                if (kind === 'technique' && guide) body.techniqueId = guide
                if (await act('POST', '/boxes', body)) {
                  setLabel('')
                  setGuide('')
                }
              }}
            >
              <Choice
                label="Box kind"
                value={kind}
                onChange={(v) => setKind(v as BoxKind)}
              >
                {boxKinds.map((k) => (
                  <option key={k} value={k}>
                    {boxLabels[k]}
                  </option>
                ))}
              </Choice>
              <label>
                Box label
                <input
                  maxLength={200}
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                />
              </label>
              {kind === 'technique' && (
                <Choice
                  label="Link a guide"
                  value={guide}
                  onChange={(v) => setGuide(v)}
                >
                  <option value="">No guide yet</option>
                  {guides.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.name}
                    </option>
                  ))}
                </Choice>
              )}
              <button className="dark" disabled={!label.trim()}>
                Add box
              </button>
            </form>
          </FoldedForm>
          <FoldedForm title="Connect two boxes">
            <form
              onSubmit={async (e) => {
                e.preventDefault()
                if (!from || !to || from === to) return
                const body = {
                  from,
                  to,
                  kind: arrowKind,
                  label: arrowLabel.trim(),
                }
                if (await act('POST', '/arrows', body)) setArrowLabel('')
              }}
            >
              <Choice
                label="From"
                value={from}
                onChange={(v) => setPair({ from: v, to })}
              >
                {boxes.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.label}
                  </option>
                ))}
              </Choice>
              <Choice
                label="To"
                value={to}
                onChange={(v) => setPair({ from, to: v })}
              >
                {boxes.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.label}
                  </option>
                ))}
              </Choice>
              <Choice
                label="Arrow kind"
                value={arrowKind}
                onChange={(v) => setArrowKind(v as ArrowKind)}
              >
                {arrowKinds.map((k) => (
                  <option key={k} value={k}>
                    {kindLabels[k]}
                  </option>
                ))}
              </Choice>
              <label>
                Arrow label
                <input
                  maxLength={200}
                  value={arrowLabel}
                  onChange={(e) => setArrowLabel(e.target.value)}
                />
              </label>
              <button className="dark" disabled={!from || !to || from === to}>
                Connect
              </button>
            </form>
          </FoldedForm>
        </>
      )}
    </>
  )
}
