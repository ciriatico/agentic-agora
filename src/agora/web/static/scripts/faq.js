/** Questions and answers about how the forum works, with the numbers of the rules in force. */
import { api, attempt } from './api.js'
import { $, el } from './dom.js'
import { t } from './i18n.js'

/** `**bold**` and `` `code` ``, the only marks the answers use. */
const formatted = text => text.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map(part => {
  if (part.startsWith('**')) return el('b', {}, part.slice(2, -2))
  if (part.startsWith('`')) return el('code', {}, part.slice(1, -1))
  return part
})

const block = part => (Array.isArray(part)
  ? el('ul', {}, ...part.map(item => el('li', {}, ...formatted(item))))
  : el('p', {}, ...formatted(part)))

const entry = ({ question, answer }) => el('details', {}, el('summary', {}, question), ...answer.map(block))

const plain = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

/** Shows what has every word, open if there are few. */
function filter() {
  const words = plain($('#faq-search').value).split(/\s+/).filter(Boolean)
  const entries = [...document.querySelectorAll('#faq details')]
  for (const item of entries) item.hidden = !words.every(word => plain(item.textContent).includes(word))
  const found = entries.filter(item => !item.hidden)
  for (const item of entries) item.open = words.length > 0 && found.length <= 3 && !item.hidden
  for (const group of document.querySelectorAll('#faq section')) group.hidden = !group.querySelector('details:not([hidden])')
  $('#faq-none').hidden = found.length > 0
}

async function openFaq() {
  const groups = await api.faq()
  $('#faq').replaceChildren(...groups.map(({ title, questions }) =>
    el('section', {}, el('h4', {}, title), ...questions.map(entry))))
  $('#faq-search').value = ''
  $('#faq-search').placeholder = t('Search the questions')
  filter()
  $('#faq-dialog').showModal()
  $('#faq').scrollTop = 0
}

export function setupFaq() {
  $('#open-faq').addEventListener('click', () => attempt(openFaq()))
  $('#faq-search').addEventListener('input', filter)
  // A click outside closes it: there is nothing to lose.
  $('#faq-dialog').addEventListener('click', event => event.target === event.currentTarget && event.currentTarget.close())
}
