import { randomUUID } from 'node:crypto'
function client(store, key) {
  return (action, building, values = {}) => store.request(key, { action, building, ...values })
}
async function signup(store, login) {
  const password = randomUUID()
  const { key } = await store.request(null, { action: 'register', login, password })
  return { call: client(store, key), password, key }
}
async function site(call, name) {
  const { building } = await call('building', null, { name })
  const { floorId } = await call('floor', building, { name: 'Ground' })
  await call('room', building, { floorId, name: 'Office', code: '101' })
  const { rooms } = await call('view', building)
  return { building, floorId, roomId: rooms[0].id }
}
async function gateway(call, building) {
  const fixture = await call('issue', building, { kind: 'gateway' })
  await call('pair', building, { kind: 'gateway', ...fixture })
  return fixture.deviceId
}
async function node(call, site, gatewayId) {
  const fixture = await call('issue', site.building, { kind: 'node' })
  await call('pair', site.building, { kind: 'node', ...fixture, gatewayId, roomId: site.roomId })
  return fixture.deviceId
}
export { client, signup, site, gateway, node }
