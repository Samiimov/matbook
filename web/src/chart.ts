import { useCallback, useEffect, useState } from 'react'
import { explain, request } from './api'

export type BoxKind = 'position' | 'situation' | 'technique'
export type ArrowKind = 'leads-to' | 'alternative' | 'counter' | 'prerequisite'
export type Status = 'suggested' | 'accepted' | 'edited'
export type Box = {
  id: string
  kind: BoxKind
  label: string
  techniqueId: string | null
  guide: 'none' | 'linked' | 'removed'
  x: number
  y: number
  status: Status
  evidence: unknown[]
}
export type Arrow = {
  id: string
  from: string
  to: string
  kind: ArrowKind
  label: string
  status: Status
  evidence: unknown[]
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
