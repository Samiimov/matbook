import { layout, type Arrow, type Box, type Chart } from './chart'

/** One move: the words before and after the box it names. */
export type Move = { before: string; box: Box; after: string }
export type Line = { when: string; moves: Move[] }
export type Block = { box: Box; lines: Line[] }

const mark = (item: Box | Arrow) =>
  item.status === 'suggested' ? ' (suggested)' : ''
// "if" on an arrow into a situation says nothing that the sentence does not say already.
const empty = /^(if|else|then|when|or)?$/i

function move(from: Box, to: Box, arrow: Arrow, first: boolean): Move {
  const go = to.kind === 'technique' ? 'use' : 'move to'
  const say = (before: string, after = '') => ({
    before: before + ' ',
    box: to,
    after: after + (mark(arrow) || mark(to)),
  })
  if (arrow.kind === 'counter')
    return say('watch out for', ', which counters this')
  if (arrow.kind === 'prerequisite') return say('this sets up')
  if (arrow.kind === 'alternative')
    return say(first ? `you can ${go}` : `or ${go}`, ' instead')
  if (from.id === to.id)
    return say(to.kind === 'technique' ? 'continue with' : 'stay in')
  return say(go)
}

/**
 * The chart as text: one block per position or technique, in the order they are reached.
 * Situations become the conditions between them. Made from the chart itself, without AI.
 */
export function chartWords({ boxes, arrows }: Chart): Block[] {
  const byId = new Map(boxes.map((b) => [b.id, b]))
  const out = (id: string) =>
    arrows.filter((a) => a.from === id && byId.has(a.to))
  const reached = new Set(arrows.map((a) => a.to))

  function describe(from: Box): Line[] {
    const lines: Line[] = []
    function follow(at: Box, when: string, path: Set<string>) {
      const answers: Move[] = []
      const deeper: (() => void)[] = []
      const next = out(at.id)
      for (const arrow of next) {
        const to = byId.get(arrow.to)!
        const label = empty.test(arrow.label) ? '' : arrow.label
        if (to.kind === 'situation') {
          if (path.has(to.id)) continue
          const said = `${to.label}${label && ` (${label})`}${mark(to)}`
          const go = () =>
            follow(
              to,
              when ? `${when}, and then ${said}` : `If ${said}`,
              new Set([...path, to.id]),
            )
          if (at === from) go()
          else deeper.push(go)
        } else if (at === from) {
          // Without a condition every move is its own sentence, led by the arrow's words.
          const m = move(from, to, arrow, true)
          const plain = arrow.kind === 'leads-to' && !label
          lines.push({
            when: label,
            moves: [{ ...m, before: plain ? 'next, ' + m.before : m.before }],
          })
        } else {
          const m = move(from, to, arrow, !answers.length)
          answers.push({ ...m, after: m.after + (label && ` (${label})`) })
        }
      }
      if (at !== from && (answers.length || !next.length))
        lines.push({ when, moves: answers })
      deeper.forEach((go) => go())
    }
    follow(from, '', new Set([from.id]))
    return lines
  }

  // Read in the order of the tidy chart, one connected line of play at a time.
  const column = new Map(layout(boxes, arrows).map((p) => [p.id, p.x]))
  const order: Box[] = []
  const seen = new Set<string>()
  for (const start of [...boxes.filter((b) => !reached.has(b.id)), ...boxes]) {
    const line: Box[] = []
    const queue = [start]
    for (let box = queue.shift(); box; box = queue.shift()) {
      if (seen.has(box.id)) continue
      seen.add(box.id)
      // A situation gets its own block only when nothing leads to it.
      if (box.kind !== 'situation' || !reached.has(box.id)) line.push(box)
      queue.push(...out(box.id).map((a) => byId.get(a.to)!))
    }
    order.push(...line.sort((a, b) => column.get(a.id)! - column.get(b.id)!))
  }
  return order.map((box) => ({ box, lines: describe(box) }))
}

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** The words around each named box, ready to print or to turn into links. */
export function sentence(line: Line): (string | Box)[] {
  if (!line.moves.length)
    return [capital(line.when) + ': no answer in the chart yet.']
  const lead = line.when && capital(line.when) + ': '
  return [
    ...line.moves.flatMap((m, i) => [
      (i ? ', ' : lead) + (i || lead ? m.before : capital(m.before)),
      m.box,
      m.after,
    ]),
    '.',
  ]
}

export const plainText = (blocks: Block[]) =>
  blocks
    .map(({ box, lines }) =>
      [
        box.label,
        ...(lines.length
          ? lines.map(
              (l) =>
                '- ' +
                sentence(l)
                  .map((p) => (typeof p === 'string' ? p : p.label))
                  .join(''),
            )
          : ['- No next step in the chart yet.']),
      ].join('\n'),
    )
    .join('\n\n')
