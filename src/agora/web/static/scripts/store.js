import { setLanguage } from './i18n.js'
import { KINDS, SCREENS } from './kinds.js'

/** In place of the id, while the item is still being written: several may be at the same time. */
const draftId = act => `draft-${act.id}`
export const isDraft = id => String(id).startsWith('draft-')

export const store = {
  forum: null, // as the server sends it, see snapshot_out in schemas.py
  kind: 'topic', // a key of KINDS: what the current screen is showing
  selected: null, // { kind: a key of KINDS, id: the item's or a draft's, part: the post or message to go to }
  content: null, // what is inside the selected item; null while loading
  connected: true,
  following: false, // whether the selection is changing because of the forum, not of the user
  backstage: localStorage.getItem('backstage') !== 'hidden', // whether private thoughts show
}
let loadedSize = null // size of the item when its content was requested
let awaited = null // { kind, id } of something just created, which the server has not announced yet
const lastItem = {} // the last item opened of each kind
const lastKind = {} // the last kind shown on each screen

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
export const itemsOf = kind => KINDS[kind].items(store.forum)
const sizeOf = (kind, item) => KINDS[kind].size(item, store.forum)
export const unreadCount = (kind, item) =>
  Math.max(0, sizeOf(kind, item) - (seen[`${kind}-${item.id}`] || 0))

/** The selected item, if it already exists on the server. */
export function selectedItem(kind) {
  if (store.selected?.kind !== kind) return undefined
  return itemsOf(kind).find(item => item[KINDS[kind].key] === store.selected.id)
}

/** What each agent, or the anthropologist, is doing now. */
export const acts = () => store.forum.live.acts.filter(act => act.phase)
export const actOf = agentId => acts().find(act => act.agent_id === agentId)

/** What an act is writing, in the same shape as `selected`, or null. */
export const writtenBy = act => act.place && { kind: act.place, id: act.place_id ?? draftId(act) }

/** The acts writing in what is selected. */
export const writingHere = () => acts().filter(act => {
  const writing = writtenBy(act)
  return writing && isSelected(writing.kind, writing.id)
})

export function toggleBackstage() {
  store.backstage = !store.backstage
  localStorage.setItem('backstage', store.backstage ? 'shown' : 'hidden')
  changed('forum')
}

export const currentScreen = () => KINDS[store.kind].screen

const firstWritten = kind => acts().map(writtenBy).find(writing => writing?.kind === kind)

/** Shows a kind, with the item that was open the last time or else the first one. */
export function show(kind) {
  const ids = itemsOf(kind).map(item => item[KINDS[kind].key])
  const id = ids.includes(lastItem[kind]) ? lastItem[kind] : ids[0]
  if (id !== undefined) return select(kind, id)
  store.kind = lastKind[KINDS[kind].screen] = kind
  store.selected = store.content = null
  const writing = firstWritten(kind)
  if (writing) return select(kind, writing.id)
  changed('selection')
}

export const openScreen = name => show(lastKind[name] ?? SCREENS[name].lists[0])

const exists = (kind, id) => itemsOf(kind).some(item => item[KINDS[kind].key] === id)

export function select(kind, id, part) {
  awaited = null
  if (!isDraft(id) && !exists(kind, id)) {
    awaited = { kind, id }
    return
  }
  store.kind = lastKind[KINDS[kind].screen] = kind
  if (!isDraft(id)) lastItem[kind] = id
  store.selected = { kind, id, part }
  store.content = loadedSize = null
  changed('selection')
  load('selection')
}

async function load(change = 'forum') {
  const { selected } = store
  if (!selected || isDraft(selected.id)) return
  const { kind, id } = selected
  const item = selectedItem(kind)
  if (item) loadedSize = sizeOf(kind, item)
  let content
  try {
    content = await KINDS[kind].load(id, store.forum)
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
  if (awaited && exists(awaited.kind, awaited.id)) return select(awaited.kind, awaited.id)
  store.following = true
  try { keepSelection() } finally { store.following = false }
}

/** Leaves what no longer exists for something that does, and brings what has changed. */
function keepSelection() {
  const { selected } = store
  if (selected && isDraft(selected.id) && !writingHere().length) {
    // The draft was published (it is the newest in the list) or canceled.
    store.selected = null
    const newest = itemsOf(selected.kind).reduce((a, b) => (a && a.id > b.id ? a : b), null)
    if (newest) return select(selected.kind, newest.id)
  }
  if (store.selected && !isDraft(store.selected.id) && !selectedItem(store.selected.kind)) {
    store.selected = store.content = null
  }
  if (!store.selected && (itemsOf(store.kind).length || firstWritten(store.kind))) return show(store.kind)
  changed('forum')
  const item = store.selected && selectedItem(store.selected.kind)
  if (item && sizeOf(store.selected.kind, item) !== loadedSize) load()
}

/** `openFirst` chooses what to show at the start and returns whether it did. */
export function connect(openFirst) {
  const source = new EventSource('/api/events')
  source.addEventListener('forum', event => {
    const first = !store.forum
    store.forum = JSON.parse(event.data)
    setLanguage(store.forum.language)
    store.connected = true
    if (first && openFirst()) return
    followForum()
  })
  source.addEventListener('live', event => {
    store.forum.live = JSON.parse(event.data)
    followForum()
  })
  source.addEventListener('draft', event => {
    for (const [id, text] of Object.entries(JSON.parse(event.data))) {
      const act = store.forum.live.acts.find(act => act.id === Number(id))
      if (act) act.draft += text
    }
    changed('draft')
  })
  source.addEventListener('error', () => {
    store.connected = false
    if (store.forum) changed('forum')
    // If the server answered with an error the browser gives up, so try again from here.
    if (source.readyState === EventSource.CLOSED) setTimeout(connect, 3000, openFirst)
  })
}
