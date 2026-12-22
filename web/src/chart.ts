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

export const LAYER_GAP = 280
export const ROW_GAP = 140

/**
 * Left-to-right layers by longest path. An arrow that points back to a box already on the
 * path (a cycle) is ignored for placement. Boxes with no arrows share the first layer.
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
  const rows = new Map<number, number>()
  return boxes.map((b) => {
    const layer = depth.get(b.id)!
    const row = rows.get(layer) ?? 0
    rows.set(layer, row + 1)
    return { id: b.id, x: layer * LAYER_GAP, y: row * ROW_GAP }
  })
}
