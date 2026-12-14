// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import CaminoGeoScreen from './CaminoGeoScreen.jsx'

const snap = {
  name: 'Clínica Norte',
  host: 'clinicanorte.com',
  visibility_pct: 18.4,
  previous_visibility_pct: 16,
  delta_pp: 2.4,
  last_analysis: 'Último análisis: hace 2 días',
  scan_count: 4,
  ga4_connected: true,
  prompt_count: 3,
  prompts: [{ text: '¿Dónde hacerse un implante?' }],
  competitors: [{ name: 'Otra Clínica', visibility_pct: 30 }],
  technical: [{ code: 'robots', text: 'Bloquea a GPTBot' }],
  trust: [],
  has_audit: true,
  ideas: [{ type: 'Guía', title: 'Implantes en Montevideo', why: 'La pregunta 1' }],
}

afterEach(() => {
  cleanup()
})

describe('piloto automatico board', () => {
  it('shows the week simulation with options and board tabs', () => {
    render(<CaminoGeoScreen snapshot={snap} testing />)
    expect(screen.getByRole('heading', { name: 'Piloto automático' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Simulación de esta semana' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Elige el artículo/ }))
    expect(screen.getByRole('button', { name: /Implantes en Montevideo/ })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Tablero' }))
    expect(screen.getByRole('heading', { name: 'Pendiente' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Por revisar' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Terminado' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Ruta' }))
    expect(screen.getByText('Tu marca en las IA')).toBeTruthy()
  })

  it('shows a WhatsApp button when the web technology is unknown', () => {
    render(<CaminoGeoScreen snapshot={snap} testing />)
    expect(screen.getByText('Etapa X')).toBeTruthy()
    const node = screen.getAllByText('Tu web').find((el) => el.className === 'name')
    fireEvent.click(node.closest('.cr-node').querySelector('button'))
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'No sé' } })
    const link = screen.getByRole('link', { name: 'Hablar por WhatsApp' })
    expect(link.getAttribute('href')).toContain('wa.me/59898579157')
  })
})
