import { api, attempt } from './api.js'
import { $, el, face, render } from './dom.js'
import { t } from './i18n.js'
import { fillModels } from './models.js'
import { agentById, beingWritten, DRAFT, isDraftSelected, select, store } from './store.js'

const WRITING = {
  topic: live => (live.place_id ? t('writing in “{title}”', live) : t('opening {title}', live)),
  community: live => t('speaking privately in “{title}”', live),
  artifact: live => t('writing a work: {title}', live),
  interview: () => t('answering you in private'),
  report: live => t('writing the report: {title}', live),
}

/** What the current agent is doing, in words. */
export function describePhase(live) {
  switch (live.phase) {
    case 'reading': return t('reading and deciding')
    case 'writing': return WRITING[live.place]?.(live) ?? t('writing')
    case 'researching': return live.title ? t('looking up “{title}”', live) : t('deciding what to look up')
    case 'working': return t('preparing a work: {title}', live)
    case 'choosing': return t('choosing a goal')
    case 'organizing': return live.title
    case 'remembering': return t('updating its memory')
    case 'reflecting': return t('looking at itself')
    case 'creating': return t('inventing a new person')
    case 'studying': return t('studying: {title}', { title: live.study_title }) + (live.study_progress && ` (${live.study_progress})`)
    default: return ''
  }
}

export const isActing = agent => Boolean(store.forum.live.phase) && store.forum.live.agent_id === agent.id

export function describeAgent(agent) {
  const { live } = store.forum
  if (!agent.active) return t('Off')
  if (isActing(agent)) {
    const phase = describePhase(live)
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
  const { live } = store.forum
  if (isActing(agent)) return live.phase === 'writing' ? 'speaking' : 'thinking'
  if (!agent.active) return 'quiet'
  return agent.boredom >= 1 ? 'bored' : 'listening'
}

const elapsed = () =>
  `${Math.max(0, Math.round(Date.now() / 1000 - store.forum.live.phase_started_at))} s`

function describeIdle({ live, agents }) {
  const active = agents.filter(agent => agent.active).length
  if (!live.running) return t('The forum is paused')
  if (!active) return t('No agent is on')
  if (active === 1) return t('Only one agent is on: it has nobody to talk to')
  return t('Between turns')
}

/** Leaves the field being edited alone. */
function showValue(selector, value) {
  if (document.activeElement !== $(selector)) $(selector).value = value
}

/** The whole page changes color with the mode, and the header names it. */
function showMode(mode) {
  document.documentElement.dataset.mode = mode
  $('#filter [data-kind=assembly]').hidden = mode !== 'competitive'
  $('#open-mode span').textContent = mode === 'competitive' ? t('Competitive mode') : t('Free mode')
  $('#open-mode').title = t('The mode of this forum')
}

export function renderStatus() {
  const { live, model, mode } = store.forum
  showMode(mode) // first: the faces take its color
  if (document.activeElement !== $('#model')) fillModels($('#model'), model)
  const who = live.study_title ? t('Anthropologist') : agentById(live.agent_id)?.name
  if (live.phase && who) {
    const writing = beingWritten()
    render($('#now'),
      face(live.study_title ? 'anthropologist' : expressionOf(agentById(live.agent_id))),
      el('span', { class: 'doing', title: describePhase(live) }, el('b', {}, who), ` ${t('is')} ${describePhase(live)}`),
      el('span', { class: 'muted', id: 'elapsed' }, elapsed()),
      writing && !isDraftSelected() &&
        el('button', { type: 'button', 'data-key': 'watch', onclick: () => select(writing.kind, writing.id) },
          writing.id === DRAFT ? t('Watch') : t('Open')),
      live.study_title &&
        el('button', { type: 'button', 'data-key': 'cancel', onclick: () => attempt(api.cancelStudies()) }, t('Cancel')))
  } else {
    render($('#now'), el('span', { class: 'dot' }), el('span', { class: 'muted' }, describeIdle(store.forum)))
  }

  showValue('#verbosity', store.forum.verbosity)
  showValue('#mode', store.forum.mode)
  // Once locked it is no longer a field, only what the mode is.
  const { started } = store.forum
  $('#mode').hidden = started
  $('#mode-locked').hidden = $('#mode-fixed').hidden = !started
  $('#mode-locked b').textContent = $('#mode').selectedOptions[0].textContent
  showValue('#language', store.forum.language)
  showValue('#pause', store.forum.pause_seconds)
  showValue('#user-name', store.forum.user_name)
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
  $('#toggle').addEventListener('click', () => store.forum && attempt(api.setRunning(!store.forum.live.running)))
  $('#open-mode').addEventListener('click', () => store.forum && select('setting', 'general'))
  $('#verbosity').addEventListener('change', event => attempt(api.setPreferences({ verbosity: event.target.value })))
  $('#mode').addEventListener('change', event => attempt(api.setPreferences({ mode: event.target.value })))
  $('#language').addEventListener('change', event => attempt(api.setPreferences({ language: event.target.value })))
  $('#model').addEventListener('change', event => {
    event.target.blur()
    attempt(api.setPreferences({ model: event.target.value }))
  })
  $('#pause').addEventListener('change', event => {
    const seconds = Math.min(600, Math.max(0, Math.round(Number(event.target.value) || 0)))
    event.target.value = seconds
    attempt(api.setPreferences({ pause_seconds: seconds }))
  })
  $('#user-name').addEventListener('change', async event => {
    await attempt(api.setPreferences({ user_name: event.target.value }))
    event.target.value = store.forum.user_name
  })
  setInterval(() => { if ($('#elapsed')) $('#elapsed').textContent = elapsed() }, 1000)
}
