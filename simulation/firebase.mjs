import { RequestError } from './registry.mjs'
export const project = 'demo-fireguard-local'
const root = 'projects/' + project + '/databases/(default)/documents'
const base = 'http://127.0.0.1:8080/v1/' + root
const prefix = '/environments/synthetic/buildingUsers/'
const name = (path) => root + prefix + path
const options = () => ({ redirect: 'error', signal: AbortSignal.timeout(3500) })
export function emulator() {
  if (
    process.env.FIRESTORE_EMULATOR_HOST !== '127.0.0.1:8080' ||
    process.env.FIREBASE_AUTH_EMULATOR_HOST !== '127.0.0.1:9099' ||
    process.env.GCLOUD_PROJECT !== project
  )
    throw Error('Start via the isolated emulator launcher.')
  let sent = new Map()
  async function login(login, password, register) {
    const method = register ? 'signUp' : 'signInWithPassword'
    const res = await fetch(
      'http://127.0.0.1:9099/identitytoolkit.googleapis.com/v1/accounts:' + method + '?key=demo-only',
      {
        ...options(),
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: login + '@example.invalid', password, returnSecureToken: true }),
      },
    )
    if (!res.ok)
      throw new RequestError(
        register ? 'Registration unavailable. Try another username.' : 'Invalid sign-in.',
        register ? 409 : 401,
      )
    const { localId, idToken, expiresIn } = await res.json()
    return { localId, idToken, expiresIn }
  }
  async function sync(documents) {
    const next = new Map(),
      writes = []
    for (const [path, data] of documents) {
      const json = JSON.stringify(data)
      next.set(path, json)
      if (sent.get(path) !== json)
        writes.push({ update: { name: name(path), fields: { payload: { stringValue: json } } } })
    }
    for (const path of sent.keys()) if (!next.has(path)) writes.push({ delete: name(path) })
    if (!writes.length) return
    // Keep uncertain writes tracked so the next pass also removes a revoked projection.
    for (const path of next.keys()) sent.set(path, null)
    const res = await fetch(base + ':commit', {
      ...options(),
      method: 'POST',
      headers: { Authorization: 'Bearer owner', 'Content-Type': 'application/json' },
      body: JSON.stringify({ writes }),
    })
    await res.arrayBuffer()
    if (!res.ok) throw new RequestError('Synchronization pending. Check the emulator before retrying.', 503)
    sent = next
  }
  async function read(token, path) {
    const res = await fetch(base + prefix + path, { ...options(), headers: { Authorization: 'Bearer ' + token } })
    if (!res.ok) throw new RequestError('Projection unavailable.', res.status)
    return JSON.parse((await res.json()).fields.payload.stringValue)
  }
  async function view({ idToken, localId }, site) {
    const directory = await read(idToken, localId)
    const details = site ? await read(idToken, localId + '/sites/' + site) : {}
    return { ...directory, ...details, cloud: true }
  }
  return { login, sync, view, read }
}
