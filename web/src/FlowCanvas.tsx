import { useEffect, useState } from 'react'
import {
  Background,
  BaseEdge,
  Controls,
  EdgeLabelRenderer,
  getSmoothStepPath,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  useNodesState,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
  type ReactFlowInstance,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { url } from './api'
import {
  boxLabels,
  kindLabels,
  LABEL_GAP,
  LAYER_GAP,
  layout,
  statusLabels,
  type Chart,
  type ChartActions,
  type Arrow,
  type Box,
} from './chart'

type BoxNode = Node<{ box: Box; instructional: string }, 'box'>

function BoxView({ data }: NodeProps<BoxNode>) {
  const { box, instructional } = data
  return (
    <div className={`flow-box box-${box.kind} status-${box.status}`}>
      <Handle type="target" position={Position.Left} />
      <small>
        {boxLabels[box.kind]}
        {box.status !== 'accepted' && ` · ${statusLabels[box.status]}`}
      </small>
      <div className="flow-label">{box.label}</div>
      {box.guide === 'removed' && <small>Technique removed</small>}
      {box.guide === 'linked' && box.techniqueId && (
        <a
          className="nodrag"
          href={url({
            view: '',
            instructional: '',
            guide: box.techniqueId,
            chart: instructional,
          })}
        >
          Open technique
        </a>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}
const nodeTypes = { box: BoxView }

// On a phone the chart starts at a readable size at its first box and is panned sideways.
const PHONE_ZOOM = 0.8
const MARGIN = 16
const BOX_WIDTH = 210 // as in style.css
const onPhone = () => window.matchMedia('(max-width: 680px)').matches

const toNodes = (chart: Chart, instructional: string): BoxNode[] =>
  chart.boxes.map((box) => ({
    id: box.id,
    type: 'box',
    position: { x: box.x, y: box.y },
    data: { box, instructional },
  }))

type Step = Edge<{ text: string; bend?: number; faded?: boolean }, 'step'>

/** A stepped line whose label wraps on its target's own row, so labels never share a spot. */
function StepView(e: EdgeProps<Step>) {
  const [path, middle] = getSmoothStepPath({
    ...e,
    centerX: e.data?.bend === undefined ? undefined : e.sourceX + e.data.bend,
  })
  const x = e.data?.bend === undefined ? middle : e.sourceX + e.data.bend
  return (
    <>
      <BaseEdge
        path={path}
        markerEnd={e.markerEnd}
        markerStart={e.markerStart}
      />
      {e.data?.text && (
        <EdgeLabelRenderer>
          <div
            className={`flow-edge-text${e.data.faded ? ' faded' : ''}`}
            style={{
              transform: `translate(-50%, -50%) translate(${x}px, ${e.targetY}px)`,
            }}
          >
            {e.data.text}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  )
}
const edgeTypes = { step: StepView }

const words = (a: Arrow) =>
  // A plain arrow already says "leads to"; the other kinds are named, not only styled.
  (a.label || (a.kind === 'leads-to' ? '' : kindLabels[a.kind])) +
  (a.status === 'accepted' ? '' : ` (${statusLabels[a.status].toLowerCase()})`)

/** A step and its way back are drawn as one line with an arrowhead at both ends. */
function toEdges(chart: Chart): Step[] {
  const at = new Map(chart.boxes.map((b) => [b.id, b]))
  const plain = new Map(
    chart.arrows
      .filter((a) => a.kind === 'leads-to')
      .map((a) => [`${a.from}>${a.to}`, a]),
  )
  const edges: Step[] = []
  for (const a of chart.arrows) {
    const from = at.get(a.from)
    const to = at.get(a.to)
    if (!from || !to) continue
    const back =
      a.kind === 'leads-to' ? plain.get(`${a.to}>${a.from}`) : undefined
    // Of a pair, draw the one that runs left to right.
    if (back && (from.x > to.x || (from.x === to.x && a.id > back.id))) continue
    const text = [words(a), back && words(back)].filter(Boolean).join(' / ')
    const gap = to.x - from.x - BOX_WIDTH
    edges.push({
      id: a.id,
      source: a.from,
      target: a.to,
      type: 'step',
      data: {
        text,
        // Turn right after the box, so a long line runs along its target's row.
        bend:
          gap > 0
            ? Math.min(
                gap / 2,
                (LAYER_GAP - BOX_WIDTH + (text ? LABEL_GAP : 0)) / 2,
              )
            : undefined,
      },
      className: `arrow-${a.kind}${back ? ' two-way' : ''}`,
      markerEnd: { type: MarkerType.ArrowClosed, color: '#173b33' },
      markerStart: back
        ? {
            type: MarkerType.ArrowClosed,
            color: '#173b33',
            orient: 'auto-start-reverse',
          }
        : undefined,
    })
  }
  return edges
}

export default function FlowCanvas({
  chart,
  act,
  instructional,
  alone = false,
}: {
  chart: Chart
  act: ChartActions
  instructional: string
  /** Already on a page of its own. */
  alone?: boolean
}) {
  const [nodes, setNodes, onNodesChange] = useNodesState<BoxNode>(
    toNodes(chart, instructional),
  )
  const [view, setView] = useState<ReactFlowInstance<BoxNode, Step>>()
  const [phone] = useState(onPhone)
  // Off at first, so looking around never moves or connects anything by accident.
  const [editing, setEditing] = useState(false)
  // The box whose connections are shown; everything else fades.
  const [focus, setFocus] = useState('')
  const near = new Set([focus])
  for (const a of chart.arrows) {
    if (a.from === focus) near.add(a.to)
    if (a.to === focus) near.add(a.from)
  }
  const focused = near.size > 1 || chart.boxes.some((b) => b.id === focus)
  const fade = <T extends { className?: string }>(item: T, keep: boolean): T =>
    !focused || keep
      ? item
      : { ...item, className: `${item.className ?? ''} faded` }
  const left = Math.min(0, ...chart.boxes.map((b) => b.x))
  const top = Math.min(0, ...chart.boxes.map((b) => b.y))
  useEffect(
    () => setNodes(toNodes(chart, instructional)),
    [chart, instructional, setNodes],
  )
  async function tidy() {
    const positions = layout(chart.boxes, chart.arrows)
    if (await act('PUT', '/layout', { positions }))
      setTimeout(() => {
        if (phone)
          view?.setViewport(
            { x: MARGIN, y: MARGIN, zoom: PHONE_ZOOM },
            { duration: 200 },
          )
        else view?.fitView({ duration: 200 })
      }, 60)
  }
  return (
    <div>
      <div className={`flow-canvas${editing ? ' editing' : ''}`}>
        <ReactFlow
          nodes={nodes.map((n) => fade(n, near.has(n.id)))}
          edges={toEdges(chart).map((e) => {
            const keep = !focused || e.source === focus || e.target === focus
            return fade({ ...e, data: { ...e.data!, faded: !keep } }, keep)
          })}
          onNodeClick={(_, n) => setFocus(n.id === focus ? '' : n.id)}
          onPaneClick={() => setFocus('')}
          // Matbook has one light look; following a dark system would hide the lines.
          className="light"
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodesChange={onNodesChange}
          onInit={setView}
          onNodeDragStop={(_, moved) =>
            act('PUT', '/layout', {
              positions: [
                { id: moved.id, x: moved.position.x, y: moved.position.y },
              ],
            })
          }
          isValidConnection={(c) => c.source !== c.target}
          onConnect={(c) =>
            act('POST', '/arrows', {
              from: c.source,
              to: c.target,
              kind: 'leads-to',
              label: '',
            })
          }
          nodesDraggable={editing}
          nodesConnectable={editing}
          deleteKeyCode={null}
          minZoom={0.1}
          maxZoom={2}
          {...(phone
            ? {
                defaultViewport: {
                  x: MARGIN - left * PHONE_ZOOM,
                  y: MARGIN - top * PHONE_ZOOM,
                  zoom: PHONE_ZOOM,
                },
              }
            : { fitView: true, fitViewOptions: { maxZoom: 1 } })}
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <div className="row flow-tools">
        <button
          className="chip"
          aria-pressed={editing}
          onClick={() => setEditing(!editing)}
        >
          {editing ? 'Done editing' : 'Edit chart'}
        </button>
        {editing && (
          <button className="chip" onClick={tidy}>
            Tidy layout
          </button>
        )}
        {!alone && (
          <a
            className="original"
            target="_blank"
            rel="noreferrer"
            href={url({ view: 'flowchart', instructional })}
          >
            Open in a new tab ↗
          </a>
        )}
        <small>
          {editing
            ? 'Drag a box to move it, and drag between the dots to connect. Changes are saved as you make them.'
            : 'Click a box to see only its connections. Drag to look around, and zoom with the mouse wheel, the buttons or by pinching.'}
          {editing &&
            !alone &&
            ' The sections below do everything without dragging.'}
        </small>
      </div>
    </div>
  )
}
