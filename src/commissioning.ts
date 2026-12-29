import {validRegistry} from './receipts.ts'
import type {Session} from './receipts.ts'

type Release = {
  enabled: boolean; origin:string; projectId:string; location:string
  apiKey:string; appId:string; session:Session; vapidKey?:string
}

// Presentation routing only. The existing Firestore reader policy still enforces access.
export function assignedRecipient(session:Session, claims:Record<string,unknown>) {
  const role = claims.fireguard_alert_role
  const room = claims.fireguard_alert_room
  const firebase = claims.firebase as {sign_in_provider?:string}|undefined
  if (session.binding.environment!=='operational' || !session.fg3 || !session.binding.destination ||
      claims.email_verified!==true || firebase?.sign_in_provider!=='password' ||
      claims.fireguard_reader!==true || claims.fireguard_stream!==session.stream ||
      claims.fireguard_session!==session.binding.demo_id ||
      (role!=='user' && role!=='officer') || typeof room!=='string' || !session.rooms.includes(room)) return
  return {role,room}
}

// Build-time public Web fields only. Never bundle arbitrary environment data.
export function approvedViewer(value: unknown, origin:string) {
  const v=value as Release
  if (!v || v.enabled!==true || !origin || v.origin!==origin ||
      !(origin==='http://127.0.0.1:8443' || new URL(origin).protocol==='https:') ||
      !/^(?!demo-)[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(v.projectId) ||
      !/^[a-z]+-[a-z]+[0-9]+$/.test(v.location) || !/^1:\d+:web:[a-z0-9]+$/i.test(v.appId) ||
      typeof v.apiKey!=='string' || !/^AIza[\w-]{35}$/.test(v.apiKey) ||
      v.session?.binding?.destination!==v.projectId+'/'+v.location ||
      !validRegistry([v.session],'operational')) return null
  if (v.vapidKey !== undefined && !/^B[\w-]{86}$/.test(v.vapidKey)) return null
  const {site,session,stream,rooms,binding}=v.session
  if (binding.relay && !(new RegExp('^'+v.projectId+'(?:-default-rtdb)?(?:\\.firebaseio\\.com|\\.[a-z0-9-]+\\.firebasedatabase\\.app)$')).test(binding.relay)) return null
  const {gateway,demo_id,acquisition_id,environment,nodes,destination}=binding
  return {
    origin, ...(v.vapidKey ? {vapidKey:v.vapidKey} : {}),
    options:{projectId:v.projectId,authDomain:v.projectId+'.firebaseapp.com',apiKey:v.apiKey,appId:v.appId,
      ...(v.vapidKey ? {messagingSenderId:v.appId.split(':')[1]} : {})},
    registration:{site,session,stream,rooms,fg3:v.session.fg3,binding:{site,gateway,demo_id,acquisition_id,environment,nodes,destination,...(binding.relay?{relay:binding.relay}:{})}}
  }
}
