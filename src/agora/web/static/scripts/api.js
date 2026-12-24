import { t } from './i18n.js'

async function request(method, path, body) {
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body && JSON.stringify(body),
    })
  } catch {
    throw new Error(t("The forum's server did not answer. Check that the container is running."))
  }
  const text = await response.text()
  if (!response.ok) {
    let detail
    try { detail = JSON.parse(text).detail } catch { /* not a JSON answer */ }
    throw new Error(detail || t('The server answered with error {status}.', { status: response.status }))
  }
  return text ? JSON.parse(text) : null
}

export const api = {
  faq: () => request('GET', '/faq'),
  network: (hours, kinds) => request('GET', `/network?${[...kinds].map(kind => `kinds=${kind}`).join('&')}${hours ? `&hours=${hours}` : ''}`),
  numbers: hours => request('GET', `/numbers?offset=${-60 * new Date().getTimezoneOffset()}${hours ? `&hours=${hours}` : ''}`),
  setRunning: running => request('PUT', '/engine', { running }),
  setPreferences: changes => request('PATCH', '/preferences', changes),
  startOver: mode => request('POST', '/reset', { mode }),
  saves: () => request('GET', '/saves'),
  save: name => request('POST', '/saves', { name }),
  restore: id => request('POST', `/saves/${id}/restore`),
  deleteSave: id => request('DELETE', `/saves/${id}`),
  addAgent: agent => request('POST', '/agents', agent),
  updateAgent: (id, agent) => request('PUT', `/agents/${id}`, agent),
  models: () => request('GET', '/models'),
  setAgentModel: (id, model) => request('PUT', `/agents/${id}/model`, { model }),
  setAgentActive: (id, active) => request('PUT', `/agents/${id}/active`, { active }),
  assignGoal: (id, goalId) => request('PUT', `/agents/${id}/goal`, { goal_id: goalId }),
  addGoal: goal => request('POST', '/goals', goal),
  setGoalEnabled: (id, enabled) => request('PUT', `/goals/${id}/enabled`, { enabled }),
  deleteGoal: id => request('DELETE', `/goals/${id}`),
  askToSpeak: id => request('POST', `/agents/${id}/turns`),
  deleteAgent: id => request('DELETE', `/agents/${id}`),
  history: agentId => request('GET', `/agents/${agentId}/history`),
  interview: agentId => request('GET', `/agents/${agentId}/interview`),
  ask: (agentId, text) => request('POST', `/agents/${agentId}/interview`, { text }),
  clearInterview: agentId => request('DELETE', `/agents/${agentId}/interview`),
  createCommunity: community => request('POST', '/communities', community),
  searchTopics: query => request('GET', `/topics?search=${encodeURIComponent(query)}`),
  messages: communityId => request('GET', `/communities/${communityId}/messages`),
  deleteCommunity: id => request('DELETE', `/communities/${id}`),
  artifact: id => request('GET', `/artifacts/${id}`),
  deleteArtifact: id => request('DELETE', `/artifacts/${id}`),
  toolUses: name => request('GET', `/tools/${name}/uses`),
  setToolEnabled: (name, enabled) => request('PUT', `/tools/${name}/enabled`, { enabled }),
  requestStudy: study => request('POST', '/studies', study),
  cancelStudies: () => request('DELETE', '/studies'),
  report: id => request('GET', `/reports/${id}`),
  deleteReport: id => request('DELETE', `/reports/${id}`),
  openTopic: topic => request('POST', '/topics', topic),
  deleteTopic: id => request('DELETE', `/topics/${id}`),
  posts: topicId => request('GET', `/topics/${topicId}/posts`),
  reply: (topicId, text) => request('POST', `/topics/${topicId}/posts`, { text }),
}

/** Runs a button's action and shows the error, if any. */
export const attempt = promise => promise.catch(error => alert(error.message))
