import {validRegistry} from './receipts.ts'
import type {Session} from './receipts.ts'

type Release = {
  enabled: boolean; origin:string; projectId:string; location:string
  apiKey:string; appId:string; session:Session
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
  const {site,session,stream,rooms,binding}=v.session
  if (binding.relay && !(new RegExp('^'+v.projectId+'(?:-default-rtdb)?(?:\\.firebaseio\\.com|\\.[a-z0-9-]+\\.firebasedatabase\\.app)$')).test(binding.relay)) return null
  const {gateway,demo_id,acquisition_id,environment,nodes,destination}=binding
  return {
    origin, options:{projectId:v.projectId,authDomain:v.projectId+'.firebaseapp.com',apiKey:v.apiKey,appId:v.appId},
    registration:{site,session,stream,rooms,fg3:v.session.fg3,binding:{site,gateway,demo_id,acquisition_id,environment,nodes,destination,...(binding.relay?{relay:binding.relay}:{})}}
  }
}
