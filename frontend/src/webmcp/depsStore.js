/** Estado mutable para tools WebMCP (evita re-registrar en cada navegación). */
let deps = {
  getUser: () => null,
  getLocation: () => ({ pathname: '/', search: '' }),
  navigate: () => {},
  hasCompletedScan: () => false,
}

export function setWebMcpDeps(next) {
  deps = { ...deps, ...next }
}

export function getWebMcpDeps() {
  return deps
}
