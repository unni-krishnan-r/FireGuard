import assert from 'node:assert/strict'
import { initializeApp, deleteApp } from 'firebase/app'
import { connectAuthEmulator, getAuth, signInWithEmailAndPassword } from 'firebase/auth'
import { connectFirestoreEmulator, doc, getDocFromServer, getFirestore, serverTimestamp,
  setDoc, setLogLevel, terminate, updateDoc } from 'firebase/firestore'
import { sessions } from '../../src/receipts.ts'

assert.equal(process.env.FG_EMULATOR_SCENARIO,'--check-drill')
assert.equal(process.env.GCLOUD_PROJECT,'demo-fireguard-local')
const app = initializeApp({projectId:'demo-fireguard-local',apiKey:'demo-only'})
const auth = getAuth(app)
connectAuthEmulator(auth,'http://127.0.0.1:9099',{disableWarnings:true})
const db = getFirestore(app)
connectFirestoreEmulator(db,'127.0.0.1',8080)
setLogLevel('silent')
const session = sessions.find(s=>s.fg3)
const base = 'environments/synthetic/streams/'+session.stream+'/sessions/'+session.binding.demo_id
const control = doc(db,base+'/drill/current')
const denied = p => assert.rejects(p,e=>e.code==='permission-denied')
try {
  await denied(getDocFromServer(control))
  await signInWithEmailAndPassword(auth,'user@example.invalid',process.env.FG_DRILL_USER)
  const {incident} = (await getDocFromServer(control)).data()
  const alert = doc(db,base+'/drillAlerts/'+incident)
  await denied(updateDoc(control,{stage:'clearing'}))
  await denied(updateDoc(alert,{officerDelivered:serverTimestamp()}))
  await denied(updateDoc(alert,{officerAcknowledged:serverTimestamp()}))
  await denied(updateDoc(alert,{userDelivered:new Date(0)}))
  await denied(updateDoc(alert,{severity:'NORMAL'}))
  await denied(updateDoc(alert,{resolved:Date.now()}))
  await denied(setDoc(doc(db,base+'/drillAlerts/forged'),{synthetic:true}))
  await signInWithEmailAndPassword(auth,'officer@example.invalid',process.env.FG_DRILL_OFFICER)
  await denied(updateDoc(control,{room:'B41-F1-R2'}))
  await denied(updateDoc(control,{stage:'ready'}))
  await denied(updateDoc(alert,{userAcknowledged:serverTimestamp()}))
  console.log('Drill rule denials passed')
} finally {
  await terminate(db)
  await deleteApp(app)
}
