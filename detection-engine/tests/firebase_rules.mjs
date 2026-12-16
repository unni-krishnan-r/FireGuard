// Real modular client, local Auth and server reads only. The fixture comes from stdin.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { initializeApp, deleteApp } from 'firebase/app';
import { getAuth, connectAuthEmulator, signInAnonymously, signInWithEmailAndPassword, signOut } from 'firebase/auth';
import { getFirestore, connectFirestoreEmulator, doc, getDocFromServer,
  setDoc, deleteDoc, terminate, setLogLevel } from 'firebase/firestore';

const projectId = 'demo-fireguard-local';
assert.equal(process.env.GCLOUD_PROJECT, projectId);
assert.equal(process.env.FIRESTORE_EMULATOR_HOST, '127.0.0.1:8080');
assert.equal(process.env.FIREBASE_AUTH_EMULATOR_HOST, '127.0.0.1:9099');
const {email, password, path, body, replayPath, grantPath} = JSON.parse(readFileSync(0, 'utf8'));
const app = initializeApp({projectId, apiKey: 'demo-only'});
const auth = getAuth(app);
connectAuthEmulator(auth, 'http://127.0.0.1:9099', {disableWarnings: true});
const db = getFirestore(app);
connectFirestoreEmulator(db, '127.0.0.1', 8080);
setLogLevel('silent');
const target = doc(db, path);
const denied = promise => assert.rejects(promise, error => error.code === 'permission-denied');
try {
  await denied(getDocFromServer(target));
  await denied(setDoc(target, {body: 'unauthorized'}));
  await signInAnonymously(auth);
  await denied(getDocFromServer(target));
  await denied(setDoc(doc(db, grantPath), {operator: true}));
  await signOut(auth);
  await signInWithEmailAndPassword(auth, email, password);
  assert.equal((await getDocFromServer(target)).data().body, body);
  await denied(getDocFromServer(doc(db, replayPath)));
  await denied(getDocFromServer(doc(db, path.replace(/streams\/[^/]+/, 'streams/other'))));
  await denied(setDoc(target, {body: 'overwrite'}));
  await denied(deleteDoc(target));
  await denied(setDoc(doc(db, path + 'extra'), {body: 'create'}));
  await denied(getDocFromServer(doc(db, grantPath)));
  await signOut(auth);
  console.log('Client rules passed');
} finally {
  await terminate(db);
  await deleteApp(app);
}
