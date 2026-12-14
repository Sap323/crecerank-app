import { spawnSync } from 'node:child_process'

const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm'
const result = spawnSync(npm, ['--prefix', 'frontend', 'run', 'test:coverage'], {
  stdio: 'inherit',
})

await import('./open-coverage.mjs')

if (result.error) {
  console.error(`Unable to run coverage: ${result.error.message}`)
  process.exitCode = 1
} else {
  process.exitCode = result.status ?? 1
}
