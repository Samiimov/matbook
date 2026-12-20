import { useEffect, useState } from 'react'
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  useNodesState,
  type Edge,
  type Node,
  type NodeProps,
  type ReactFlowInstance,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { url } from './api'
import {
  boxLabels,
  kindLabels,
  layout,
  statusLabels,
  type Chart,
  type ChartActions,
  type Box,
} from './chart'

type BoxNode = Node<{ box: Box; instructional: string }, 'box'>

function BoxView({ data }: NodeProps<BoxNode>) {
  const { box, instructional } = data
  return (
    <div className={`flow-box box-${box.kind}`}>
      <Handle type="target" position={Position.Left} />
      <small>
        {boxLabels[box.kind]}
        {box.status !== 'accepted' && ` · ${statusLabels[box.status]}`}
      </small>
      <div className="flow-label">{box.label}</div>
      {box.guide === 'removed' && <small>Guide removed</small>}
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
          Open guide
        </a>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}
const nodeTypes = { box: BoxView }

const toNodes = (chart: Chart, instructional: string): BoxNode[] =>
  chart.boxes.map((box) => ({
    id: box.id,
    type: 'box',
    position: { x: box.x, y: box.y },
    data: { box, instructional },
  }))

const toEdges = (chart: Chart): Edge[] =>
  chart.arrows.map((a) => ({
    id: a.id,
    source: a.from,
    target: a.to,
    type: 'smoothstep',
    className: `arrow-${a.kind}`,
    // The kind is named in words too, so it does not depend on the line style.
    label:
      (a.label || kindLabels[a.kind]) +
      (a.status === 'accepted'
        ? ''
        : ` (${statusLabels[a.status].toLowerCase()})`),
    markerEnd: { type: MarkerType.ArrowClosed },
  }))

export default function FlowCanvas({
  chart,
  act,
  instructional,
}: {
  chart: Chart
  act: ChartActions
  instructional: string
}) {
  const [nodes, setNodes, onNodesChange] = useNodesState<BoxNode>(
    toNodes(chart, instructional),
  )
  const [view, setView] = useState<ReactFlowInstance<BoxNode, Edge>>()
  useEffect(
    () => setNodes(toNodes(chart, instructional)),
    [chart, instructional, setNodes],
  )
  async function tidy() {
    const positions = layout(chart.boxes, chart.arrows)
    if (await act('PUT', '/layout', { positions }))
      setTimeout(() => view?.fitView({ duration: 200 }), 60)
  }
  return (
    <div>
      <div className="flow-canvas">
        <ReactFlow
          nodes={nodes}
          edges={toEdges(chart)}
          nodeTypes={nodeTypes}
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
          nodesConnectable
          deleteKeyCode={null}
          zoomOnScroll={false}
          preventScrolling={false}
          minZoom={0.2}
          maxZoom={1.5}
          fitView
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <div className="row">
        <button className="chip" onClick={tidy}>
          Tidy layout
        </button>
        <small>
          Drag a box to move it, drag between the dots to connect, and drag the
          background to pan. Zoom with the buttons or by pinching. The outline
          below does everything without dragging.
        </small>
      </div>
    </div>
  )
}
