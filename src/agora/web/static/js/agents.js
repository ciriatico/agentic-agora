import { api, attempt } from './api.js'
import { openAgentDialog } from './dialogs.js'
import { $, avatar, button, el, plural, render, toggle } from './dom.js'
import { openHistory } from './history.js'
import { t } from './i18n.js'
import { describePhase, expressionOf } from './status.js'
import { agentById, goalOf, store } from './store.js'

function describeAgent(agent, live, speaking) {
  if (!agent.active) return t('Off')
  if (speaking) {
    const phase = describePhase(live)
    return phase[0].toUpperCase() + phase.slice(1)
  }
  if (live.queue.includes(agent.id)) return t('Waiting to speak')
  return live.running ? t('Waiting its turn') : t('Paused')
}

function describeLife(agent) {
  const parent = agentById(agent.parent_id)
  return [
    agent.parent_id && t('created by {name}', { name: parent?.name ?? t('somebody who is gone') }),
    agent.change_count && t('changed {times}×', { times: agent.change_count }),
    agent.message_count && plural(agent.message_count, 'private message'),
    agent.boredom > 0 && t('boredom {percent}%', { percent: Math.round(agent.boredom * 100) }),
  ].filter(Boolean).join(' · ')
}

/** The agent's goal and communities. */
function agentTies(agent) {
  const goal = goalOf(agent.id)
  const mine = store.forum.communities.filter(c => c.members.some(m => m.agent_id === agent.id))
  const names = mine.map(c => c.name + (c.members.find(m => m.agent_id === agent.id).role === 'admin' ? ' (admin)' : ''))
  return [
    goal && (goal.followers.find(f => f.agent_id === agent.id).given_by_user
      ? t('Goal given by you: {name}', goal)
      : t('Goal: {name}', goal)),
    names.length > 0 && t('Communities: {names}', { names: names.join(', ') }),
  ].filter(Boolean).map(line => el('p', { class: 'agent-ties muted' }, line))
}

function confirmDelete(agent) {
  const question = t('Delete {name}? The persona and the memory are erased. The posts and works stay on the forum.', agent)
  if (confirm(question)) attempt(api.deleteAgent(agent.id))
}

function agentCard(agent) {
  const { live } = store.forum
  const speaking = Boolean(live.phase) && live.agent_id === agent.id

  return el('article', { class: ['agent', speaking && 'speaking', !agent.active && 'off'].filter(Boolean).join(' ') },
    el('div', { class: 'agent-head' },
      avatar(agent.name, agent.id, expressionOf(agent)),
      el('div', {},
        el('b', {}, agent.name),
        el('span', { class: 'muted' }, ` ${agent.age} · ${plural(agent.post_count, 'post')}`),
        el('div', { class: 'agent-status' }, describeAgent(agent, live, speaking)),
        el('div', { class: 'muted' }, describeLife(agent))),
      toggle(`active-${agent.id}`, t('{name} is on', agent), agent.active, on => attempt(api.setAgentActive(agent.id, on)))),
    speaking && live.thought && el('p', { class: 'agent-thought' }, live.thought),
    ...agentTies(agent),
    el('div', { class: 'actions' },
      button(`speak-${agent.id}`, t('Speak'), () => attempt(api.askToSpeak(agent.id)),
        { disabled: !agent.active || speaking || live.queue.includes(agent.id) }),
      button(`history-${agent.id}`, t('History'), () => openHistory(agent)),
      button(`edit-${agent.id}`, t('Edit'), () => openAgentDialog(agent)),
      button(`delete-${agent.id}`, t('Delete'), () => confirmDelete(agent))))
}

export function renderAgents() {
  const { agents } = store.forum
  render($('#agents'), ...agents.map(agentCard),
    !agents.length && el('p', { class: 'muted' }, t('No agents. Add at least two for a conversation.')))
}
