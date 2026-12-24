import { api } from './api.js'
import { $, el, plural } from './dom.js'
import { t } from './i18n.js'
import { ACTIVITIES } from './kinds.js'
import { goalOf, select, selectedItem, store } from './store.js'

let editedAgent = null
let givenGoal = '' // id of the goal the user had already given to it

function open(dialog) {
  $('.form-error', dialog).textContent = ''
  dialog.showModal()
}

export function openAgentDialog(agent = null) {
  editedAgent = agent
  const dialog = $('#agent-dialog')
  const form = $('form', dialog)
  form.reset()
  $('h3', dialog).textContent = agent ? t('Edit {name}', agent) : t('Add agent')
  $('#memory-field').hidden = !agent
  const goal = agent && goalOf(agent.id)
  givenGoal = goal?.followers.find(f => f.agent_id === agent.id).given_by_user ? String(goal.id) : ''
  form.elements.goal.replaceChildren(
    el('option', { value: '' }, goal && !givenGoal ? t('The agent chooses (now: {name})', goal) : t('The agent chooses')),
    ...store.forum.goals.filter(g => g.enabled).map(g => el('option', { value: g.id }, g.name)))
  const values = { temperature: 1, ...agent, goal: givenGoal }
  for (const field of form.elements) {
    if (field.name && field.name in values) field.value = values[field.name] ?? ''
  }
  open(dialog)
}

export function openTopicDialog() {
  $('#topic-dialog form').reset()
  open($('#topic-dialog'))
}

export function openStudyDialog() {
  const { agents, topics, communities } = store.forum
  const dialog = $('#study-dialog')
  const total = [...topics.map(t => t.post_count), ...communities.map(c => c.message_count)].reduce((a, b) => a + b, 0)
  const option = (value, label, count) => el('option', { value }, `${label} (${plural(count, 'record')})`)
  $('form', dialog).reset()
  $('select', dialog).replaceChildren(
    option('forum', t('The whole forum'), total),
    el('optgroup', { label: t('Agents') }, ...agents.map(a => option(`agent:${a.id}`, t('{name}, {age} years old', a), a.post_count + a.message_count))),
    el('optgroup', { label: t('Topics') }, ...topics.map(t => option(`topic:${t.id}`, t.title, t.post_count))),
    el('optgroup', { label: t('Communities') }, ...communities.map(c => option(`community:${c.id}`, c.name, c.message_count))))
  const { selected } = store
  if (selectedItem('topic') || selectedItem('community')) $('select', dialog).value = `${selected.kind}:${selected.id}`
  open(dialog)
}

export function openGoalDialog() {
  const dialog = $('#goal-dialog')
  $('form', dialog).reset()
  $('.checks', dialog).replaceChildren(...Object.entries(ACTIVITIES).map(([name, label]) =>
    el('label', { class: 'check' }, el('input', { type: 'checkbox', name: 'favors', value: name }), t(label))))
  open(dialog)
}

function requestStudy({ target, until_post: untilPost, question }) {
  const [subject, id] = target.split(':')
  return api.requestStudy({
    subject, subject_id: id ? Number(id) : null, until_post: untilPost ? Number(untilPost) : null, question,
  })
}

function setupForm(dialog, submit) {
  $('form', dialog).addEventListener('submit', async event => {
    event.preventDefault()
    try {
      await submit(Object.fromEntries(new FormData(event.target)), event.target)
      dialog.close()
    } catch (error) {
      $('.form-error', dialog).textContent = error.message
    }
  })
}

export function setupDialogs() {
  for (const button of document.querySelectorAll('[data-close]')) {
    button.addEventListener('click', () => button.closest('dialog').close())
  }
  setupForm($('#study-dialog'), requestStudy)
  setupForm($('#agent-dialog'), async ({ goal, ...values }) => {
    const agent = { ...values, verbosity: values.verbosity || null }
    const before = editedAgent
    if (before) await api.updateAgent(before.id, agent)
    else editedAgent = await api.addAgent(agent) // if the goal fails, saving again only edits it
    if (goal !== givenGoal) await api.assignGoal(editedAgent.id, goal ? Number(goal) : null)
  })
  setupForm($('#topic-dialog'), async values => {
    const { id } = await api.openTopic(values)
    select('topic', id)
  })
  setupForm($('#goal-dialog'), async ({ name, description }, form) => {
    const favors = new FormData(form).getAll('favors')
    if (!favors.length) throw new Error(t('Check at least one activity.'))
    const { id } = await api.addGoal({ name, description, favors })
    select('goal', id)
  })
  $('#new-agent').addEventListener('click', () => openAgentDialog())
}
