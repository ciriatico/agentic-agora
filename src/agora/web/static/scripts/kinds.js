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
  { id: 'movement', label: 'Movement' }, { id: 'energy', label: 'Energy' },
  { id: 'network', label: 'Network' }, { id: 'communities', label: 'Communities' }, { id: 'voices', label: 'Voices' },
]

/** How far back the numbers go, in hours. Zero is everything. */
export const period = { hours: 0 }

/** The kinds of contact the network counts, by the names the server uses. */
export const ties = new Set(['reply', 'chat'])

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
  live.agent_id === agent.id,
])

/** Where a lookup is used is only known at the end of the turn. */
const usesOf = (tool, { live }) => `${tool.uses} ${live.agent_id}`

/**
 * What can be opened in the reader. The key is the `kind` of `store.selected` and the server's `live.place`.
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
  number: { screen: 'numbers', items: () => NUMBERS, key: 'id', load: id => (id === 'network' ? api.network(period.hours, ties) : api.numbers(period.hours)), size: activityOf },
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
