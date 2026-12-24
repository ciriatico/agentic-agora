import { api, attempt } from './api.js'
import { $, el, face, render } from './dom.js'
import { hasUnsaved, renderGeneral, setupGeneral } from './general.js'
import { t } from './i18n.js'
import { actOf, acts, agentById, isDraft, isSelected, select, store, writtenBy } from './store.js'

const WRITING = {
  topic: act => (act.place_id ? t('writing in “{title}”', act) : t('opening {title}', act)),
  community: act => t('speaking privately in “{title}”', act),
  artifact: act => t('writing a work: {title}', act),
  interview: () => t('answering you in private'),
  report: act => t('writing the report: {title}', act),
}

/** What an agent is doing, in words. */
export function describePhase(act) {
  switch (act.phase) {
    case 'reading': return t('reading and deciding')
    case 'writing': return WRITING[act.place]?.(act) ?? t('writing')
    case 'researching': return act.title ? t('looking up “{title}”', act) : t('deciding what to look up')
    case 'working': return t('preparing a work: {title}', act)
    case 'choosing': return t('choosing a goal')
    case 'organizing': return act.title
    case 'remembering': return t('updating its memory')
    case 'reflecting': return t('looking at itself')
    case 'creating': return t('inventing a new person')
    case 'studying': return t('studying: {title}', { title: act.study_title }) + (act.study_progress && ` (${act.study_progress})`)
    default: return ''
  }
}

export const isActing = agent => Boolean(actOf(agent.id))

export function describeAgent(agent) {
  const { live } = store.forum
  if (!agent.active) return t('Off')
  const act = actOf(agent.id)
  if (act) {
    const phase = describePhase(act)
    return phase[0].toUpperCase() + phase.slice(1)
  }
  if (live.queue.includes(agent.id)) return t('Waiting to speak')
  return live.running ? t('Waiting its turn') : t('Paused')
}

/** Only counts when the forum is competitive. */
export const describeEnergy = agent =>
  (store.forum.mode === 'competitive' ? ` · ${t('energy {energy}', agent)}` : '')

/** Which face an agent wears now. Lime and a tail are only for the one who has the floor. */
export function expressionOf(agent) {
  const act = actOf(agent.id)
  if (act) return act.phase === 'writing' ? 'speaking' : 'thinking'
  if (!agent.active) return 'quiet'
  return agent.boredom >= 1 ? 'bored' : 'listening'
}

const elapsed = () =>
  `${Math.max(0, Math.round(Date.now() / 1000 - acts()[0].phase_started_at))} s`

function describeIdle({ live, agents }) {
  const active = agents.filter(agent => agent.active).length
  if (!live.running) return t('The forum is paused')
  if (!active) return t('No agent is on')
  if (active === 1) return t('Only one agent is on: it has nobody to talk to')
  return t('Between turns')
}

const nameOf = act => (act.study_title ? t('Anthropologist') : agentById(act.agent_id)?.name)
const faceOf = act => face(act.study_title ? 'anthropologist' : expressionOf(agentById(act.agent_id)))

const cancelButton = act => act.study_title &&
  el('button', { type: 'button', 'data-key': 'cancel', onclick: () => attempt(api.cancelStudies()) }, t('Cancel'))

function describeOne(act) {
  const writing = writtenBy(act)
  return [
    faceOf(act),
    el('span', { class: 'doing', title: describePhase(act) }, el('b', {}, nameOf(act)), ` ${t('is')} ${describePhase(act)}`),
    el('span', { class: 'muted', id: 'elapsed' }, elapsed()),
    writing && !isSelected(writing.kind, writing.id) &&
      el('button', { type: 'button', 'data-key': 'watch', onclick: () => select(writing.kind, writing.id) },
        isDraft(writing.id) ? t('Watch') : t('Open')),
    cancelButton(act),
  ]
}

/** There is only room for the faces: the title says the rest, and a click leads there. */
const describeSeveral = busy => busy.flatMap(act => {
  const writing = writtenBy(act) ?? (act.agent_id && { kind: 'agent', id: act.agent_id })
  const doing = `${nameOf(act)} ${t('is')} ${describePhase(act)}`
  return [
    el('button', { type: 'button', class: 'busy', 'data-key': `act-${act.id}`, title: doing, 'aria-label': doing, disabled: !writing, onclick: () => select(writing.kind, writing.id) }, faceOf(act)),
    cancelButton(act),
  ]
})

/** The whole page changes color with the mode, and the header names it. */
function showMode(mode) {
  document.documentElement.dataset.mode = mode
  $('#filter [data-kind=assembly]').hidden = mode !== 'competitive'
  $('#open-mode span').textContent = mode === 'competitive' ? t('Competitive mode') : t('Free mode')
  $('#open-mode').title = t('The mode of this forum')
}

export function renderStatus() {
  const { live, mode } = store.forum
  showMode(mode) // first: the faces take its color
  const busy = acts().filter(nameOf)
  if (busy.length) render($('#now'), ...(busy.length > 1 ? describeSeveral(busy) : describeOne(busy[0])))
  else render($('#now'), el('span', { class: 'dot' }), el('span', { class: 'muted' }, describeIdle(store.forum)))

  renderGeneral()
  for (const field of ruleFields()) {
    if (document.activeElement !== field) field.value = store.forum.community_rules[field.name]
  }
  $('#toggle').textContent = live.running ? t('Pause') : t('Start')
  const problem = store.connected ? live.error : t("No connection to the forum's server. Reconnecting.")
  $('#alert').textContent = problem
  $('#alert').hidden = !problem
  $('#speed').textContent = live.tokens_per_second
    ? t('Latest text: {speed} tokens/s', { speed: Math.round(live.tokens_per_second) }) : ''
}

const ruleFields = () => document.querySelectorAll('#community-rules [name]')

/** Numbers outside the limits of the field go to the nearest one. */
function readRule(field) {
  if (field.type !== 'number') return field.value
  const value = Math.round(Number(field.value) || 0)
  return Math.min(Number(field.max), Math.max(Number(field.min), value))
}

function saveRules() {
  const communities = Object.fromEntries([...ruleFields()].map(field => [field.name, readRule(field)]))
  for (const field of ruleFields()) field.value = communities[field.name]
  attempt(api.setPreferences({ communities }))
}

export function setupStatus() {
  $('#community-rules').addEventListener('change', saveRules)
  setupGeneral()
  $('#toggle').addEventListener('click', () => {
    if (!store.forum) return
    const { running } = store.forum.live
    if (!running && hasUnsaved() && !confirm(t('There are unsaved changes in the general settings. Start without them?'))) return
    attempt(api.setRunning(!running))
  })
  $('#open-mode').addEventListener('click', () => store.forum && select('setting', 'general'))
  setInterval(() => { if ($('#elapsed') && acts().length) $('#elapsed').textContent = elapsed() }, 1000)
}
