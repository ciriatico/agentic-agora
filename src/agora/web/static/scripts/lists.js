import { api, attempt } from './api.js'
import { openAgentDialog, openCommunityDialog, openGoalDialog, openStudyDialog, openTopicDialog } from './dialogs.js'
import { $, button, el, face, formatTime, plural, render } from './dom.js'
import { filterTopics, isFiltering } from './filter.js'
import { t } from './i18n.js'
import { KINDS, SCREENS } from './kinds.js'
import { describeAgent, describeEnergy, expressionOf } from './status.js'
import { currentScreen, isSelected, itemsOf, openScreen, select, store, unreadCount } from './store.js'

const describePot = ({ pot }) => (store.forum.mode === 'competitive' ? `${t('pot {pot}', { pot })} · ` : '')
const people = community => community.members.map(member => member.name).join(', ')

/** Each list: its name, what to say when it is empty and the second line of each item. */
const LISTS = {
  topic: {
    label: 'Topics',
    empty: 'No topics yet.',
    title: topic => topic.title,
    detail: topic => `${plural(topic.post_count, 'post')} · ${topic.last_author}`,
    badge: topic => ({ story: 'Story', artifact: 'Work', assembly: 'Assembly' })[topic.kind],
    action: () => button('new-topic', t('Open topic'), openTopicDialog),
  },
  community: {
    label: 'Communities',
    empty: 'None yet. Create one or wait: after a few posts of its own, an agent may want to found one.',
    title: community => community.name,
    detail: community => `${plural(community.message_count, 'message')} · ${describePot(community)}${people(community)}`,
    action: () => button('new-community', t('Create community'), openCommunityDialog),
  },
  artifact: {
    label: 'Works',
    empty: 'No works yet. Give an agent the goal of writing, under Edit, or wait until one wants to.',
    title: artifact => artifact.title,
    detail: artifact => [artifact.kind, artifact.community || artifact.author, artifact.chapters > 1 && t('{chapters} chapters', artifact)].filter(Boolean).join(' · '),
  },
  agent: {
    label: 'Agents',
    empty: 'No agents. Add at least two for a conversation.',
    title: agent => agent.name,
    detail: agent => describeAgent(agent) + describeEnergy(agent),
    face: expressionOf,
    action: () => button('new-agent', t('Add'), () => openAgentDialog()),
  },
  goal: {
    label: 'Goals',
    empty: 'No goals. Create one, or the agents will invent theirs.',
    title: goal => goal.name,
    detail: goal => `${goal.enabled ? plural(goal.followers.length, 'agent') : t('Off')}${goal.author && ` · ${t('created by {name}', { name: goal.author })}`}`,
    action: () => button('new-goal', t('Create goal'), openGoalDialog),
  },
  report: {
    label: 'Reports',
    empty: 'Ask for the summary of a topic, the portrait of an agent or a community, or a reading of the whole forum.',
    title: report => report.title,
    detail: report => formatTime(report.created_at),
    action: () => button('new-study', t('Request study'), () => openStudyDialog()),
  },
  number: {
    label: 'Numbers',
    title: ({ label }) => t(label),
    detail: ({ id }) => ({
      movement: t('How much they write, and who'),
      energy: t('Who has it, and who gives it to whom'),
      network: t('Who deals with whom, and in which groups'),
      communities: t('Whether they are alive'),
      voices: t('Whether they sound alike'),
    })[id],
  },
  setting: {
    label: 'Settings',
    title: ({ id }) => ({ general: t('General'), communities: t('Communities'), tools: t('Tools'), saves: t('Save and start over') })[id],
    detail: ({ id }) => ({
      general: t('Posts, energy, pace, name, language and model'),
      communities: t('When agents can found and join them'),
      tools: t('What the agents look things up in'),
      saves: t('Save points of the forum'),
    })[id],
  },
}

/** The lookups of a tool are part of the settings of the tools, and an interview is part of the agent. */
const isOpen = (kind, id) => isSelected(kind, id)
  || (kind === 'setting' && id === 'tools' && store.kind === 'tool')
  || (kind === 'agent' && isSelected('interview', id))

function itemButton(kind, item) {
  const list = LISTS[kind]
  const id = item[KINDS[kind].key]
  const open = isOpen(kind, id)
  const unread = KINDS[kind].grows && !open ? unreadCount(kind, item) : 0
  const badge = list.badge?.(item)
  return el('button', {
    type: 'button', class: 'item', 'data-key': `${kind}-${id}`, 'aria-current': String(open), onclick: () => select(kind, id),
  },
  list.face && face(list.face(item)),
  el('span', {},
    el('b', {}, list.title(item)),
    badge && el('span', { class: 'badge' }, t(badge)),
    el('span', { class: 'muted' }, `${list.detail(item)} `),
    unread > 0 && el('span', { class: 'muted unread' }, plural(unread, 'new one'))))
}

function pendingStudies() {
  const waiting = store.forum.live.pending_studies
  if (!waiting.length) return null
  return el('p', { class: 'muted' }, t('Queued: {titles}', { titles: waiting.join('; ') }), ' ',
    button('cancel-studies', t('Cancel'), () => attempt(api.cancelStudies())))
}

function entries(kind) {
  const all = itemsOf(kind)
  const items = kind === 'topic' ? filterTopics(all) : all
  const hidesAll = kind === 'topic' && all.length > 0 && isFiltering()
  return [
    kind === 'report' && pendingStudies(),
    ...items.map(item => itemButton(kind, item)),
    !items.length && el('p', { class: 'muted' }, hidesAll ? t('No topic matches.') : t(LISTS[kind].empty)),
  ]
}

const heading = kind =>
  el('div', { class: 'heading' }, el('h2', {}, t(LISTS[kind].label)), LISTS[kind].action?.())

/** The heading of the topics stays apart, above the filter, which is never redrawn while in use. */
const group = kind => el('section', { class: 'group' }, kind !== 'topic' && heading(kind),
  ...entries(kind).filter(Boolean))

const hasNews = kind => KINDS[kind].grows && store.kind !== kind && itemsOf(kind).some(item => unreadCount(kind, item) > 0)

/** The screens that are icons beside the Start button, apart from the menu. */
const ICONS = ['numbers', 'settings']

export function setupLists() {
  for (const name of ICONS) $(`#open-${name}`).addEventListener('click', () => store.forum && openScreen(name))
}

export function renderLists() {
  const screen = currentScreen()
  document.body.dataset.screen = screen
  render($('#screens'), ...Object.entries(SCREENS).filter(([name]) => !ICONS.includes(name)).map(([name, { label, lists }]) => {
    const news = lists.some(hasNews)
    return button(`screen-${name}`, t(label), () => openScreen(name), {
      'aria-current': screen === name && 'page', class: news && 'news', title: news && t('Something new'),
    })
  }))
  for (const name of ICONS) {
    const icon = $(`#open-${name}`)
    icon.title = t(SCREENS[name].label)
    icon.setAttribute('aria-label', t(SCREENS[name].label))
    icon.toggleAttribute('aria-current', screen === name)
  }
  render($('#list-head'), screen === 'square' && heading('topic'))
  render($('#list'), ...SCREENS[screen].lists.map(group))
}
