import assert from 'node:assert/strict'
import { describe, it } from 'vitest'

import en from './locales/en.json'
import es from './locales/es.json'
import pt from './locales/pt.json'

function leafKeys(value, prefix = '') {
  return Object.entries(value).flatMap(([key, child]) => {
    const path = prefix ? `${prefix}.${key}` : key
    return child && typeof child === 'object' ? leafKeys(child, path) : [path]
  })
}

function valueAt(value, path) {
  return path.split('.').reduce((current, key) => current?.[key], value)
}

describe('locale catalogs', () => {
  it('keeps nearly all English and Spanish message keys in sync', () => {
    const enKeys = new Set(leafKeys(en))
    const esKeys = new Set(leafKeys(es))
    const ptKeys = new Set(leafKeys(pt))
    const shared = [...enKeys].filter((key) => esKeys.has(key))
    const parity = shared.length / Math.max(enKeys.size, esKeys.size)

    assert.ok(parity > 0.99, `locale key parity was ${(parity * 100).toFixed(2)}%`)
    for (const key of enKeys) {
      assert.ok(ptKeys.has(key), key)
    }
    for (const required of ['common.loading', 'common.error', 'prompts.loadingTitle', 'perfil.language.pt']) {
      assert.ok(enKeys.has(required), required)
      assert.ok(esKeys.has(required), required)
      assert.ok(ptKeys.has(required), required)
    }
    assert.equal(en.prompts.providerLabels.copilot, 'Copilot')
    assert.equal(es.prompts.providerLabels.copilot, 'Copilot')
    assert.equal(pt.prompts.providerLabels.copilot, 'Copilot')
    assert.equal(pt.perfil.language.pt, 'Português')
    assert.equal(pt.common.loading, 'Carregando…')
  })

  it('contains strings and leaves fewer than one percent intentionally blank', () => {
    for (const messages of [en, es, pt]) {
      const keys = leafKeys(messages)
      let empty = 0
      for (const key of keys) {
        const translated = valueAt(messages, key)
        assert.equal(typeof translated, 'string', key)
        if (translated.trim().length === 0) empty += 1
      }
      assert.ok(empty / keys.length < 0.01, `${empty} of ${keys.length} messages were blank`)
    }
  })
})
