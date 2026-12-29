import { createServer } from 'node:http'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { build } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
import { registry, RequestError } from './registry.mjs'

// Separate origin, no Firebase settings, no access to source files or existing builds.
export async function assets(entry = 'buildings.html') {
  const { output } = await build({
    configFile: false,
    define: { __FIREGUARD_RELEASE__: 'null' },
    envFile: false,
    publicDir: false,
    logLevel: 'error',
    plugins: [react(), tailwind()],
    build: { write: false, rollupOptions: { input: entry } },
  })
  const files = new Map()
  for (const item of output) {
    const path = item.fileName === entry ? '/' : '/' + item.fileName
    const type = path === '/' ? 'text/html' : path.endsWith('.css') ? 'text/css' : 'text/javascript'
    files.set(path, { type, body: item.type === 'chunk' ? item.code : item.source })
    if (path === '/') files.set('/?mode=demo', files.get('/'))
  }
  return files
}

export function server(store, files) {
  let attempts = []
  const app = createServer(async (req, res) => {
    const host = '127.0.0.1:' + app.address().port
    res.setHeader('Cache-Control', 'no-store')
    res.setHeader('X-Content-Type-Options', 'nosniff')
    res.setHeader(
      'Content-Security-Policy',
      "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    )
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    try {
      if (req.headers.host !== host) throw new RequestError('Invalid host.', 403)
      if (req.method === 'GET' && files.has(req.url)) {
        const file = files.get(req.url)
        res.setHeader('Content-Type', file.type + '; charset=utf-8')
        return res.end(file.body)
      }
      if (
        req.method !== 'POST' ||
        req.url !== '/api' ||
        req.headers.origin !== 'http://' + host ||
        req.headers['content-type'] !== 'application/json'
      )
        throw new RequestError('Unavailable.', 403)
      const length = Number(req.headers['content-length'])
      if (!Number.isInteger(length) || length < 1 || length > 4096) throw new RequestError('Invalid length.', 413)
      let body = ''
      req.setEncoding('utf8')
      for await (const chunk of req) body += chunk
      let data
      try {
        data = JSON.parse(body)
      } catch {
        throw new RequestError('Invalid JSON.')
      }
      if (['register', 'login'].includes(data?.action)) {
        attempts = attempts.filter((t) => Date.now() - t < 60_000)
        if (attempts.length >= 20) throw new RequestError('Try again in one minute.', 429)
        attempts.push(Date.now())
      }
      const key = req.headers.authorization?.match(/^Bearer ([a-f0-9]{64})$/)?.[1]
      res.end(JSON.stringify(await store.request(key, data)))
    } catch (error) {
      const expected = error instanceof RequestError
      res.statusCode = expected ? error.status : 500
      res.end(JSON.stringify({ error: expected ? error.message : 'Simulator unavailable.' }))
    }
  })
  let running = false
  const timer = setInterval(async () => {
    if (running) return
    running = true
    try {
      await store.tick()
      await store.deliver()
    } catch {
      console.error('Sample or synchronization failed. Retrying next tick.')
    } finally {
      running = false
    }
  }, 2000)
  app.on('close', () => {
    clearInterval(timer)
    store.close()
  })
  return app
}

if (import.meta.main) {
  const files = await assets()
  const dir = join(homedir(), '.fireguard-simulation')
  const cloud = process.argv.includes('--cloud') ? (await import('./firebase.mjs')).emulator() : null
  const demo = process.argv.includes('--classroom')
  if(demo && cloud) throw Error('Classroom fixtures require local memory only.')
  const temporary = demo || !!cloud || process.argv.includes('--temporary')
  if (!temporary) mkdirSync(dir, { recursive: true, mode: 0o700 })
  const store = registry(temporary ? ':memory:' : join(dir, 'buildings.sqlite'), Date.now, cloud)
  const accounts = demo ? await (await import('./demo.mjs')).classroom(store) : null
  server(store, files).listen(8742, '127.0.0.1', () => {
    if(accounts) {
      console.log('Temporary accounts for this run only. Keep this terminal private.')
      for(const [login,password] of Object.entries(accounts)) console.log(login,password)
    }
    console.log(
      'FireGuard · synthetic only · http://127.0.0.1:8742/ · ' + (temporary ? 'temporary' : 'saved locally'),
    )
  })
}
