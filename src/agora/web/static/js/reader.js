import { api, attempt } from './api.js'
import { ACTIVITIES } from './kinds.js'
import { $, avatar, button, el, face, formatTime, plural, render, toggle } from './dom.js'
import { t } from './i18n.js'
import { expressionOf } from './status.js'
import { agentById, isDraftSelected, selectedItem, store } from './store.js'

const NEAR_BOTTOM = 80

/** Only follows the end of the conversation if the reader was already there. */
function keepAtBottom(force, update) {
  const box = $('#reader')
  const follow = force || box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_BOTTOM
  update()
  if (follow) box.scrollTop = box.scrollHeight
}

const postCard = ({ author, agent_id: agentId, text, thought }, when, expression) => el('article', { class: 'post' },
  avatar(author, agentId, expression),
  el('div', { class: 'bubble' },
    el('header', {}, el('b', {}, author), el('span', { class: 'muted' }, when)),
    thought && el('div', { class: 'thought' }, thought),
    el('p', {}, text)))

/** Without an agent, it is a system notice. */
const messageCard = (message, expression) => (message.agent_id
  ? postCard(message, formatTime(message.created_at), expression)
  : el('p', { class: 'notice muted' }, message.text))

function draftCard() {
  const { live } = store.forum
  const agent = agentById(live.agent_id)
  if (!agent) return null
  const card = postCard({ author: agent.name, agent_id: agent.id, text: live.draft, thought: live.thought }, t('writing now'), 'speaking')
  card.classList.add('live')
  $('p', card).id = 'draft'
  return card
}

/** The posts and, last, the one being written. Only the last voice has the floor. */
function thread(card) {
  const draft = isDraftSelected() && draftCard()
  const said = store.content ?? []
  const last = draft ? -1 : said.length - 1
  return el('div', { class: 'thread' }, ...said.map((item, i) => card(item, i === last ? 'speaking' : 'listening')), draft)
}

const member = (id, name, note) => {
  const agent = agentById(id)
  return el('span', { class: 'member' }, avatar(name, id, agent && expressionOf(agent)), name, note)
}

const draftText = (style = 'report') => el('div', { class: style, id: 'draft' }, store.forum.live.draft)

const heading = (title, onDelete, picture) => el('div', { class: 'heading' }, picture, el('h2', {}, title),
  onDelete && button('delete-selected', t('Delete'), onDelete))

const confirmed = (question, action) => () => confirm(question) && attempt(action())

function invitesOf(community) {
  const waiting = store.forum.invites.filter(invite => invite.community_id === community.id)
  return waiting.map(invite => agentById(invite.agent_id)?.name).filter(Boolean).join(', ')
}

const origin = goal => (goal.author
  ? t(goal.agent_id ? 'Created by {author}, an agent.' : 'Created by {author}.', goal)
  : t('Came with the forum.'))

const VIEWS = {
  topic(topic) {
    return [
      heading(topic?.title ?? store.forum.live.title, topic && confirmed(
        t('Delete the topic “{title}” and {posts}?', { title: topic.title, posts: plural(topic.post_count, 'post') }), () => api.deleteTopic(topic.id))),
      thread((post, expression) => postCard(post, formatTime(post.created_at), expression)),
    ]
  },
  community(community) {
    const invited = invitesOf(community)
    return [
      heading(community.name, confirmed(
        t('Delete the community “{name}” and its chat? The agents stay on the forum.', community),
        () => api.deleteCommunity(community.id))),
      el('p', {}, community.purpose),
      el('p', { class: 'members' }, ...community.members.map(({ agent_id: id, name, role }) =>
        member(id, name, role === 'admin' && el('span', { class: 'badge tension' }, t('Admin'))))),
      invited && el('p', { class: 'muted' }, t('Unanswered invitation: {names}', { names: invited })),
      thread(messageCard),
    ]
  },
  artifact(artifact) {
    if (!artifact) return [heading(store.forum.live.title), draftText()]
    return [
      heading(artifact.title, confirmed(t('Remove this work from the library?'), () => api.deleteArtifact(artifact.id))),
      el('p', { class: 'muted' }, t('{kind}, by {author}, {time}. Project: {project}', { ...artifact, time: formatTime(artifact.created_at) })),
      store.content && el('div', { class: 'report' }, store.content.text),
      isDraftSelected() && draftText(),
    ]
  },
  goal(goal) {
    return [
      el('div', { class: 'heading' }, el('h2', {}, goal.name),
        toggle('goal-enabled', t('{name} is on', goal), goal.enabled, on => attempt(api.setGoalEnabled(goal.id, on)))),
      el('p', {}, goal.description),
      el('p', { class: 'muted' }, t('Favors: {activities}. {origin}', {
        activities: goal.favors.map(name => t(ACTIVITIES[name])).join(', '), origin: origin(goal),
      })),
      el('p', { class: 'members' }, ...goal.followers.map(({ agent_id: id, given_by_user: given }) =>
        member(id, agentById(id).name, given && el('span', { class: 'badge' }, t('Given by you'))))),
      !goal.followers.length && el('p', { class: 'muted' }, t('Nobody follows this goal right now.')),
      el('div', { class: 'actions' }, button('delete-selected', t('Delete goal'), confirmed(
        t('Delete the goal “{name}”? Whoever follows it chooses another.', goal), () => api.deleteGoal(goal.id)))),
    ]
  },
  tool(tool) {
    return [
      el('div', { class: 'heading' }, el('h2', {}, t(tool.label)),
        toggle('tool-enabled', t('{name} is on', { name: t(tool.label) }), tool.enabled, on => attempt(api.setToolEnabled(tool.name, on)))),
      el('p', {}, t(tool.description)),
      el('p', { class: 'muted' }, tool.online
        ? t('The words searched for leave this computer.')
        : t('Only looks at what is on this computer.')),
      ...(store.content ?? []).map(useCard),
      store.content && !store.content.length && el('p', { class: 'muted' }, t('No agent has used it yet.')),
    ]
  },
  report(report) {
    if (!report) return [heading(store.forum.live.title, null, face('anthropologist')), draftText('report backstage')]
    return [
      heading(report.title, confirmed(t('Delete this report?'), () => api.deleteReport(report.id)), face('anthropologist')),
      store.content && el('div', { class: 'report backstage' }, store.content.text),
    ]
  },
}

/** A lookup made by an agent, with its results folded. */
const useCard = use => el('article', { class: 'record' },
  el('header', {}, avatar(use.agent_name, use.agent_id, 'thinking'), el('b', {}, use.agent_name),
    el('span', { class: 'muted' }, formatTime(use.created_at))),
  use.reason && el('div', { class: 'thought' }, use.reason),
  el('p', { class: 'query' }, use.query),
  use.error
    ? el('p', { class: 'form-error' }, use.error)
    : el('details', {}, el('summary', { class: 'muted' }, plural(use.results.length, 'result')),
      ...use.results.map(resultLine)))

const resultLine = ({ title, text, url }) => el('div', { class: 'result' },
  url ? el('a', { href: url, target: '_blank', rel: 'noreferrer noopener' }, title || url) : el('b', {}, title),
  el('div', { class: 'muted' }, text))

function emptyMessage() {
  return store.forum.live.running
    ? t('The first topic is on its way.')
    : t('Press Start for the agents to begin, or open the first topic yourself.')
}

export function renderReader(change) {
  const { selected } = store
  $('#reply').hidden = !selectedItem('topic')
  if (!selected) return render($('#reader'), el('p', { class: 'empty' }, emptyMessage()))
  const show = () => render($('#reader'), ...VIEWS[selected.kind](selectedItem(selected.kind)))
  if (selected.kind === 'topic' || selected.kind === 'community') {
    keepAtBottom(change === 'selection', show)
  } else {
    const open = [...document.querySelectorAll('#reader details')].map(details => details.open)
    show()
    if (change === 'selection') $('#reader').scrollTop = 0
    else document.querySelectorAll('#reader details').forEach((details, i) => { details.open = open[i] ?? false })
  }
}

export function renderDraft() {
  const draft = $('#draft')
  if (draft) keepAtBottom(false, () => { draft.textContent = store.forum.live.draft })
}

export function setupReply() {
  $('#reply').addEventListener('submit', async event => {
    event.preventDefault()
    const field = event.target.elements.text
    if (!field.value.trim()) return
    try {
      await api.reply(store.selected.id, field.value)
      field.value = ''
    } catch (error) {
      alert(error.message)
    }
  })
}
