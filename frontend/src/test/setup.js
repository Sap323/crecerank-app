import { afterEach, beforeEach, vi } from 'vitest'

function memoryStorage() {
  const data = new Map()
  const api = {
    get length() {
      return data.size
    },
    clear() {
      data.clear()
    },
    getItem(key) {
      const value = data.get(String(key))
      return value === undefined ? null : value
    },
    key(index) {
      return [...data.keys()][index] ?? null
    },
    removeItem(key) {
      data.delete(String(key))
    },
    setItem(key, value) {
      data.set(String(key), String(value))
    },
  }
  return new Proxy(api, {
    ownKeys() {
      return [...data.keys()]
    },
    getOwnPropertyDescriptor(_, prop) {
      if (data.has(String(prop))) {
        return { configurable: true, enumerable: true, value: data.get(String(prop)) }
      }
      return undefined
    },
    get(target, prop, receiver) {
      if (prop in target) return Reflect.get(target, prop, receiver)
      if (data.has(String(prop))) return data.get(String(prop))
      return undefined
    },
  })
}

function installBrowserStorage() {
  const local = memoryStorage()
  const session = memoryStorage()
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, writable: true, value: local })
  Object.defineProperty(globalThis, 'sessionStorage', { configurable: true, writable: true, value: session })
  if (typeof window !== 'undefined') {
    Object.defineProperty(window, 'localStorage', { configurable: true, writable: true, value: local })
    Object.defineProperty(window, 'sessionStorage', { configurable: true, writable: true, value: session })
  }
}

function installBrowserApis() {
  if (typeof window === 'undefined') return
  if (!window.matchMedia) {
    window.matchMedia = (query) => ({
      matches:
        String(query).includes('prefers-reduced-motion') || String(query).includes('min-width'),
      media: query,
      onchange: null,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
      dispatchEvent() {
        return false
      },
    })
  }
  if (!globalThis.IntersectionObserver) {
    globalThis.IntersectionObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  }
  if (!globalThis.ResizeObserver) {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  }
  if (!Element.prototype.scrollTo) {
    Element.prototype.scrollTo = function scrollTo() {}
  }
  if (!Element.prototype.scrollIntoView) {
    Element.prototype.scrollIntoView = function scrollIntoView() {}
  }
}

beforeEach(() => {
  installBrowserStorage()
  installBrowserApis()
})

afterEach(() => {
  vi.unstubAllEnvs()
})
