import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'e2e-gallery'))
const port = Number(process.env.E2E_GALLERY_PORT || 9324)
const host = '127.0.0.1'

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.png': 'image/png',
  '.json': 'application/json; charset=utf-8',
}

function safeFile(urlPath) {
  const decoded = decodeURIComponent(urlPath.split('?')[0])
  const relative = decoded === '/' ? 'index.html' : decoded.replace(/^\/+/, '')
  const file = path.resolve(root, relative)
  if (!file.startsWith(root)) return null
  return file
}

const server = http.createServer((req, res) => {
  const file = safeFile(req.url || '/')
  if (!file) {
    res.writeHead(403)
    res.end('Forbidden')
    return
  }
  fs.readFile(file, (err, data) => {
    if (err) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' })
      res.end('Not found')
      return
    }
    res.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream' })
    res.end(data)
  })
})

server.listen(port, host, () => {
  console.log(`Serving E2E gallery at http://${host}:${port}`)
})
