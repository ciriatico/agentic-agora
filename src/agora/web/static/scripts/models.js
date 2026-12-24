/** The models installed in Ollama, for the user to choose from. */
import { api } from './api.js'
import { el } from './dom.js'
import { t } from './i18n.js'
import { store } from './store.js'

let installed = null // null: not known yet, or Ollama did not answer

/** Without the address of who published it. */
export const shortName = model => model.split('/').pop()

/** Asked again every time a choice is about to be made, since models come and go. */
export async function loadModels() {
  try {
    installed = await api.models()
  } catch { installed = null }
}

const sizeOf = ({ size }) => (size ? ` · ${(size / 1e9).toFixed(1)} GB` : '')

/** Fills in the select. What was chosen always shows, even if it was removed from Ollama. */
export function fillModels(select, chosen, { inherits = false } = {}) {
  const models = installed ?? []
  const missing = chosen && !models.some(model => model.name === chosen)
  select.replaceChildren(...[
    inherits && el('option', { value: '' }, t('Follow the default ({name})', { name: shortName(store.forum.model) })),
    missing && el('option', { value: chosen }, installed
      ? t('{name} (not installed)', { name: shortName(chosen) }) : shortName(chosen)),
    ...models.map(model => el('option', { value: model.name }, shortName(model.name) + sizeOf(model))),
  ].filter(Boolean))
  select.value = chosen
}
