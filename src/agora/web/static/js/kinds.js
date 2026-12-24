import { api } from './api.js'

/**
 * What can be opened in the reader. The key is the `kind` of `store.selected` and the server's `live.place`.
 * `size` changes when the content does; `grows` says it only grows, so a smaller answer is a late one.
 */
export const KINDS = {
  topic: { list: 'topics', key: 'id', load: api.posts, size: topic => topic.post_count, grows: true },
  community: { list: 'communities', key: 'id', load: api.messages, size: community => community.message_count, grows: true },
  artifact: { list: 'artifacts', key: 'id', load: api.artifact, size: artifact => artifact.chapters },
  goal: { list: 'goals', key: 'id', load: async () => true, size: () => 1 }, // everything is already in the list
  tool: { list: 'tools', key: 'name', load: api.toolUses, size: tool => tool.uses },
  report: { list: 'reports', key: 'id', load: api.report, size: () => 1 },
}

/** The actions a goal can favor, by the name the server uses. */
export const ACTIVITIES = {
  reply: 'reply to others',
  discuss: 'open discussions',
  tell_story: 'tell experiences',
  write: 'write works',
  research: 'research',
  chat: 'talk in the communities',
}
