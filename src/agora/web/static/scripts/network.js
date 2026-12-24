/** The graph of who deals with whom. The server decides the places and the groups; here it is only drawn. */
import { button, el } from './dom.js'
import { t } from './i18n.js'
import { ties } from './kinds.js'
import { asTable, muted, nameOf, part, shape, tile, tiles } from './pieces.js'
import { select } from './store.js'

const TIES = [
  { id: 'reply', label: 'Replies' }, { id: 'chat', label: 'Chat' }, { id: 'mention', label: 'Mentions' },
  { id: 'energy', label: 'Energy given' }, { id: 'vote', label: 'Votes' },
]
const WIDTH = 760
const HEIGHT = 500
const MARGIN = 60
const BEND = 0.14 // so that both directions of a pair can be seen
const NAMED = 3

/** At least one is always chosen. */
const tiePicker = totals => el('div', { class: 'periods', role: 'group', 'aria-label': t('What to count') },
  ...TIES.map(({ id, label }) => button(`tie-${id}`, `${t(label)} ${totals[id]}`, () => {
    if (!ties.has(id)) ties.add(id)
    else if (ties.size > 1) ties.delete(id)
    select('number', 'network')
  }, { 'aria-pressed': String(ties.has(id)) })))

function arrow(from, to, weight, strongest) {
  const [dx, dy] = [to.cx - from.cx, to.cy - from.cy]
  const length = Math.hypot(dx, dy) || 1
  const bend = [(from.cx + to.cx) / 2 - dy * BEND, (from.cy + to.cy) / 2 + dx * BEND]
  // It leaves and arrives at the edge of the circles, in the direction of the curve.
  const edge = (node, gap) => {
    const [ex, ey] = [bend[0] - node.cx, bend[1] - node.cy]
    const reach = Math.min(node.radius + gap, length / 2) / (Math.hypot(ex, ey) || 1)
    return [node.cx + ex * reach, node.cy + ey * reach]
  }
  const share = weight / strongest
  const path = shape('path', {
    class: 'link', d: `M${edge(from, 3)} Q${bend} ${edge(to, 11)}`, 'marker-end': 'url(#arrowhead)',
    'stroke-width': 1 + 5 * share, 'stroke-opacity': 0.25 + 0.65 * share,
  })
  const title = shape('title', {})
  title.textContent = `${from.name} → ${to.name}: ${weight}`
  path.append(title)
  return path
}

const strongestOf = (links, side) => links.slice(0, NAMED).map(link => `${nameOf(link[side])} (${link.weight})`).join(', ')

function describe(node, links) {
  const [to, from] = [links.filter(link => link.source === node.agent_id), links.filter(link => link.target === node.agent_id)]
  return [t('{name}: {sent} sent and {received} received.', node),
    to.length && t('Mostly to {names}.', { names: strongestOf(to, 'target') }),
    from.length && t('Mostly from {names}.', { names: strongestOf(from, 'source') })].filter(Boolean).join(' ')
}

function drawing({ nodes, links }) {
  const most = Math.max(1, ...nodes.map(node => node.received))
  const placed = new Map(nodes.map(node => [node.agent_id, {
    ...node, radius: 14 + 16 * Math.sqrt(node.received / most),
    cx: MARGIN + node.x * (WIDTH - 2 * MARGIN), cy: MARGIN + node.y * (HEIGHT - 2 * MARGIN),
  }]))
  const svg = shape('svg', { class: 'network', viewBox: `0 0 ${WIDTH} ${HEIGHT}`, role: 'group', 'aria-label': t('The network') })
  const defs = shape('defs', {})
  const marker = shape('marker', { id: 'arrowhead', viewBox: '0 0 10 10', refX: 2, refY: 5, markerWidth: 10, markerHeight: 10, markerUnits: 'userSpaceOnUse', orient: 'auto' })
  marker.append(shape('path', { d: 'M0 0L10 5L0 10z' }))
  defs.append(marker)
  const hint = t('Point at an agent to see only its contacts.')
  const note = el('p', { class: 'network-note muted', 'aria-live': 'polite' }, hint)
  // The strongest go last, on top of the others.
  const drawn = [...links].reverse().map(link => ({
    link, path: arrow(placed.get(link.source), placed.get(link.target), link.weight, links[0].weight),
  }))
  const circles = [...placed.values()].map(node => {
    const open = () => select('agent', node.agent_id)
    const group = shape('g', { class: `node group-${node.group ?? 0}`, tabindex: 0, role: 'link', 'aria-label': describe(node, links), 'data-key': `node-${node.agent_id}` })
    const number = shape('text', { x: node.cx, y: node.cy })
    number.textContent = node.group ?? ''
    const name = shape('text', { x: node.cx, y: node.cy + node.radius + 18 })
    name.textContent = node.name
    group.append(shape('circle', { cx: node.cx, cy: node.cy, r: node.radius }), number, name)
    group.addEventListener('click', open)
    group.addEventListener('keydown', event => event.key === 'Enter' && open())
    return { node, group }
  })
  const focus = node => {
    const near = new Set([node?.agent_id])
    for (const { link, path } of drawn) {
      const touches = node && [link.source, link.target].includes(node.agent_id)
      path.classList.toggle('near', Boolean(touches))
      if (touches) near.add(link.source).add(link.target)
    }
    for (const other of circles) other.group.classList.toggle('near', near.has(other.node.agent_id))
    svg.classList.toggle('focused', Boolean(node))
    note.textContent = node ? describe(node, links) : hint
  }
  for (const { node, group } of circles) {
    for (const event of ['pointerenter', 'focus']) group.addEventListener(event, () => focus(node))
    for (const event of ['pointerleave', 'blur']) group.addEventListener(event, () => focus(null))
  }
  svg.append(defs, ...drawn.map(({ path }) => path), ...circles.map(({ group }) => group))
  return [svg, note]
}

export function networkView(found) {
  const { nodes, links, totals } = found
  if (!links) return [] // still what another part of the screen had loaded
  if (!links.length) return [tiePicker(totals), muted(t('No contact of this kind yet.'))]
  const pairs = new Set(links.map(({ source, target }) => [source, target].sort((a, b) => a - b).join()))
  const grouped = [...new Set(nodes.map(node => node.group).filter(Boolean))].sort((a, b) => a - b)
    .map(id => [id, nodes.filter(node => node.group === id)])
  return [
    tiePicker(totals),
    tiles(tile(links.reduce((sum, { weight }) => sum + weight, 0), t('contacts between agents')),
      tile(`${Math.round((links.length / pairs.size - 1) * 100)}%`, t('of the pairs went both ways')),
      tile(nodes.filter(({ sent, received }) => !sent && !received).length, t('agents without any contact'))),
    part(t('The network'),
      muted(t('An arrow goes from whoever acts to whoever receives, and is thicker the more it happened. Larger circles receive more. Whoever deals more with each other is drawn closer.')),
      ...drawing(found),
      asTable([t('Who'), t('To whom'), t('Times')], links.map(({ source, target, weight }) => [nameOf(source), nameOf(target), weight]))),
    part(t('Groups'), ...(grouped.length
      ? [muted(t('They deal with each other more than they would by chance.')),
        el('ul', { class: 'groups' }, ...grouped.map(([id, members]) => el('li', { class: `group-${id}` }, el('b', {}, String(id)), members.map(({ name }) => name).join(', '))))]
      : [muted(t('No clear groups: everybody deals with everybody in much the same way.'))])),
  ]
}
