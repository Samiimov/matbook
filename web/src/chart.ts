import { useCallback, useEffect, useState } from 'react'
import { explain, request } from './api'

export type BoxKind = 'position' | 'situation' | 'technique'
export type ArrowKind = 'leads-to' | 'alternative' | 'counter' | 'prerequisite'
export type Status = 'suggested' | 'accepted' | 'edited'
/** Where a suggestion comes from: a moment in a video, or a guide. */
export type Evidence =
  | { videoId: string; name: string; startMs: number; endMs: number }
  | { techniqueId: string; name: string }
export type Box = {
  id: string
  kind: BoxKind
  label: string
  techniqueId: string | null
  guide: 'none' | 'linked' | 'removed'
  x: number
  y: number
  status: Status
  evidence: Evidence[]
}
export type Arrow = {
  id: string
  from: string
  to: string
  kind: ArrowKind
  label: string
  status: Status
  evidence: Evidence[]
}
export type Chart = { boxes: Box[]; arrows: Arrow[] }
export type ChartActions = (
  method: string,
  path: string,
  body?: object,
) => Promise<boolean>

export const boxLabels: Record<BoxKind, string> = {
  position: 'Position',
  situation: 'Situation',
  technique: 'Technique',
}
export const kindLabels: Record<ArrowKind, string> = {
  'leads-to': 'Leads to',
  alternative: 'Alternative',
  counter: 'Counter',
  prerequisite: 'Prerequisite',
}
export const statusLabels: Record<Status, string> = {
  suggested: 'Suggested',
  accepted: 'Accepted',
  edited: 'Edited',
}

/** The chart of one instructional, with a writer that reloads it and reports the server's reason. */
export function useChart(id: string) {
  const [chart, setChart] = useState<Chart>()
  const [error, setError] = useState('')
  const endpoint = `/api/instructionals/${id}/chart`
  const reload = useCallback(async () => {
    try {
      const loaded = await request<Chart>(endpoint)
      if (!Array.isArray(loaded?.boxes) || !Array.isArray(loaded?.arrows))
        throw new Error('malformed')
      setChart(loaded)
      setError('')
    } catch {
      setError('The flow chart could not be loaded.')
    }
  }, [endpoint])
  useEffect(() => {
    reload()
    // The same chart may be open, and changed, in another tab.
    window.addEventListener('focus', reload)
    return () => window.removeEventListener('focus', reload)
  }, [reload])
  const act: ChartActions = async (method, path, body) => {
    try {
      const response = await fetch(endpoint + path, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: body && JSON.stringify(body),
      })
      if (!response.ok)
        throw new Error(await explain(response, 'Could not save that change.'))
      setError('')
      await reload()
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    }
  }
  return { chart, error, act, reload }
}

export const LAYER_GAP = 270
/** Extra room after a column when a labelled arrow leaves it. */
export const LABEL_GAP = 110
export const ROW_GAP = 150

/**
 * Left-to-right layers by longest path. An arrow that points back to a box already on the
 * path (a cycle) is ignored for placement. Boxes with no arrows share the first layer.
 * Each box sits as level as it can with the boxes leading to it, and never in the way of a
 * line that passes its column.
 */
export function layout(
  boxes: Box[],
  arrows: Arrow[],
): { id: string; x: number; y: number }[] {
  const known = new Set(boxes.map((b) => b.id))
  const next = new Map<string, string[]>(boxes.map((b) => [b.id, []]))
  const incoming = new Set<string>()
  for (const a of arrows) {
    if (!known.has(a.from) || !known.has(a.to) || a.from === a.to) continue
    next.get(a.from)!.push(a.to)
    incoming.add(a.to)
  }
  // Find the arrows that close a cycle, so the rest form a graph without loops.
  const state = new Map<string, 1 | 2>()
  const back = new Set<string>()
  const visit = (id: string) => {
    state.set(id, 1)
    for (const to of next.get(id)!) {
      if (state.get(to) === 1) back.add(`${id}>${to}`)
      else if (!state.has(to)) visit(to)
    }
    state.set(id, 2)
  }
  const roots = boxes.filter((b) => !incoming.has(b.id))
  for (const b of [...roots, ...boxes]) if (!state.has(b.id)) visit(b.id)
  // Longest path from any start, in an order where every box follows the boxes pointing at it.
  const depth = new Map(boxes.map((b) => [b.id, 0]))
  const waiting = new Map(boxes.map((b) => [b.id, 0]))
  for (const [from, list] of next)
    for (const to of list)
      if (!back.has(`${from}>${to}`)) waiting.set(to, waiting.get(to)! + 1)
  const queue = boxes.filter((b) => !waiting.get(b.id)).map((b) => b.id)
  for (let i = 0; i < queue.length; i++) {
    const from = queue[i]
    for (const to of next.get(from)!) {
      if (back.has(`${from}>${to}`)) continue
      depth.set(to, Math.max(depth.get(to)!, depth.get(from)! + 1))
      waiting.set(to, waiting.get(to)! - 1)
      if (!waiting.get(to)) queue.push(to)
    }
  }
  const parents = new Map<string, string[]>(boxes.map((b) => [b.id, []]))
  for (const [from, list] of next)
    for (const to of list)
      if (!back.has(`${from}>${to}`)) parents.get(to)!.push(from)
  const y = new Map<string, number>()
  const columns: { id: string; y: number }[][] = []
  const layers = Math.max(0, ...depth.values())
  for (let layer = 0; layer <= layers; layer++) {
    const column: { id: string; y: number }[] = []
    columns.push(column)
    const wanted = (id: string) => {
      const from = parents.get(id)!.map((p) => y.get(p)!)
      return from.length ? from.reduce((a, b) => a + b, 0) / from.length : 0
    }
    // How far back this box's lines come from; those boxes go last, below the busy rows.
    const reach = (id: string) =>
      Math.max(1, ...parents.get(id)!.map((p) => layer - depth.get(p)!))
    const members = boxes
      .filter((b) => depth.get(b.id) === layer)
      .sort((a, b) => reach(a.id) - reach(b.id) || wanted(a.id) - wanted(b.id))
    for (const { id } of members) {
      const between = columns.slice(layer - reach(id) + 1, layer + 1).flat()
      let at = Math.round(wanted(id) / ROW_GAP) * ROW_GAP
      while (between.some((other) => Math.abs(other.y - at) < ROW_GAP))
        at += ROW_GAP
      y.set(id, at)
      column.push({ id, y: at })
    }
  }
  const wide = new Set<number>()
  for (const a of arrows)
    if (
      (a.label || a.kind !== 'leads-to') &&
      known.has(a.from) &&
      known.has(a.to)
    )
      wide.add(Math.min(depth.get(a.from)!, depth.get(a.to)!))
  const left = [0]
  for (let layer = 0; layer < layers; layer++)
    left.push(left[layer] + LAYER_GAP + (wide.has(layer) ? LABEL_GAP : 0))
  return boxes.map((b) => ({
    id: b.id,
    x: left[depth.get(b.id)!],
    y: y.get(b.id)!,
  }))
}
