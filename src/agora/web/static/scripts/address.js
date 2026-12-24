/**
 * The address of what is open, such as `#/topic/12`, or `#/topic/12/80` for one of its posts.
 * It survives a reload, and the back button works.
 */
import { t } from './i18n.js'
import { KINDS, SCREENS } from './kinds.js'
import { currentScreen, isDraft, itemsOf, openScreen, select, selectedItem, store } from './store.js'

const NAME = document.title
let opening = false // while following an address, there is nothing to add to the history

function currentAddress() {
  const { selected } = store
  // What is still being written has no id yet.
  if (!selected || isDraft(selected.id)) return `#/${currentScreen()}`
  return ['#', selected.kind, selected.id, selected.part].filter(part => part !== undefined).join('/')
}

function currentTitle() {
  const { selected } = store
  const item = selected && selectedItem(selected.kind)
  const name = item?.title ?? (item?.label && t(item.label)) ?? item?.name
  return `${name ?? t(SCREENS[currentScreen()].label)} · ${NAME}`
}

/** Moves of the user can be undone with the back button; those the forum causes cannot. */
export function updateAddress() {
  document.title = currentTitle()
  const address = currentAddress()
  if (address === location.hash) return
  if (opening || store.following) history.replaceState(null, '', address)
  else history.pushState(null, '', address)
}

/** Opens what the address says, or its screen if that is gone. Returns whether it said anything. */
export function openAddress() {
  const [kind, id, part] = location.hash.split('/').slice(1)
  const known = Object.hasOwn(KINDS, kind ?? '')
  if (!known && !Object.hasOwn(SCREENS, kind ?? '')) return false
  const { key } = known ? KINDS[kind] : {}
  const item = known && itemsOf(kind).find(item => String(item[key]) === id)
  opening = true
  try {
    if (item) select(kind, item[key], Number(part) || undefined)
    else openScreen(known ? KINDS[kind].screen : kind)
  } finally {
    opening = false
  }
  return true
}

export const setupAddress = () => addEventListener('popstate', () => store.forum && openAddress())
