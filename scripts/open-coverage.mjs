import { spawn } from 'node:child_process'
import { resolve } from 'node:path'

const reportPath = resolve('frontend/coverage/index.html')
const command =
  process.platform === 'darwin'
    ? { executable: 'open', args: [reportPath] }
    : process.platform === 'win32'
      ? { executable: 'cmd', args: ['/c', 'start', '', reportPath] }
      : { executable: 'xdg-open', args: [reportPath] }

const child = spawn(command.executable, command.args, {
  detached: true,
  stdio: 'ignore',
})

child.on('error', (error) => {
  console.error(`Coverage generated at ${reportPath}, but the browser could not be opened: ${error.message}`)
  process.exitCode = 1
})

child.unref()
