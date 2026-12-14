import { describe, expect, it } from 'vitest'

import { buildSourcesCsv, sourcesExportFilename } from './sourcesExportCsv.js'

const t = (key) =>
  ({
    'fuentes.colDomain': 'Dominio',
    'fuentes.colUrl': 'URL',
    'fuentes.colSource': 'Fuente',
    'fuentes.colType': 'Tipo',
    'fuentes.colRelevance': 'Relevancia',
    'fuentes.colCitations': 'Citaciones',
    'fuentes.colYourBrand': 'Tu marca',
    'fuentes.colDate': 'Fecha',
    'fuentes.category.editorial': 'Medios y listados',
    'fuentes.mentionsUnverified': 'Sin verificar',
    'common.yes': 'Sí',
    'common.no': 'No',
  })[key] || key

describe('sources export CSV', () => {
  it('builds one row per URL with its domain', () => {
    const csv = buildSourcesCsv(
      [
        {
          url: 'https://www.Example.com/guia',
          label: 'Guía',
          url_category: 'editorial',
          relevance_score: 80.4,
          relevance_meta: { citations_url_scan: 3 },
          mentions_brand: true,
          published_at: '2026-03-01',
        },
        {
          url: 'https://example.com/otra',
          label: '=cmd',
          url_category: 'other',
          mentions_brand: null,
        },
      ],
      { t },
    )
    const lines = csv.replace(/^\uFEFF/, '').split('\r\n')
    expect(lines[0]).toBe('"Dominio";"URL";"Fuente";"Tipo";"Relevancia";"Citaciones";"Tu marca";"Fecha"')
    expect(lines[1]).toBe(
      '"example.com";"https://www.Example.com/guia";"Guía";"Medios y listados";"80%";"3";"Sí";"2026-03-01"',
    )
    expect(lines[2]).toContain('"example.com"')
    expect(lines[2]).toContain('"\'=cmd"')
    expect(lines[2]).toContain('"Sin verificar"')
  })

  it('names the file with the scan id and the day', () => {
    expect(sourcesExportFilename('abc12345-rest', new Date('2026-11-17T12:00:00Z'))).toBe(
      'fuentes-abc12345-2026-11-17.csv',
    )
  })
})