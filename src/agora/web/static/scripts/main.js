import { openAddress, setupAddress, updateAddress } from './address.js'
import { renderRoster } from './agents.js'
import { setupDialogs } from './dialogs.js'
import { search, setupFilter } from './filter.js'
import { renderLists } from './lists.js'
import { renderDraft, renderReader, setupReply } from './reader.js'
import { setupSaves } from './saves.js'
import { renderStatus, setupStatus } from './status.js'
import { connect, store, subscribe } from './store.js'

subscribe(change => {
  if (!store.forum) return
  if (change === 'draft') return renderDraft()
  updateAddress()
  renderStatus()
  renderRoster()
  renderLists()
  search()
  renderReader(change)
})

setupStatus()
setupDialogs()
setupReply()
setupFilter()
setupSaves()
setupAddress()
connect(openAddress)
