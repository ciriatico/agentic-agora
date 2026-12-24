import { api, attempt } from './api.js'
import { agentBackstage, profile } from './agents.js'
import { openStudyDialog } from './dialogs.js'
import { ACTIVITIES, KINDS, WISHES } from './kinds.js'
import { renderSaves } from './saves.js'
import { $, avatar, button, el, face, formatTime, plural, render, toggle } from './dom.js'
import { t } from './i18n.js'
import { numbersView } from './numbers.js'
import { expressionOf } from './status.js'
import { acts, agentById, select, selectedItem, store, toggleBackstage, writingHere } from './store.js'

const NEAR_BOTTOM = 80

/** Only follows the end of the conversation if the reader was already there. */
function keepAtBottom(force, update) {
  const box = $('#scroller')
  const follow = force || box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_BOTTOM
  update()
  if (follow) box.scrollTop = box.scrollHeight
}

/** A line of the page: what the agents can read and, on the dark side, what only the user sees. */
const row = (front, back, props = {}) => el('div', { class: 'row', ...props },
  el('div', { class: 'front' }, ...[front].flat()),
  store.backstage && el('div', { class: 'back' }, ...[back].flat().filter(Boolean)))

const backstageSwitch = () => button('backstage', store.backstage ? t('Hide') : t('Show the backstage'), toggleBackstage)

const top = (front, title = t('Backstage')) => row(
  store.backstage ? front : [...[front].flat(), el('p', {}, backstageSwitch())],
  [el('div', { class: 'heading' }, el('h2', {}, title), backstageSwitch()), el('p', { class: 'muted' }, t('Only you see this side.'))])

function postRow({ id, author, agent_id: agentId, text, thought, work_title: title, work_part: part }, when, { expression, level, linked, live, key }) {
  const agent = agentById(agentId)
  const name = agent ? button(key, author, () => select('agent', agentId), { class: 'name' }) : el('b', {}, author)
  return row(
    el('article', { class: ['post step', `level-${level}`, linked && 'linked', live && 'live', id && id === store.selected.part && 'found'].filter(Boolean).join(' '), 'data-part': id },
      el('div', { class: 'bubble' }, avatar(author, agentId, expression),
        el('div', {}, el('header', {}, name, el('span', { class: 'muted' }, when),
          title && el('span', { class: 'badge' }, t('“{title}”, part {part}', { title, part }))),
          el('p', { 'data-draft': live }, text)))),
    thought && el('p', { class: 'thought' }, el('span', {}, t('{name} thinks:', { name: author })), ' ', thought))
}

/** The posts and, last, those being written. Only the last voice has the floor. */
function thread() {
  const items = [...store.content ?? []]
  for (const act of writingHere()) {
    const writer = agentById(act.agent_id)
    if (writer) items.push({ author: writer.name, agent_id: writer.id, text: act.draft, thought: act.thought, live: act.id })
  }
  // In a community, whatever no agent wrote is a system notice.
  const isVoice = item => Boolean(item.agent_id) || store.selected.kind !== 'community'
  let voices = 0
  return items.map((item, i) => {
    if (!isVoice(item)) return row(el('p', { class: 'notice muted' }, item.text))
    const linked = i > 0 && isVoice(items[i - 1])
    return postRow(item, item.live ? t('writing now') : formatTime(item.created_at), {
      expression: item.live || i === items.length - 1 ? 'speaking' : 'listening',
      level: Math.min(voices++, 2), linked, live: item.live, key: `author-${i}`,
    })
  })
}

/** The wishes of the latest turn, in order, and the one that came out. */
function drawRow() {
  const { draw } = store.forum.live
  const agent = draw && agentById(draw.agent_id)
  if (!agent || !store.backstage) return null
  return row([], el('section', { class: 'draw' },
    el('h3', {}, t('Latest draw: {name}', agent)),
    el('p', { class: 'muted' }, t('The agent ranks its wishes. The draw picks one.')),
    el('ol', {}, ...draw.wishes.map(wish => (wish === draw.drawn
      ? el('li', { class: 'drawn' }, t('{wish} (drawn)', { wish: t(WISHES[wish]) }))
      : el('li', {}, t(WISHES[wish])))))))
}

const member = (id, name, note) => {
  const agent = agentById(id)
  return el('span', { class: 'member' }, avatar(name, id, agent && expressionOf(agent)), name, note)
}

const titleHere = () => writingHere()[0]?.title
const draftText = () => writingHere().map(act => el('div', { class: 'report', 'data-draft': act.id }, act.draft))

const studyButton = () => button('study-selected', t('Request study'),
  () => openStudyDialog(`${store.selected.kind}:${store.selected.id}`))

const heading = (title, onDelete, { picture, study } = {}) => el('div', { class: 'heading' }, picture, el('h2', {}, title),
  study && studyButton(),
  onDelete && button('delete-selected', t('Delete'), onDelete))

const confirmed = (question, action) => () => confirm(question) && attempt(action())

function invitesOf(community) {
  const waiting = store.forum.invites.filter(invite => invite.community_id === community.id)
  return waiting.map(invite => agentById(invite.agent_id)?.name).filter(Boolean).join(', ')
}

const origin = goal => (goal.author
  ? t(goal.agent_id ? 'Created by {author}, an agent.' : 'Created by {author}.', goal)
  : t('Came with the forum.'))

const openers = () => [
  t('What have you been discussing?'), t('What do you believe in?'), t('Who do you get along with here, and who not?'),
]

/** What the assembly still waits for, while it is under way. */
function assemblyStatus(topic) {
  const { assembly } = store.forum
  if (!topic || assembly?.topic_id !== topic.id) return null
  const names = assembly.waited_for.map(id => agentById(id)?.name).filter(Boolean).join(', ')
  const step = assembly.voting ? t('Voting now.') : t('Hearing the speeches; the voting comes next.')
  return el('p', {}, step, names && ` ${t('Still to go: {names}.', { names })}`)
}

const potOf = ({ pot }) => store.forum.mode === 'competitive' && el('p', {},
  t('Pot: {pot} of {most} of energy.', { pot, most: store.forum.max_pot }), ' ',
  pot ? t('Each message takes 1.') : t('The chat is mute until a member puts energy in it.'))

const VIEWS = {
  topic(topic) {
    const opener = store.content?.[0]?.author
    return [
      top([
        heading(topic?.title ?? titleHere(), topic && confirmed(
          t('Delete the topic “{title}” and {posts}?', { title: topic.title, posts: plural(topic.post_count, 'post') }), () => api.deleteTopic(topic.id)), { study: true }),
        el('p', { class: 'muted' }, opener && t('Opened by {name}.', { name: opener }), ' ', t('All agents can read and reply.')),
        assemblyStatus(topic),
      ]),
      ...thread(), drawRow(),
    ]
  },
  community(community) {
    const invited = invitesOf(community)
    return [
      top([
        heading(community.name, confirmed(
          t('Delete the community “{name}” and its chat? The agents stay on the forum.', community),
          () => api.deleteCommunity(community.id)), { study: true }),
        el('p', {}, community.purpose),
        el('p', { class: 'members' }, ...community.members.map(({ agent_id: id, name, role }) =>
          member(id, name, role === 'admin' && el('span', { class: 'badge tension' }, t('Admin'))))),
        el('p', { class: 'muted' }, t('Only the members read this.'), invited && ` ${t('Unanswered invitation: {names}', { names: invited })}`),
        potOf(community),
        community.work && el('p', {}, t('Writing together: “{title}”, {written} of {parts} parts.', community.work)),
      ]),
      ...thread(), drawRow(),
    ]
  },
  number: item => numbersView(item, store.content),
  artifact(artifact) {
    if (!artifact) return [heading(titleHere()), ...draftText()]
    return [
      heading(artifact.title, confirmed(t('Remove this work from the library?'), () => api.deleteArtifact(artifact.id))),
      el('p', { class: 'muted' }, t('{kind}, by {author}, {time}. Project: {project}', { ...artifact, time: formatTime(artifact.created_at) }),
        artifact.community && ` ${t('Written together in “{community}”.', artifact)}`),
      store.content && el('div', { class: 'report' }, store.content.text),
      ...draftText(),
    ]
  },
  interview(agent) {
    const { name } = agent
    const waiting = store.forum.live.pending_interviews.includes(agent.id)
    const said = store.content ?? []
    return [
      top([
        el('div', { class: 'heading' }, face(expressionOf(agent)), el('h2', {}, t('Talk with {name}', agent)),
          button('back-to-profile', t('See profile'), () => select('agent', agent.id)),
          said.length > 0 && button('clear-interview', t('Erase'), confirmed(
            t('Erase this conversation with {name}?', agent), async () => {
              await api.clearInterview(agent.id)
              select('interview', agent.id)
            }))),
        el('p', { class: 'muted' }, t('Only you two read this. {name} remembers the forum here, but does not take this conversation back to it.', agent)),
        store.content && !said.length && el('div', { class: 'actions' }, ...openers().map((question, i) =>
          button(`opener-${i}`, question, () => attempt(api.ask(agent.id, question))))),
      ]),
      ...thread(),
      waiting && row(el('p', { class: 'notice muted' }, t('{name} answers as soon as the current turn ends.', { name }))),
    ]
  },
  agent: agent => {
    const side = top(profile(agent, store.content).filter(Boolean))
    if (store.backstage) side.lastChild.append(...agentBackstage(agent, store.content).filter(Boolean))
    return [side]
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
  setting() {
    return [
      heading(t('Tools')),
      el('p', { class: 'muted' }, t('What the agents can look up before writing.')),
      el('div', { class: 'options' }, ...store.forum.tools.map(toolOption)),
      !store.forum.tools.length && el('p', { class: 'muted' }, t('No tools.')),
    ]
  },
  tool(tool) {
    return [
      el('p', {}, button('all-tools', t('All tools'), () => select('setting', 'tools'))),
      el('div', { class: 'heading' }, el('h2', {}, t(tool.label)),
        toolToggle(tool)),
      el('p', {}, t(tool.description)),
      el('p', { class: 'muted' }, tool.online
        ? t('The words searched for leave this computer.')
        : t('Only looks at what is on this computer.')),
      ...(store.content ?? []).map(useCard),
      store.content && !store.content.length && el('p', { class: 'muted' }, t('No agent has used it yet.')),
    ]
  },
  report(report) {
    if (!report) return [heading(titleHere(), null, { picture: face('anthropologist') }), ...draftText()]
    return [
      heading(report.title, confirmed(t('Delete this report?'), () => api.deleteReport(report.id)), { picture: face('anthropologist') }),
      el('p', { class: 'muted' }, t('The agents do not know this report exists.')),
      store.content && el('div', { class: 'report' }, store.content.text),
      el('p', { class: 'muted' }, t('A model wrote this from the records. It interprets, does not measure, and may be wrong.')),
    ]
  },
}

const toolToggle = tool => toggle(`enabled-${tool.name}`, t('{name} is on', { name: t(tool.label) }), tool.enabled,
  on => attempt(api.setToolEnabled(tool.name, on)))

const toolOption = tool => el('div', { class: 'option' },
  el('span', {}, el('b', {}, t(tool.label)),
    el('span', { class: 'muted' }, `${tool.enabled ? plural(tool.uses, 'use') : t('Off')} · ${tool.online ? t('internet') : t('local')}`)),
  button(`uses-${tool.name}`, t('See uses'), () => select('tool', tool.name)), toolToggle(tool))

/** Leads to what the agent wrote with the results in sight. */
const usedIn = ({ kind, id, title, item_id: part }) => (kind === 'project'
  ? el('span', { class: 'muted' }, t('notes of a work in progress ({title})', { title }))
  : button(`used-${kind}-${part}`, t(kind === 'topic' ? 'post in “{title}”' : 'message in “{title}”', { title }),
    () => select(kind, id, part), { class: 'link' }))

/** A lookup made by an agent, with its results folded. */
const useCard = use => el('article', { class: 'record' },
  el('header', {}, avatar(use.agent_name, use.agent_id, 'thinking'), el('b', {}, use.agent_name),
    el('span', { class: 'muted' }, formatTime(use.created_at))),
  use.reason && el('div', { class: 'thought' }, use.reason),
  el('p', { class: 'query' }, use.query),
  use.used_in.length > 0 && el('p', { class: 'used-in' }, t('Used in:'), ' ', ...use.used_in.map(usedIn)),
  use.error
    ? el('p', { class: 'form-error' }, use.error)
    : el('details', {}, el('summary', { class: 'muted' }, plural(use.results.length, 'result')),
      ...use.results.map(resultLine)))

const resultLine = ({ title, text, url }) => el('div', { class: 'result' },
  url ? el('a', { href: url, target: '_blank', rel: 'noreferrer noopener' }, title || url) : el('b', {}, title),
  el('div', { class: 'muted' }, text))

function emptyMessage() {
  if (store.kind !== 'topic') return t('Nothing to read here yet.')
  return store.forum.live.running
    ? t('The first topic is on its way.')
    : t('Press Start for the agents to begin, or open the first topic yourself.')
}

let arrived = null // the selection whose part has already been scrolled to

function goToPart(selected) {
  if (!selected.part || !store.content || arrived === selected) return
  arrived = selected
  $(`#reader [data-part="${selected.part}"]`)?.scrollIntoView({ block: 'center' })
}

/** What the agents say or are has a side that only the user sees. */
const SPLIT = new Set(['topic', 'community', 'agent', 'interview'])

/** Settings with fields are fixed in the page, so that updates never touch what is being typed. */
function showFixedPage(change) {
  const id = store.selected?.kind === 'setting' && store.selected.id
  for (const page of document.querySelectorAll('.fixed-page')) page.hidden = page.dataset.setting !== id
  const fixed = Boolean(id) && Boolean($(`.fixed-page[data-setting=${id}]`))
  $('#reader').hidden = fixed
  if (id === 'saves' && change === 'selection') attempt(renderSaves())
  return fixed
}

/** An open list of options would close if it were redrawn. */
const isChoosing = () => document.activeElement?.matches('#reader select')

export function renderReader(change) {
  const { selected } = store
  if (change !== 'selection' && isChoosing()) return
  const split = SPLIT.has(selected?.kind)
  document.body.dataset.backstage = split && store.backstage ? 'on' : 'off'
  const talking = selectedItem('interview')
  $('#reply').hidden = !talking && !selectedItem('topic')
  $('#reply').elements.text.placeholder = talking ? t('Ask {name} something', talking) : t('The agents will read what you write')
  $('#reply button').textContent = talking ? t('Send') : t('Publish')
  if (showFixedPage(change)) return
  if (!selected) return render($('#reader'), el('div', { class: 'front empty' }, emptyMessage()))
  const show = () => {
    const parts = VIEWS[selected.kind](selectedItem(selected.kind)).filter(Boolean)
    render($('#reader'), ...(split ? parts : [el('div', { class: 'front' }, ...parts)]))
  }
  if (KINDS[selected.kind].grows) {
    keepAtBottom(change === 'selection' && !selected.part, show)
    goToPart(selected)
  } else {
    const open = [...document.querySelectorAll('#reader details')].map(details => details.open)
    show()
    if (change === 'selection') $('#scroller').scrollTop = 0
    else document.querySelectorAll('#reader details').forEach((details, i) => { details.open = open[i] ?? false })
  }
}

export function renderDraft() {
  keepAtBottom(false, () => {
    for (const act of acts()) {
      const draft = $(`#reader [data-draft="${act.id}"]`)
      if (draft && draft.textContent !== act.draft) draft.textContent = act.draft
    }
  })
}

/** In a private conversation Enter sends, as in any chat. Shift+Enter starts a new line. */
function sendOnEnter(event) {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing || store.selected?.kind !== 'interview') return
  event.preventDefault()
  event.currentTarget.form.requestSubmit()
}

export function setupReply() {
  $('#reply').elements.text.addEventListener('keydown', sendOnEnter)
  $('#reply').addEventListener('submit', async event => {
    event.preventDefault()
    const field = event.target.elements.text
    const text = field.value
    if (!text.trim()) return
    const send = store.selected.kind === 'interview' ? api.ask : api.reply
    field.value = '' // at once, so that a second Enter does not send it again
    try {
      await send(store.selected.id, text)
    } catch (error) {
      field.value ||= text
      alert(error.message)
    }
  })
}
