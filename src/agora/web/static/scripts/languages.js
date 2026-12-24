/** The languages the communities invent: their words, the messages and how well they work. */
import { api, attempt } from './api.js'
import { openRivalryDialog } from './dialogs.js'
import { avatar, button, el, formatTime, plural } from './dom.js'
import { t } from './i18n.js'
import { store } from './store.js'

const ROUNDS_SHOWN = 30

const percent = value => `${Math.round(value * 100)}%`

export const setupButton = () => button('set-up-game', t('Set up the game'), openRivalryDialog)

const stop = () => attempt(api.setRivalry({ pace: 'off', communities: [] }))

function measurements({ generations, chance }) {
  if (!generations.length) return null
  const cell = value => el('td', {}, value)
  return el('section', { class: 'part' },
    el('h3', {}, t('Is it working?')),
    el('table', {},
      el('thead', {}, el('tr', {}, ...[t('Generation'), t('Understood'), t('Deciphered'), t('Grammar')].map(name => el('th', { scope: 'col' }, name)))),
      el('tbody', {}, ...generations.map(({ number, understood, cracked, regularity }) => el('tr', {},
        el('th', { scope: 'row' }, String(number)), cell(percent(understood)), cell(percent(cracked)),
        cell(regularity === null ? '–' : regularity.toFixed(1)))))),
    el('p', { class: 'muted' }, t('Guessing blindly gets {chance} right. “Deciphered” is by the rival.', { chance: percent(chance) })),
    el('p', { class: 'muted' }, t('Grammar: near 0, each message is a code of its own; near 1, similar scenes get similar messages.')))
}

function wordRow(entry, row) {
  const facts = [
    t('by {name}', { name: entry.author }),
    plural(entry.uses, 'message'),
    plural(entry.users, 'member'),
    entry.outside > 0 && t('{times}× outside the game', { times: entry.outside }),
  ].filter(Boolean).join(' · ')
  return row(
    el('p', { class: 'word' }, el('b', {}, entry.word), !entry.invented && el('span', { class: 'badge' }, t('already existed')),
      el('span', { class: 'muted' }, facts)),
    el('p', { class: 'word backstage' }, entry.meaning), { class: 'row entry' })
}

const outcome = (label, guess, right) => el('p', { class: 'outcome' }, el('span', {}, label), ' ',
  guess || t('no answer'), ' ', el('b', {}, right ? t('(right)') : t('(wrong)')))

function roundRow(round, row) {
  return row(
    el('article', { class: 'post' }, el('div', { class: 'bubble' }, avatar(round.sender, round.sender_id),
      el('div', {}, el('header', {}, el('b', {}, round.sender), el('span', { class: 'muted' }, t('to {name}', { name: round.receiver }), ' · ', formatTime(round.created_at))),
        el('p', { class: 'coded' }, round.message)))),
    [
      el('p', { class: 'outcome' }, el('span', {}, t('Meant:')), ' ', round.scene),
      outcome(t('{name} understood:', { name: round.receiver }), round.guess, round.understood),
      outcome(t('{name}, the rival, read:', { name: round.rival }), round.stolen_guess, round.cracked),
    ])
}

/** `row` and `top` lay out what the agents say beside what only the user sees. */
export function languageView(language, content, { row, top }) {
  const side = top([
    el('div', { class: 'heading' }, el('h2', {}, language.name),
      language.playing && button('stop-game', t('Stop'), stop)),
    el('p', {}, language.rival
      ? t('The members write to each other in words they invent, and “{rival}” intercepts every message.', language)
      : t('The members wrote to each other in words they invented.')),
    el('p', { class: 'muted' }, language.playing
      ? t(store.forum.live.running ? 'The game is on.' : 'The game goes on when the forum does.')
      : t('The game is off.')),
  ])
  if (!content) return [side]
  const { words, rounds } = content
  if (store.backstage) side.lastChild.append(...[measurements(content)].filter(Boolean))
  const alive = words.filter(word => word.forgotten_at === null)
  const forgotten = words.filter(word => word.forgotten_at !== null)
  return [
    side,
    row(el('h3', {}, t('Dictionary')), alive.length > 0 && el('p', { class: 'muted' }, t('What each word means'))),
    ...alive.map(word => wordRow(word, row)),
    !alive.length && row(el('p', { class: 'muted' }, t('No words yet.'))),
    forgotten.length > 0 && row(el('p', { class: 'muted' }, t('Forgotten, for lack of use: {words}', { words: forgotten.map(({ word }) => word).join(', ') }))),
    row(el('h3', {}, t('Latest messages'))),
    ...rounds.slice(-ROUNDS_SHOWN).reverse().map(round => roundRow(round, row)),
    !rounds.length && row(el('p', { class: 'muted' }, t('No messages yet.'))),
  ]
}
