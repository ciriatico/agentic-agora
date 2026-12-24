/** The general settings. Nothing counts until the user saves, and the forum goes on meanwhile. */
import { api } from './api.js'
import { $ } from './dom.js'
import { t } from './i18n.js'
import { fillModels } from './models.js'
import { store } from './store.js'

/** Each field, by the name of the preference it changes. */
const FIELDS = {
  verbosity: '#verbosity', mode: '#mode', parallel: '#parallel', pause_seconds: '#pause', user_name: '#user-name', language: '#language', model: '#model',
}
const draft = {} // what was changed and not yet saved
let saved = false // whether the latest thing that happened here was saving

export const hasUnsaved = () => Object.keys(draft).length > 0

const valueOf = field => (field.type === 'number' && field.value !== '' ? Number(field.value) : field.value.trim())

export function renderGeneral() {
  const { forum } = store
  if (forum.started) delete draft.mode // it was locked in the meantime
  for (const [name, selector] of Object.entries(FIELDS)) {
    if (draft[name] === forum[name]) delete draft[name]
    const field = $(selector)
    if (name in draft) continue
    if (name === 'model' && document.activeElement !== field) fillModels(field, forum.model)
    else if (valueOf(field) !== forum[name]) field.value = forum[name]
  }
  // Once locked it is no longer a field, only what the mode is.
  $('#mode').hidden = forum.started
  $('#mode-locked').hidden = $('#mode-fixed').hidden = !forum.started
  $('#mode-locked b').textContent = $('#mode').selectedOptions[0].textContent
  renderState()
}

function renderState() {
  const unsaved = hasUnsaved()
  $('#save-general').disabled = $('#discard-general').disabled = !unsaved
  $('#general-state').textContent = unsaved ? t('Unsaved changes') : saved ? t('Saved') : ''
}

export function setupGeneral() {
  const form = $('#general-form')
  const error = $('.form-error', form)
  form.addEventListener('input', event => {
    const name = Object.keys(FIELDS).find(key => $(FIELDS[key]) === event.target)
    draft[name] = valueOf(event.target)
    if (draft[name] === store.forum[name]) delete draft[name]
    saved = false
    error.textContent = ''
    renderState()
  })
  form.addEventListener('submit', async event => {
    event.preventDefault()
    if (!hasUnsaved()) return
    try {
      await api.setPreferences({ ...draft })
      saved = true
      error.textContent = ''
    } catch (failure) {
      error.textContent = failure.message
    }
    renderGeneral() // each change stops being a draft when the forum announces it
  })
  $('#discard-general').addEventListener('click', () => {
    for (const name of Object.keys(draft)) delete draft[name]
    error.textContent = ''
    renderGeneral()
  })
}
