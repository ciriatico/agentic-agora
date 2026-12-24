import { PORTUGUESE } from './pt.js'

/** The interface is written in English; other languages are looked up by the English text. */
const DICTIONARIES = { en: {}, pt: PORTUGUESE }
const LANGUAGE_KEY = 'language'
const ATTRIBUTES = ['placeholder', 'aria-label', 'label']

let language = localStorage.getItem(LANGUAGE_KEY) in DICTIONARIES ? localStorage.getItem(LANGUAGE_KEY) : 'en'

/** Translates a text and fills in its {fields}. */
export function t(text, values = {}) {
  const template = DICTIONARIES[language][text] ?? text
  return template.replace(/{(\w+)}/g, (_, name) => values[name])
}

// The fixed texts of the page, with the English original of each. Collected before anything is drawn.
const fixed = []
const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
while (walker.nextNode()) {
  const node = walker.currentNode
  const text = node.data.trim()
  const [before, after] = node.data.split(text)
  if (text) fixed.push(() => { node.data = before + t(text) + after })
}
for (const name of ATTRIBUTES) {
  for (const node of document.querySelectorAll(`[${name}]`)) {
    const text = node.getAttribute(name)
    fixed.push(() => node.setAttribute(name, t(text)))
  }
}

function translatePage() {
  document.documentElement.lang = language === 'pt' ? 'pt-BR' : language
  fixed.forEach(translate => translate())
}

export function setLanguage(chosen) {
  if (chosen === language) return
  language = chosen
  localStorage.setItem(LANGUAGE_KEY, language)
  translatePage()
}

translatePage()
