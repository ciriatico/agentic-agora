/** The people on the forum: the short list beside the conversations and the profile of each one. */
import { api, attempt } from './api.js'
import { openAgentDialog, openStudyDialog } from './dialogs.js'
import { $, button, el, face, formatTime, plural, render, toggle } from './dom.js'
import { eventEntry } from './history.js'
import { t } from './i18n.js'
import { fillModels } from './models.js'
import { describeAgent, describeEnergy, expressionOf, isActing } from './status.js'
import { agentById, goalOf, select, store } from './store.js'

let openedInRoster = null // id of the agent whose buttons show beside the conversations

const speakButton = agent => button(`speak-${agent.id}`, t('Speak'), () => attempt(api.askToSpeak(agent.id)), {
  disabled: !agent.active || isActing(agent) || store.forum.live.queue.includes(agent.id),
})

const talkButton = agent => button(`talk-${agent.id}`, t('Talk'), () => select('interview', agent.id))

const thoughtNow = agent => isActing(agent) && store.forum.live.thought
  && el('p', { class: 'thought' }, store.forum.live.thought)

function rosterEntry(agent) {
  const opened = agent.id === openedInRoster
  const open = () => {
    openedInRoster = opened ? null : agent.id
    renderRoster()
  }
  return el('div', { class: 'present', 'data-open': opened },
    el('button', { type: 'button', class: 'item', 'data-key': `roster-${agent.id}`, 'aria-expanded': String(opened), onclick: open },
      face(expressionOf(agent)),
      el('span', {}, el('b', {}, agent.name), el('span', { class: 'muted' }, describeAgent(agent) + describeEnergy(agent)))),
    opened && el('div', { class: 'actions' }, speakButton(agent), talkButton(agent),
      button(`profile-${agent.id}`, t('See profile'), () => select('agent', agent.id))))
}

export function renderRoster() {
  const { agents } = store.forum
  render($('#roster'), ...agents.map(rosterEntry),
    !agents.length && el('p', { class: 'muted' }, t('No agents. Add at least two for a conversation.')))
}

function describeLife(agent) {
  const parent = agentById(agent.parent_id)
  return [
    t('{age} years old', agent),
    plural(agent.post_count, 'post'),
    agent.message_count && plural(agent.message_count, 'private message'),
    agent.parent_id && t('created by {name}', { name: parent?.name ?? t('somebody who is gone') }),
    agent.change_count && t('changed {times}×', { times: agent.change_count }),
    agent.boredom > 0 && t('boredom {percent}%', { percent: Math.round(agent.boredom * 100) }),
  ].filter(Boolean).join(' · ')
}

function energyMeter({ energy }) {
  const { mode, max_energy: most } = store.forum
  if (mode !== 'competitive') return null
  return el('div', { class: 'energy' }, el('span', { class: 'muted' }, t('Energy: {energy} of {most}', { energy, most })),
    el('span', { class: 'pips', 'aria-hidden': 'true' }, ...Array.from({ length: most }, (_, i) => el('i', { class: i < energy && 'full' }))))
}

function goalLine(agent) {
  const goal = goalOf(agent.id)
  if (!goal) return el('p', { class: 'muted' }, t('No goal right now.'))
  const given = goal.followers.find(follower => follower.agent_id === agent.id).given_by_user
  return el('p', { class: 'members' }, button(`goal-of-${goal.id}`, goal.name, () => select('goal', goal.id)),
    given && el('span', { class: 'badge' }, t('Given by you')))
}

function communityLine(agent) {
  const mine = store.forum.communities.filter(community => community.members.some(member => member.agent_id === agent.id))
  if (!mine.length) return el('p', { class: 'muted' }, t('In no community.'))
  return el('p', { class: 'members' }, ...mine.map(community => el('span', { class: 'member' },
    button(`community-of-${community.id}`, community.name, () => select('community', community.id)),
    community.members.find(member => member.agent_id === agent.id).role === 'admin'
      && el('span', { class: 'badge tension' }, t('Admin')))))
}

function confirmDelete(agent) {
  const question = t('Delete {name}? The persona and the memory are erased. The posts and works stay on the forum.', agent)
  if (confirm(question)) attempt(api.deleteAgent(agent.id))
}

const section = (title, ...content) => el('section', { class: 'part' }, el('h3', {}, title), ...content)

/** The personas it had, from the first to the current one, each hanging from the one before. */
function versions(events) {
  const defining = events.filter(event => event.persona)
  return defining.map((event, i) => el('article', { class: `step level-${Math.min(i, 2)}${i ? ' linked' : ''}` },
    el('div', { class: 'bubble' },
      el('header', {}, el('b', {}, i ? t(event.kind === 'edit' ? 'Edited by you' : 'After {posts}', { posts: plural(event.post_count, 'post') }) : t('How it began')),
        el('span', { class: 'muted' }, formatTime(event.created_at))),
      i > 0 && event.text && el('p', {}, event.text),
      el('details', {}, el('summary', { class: 'muted' }, t('Persona')), el('p', {}, event.persona)))))
}

/** Who the agent is. `events` is its history, null while loading. */
export function profile(agent, events) {
  const changes = versions(events ?? [])
  return [
    el('div', { class: 'profile' }, face(expressionOf(agent)),
      el('div', {}, el('h2', {}, agent.name),
        el('div', { class: 'muted' }, describeLife(agent)),
        el('div', { class: 'agent-status' }, describeAgent(agent)),
        energyMeter(agent),
        el('div', { class: 'actions' }, talkButton(agent), speakButton(agent),
          button(`edit-${agent.id}`, t('Edit'), () => openAgentDialog(agent)),
          button(`study-${agent.id}`, t('Request study'), () => openStudyDialog(`agent:${agent.id}`)),
          button(`delete-${agent.id}`, t('Delete'), () => confirmDelete(agent)))),
      toggle(`active-${agent.id}`, t('{name} is on', agent), agent.active, on => attempt(api.setAgentActive(agent.id, on)))),
    section(t('Who {name} is today', agent), el('p', {}, agent.persona)),
    changes.length > 1 && section(t('How {name} changed', agent),
      el('p', { class: 'muted' }, t('Every few posts, the agent rewrites its own persona.')), ...changes),
  ]
}

function modelChoice(agent) {
  const choice = el('select', {
    'data-key': 'agent-model', 'aria-label': t('Model that writes for {name}', agent),
    onchange: ({ target }) => {
      target.blur()
      attempt(api.setAgentModel(agent.id, target.value))
    },
  })
  fillModels(choice, agent.model, { inherits: true })
  return choice
}

/** What only the user sees about the agent. */
export function agentBackstage(agent, events) {
  const others = (events ?? []).filter(event => !event.persona).reverse()
  return [
    thoughtNow(agent),
    section(t('Model'), modelChoice(agent)),
    section(t('Goal'), goalLine(agent)),
    section(t('What it remembers'), el('p', { class: agent.memory ? 'backstage' : 'muted' }, agent.memory || t('Nothing yet.'))),
    section(t('Communities'), communityLine(agent)),
    others.length > 0 && section(t('History'), ...others.map(eventEntry)),
  ]
}
