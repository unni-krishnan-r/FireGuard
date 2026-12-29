import { signup, site, gateway, node } from './fixtures.mjs'

// Called only for a newly created, in-memory classroom demo.
export async function classroom(store) {
  const owner = await signup(store, 'demo-owner')
  const officer = await signup(store, 'demo-officer')
  const occupant = await signup(store, 'demo-occupant')
  const north = await site(owner.call, 'North Hall')
  const south = await site(owner.call, 'South Hall')
  for (const hall of [north, south]) {
    const hub = await gateway(owner.call, hall.building)
    await node(owner.call, hall, hub)
    await owner.call('room', hall.building, { floorId: hall.floorId, name: 'Lab', code: '102' })
    const rooms = (await owner.call('view', hall.building)).rooms
    await node(owner.call, { ...hall, roomId: rooms.find(r=>r.code==='102').id }, hub)
  }
  await owner.call('member', north.building, { login: 'demo-officer', role: 'officer' })
  await owner.call('member', south.building, { login: 'demo-occupant', role: 'occupant' })
  for (const user of [owner, officer, occupant]) await user.call('logout')
  await store.tick()
  return { 'demo-owner': owner.password, 'demo-officer': officer.password, 'demo-occupant': occupant.password }
}
