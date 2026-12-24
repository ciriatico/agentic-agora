/** Saving the state of the forum, going back to it and starting over. */
import { api, attempt } from './api.js'
import { $, button, el, formatTime, plural, render } from './dom.js'
import { t } from './i18n.js'
import { select, show, store } from './store.js'

function saveRow(point) {
  const restore = async () => {
    if (!confirm(t('Take the forum back to “{name}”? What is there now is kept as another save point first.', point))) return
    await api.restore(point.id)
    show('topic')
  }
  const remove = async () => {
    if (!confirm(t('Delete the save point “{name}”? It cannot be recovered.', point))) return
    await api.deleteSave(point.id)
    await renderSaves()
  }
  return el('div', { class: 'save' },
    el('div', {}, el('b', {}, point.name),
      el('div', { class: 'muted' }, `${formatTime(point.created_at)} · ${plural(point.posts, 'post')} · ${plural(point.agents, 'agent')}`)),
    button(`restore-${point.id}`, t('Go back to this'), () => attempt(restore())),
    button(`delete-save-${point.id}`, t('Delete'), () => attempt(remove())))
}

export async function renderSaves() {
  if (document.activeElement !== $('#reset-mode')) $('#reset-mode').value = store.forum.mode
  const points = await api.saves()
  render($('#saves'), ...points.map(saveRow), !points.length && el('p', { class: 'muted' }, t('None yet.')))
}

export function setupSaves() {
  const form = $('#save-form')
  const error = $('.form-error', form)
  form.addEventListener('submit', async event => {
    event.preventDefault()
    try {
      await api.save(form.elements.name.value)
      form.reset()
      error.textContent = ''
      await renderSaves()
    } catch (failure) {
      error.textContent = failure.message
    }
  })
  $('#reset').addEventListener('click', async () => {
    if (!confirm(t('Reset the forum? Whatever is not in a save point is lost.'))) return
    try { await api.startOver($('#reset-mode').value) } catch (failure) { return alert(failure.message) }
    select('setting', 'general') // where the new forum is set up, mode included
  })
}
