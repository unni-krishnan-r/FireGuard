// Invoked only by the disposable Batch L dashboard fixture.
import assert from 'node:assert/strict'
import { initializeApp, deleteApp } from 'firebase/app'
import { getAuth, connectAuthEmulator, signInWithEmailAndPassword } from 'firebase/auth'
import { collection, connectFirestoreEmulator, doc, getDocFromServer, getDocsFromServer,
  getFirestore, limit, query, setDoc, setLogLevel, terminate } from 'firebase/firestore'
import { sessions } from '../../src/receipts.ts'

const projectId = 'demo-fireguard-local'
assert.equal(process.env.GCLOUD_PROJECT,projectId)
const app = initializeApp({projectId,apiKey:'demo-only'})
const auth = getAuth(app)
connectAuthEmulator(auth,'http://127.0.0.1:9099',{disableWarnings:true})
const db = getFirestore(app)
connectFirestoreEmulator(db,'127.0.0.1',8080)
setLogLevel('silent')
const fg3 = process.env.FG_EMULATOR_SCENARIO === '--fg3'
const {stream,binding} = fg3 ? sessions.find(s=>s.fg3) : sessions[0]
const ref = 'environments/synthetic/streams/'+stream+'/sessions/'+binding.demo_id
const status = doc(db,ref+'/runtime/current')
const events = collection(db,ref+'/events')
const denied = p => assert.rejects(p,e=>e.code==='permission-denied')
try {
  await denied(getDocFromServer(status))
  const {user} = await signInWithEmailAndPassword(auth,'demo@example.invalid',process.env.FG_LOCAL_ACCOUNT)
  assert.equal((await getDocFromServer(status)).data().binding.demo_id,binding.demo_id)
  const count = (await getDocsFromServer(query(events,limit(60)))).size
  assert(fg3 ? count > 0 : count === 60)
  await denied(getDocsFromServer(events))
  await denied(getDocsFromServer(query(events,limit(61))))
  await denied(getDocFromServer(doc(db,ref.replace('synthetic','operational')+'/runtime/current')))
  await denied(getDocFromServer(doc(db,ref.replace(binding.demo_id,sessions[1].binding.demo_id)+'/runtime/current')))
  await denied(setDoc(status,{sync:'healthy'}))
  await denied(setDoc(doc(db,ref+'/operators/'+user.uid),{operator:true}))
  await denied(setDoc(doc(db,ref),binding))
  console.log('Session scope, status writes, grants and query limits passed')
} finally {
  await terminate(db)
  await deleteApp(app)
}
