import { describe, expect, it } from 'vitest'
import { brandOptionLabel, filterBrands, pickPreferredBrand } from './AdminCaminoGeo.jsx'

const rows = [
  { brand_id: 'vacia', name: 'CRMDemo', host: 'crm-demo.com', url: 'https://crm-demo.com', prompt_count: 1, visibility_pct: 0, owner_email: 'tester+1@example.com' },
  { brand_id: 'real', name: 'CRMDemo', host: 'crm-demo.com', url: 'https://crm-demo.com', prompt_count: 20, visibility_pct: 11.3, owner_email: 'tester@example.com' },
  { brand_id: 'up', name: 'Upcars Renting', host: 'upcarsrenting.es', url: 'https://upcarsrenting.es', prompt_count: 20, visibility_pct: 5.7, owner_email: 'dpuyod@upcars.es' },
]

describe('selector de Piloto automático', () => {
  it('elige la CRMDemo que ya tiene los prompts', () => {
    expect(pickPreferredBrand(rows).brand_id).toBe('real')
  })

  it('distingue dos marcas con el mismo sitio', () => {
    expect(brandOptionLabel(rows[0], rows)).toContain('1 prompt')
    expect(brandOptionLabel(rows[0], rows)).toContain('tester+1@example.com')
    expect(brandOptionLabel(rows[1], rows)).toContain('20 prompts')
    expect(brandOptionLabel(rows[1], rows)).toContain('11.3%')
  })

  it('filtra marcas por nombre, host o email', () => {
    expect(filterBrands(rows, 'upcars').map((r) => r.brand_id)).toEqual(['up'])
    expect(filterBrands(rows, 'dpuyod').map((r) => r.brand_id)).toEqual(['up'])
    expect(filterBrands(rows, 'CRMDEMO').map((r) => r.brand_id)).toEqual(['vacia', 'real'])
    expect(filterBrands(rows, '')).toHaveLength(3)
  })
})
