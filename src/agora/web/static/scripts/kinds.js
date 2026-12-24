import { api } from './api.js'

/** The screens, in the order of the menu, and the lists on the left of each. */
export const SCREENS = {
  square: { label: 'Square', lists: ['topic'] },
  communities: { label: 'Communities', lists: ['community'] },
  library: { label: 'Library', lists: ['artifact'] },
  agents: { label: 'Agents', lists: ['agent', 'goal'] },
  anthropologist: { label: 'Anthropologist', lists: ['report'] },
  numbers: { label: 'Numbers', lists: ['number'] },
  settings: { label: 'Settings', lists: ['setting'] },
}

const NUMBERS = [
  { id: 'movement', label: 'Movement' }, { id: 'energy', label: 'Energy', competitive: true },
  { id: 'network', label: 'Network' }, { id: 'communities', label: 'Communities' }, { id: 'voices', label: 'Voices' },
]

/** How far back the numbers go, in hours. Zero is everything. */
export const period = { hours: 0 }

/** A free forum has no energy, assemblies or pots, and so nothing on the page speaks of them. */
const inMode = (items, { mode }) => items.filter(item => !item.competitive || mode === 'competitive')

/** The kinds of contact the network can count, by the names the server uses. */
const TIES = [
  { id: 'reply', label: 'Replies' }, { id: 'chat', label: 'Chat' }, { id: 'mention', label: 'Mentions' },
  { id: 'energy', label: 'Energy given', competitive: true }, { id: 'vote', label: 'Votes', competitive: true },
]
const DEFAULT_TIES = ['reply', 'chat']
let chosen = DEFAULT_TIES
export const tiesOf = forum => inMode(TIES, forum)

/** At least one, always. Going back to a free forum leaves out those of the competitive one. */
export function chosenTies(forum) {
  const ids = tiesOf(forum).map(tie => tie.id).filter(id => chosen.includes(id))
  return ids.length ? ids : DEFAULT_TIES
}

export function toggleTie(id, forum) {
  const ids = chosenTies(forum)
  chosen = ids.includes(id) ? ids.filter(other => other !== id) : [...ids, id]
  if (!chosen.length) chosen = ids
}

/** They change with every turn and with whatever the user does. */
const activityOf = (_, { topics, communities, agents }) => JSON.stringify([
  topics.map(topic => [topic.id, topic.post_count]), communities,
  agents.map(agent => [agent.id, agent.name, agent.energy, agent.last_turn_at]),
])

const SETTINGS = [{ id: 'general' }, { id: 'communities' }, { id: 'tools' }, { id: 'saves' }]
const immediate = async () => true // everything is already in the list

/** Whatever may add to an agent's history: its own data, its goal, its roles and the end of its turn. */
const lifeOf = (agent, { goals, communities, live }) => JSON.stringify([
  agent,
  goals.filter(goal => goal.followers.some(follower => follower.agent_id === agent.id)).map(goal => goal.id),
  communities.flatMap(community => community.members.filter(member => member.agent_id === agent.id)),
  live.acts.some(act => act.agent_id === agent.id),
])

/** Where a lookup is used is only known at the end of the turn. */
const usesOf = (tool, { live }) => `${tool.uses} ${live.acts.map(act => act.id)}`

/**
 * What can be opened in the reader. The key is the `kind` of `store.selected` and the server's `place` of an act.
 * `size` changes when the content does; `grows` says it only grows, so a smaller answer is a late one.
 */
export const KINDS = {
  topic: { screen: 'square', items: forum => forum.topics, key: 'id', load: api.posts, size: topic => topic.post_count, grows: true },
  community: { screen: 'communities', items: forum => forum.communities, key: 'id', load: api.messages, size: community => community.message_count, grows: true },
  artifact: { screen: 'library', items: forum => forum.artifacts, key: 'id', load: api.artifact, size: artifact => artifact.chapters },
  agent: { screen: 'agents', items: forum => forum.agents, key: 'id', load: api.history, size: lifeOf },
  interview: { screen: 'agents', items: forum => forum.agents, key: 'id', load: api.interview, size: agent => agent.interview_count, grows: true },
  goal: { screen: 'agents', items: forum => forum.goals, key: 'id', load: immediate, size: () => 1 },
  report: { screen: 'anthropologist', items: forum => forum.reports, key: 'id', load: api.report, size: () => 1 },
  number: { screen: 'numbers', items: forum => inMode(NUMBERS, forum), key: 'id', load: (id, forum) => (id === 'network' ? api.network(period.hours, chosenTies(forum)) : api.numbers(period.hours)), size: activityOf },
  setting: { screen: 'settings', items: () => SETTINGS, key: 'id', load: immediate, size: () => 1 },
  tool: { screen: 'settings', items: forum => forum.tools, key: 'name', load: api.toolUses, size: usesOf },
}

/** The actions a goal can favor, by the name the server uses. */
export const ACTIVITIES = {
  reply: 'reply to others',
  discuss: 'open discussions',
  tell_story: 'tell experiences',
  write: 'write works',
  write_together: 'write with a community',
  research: 'research',
  chat: 'talk in the communities',
}

/** Everything an agent can wish for when it has the floor. */
export const WISHES = {
  ...ACTIVITIES,
  stay_quiet: 'stay quiet',
  found_community: 'found a community',
  invite: 'invite somebody',
  rule: 'use its power in a community',
  fund_community: 'put energy in a pot',
  hand_out_pot: 'hand out the pot',
  leave_community: 'leave a community',
  create_person: 'invent a person',
  change_goal: 'change goals',
}
