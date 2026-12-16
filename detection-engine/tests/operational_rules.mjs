import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {initializeApp, deleteApp} from 'firebase/app'
import {getAuth, connectAuthEmulator, signInWithEmailAndPassword, signOut} from 'firebase/auth'
import {collection, doc, getFirestore, connectFirestoreEmulator, getDocFromServer,
  getDocsFromServer, query, limit, setDoc, deleteDoc, setLogLevel, terminate} from 'firebase/firestore'

const projectId='demo-fireguard-local'
assert.equal(process.env.GCLOUD_PROJECT,projectId)
assert.equal(process.env.FIRESTORE_EMULATOR_HOST,'127.0.0.1:8080')
assert.equal(process.env.FIREBASE_AUTH_EMULATOR_HOST,'127.0.0.1:9099')
const password=JSON.parse(readFileSync(0,'utf8'))
const app=initializeApp({projectId,apiKey:'demo-only'})
const auth=getAuth(app)
connectAuthEmulator(auth,'http://127.0.0.1:9099',{disableWarnings:true})
const db=getFirestore(app)
connectFirestoreEmulator(db,'127.0.0.1',8080)
setLogLevel('silent')
const path='environments/operational/streams/fixture/sessions/test'
const events=collection(db,path+'/events')
const status=doc(db,path+'/runtime/current')
const denied=p=>assert.rejects(p,e=>e.code==='permission-denied')
try {
  await denied(getDocFromServer(status))
  for(const name of ['unverified','unassigned','reader']) {
    await signInWithEmailAndPassword(auth,name+'@example.invalid',password)
    if(name!=='reader') {
      await denied(getDocFromServer(status))
      await signOut(auth)
    }
  }
  await getDocFromServer(status)
  await getDocFromServer(doc(db,path))
  await getDocFromServer(doc(events,'example'))
  await getDocsFromServer(query(events,limit(60)))
  await denied(getDocsFromServer(events))
  await denied(getDocsFromServer(query(events,limit(61))))
  for(const key of ['test','fixture','operational']) {
    await denied(getDocFromServer(doc(db,path.replace(key,key==='operational'?'synthetic':'other'))))
  }
  for(const target of [status,doc(events,'example'),doc(db,path),doc(db,path+'/operators/reader')]) {
    await denied(setDoc(target,{forged:true}))
    await denied(deleteDoc(target))
  }
  console.log('Scoped verified reader, unverified and unassigned users, isolation, limits and denied mutations passed')
} finally {
  await terminate(db)
  await deleteApp(app)
}
