// @vitest-environment jsdom
import React from 'react'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, applyDefaultApiMocks } from '../test/mockApi.js'

vi.mock('../api.js', async (importOriginal) => {
  const { mockApiModule } = await import('../test/mockApi.js')
  return mockApiModule(importOriginal)
})

import AdminExp789CensusPanel from './AdminExp789CensusPanel.jsx'

const HASH = 'a'.repeat(64)

beforeEach(() => {
  vi.clearAllMocks()
  applyDefaultApiMocks()
  api.adminExp789Overview.mockResolvedValue({
    piloto_celda_id: 'montevideo-clinicas-dentales',
    places_configurado: true,
    censo: { sha256: HASH, frozen_at: '2026-09-25T12:00:00+00:00', empresas: 4, altas: 1 },
    prompts: { sha256: 'b'.repeat(64), frozen_at: '2026-09-25T12:05:00+00:00', total: 30 },
    celdas: [
      {
        celda_id: 'montevideo-clinicas-dentales',
        ciudad: 'Montevideo',
        pais: 'UY',
        sector_label: 'Clínicas dentales',
        es_piloto: true,
        terminos: ['clínica dental', 'odontólogo', 'policlínica dental'],
        vertices: 120,
        empresas: 4,
        sin_web: 1,
        cerradas: 1,
        solapamiento: { ambas: 2, solo_places: 1, solo_segunda: 1 },
        altas: 1,
        censo_sha256: HASH,
        prompts: 30,
        checklist: {
          hechas: 1,
          total: 2,
          items: [
            { id: 'censo', label: 'Censo congelado', estado: 'hecho', cuando: '2026-09-25T12:00:00+00:00', detalle: '4 empresas' },
            { id: 'prompts', label: '30 prompts congelados', estado: 'falta', cuando: null, detalle: '' },
          ],
        },
      },
    ],
    job: null,
  })
})

afterEach(cleanup)

describe('panel del censo 7/8/9', () => {
  it('muestra el hash sha256 del censo y la celda piloto', async () => {
    render(<AdminExp789CensusPanel />)
    const census = await screen.findByTestId('exp789-censo-hash')
    expect(census.textContent).toContain(HASH)
    expect(screen.getByTestId('exp789-prompts-hash').textContent).toContain('b'.repeat(64))
    expect(screen.getByTestId('exp789-pilot').textContent).toContain('Piloto')
    expect(screen.getByText(/altas posteriores fuera del hash/i)).toBeTruthy()
    expect(screen.getByText(/policlínica dental/i)).toBeTruthy()
    const checklist = screen.getByTestId('exp789-checklist')
    expect(checklist.textContent).toContain('Censo congelado')
    expect(checklist.textContent).toContain('Hecho')
    expect(checklist.textContent).toContain('30 prompts congelados')
    expect(checklist.textContent).toContain('Falta')
    expect(checklist.textContent).toContain('1/2 hechas')
    expect(screen.getByRole('button', { name: 'Pegar prompts de este rubro' })).toBeTruthy()
  })
})
