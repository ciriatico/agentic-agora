/** What the parts of the Numbers screen are made of. */
import { button, el } from './dom.js'
import { t } from './i18n.js'
import { select, store } from './store.js'

const SVG = 'http://www.w3.org/2000/svg'

export const nameOf = id => store.forum.agents.find(agent => agent.id === id)?.name ?? ''
export const muted = (...children) => el('p', { class: 'muted' }, ...children)
export const part = (title, ...children) => el('section', { class: 'part' }, el('h3', {}, title), ...children)
export const agentLink = (id, name) => (nameOf(id) ? button(`number-agent-${id}`, name, () => select('agent', id), { class: 'name' }) : name)

export const tile = (value, label) => el('div', { class: 'tile' }, el('b', {}, String(value)), el('span', { class: 'muted' }, label))
export const tiles = (...items) => el('div', { class: 'tiles' }, ...items)

export const table = (heads, rows) => el('table', {},
  el('thead', {}, el('tr', {}, ...heads.map(head => el('th', { scope: 'col' }, head)))),
  el('tbody', {}, ...rows.map(([first, ...rest]) => el('tr', {}, el('th', { scope: 'row' }, first), ...rest.map(cell => el('td', {}, cell))))))

/** The same numbers of a chart, for whoever cannot see or hover it. */
export const asTable = (heads, rows) => el('details', {}, el('summary', { class: 'muted' }, t('See as a table')), table(heads, rows))

export function shape(tag, attributes) {
  const node = document.createElementNS(SVG, tag)
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value)
  return node
}
