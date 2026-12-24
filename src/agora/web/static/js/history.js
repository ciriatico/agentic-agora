import { api } from './api.js'
import { $, el, formatTime, plural, render } from './dom.js'
import { t } from './i18n.js'

const LABELS = {
  birth: 'Joined', change: 'Changed', edit: 'Edited by you', silence: 'Did not act', blocked: 'Stopped by the guard',
  goal: 'Took up a goal', artifact: 'Published a work', founded: 'Founded a community', invited: 'Was invited',
  joined: 'Entered a community', declined: 'Refused an invitation', left: 'Left a community', expelled: 'Was expelled', power: 'Change of power',
}

/** What the brand's pink is for: disputes over power. */
const TENSE = new Set(['expelled', 'power'])

function eventEntry(event) {
  return el('article', { class: 'life-event' },
    el('b', TENSE.has(event.kind) ? { class: 'tension' } : {}, t(LABELS[event.kind])),
    el('span', { class: 'muted' }, ` · ${formatTime(event.created_at)} · ${plural(event.post_count, 'post')}`),
    el('p', {}, event.text),
    event.persona && el('p', { class: 'muted' }, t('Persona: {persona}', event)))
}

export async function openHistory(agent) {
  let events
  try { events = await api.history(agent.id) } catch (error) { return alert(error.message) }
  const dialog = $('#history-dialog')
  $('h3', dialog).textContent = t('History of {name}', agent)
  render($('#history'), ...events.reverse().map(eventEntry))
  dialog.showModal()
}
