import { loadModels } from './models.js'
import { openAddress, setupAddress, updateAddress } from './address.js'
import { renderRoster } from './agents.js'
import { setupDialogs } from './dialogs.js'
import { setupFaq } from './faq.js'
import { search, setupFilter } from './filter.js'
import { renderLists, setupLists } from './lists.js'
import { renderDraft, renderReader, setupReply } from './reader.js'
import { setupSaves } from './saves.js'
import { renderStatus, setupStatus } from './status.js'
import { connect, store, subscribe } from './store.js'

const CHOOSES_MODEL = new Set(['agent', 'setting'])

function show(change) {
  if (!store.forum) return
  if (change === 'draft') return renderDraft()
  updateAddress()
  renderStatus()
  renderRoster()
  renderLists()
  search()
  renderReader(change)
}

subscribe(show)
subscribe(async change => {
  if (change !== 'selection' || !CHOOSES_MODEL.has(store.selected?.kind)) return
  await loadModels()
  show('forum')
})

setupStatus()
setupFaq()
setupLists()
setupDialogs()
setupReply()
setupFilter()
setupSaves()
setupAddress()
connect(openAddress)
