import { describe, expect, it } from 'vitest'

import { buildPromptSummaryCsv, csvCell, visiblePromptSummaryRows } from './promptSummaryCsv.js'

const t = (key) =>
  ({
    'dashboard.promptSummary.prompt': 'Prompt',
    'dashboard.promptSummary.visibility': 'Visibilidad',
    'dashboard.promptSummary.position': 'Posición promedio',
    'dashboard.promptSummary.mentions': 'Menciones',
    'common.yes': 'Sí',
    'common.no': 'No',
  })[key] || key

describe('prompt summary CSV', () => {
  it('escapes formulas, quotes and separators', () => {
    expect(csvCell('=2+2')).toBe('"\'=2+2"')
    expect(csvCell('dijo "hola"')).toBe('"dijo ""hola"""')
  })

  it('drops deleted and appending rows', () => {
    const rows = visiblePromptSummaryRows([
      { prompt_id: 'a', prompt_text: 'Keep' },
      { prompt_id: 'b', prompt_text: 'Gone', deleted: true },
      { prompt_id: 'c', prompt_text: 'Pending', _appending: true },
    ])
    expect(rows.map((row) => row.prompt_id)).toEqual(['a'])
  })

  it('builds a semicolon CSV sorted by visibility', () => {
    const csv = buildPromptSummaryCsv(
      [
        {
          prompt_text: 'Segundo',
          visibility_pct: 10,
          avg_position: 3,
          cells: {},
        },
        {
          prompt_text: 'Primero',
          visibility_pct: 80.4,
          avg_position: 1.5,
          cells: { chatgpt: { mentioned_count: 1 } },
        },
      ],
      { t, localeTag: 'es' },
    )
    const lines = csv.replace(/^\uFEFF/, '').split('\r\n')
    expect(lines[0]).toBe('"Prompt";"Visibilidad";"Posición promedio";"Menciones"')
    expect(lines[1]).toContain('"Primero"')
    expect(lines[1]).toContain('"80%"')
    expect(lines[1]).toContain('"Sí"')
    expect(lines[2]).toContain('"Segundo"')
    expect(lines[2]).toContain('"No"')
  })
})
