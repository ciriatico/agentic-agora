import { t } from './i18n.js'

export const $ = (selector, root = document) => root.querySelector(selector)

/** Creates an element. Text goes in as a text node: nothing the model writes becomes HTML. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag)
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value)
    else if (value === true) node.setAttribute(key, '')
    else if (value != null && value !== false) node.setAttribute(key, value)
  }
  node.append(...children.filter(child => child != null && child !== false))
  return node
}

/** Replaces the content without losing keyboard focus on elements with a data-key. */
export function render(container, ...children) {
  const focused = container.contains(document.activeElement) && document.activeElement.dataset.key
  container.replaceChildren(...children.filter(child => child != null && child !== false))
  if (focused) $(`[data-key="${CSS.escape(focused)}"]`, container)?.focus()
}

/** A face stands for an agent, never for a person: whoever is not an agent gets an initial. */
export function face(expression) {
  const color = document.documentElement.dataset.mode === 'competitive' ? '#competitive' : '' // see the SVG
  return el('img', { class: 'avatar', src: `/brand/faces/${expression}.svg${color}`, alt: '', width: 36, height: 36 })
}

export const avatar = (name, agentId, expression = 'listening') => (agentId
  ? face(expression)
  : el('span', { class: 'avatar person', 'aria-hidden': 'true' }, name[0].toUpperCase()))

/** Both forms are looked up in the dictionary. */
export const plural = (count, one, many = `${one}s`) => `${count} ${t(count === 1 ? one : many)}`

export const formatTime = seconds => new Date(seconds * 1000).toLocaleString(undefined, {
  day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
})

/** A button with a key, so that focus survives screen updates. */
export const button = (key, label, onclick, props = {}) =>
  el('button', { type: 'button', 'data-key': key, onclick, ...props }, label)

export const toggle = (key, label, on, onchange) => el('button', {
  type: 'button', class: 'switch', role: 'switch', 'data-key': key,
  'aria-checked': String(on), 'aria-label': label, title: on ? t('Turn off') : t('Turn on'),
  onclick: () => onchange(!on),
})
