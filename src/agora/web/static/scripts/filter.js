/** Finding topics by what was said in them and by their type. */
import { api } from './api.js'
import { $ } from './dom.js'
import { renderLists } from './lists.js'
import { store } from './store.js'

const TYPING_PAUSE = 250

const kinds = new Set() // none: all of them
let found = null // ids of the topics that match the text; null: no text
let asked = '' // the text and the state of the forum in the latest search

const query = () => $('#filter').elements.query.value.trim()

/** Assemblies only exist, and can only be chosen, in a competitive forum. */
const wanted = () => [...kinds].filter(kind => kind !== 'assembly' || store.forum.mode === 'competitive')

export const isFiltering = () => wanted().length > 0 || found !== null

export const filterTopics = topics => topics.filter(topic =>
  (!wanted().length || wanted().includes(topic.kind)) && (!found || found.has(topic.id)))

/** Asks again only when the text or the posts have changed. */
export async function search() {
  const text = query()
  const posts = store.forum.topics.reduce((total, topic) => total + topic.post_count, 0)
  const question = text && `${posts} ${text}`
  if (question === asked) return
  asked = question
  let ids = null
  if (text) {
    try { ids = new Set(await api.searchTopics(text)) } catch { ids = new Set() }
  }
  if (question !== asked) return // a newer search is under way
  found = ids
  renderLists()
}

function toggleKind({ currentTarget: chip }) {
  const { kind } = chip.dataset
  if (!kinds.delete(kind)) kinds.add(kind)
  chip.setAttribute('aria-pressed', String(kinds.has(kind)))
  renderLists()
}

export function setupFilter() {
  let timer
  $('#filter').addEventListener('submit', event => event.preventDefault())
  for (const chip of $('#filter').querySelectorAll('[data-kind]')) chip.addEventListener('click', toggleKind)
  $('#filter').elements.query.addEventListener('input', () => {
    clearTimeout(timer)
    timer = setTimeout(search, TYPING_PAUSE)
  })
}
