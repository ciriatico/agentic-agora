import { setLanguage } from './i18n.js'
import { KINDS } from './kinds.js'

/** In place of the id, while the item is still being written. */
export const DRAFT = 'draft'

export const store = {
  forum: null, // as the server sends it, see snapshot_out in schemas.py
  tab: 'topic', // which list shows on the left
  selected: null, // { kind: a key of KINDS, id: the item's or DRAFT }
  content: null, // what is inside the selected item; null while loading
  connected: true,
}
let loadedSize = null // size of the item when its content was requested

const listeners = new Set()
export const subscribe = listener => listeners.add(listener)
const changed = change => listeners.forEach(listener => listener(change))

const SEEN_KEY = 'seen'
let seen = {}
try { seen = JSON.parse(localStorage.getItem(SEEN_KEY)) || {} } catch { /* start from scratch */ }

export const agentById = id => store.forum.agents.find(agent => agent.id === id)
export const goalOf = agentId =>
  store.forum.goals.find(goal => goal.followers.some(follower => follower.agent_id === agentId))
export const isSelected = (kind, id) => store.selected?.kind === kind && store.selected.id === id
export const itemsOf = kind => store.forum[KINDS[kind].list]
const sizeOf = (kind, item) => KINDS[kind].size(item)
export const unreadCount = (kind, item) =>
  Math.max(0, sizeOf(kind, item) - (seen[`${kind}-${item.id}`] || 0))

/** The selected item, if it already exists on the server. */
export function selectedItem(kind) {
  if (store.selected?.kind !== kind) return undefined
  return itemsOf(kind).find(item => item[KINDS[kind].key] === store.selected.id)
}

/** What is being written now, in the same shape as `selected`, or null. */
export function beingWritten() {
  const { place, place_id: id } = store.forum.live
  return place && { kind: place, id: id ?? DRAFT }
}

export function isDraftSelected() {
  const writing = beingWritten()
  return Boolean(writing) && isSelected(writing.kind, writing.id)
}

export function showTab(tab) {
  store.tab = tab
  changed('forum')
}

export function select(kind, id) {
  store.tab = kind
  store.selected = { kind, id }
  store.content = loadedSize = null
  changed('selection')
  load('selection')
}

async function load(change = 'forum') {
  const { selected } = store
  if (!selected || selected.id === DRAFT) return
  const { kind, id } = selected
  const item = selectedItem(kind)
  if (item) loadedSize = sizeOf(kind, item)
  let content
  try {
    content = await KINDS[kind].load(id)
  } catch { return } // deleted or offline: the next event fixes it
  if (selected !== store.selected) return
  if (KINDS[kind].grows) {
    if (content.length < (store.content?.length ?? 0)) return // late answer
    seen[`${kind}-${id}`] = content.length
    localStorage.setItem(SEEN_KEY, JSON.stringify(seen))
  }
  store.content = content
  changed(change)
}

function followForum() {
  const { selected } = store
  if (selected?.id === DRAFT && !isDraftSelected()) {
    // The draft was published (it is the newest in the list) or canceled.
    store.selected = null
    const newest = itemsOf(selected.kind).reduce((a, b) => (a && a.id > b.id ? a : b), null)
    if (newest) return select(selected.kind, newest.id)
  }
  if (store.selected && store.selected.id !== DRAFT && !selectedItem(store.selected.kind)) {
    store.selected = store.content = null
  }
  if (!store.selected) {
    const writing = beingWritten()
    const { tab } = store
    if (store.forum.topics.length) select('topic', store.forum.topics[0].id)
    else if (writing) select(writing.kind, writing.id)
    if (store.selected && tab !== store.tab) return showTab(tab) // leave the reader on the tab they are on
    if (store.selected) return
  }
  changed('forum')
  const item = store.selected && selectedItem(store.selected.kind)
  if (item && sizeOf(store.selected.kind, item) !== loadedSize) load()
}

export function connect() {
  const source = new EventSource('/api/events')
  source.addEventListener('forum', event => {
    store.forum = JSON.parse(event.data)
    setLanguage(store.forum.language)
    store.connected = true
    followForum()
  })
  source.addEventListener('live', event => {
    store.forum.live = JSON.parse(event.data)
    followForum()
  })
  source.addEventListener('draft', event => {
    store.forum.live.draft += JSON.parse(event.data)
    changed('draft')
  })
  source.addEventListener('error', () => {
    store.connected = false
    if (store.forum) changed('forum')
    // If the server answered with an error the browser gives up, so try again from here.
    if (source.readyState === EventSource.CLOSED) setTimeout(connect, 3000)
  })
}
