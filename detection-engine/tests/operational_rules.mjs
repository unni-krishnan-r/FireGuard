import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {initializeApp, deleteApp} from 'firebase/app'
import {getAuth, connectAuthEmulator, signInWithEmailAndPassword, signOut} from 'firebase/auth'
import {collection, doc, getFirestore, connectFirestoreEmulator, getDocFromServer, serverTimestamp,
  getDocsFromServer, query, limit, setDoc, deleteDoc, setLogLevel, terminate} from 'firebase/firestore'

const projectId='demo-fireguard-local'
assert.equal(process.env.GCLOUD_PROJECT,projectId)
assert.equal(process.env.FIRESTORE_EMULATOR_HOST,'127.0.0.1:8080')
assert.equal(process.env.FIREBASE_AUTH_EMULATOR_HOST,'127.0.0.1:9099')
const [password,stream,sid]=JSON.parse(readFileSync(0,'utf8'))
const app=initializeApp({projectId,apiKey:'demo-only'})
const auth=getAuth(app)
connectAuthEmulator(auth,'http://127.0.0.1:9099',{disableWarnings:true})
const db=getFirestore(app)
connectFirestoreEmulator(db,'127.0.0.1',8080)
setLogLevel('silent')
const path='environments/operational/streams/'+stream+'/sessions/'+sid
const events=collection(db,path+'/events')
const status=doc(db,path+'/runtime/current')
const site='environments/operational/buildings/North'
const room=doc(db,site+'/rooms/B1-F1-R1')
const denied=p=>assert.rejects(p,e=>e.code==='permission-denied')
try {
  await denied(getDocFromServer(status))
  for(const name of ['unverified','unassigned','reader']) {
    await signInWithEmailAndPassword(auth,name+'@example.invalid',password)
    if(name!=='reader') {
      await denied(getDocFromServer(room))
      await denied(getDocFromServer(status))
      await signOut(auth)
    }
  }
  await getDocFromServer(room)
  await getDocsFromServer(query(collection(db,site+'/incidents'),limit(60)))
  await denied(getDocsFromServer(collection(db,site+'/rooms')))
  await denied(getDocFromServer(doc(db,site.replace('North','South')+'/rooms/B1-F1-R1')))
  await denied(getDocFromServer(doc(db,site.replace('North','Elsewhere')+'/rooms/B1-F1-R1')))
  await denied(getDocFromServer(doc(db,site+'/routes/B1-F1-R1')))
  await denied(getDocFromServer(doc(db,site+'/members/someone')))
  await denied(setDoc(room,{forged:true}))
  await denied(deleteDoc(doc(db,site+'/members/'+auth.currentUser.uid)))
  const uid=auth.currentUser.uid
  const ref=doc(db,site+'/subscriptions/'+uid)
  const subscription={fid:'c'+'X'.repeat(21),channel:'a'.repeat(32),updated:serverTimestamp()}
  await setDoc(ref,subscription)
  await denied(setDoc(ref,{...subscription,role:'officer'}))
  await denied(setDoc(ref,{...subscription,fid:'short'}))
  await denied(setDoc(doc(db,site+'/subscriptions/other'),subscription))
  await denied(setDoc(doc(db,site.replace('North','South')+'/subscriptions/'+uid),subscription))
  await denied(getDocsFromServer(collection(db,site+'/subscriptions')))
  await deleteDoc(ref)
  const ack=doc(db,site+'/acknowledgements/fixture')
  await denied(setDoc(ack,{uid:'other',at:serverTimestamp()}))
  await setDoc(ack,{uid,at:serverTimestamp()})
  await denied(setDoc(ack,{uid,at:serverTimestamp()}))
  await denied(deleteDoc(ack))
  await denied(setDoc(doc(db,site+'/acknowledgements/closed'),{uid,at:serverTimestamp()}))
  await getDocFromServer(status)
  await getDocFromServer(doc(db,path))
  await getDocFromServer(doc(events,'example'))
  await getDocsFromServer(query(events,limit(60)))
  await denied(getDocsFromServer(events))
  await denied(getDocsFromServer(query(events,limit(61))))
  for(const key of [sid,stream,'operational']) {
    await denied(getDocFromServer(doc(db,path.replace(key,key==='operational'?'synthetic':'other'))))
  }
  for(const target of [status,doc(events,'example'),doc(db,path),doc(db,path+'/operators/reader')]) {
    await denied(setDoc(target,{forged:true}))
    await denied(deleteDoc(target))
  }
  const personal = (user,id='fixture') => doc(db,site+'/members/'+user+'/receipts/'+id)
  await setDoc(personal(uid),{at:serverTimestamp()})
  await signOut(auth)
  await signInWithEmailAndPassword(auth,'occupant@example.invalid',password)
  const occupant = auth.currentUser.uid
  await denied(getDocFromServer(personal(uid)))
  await denied(setDoc(personal(uid,'occupant-test'),{at:serverTimestamp()}))
  await denied(setDoc(personal(occupant,'closed'),{at:serverTimestamp()}))
  await denied(setDoc(personal(occupant,'missing'),{at:serverTimestamp()}))
  await denied(setDoc(personal(occupant),{at:serverTimestamp(),role:'officer'}))
  await denied(setDoc(personal(occupant),{at:0}))
  await denied(setDoc(doc(db,site+'/acknowledgements/occupant-test'),{uid:occupant,at:serverTimestamp()}))
  await denied(getDocFromServer(status))
  await setDoc(personal(occupant),{at:serverTimestamp()})
  assert.ok((await getDocFromServer(personal(occupant))).exists())
  await denied(setDoc(personal(occupant),{at:serverTimestamp()}))
  await denied(deleteDoc(personal(occupant)))
  await denied(getDocsFromServer(personal(occupant).parent))
  console.log('Scoped readers, independent receipts, isolation, limits and denied mutations passed')
} finally {
  await terminate(db)
  await deleteApp(app)
}
