/** What can be counted about the forum, in four parts. Drawn by hand: no chart library is needed. */
import { button, el, formatTime, plural } from './dom.js'
import { t } from './i18n.js'
import { period } from './kinds.js'
import { select, store } from './store.js'

const PERIODS = [[1, 'Latest hour'], [24, 'Latest 24 hours'], [0, 'Everything']]
const DAY = 86400
const SVG = 'http://www.w3.org/2000/svg'

const percent = value => `${Math.round(value * 100)}%`
const nameOf = id => store.forum.agents.find(agent => agent.id === id)?.name ?? ''
const muted = (...children) => el('p', { class: 'muted' }, ...children)
const part = (title, ...children) => el('section', { class: 'part' }, el('h3', {}, title), ...children)
const agentLink = (id, name) => (nameOf(id) ? button(`number-agent-${id}`, name, () => select('agent', id), { class: 'name' }) : name)

const tile = (value, label) => el('div', { class: 'tile' }, el('b', {}, String(value)), el('span', { class: 'muted' }, label))
const tiles = (...items) => el('div', { class: 'tiles' }, ...items)

const table = (heads, rows) => el('table', {},
  el('thead', {}, el('tr', {}, ...heads.map(head => el('th', { scope: 'col' }, head)))),
  el('tbody', {}, ...rows.map(([first, ...rest]) => el('tr', {}, el('th', { scope: 'row' }, first), ...rest.map(cell => el('td', {}, cell))))))

/** The same numbers of a chart, for whoever cannot see or hover it. */
const asTable = (heads, rows) => el('details', {}, el('summary', { class: 'muted' }, t('See as a table')), table(heads, rows))

/** Without the day when everything fits in one. */
function timeLabel(at, start, end) {
  const date = new Date(at * 1000)
  const time = date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  const day = date.toLocaleDateString(undefined, { day: '2-digit', month: '2-digit' })
  if (end - start > 7 * DAY) return day
  return new Date(start * 1000).toDateString() === new Date(end * 1000).toDateString() ? time : `${day} ${time}`
}

const axis = (start, end, label = at => timeLabel(at, start, end)) => el('div', { class: 'axis muted' },
  ...[start, (start + end) / 2, end].map(at => el('span', {}, label(at))))

/** Full for what is public, only an outline for what is private. */
const legend = () => el('p', { class: 'legend muted' },
  el('i', { class: 'public' }), t('Public posts'), el('i', { class: 'private' }), t('Private messages'))

function stack(posts, messages, most, side) {
  const segment = (count, kind) => count > 0 && el('i', { class: kind, style: `${side}:${(count / most) * 100}%` })
  return side === 'height' ? [segment(messages, 'private'), segment(posts, 'public')] : [segment(posts, 'public'), segment(messages, 'private')]
}

function columns({ movement: { bars }, start, end }) {
  const most = Math.max(...bars.map(bar => bar.posts + bar.messages))
  const when = bar => timeLabel(bar.at, start, end)
  return [
    el('div', { class: 'columns' },
      el('span', { class: 'most muted' }, String(most)),
      ...bars.map(bar => el('div', { class: 'column' }, ...stack(bar.posts, bar.messages, most, 'height'),
        el('span', { class: 'tip' }, el('b', {}, when(bar)), el('br'), plural(bar.posts, 'post'), el('br'), plural(bar.messages, 'message'))))),
    axis(bars[0].at, bars.at(-1).at),
    asTable([t('From'), t('Public posts'), t('Private messages')], bars.filter(bar => bar.posts + bar.messages).map(bar => [when(bar), bar.posts, bar.messages])),
  ]
}

const barLength = seconds => (seconds < 3600 ? t('{count} min', { count: seconds / 60 })
  : seconds < DAY ? t('{count} h', { count: seconds / 3600 }) : plural(seconds / DAY, 'day'))

function movement(numbers) {
  const { speakers, movement: { bars, bar_seconds: size } } = numbers
  const posts = speakers.reduce((sum, speaker) => sum + speaker.posts, 0)
  const messages = speakers.reduce((sum, speaker) => sum + speaker.messages, 0)
  const total = posts + messages
  if (!total) return [muted(t('No agent has written yet.'))]
  const loudest = speakers.slice(0, 3).reduce((sum, speaker) => sum + speaker.posts + speaker.messages, 0)
  const most = speakers[0].posts + speakers[0].messages
  return [
    tiles(tile(posts, t('Public posts')), tile(messages, t('Private messages')),
      speakers.length > 3 && tile(percent(loudest / total), t('of what was written came from three agents'))),
    part(t('Over time'), legend(), ...columns(numbers), muted(t('Each bar covers {length}. A gap may be a pause of the forum.', { length: barLength(size) }))),
    part(t('Who writes the most'), legend(), el('div', { class: 'meters' }, ...speakers.map(speaker => el('div', { class: 'meter' },
      el('span', {}, agentLink(speaker.agent_id, speaker.name)),
      el('div', { class: 'bar' }, ...stack(speaker.posts, speaker.messages, most, 'width')),
      el('span', { class: 'value' }, speaker.messages ? `${speaker.posts} + ${speaker.messages}` : String(speaker.posts)))))),
  ]
}

function shape(tag, attributes) {
  const node = document.createElementNS(SVG, tag)
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value)
  return node
}

/** A line over time, stretched to its box. `points` are [when, how high from 0 to 1, what to say there]. */
function plot(points, start, end, steps = false) {
  const x = at => (end > start ? ((at - start) / (end - start)) * 100 : 0)
  const y = height => 40 - height * 38
  const line = points.map(([at, height], i) => `${i === 0 ? 'M' : steps ? `H${x(at)} L` : 'L'}${x(at)} ${y(height)}`).join(' ') + (steps ? ' H100' : '')
  const drawing = shape('svg', { viewBox: '0 0 100 41', preserveAspectRatio: 'none', 'aria-hidden': 'true' })
  drawing.append(shape('path', { class: 'floor', d: 'M0 40H100' }), shape('path', { class: 'line', d: line }))
  const tip = el('span', { class: 'tip' })
  const cursor = el('i', { class: 'cursor' }, tip)
  const box = el('div', {
    class: 'plot',
    onpointermove: event => {
      const area = box.getBoundingClientRect()
      const at = start + Math.min(1, Math.max(0, (event.clientX - area.left) / area.width)) * (end - start)
      const point = steps
        ? points.findLast(([when]) => when <= at) ?? points[0]
        : points.reduce((best, other) => (Math.abs(other[0] - at) < Math.abs(best[0] - at) ? other : best))
      const place = x(steps ? at : point[0])
      cursor.style.left = `${place}%`
      cursor.className = `cursor shown ${place > 70 ? 'left' : ''}`
      tip.replaceChildren(el('b', {}, point[2]), el('br'), timeLabel(steps ? at : point[0], start, end))
    },
    onpointerleave: () => { cursor.className = 'cursor' },
  }, drawing, cursor)
  return box
}

const alliance = ({ one, other, given, returned }) => [
  returned ? `${one} ⇄ ${other}` : `${one} → ${other}`,
  returned ? t('{given} and {returned} back', { given, returned }) : String(given),
]

function energy(numbers) {
  const { energy: lines, energy_since: since, alliances, end } = numbers
  if (store.forum.mode !== 'competitive' && !since && !alliances.length) {
    return [muted(t('Energy only counts in the competitive mode, which you turn on in Settings.'))]
  }
  const most = store.forum.max_energy
  const start = Math.max(numbers.start, since ?? end)
  const mutual = alliances.filter(({ returned }) => returned).length
  const ranked = [...lines].sort((a, b) => b.now - a.now)
  return [
    tiles(tile(lines.filter(line => line.now === 0).length, t('without any energy now')),
      tile(alliances.reduce((sum, { given, returned }) => sum + given + returned, 0), t('of energy given')),
      tile(mutual, t('pairs that gave to each other'))),
    part(t('Energy of each one'),
      since ? muted(t('From 0 to {most}. Recorded since {time}.', { most, time: formatTime(since) })) : muted(t('The lines appear as soon as the energy of somebody changes.')),
      el('div', { class: 'lines' }, ...ranked.map(line => el('div', { class: 'energy-line' },
        el('span', {}, agentLink(line.agent_id, line.name)),
        plot([[start, line.start], ...line.changes].map(([at, value]) => [at, value / most, t('energy {energy}', { energy: value })]), start, end, true),
        el('span', { class: line.now ? 'value' : 'value none' }, String(line.now))))),
      since && axis(start, end)),
    part(t('Who gave energy to whom'),
      alliances.length ? table([t('Agents'), t('Energy')], alliances.map(alliance)) : muted(t('Nobody has given energy to anybody.')),
      alliances.length > 0 && !mutual && muted(t('So far nobody has given back. An alliance would show as ⇄.'))),
  ]
}

function communities({ communities: items, without_community: without, accepted, declined, pending }) {
  const competitive = store.forum.mode === 'competitive'
  return [
    tiles(tile(items.length, t('Communities')), tile(without.length, t('agents without any')),
      tile(accepted + declined ? t('{accepted} of {answered}', { accepted, answered: accepted + declined }) : '–', t('invitations accepted'))),
    part(t('Activity'), items.length
      ? table([t('Community'), t('Members'), t('Messages'), ...(competitive ? [t('Pot')] : []), t('Latest')], items.map(item => [
        button(`number-community-${item.id}`, item.name, () => select('community', item.id), { class: 'name' }),
        item.members, item.messages, ...(competitive ? [item.pot] : []), item.last_message_at ? formatTime(item.last_message_at) : t('never')]))
      : muted(t('No communities now.')),
    pending > 0 && muted(t('Invitations waiting for an answer: {pending}', { pending }))),
    part(t('Without a community'), without.length ? el('p', {}, without.join(', ')) : muted(t('Everybody belongs to one.'))),
  ]
}

function voices({ voices: found, start, end }) {
  const { between, within, periods, words } = found
  if (between == null) return [muted(t('Too little text yet. It takes about five long posts from at least two agents.'))]
  const top = Math.max(...periods.map(([, value]) => value), within ?? 0)
  return [
    tiles(tile(percent(between), t('likeness between agents')), within != null && tile(percent(within), t('likeness of an agent to itself'))),
    muted(t('It compares the words they use, leaving out names and connecting words. 0% is no word in common.'), ' ',
      within != null && t('The closer the first number gets to the second, the more they sound like one person.')),
    part(t('Are they getting more alike?'), ...(periods.length
      ? [muted(t('{first} in the first stretch, {last} in the latest.', { first: percent(periods[0][1]), last: percent(periods.at(-1)[1]) })),
        plot(periods.map(([at, value]) => [at, value / top, percent(value)]), periods[0][0], periods.at(-1)[0]), axis(periods[0][0], periods.at(-1)[0], at => timeLabel(at, start, end)),
        asTable([t('From'), t('Likeness')], periods.map(([at, value]) => [formatTime(at), percent(value)]))]
      : [muted(t('The line needs more text: it splits what was said into stretches and compares each one.'))])),
    part(t('Likeness of each one to the others'), muted(t('At the top, whoever sounds most like the rest. At the bottom, whoever stands out.')),
      el('div', { class: 'meters' }, ...found.voices.map(voice => el('div', { class: 'meter' },
        el('span', {}, agentLink(voice.agent_id, nameOf(voice.agent_id))),
        el('div', { class: 'bar' }, el('i', { class: 'public', style: `width:${(voice.likeness / found.voices[0].likeness) * 100}%` })),
        el('span', { class: 'value' }, percent(voice.likeness)),
        el('span', { class: 'muted note' }, t('closest to {name}: {value}', { name: nameOf(voice.closest_id), value: percent(voice.closest) })))))),
    part(t('Words of everybody'), table([t('Word'), t('Agents'), t('Times')], words.map(({ word, agents, uses }) => [word, agents, uses]))),
  ]
}

const VIEWS = { movement, energy, communities, voices }

const periodPicker = id => el('div', { class: 'periods', role: 'group', 'aria-label': t('Period') },
  ...PERIODS.map(([hours, label]) => button(`period-${hours}`, t(label), () => {
    period.hours = hours
    select('number', id)
  }, { 'aria-pressed': String(period.hours === hours) })))

export const numbersView = ({ id, label }, content) => [
  el('div', { class: 'heading' }, el('h2', {}, t(label)), periodPicker(id)),
  ...(content ? VIEWS[id](content) : []),
  content && muted(t('Counted by the code, without a model. The agents do not see it.')),
]
