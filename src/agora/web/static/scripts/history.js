import { el, formatTime, plural } from './dom.js'
import { t } from './i18n.js'

const LABELS = {
  birth: 'Joined', change: 'Changed', edit: 'Edited by you', silence: 'Did not act', blocked: 'Stopped by the guard',
  goal: 'Took up a goal', artifact: 'Published a work', founded: 'Founded a community', invited: 'Was invited',
  joined: 'Entered a community', declined: 'Refused an invitation', left: 'Left a community', expelled: 'Was expelled', power: 'Change of power', energy: 'Energy',
}

/** What the brand's pink is for: disputes over power. */
const TENSE = new Set(['expelled', 'power'])

export function eventEntry(event) {
  return el('article', { class: 'life-event' },
    el('b', TENSE.has(event.kind) ? { class: 'tension' } : {}, t(LABELS[event.kind])),
    el('span', { class: 'muted' }, ` · ${formatTime(event.created_at)} · ${plural(event.post_count, 'post')}`),
    el('p', {}, event.text))
}
