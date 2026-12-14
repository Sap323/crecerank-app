import { describe, expect, it } from 'vitest'
import { applyCorpusPrompt } from './corpusPrompt.js'

describe('applyCorpusPrompt', () => {
  it('llena el primer hueco y deja el prompt de la marca', () => {
    const { lines, placed } = applyCorpusPrompt(
      [
        { text: 'Quiero contratar a Mi Marca', included: true, promptSet: 'primary' },
        { text: '', included: true, promptSet: 'primary' },
      ],
      '¿Cuáles son los mejores implantes dentales en Madrid?',
      2,
    )
    expect(placed).toBe(true)
    expect(lines[0].text).toMatch(/Mi Marca/)
    expect(lines[1].text).toMatch(/Madrid/)
    expect(lines[1].included).toBe(true)
  })

  it('no pisa textos si no hay hueco', () => {
    const { lines, placed } = applyCorpusPrompt(
      [
        { text: 'Uno', included: true, promptSet: 'primary' },
        { text: 'Dos', included: true, promptSet: 'primary' },
      ],
      'Top 10 hoteles en Madrid',
      2,
    )
    expect(placed).toBe(false)
    expect(lines.map((line) => line.text)).toEqual(['Uno', 'Dos'])
  })
})
