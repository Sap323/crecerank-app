// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render } from '@testing-library/react'
import FaviconWithFallbacks from './FaviconWithFallbacks.jsx'

afterEach(cleanup)

describe('FaviconWithFallbacks', () => {
  it('keeps a failed icon hidden and tries the next url', () => {
    const { container } = render(<FaviconWithFallbacks hostOrUrl="crecerank.com" size={20} />)
    const first = container.querySelector('img')
    expect(first).toBeTruthy()
    expect(first.getAttribute('src')).toContain('s2/favicons')
    expect(first.className).toContain('opacity-0')

    fireEvent.error(first)

    const second = container.querySelector('img')
    expect(second.getAttribute('src')).toContain('t2.gstatic.com/faviconV2')
    expect(second.className).toContain('opacity-0')
  })

  it('shows the letter until the icon loads, then only the icon', () => {
    const { container } = render(
      <FaviconWithFallbacks hostOrUrl="crecerank.com" size={20} fallback={<span>C</span>} />,
    )
    expect(container.textContent).toContain('C')
    fireEvent.load(container.querySelector('img'))
    expect(container.querySelector('img').className).not.toContain('opacity-0')
    expect(container.textContent).not.toContain('C')
  })

  it('uses the letter fallback when every url fails', () => {
    const { container } = render(
      <FaviconWithFallbacks hostOrUrl="crecerank.com" size={20} sources="cdn" fallback={<span>C</span>} />,
    )
    for (let i = 0; i < 5 && container.querySelector('img'); i += 1) {
      fireEvent.error(container.querySelector('img'))
    }
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('C')
  })
})
