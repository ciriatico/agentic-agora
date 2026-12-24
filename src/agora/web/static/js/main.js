import { renderAgents } from './agents.js'
import { setupDialogs } from './dialogs.js'
import { renderLists } from './lists.js'
import { renderDraft, renderReader, setupReply } from './reader.js'
import { setupSaves } from './saves.js'
import { renderStatus, setupStatus } from './status.js'
import { connect, store, subscribe } from './store.js'

subscribe(change => {
  if (!store.forum) return
  if (change === 'draft') return renderDraft()
  renderStatus()
  renderAgents()
  renderLists()
  renderReader(change)
})

setupStatus()
setupDialogs()
setupReply()
setupSaves()
connect()
