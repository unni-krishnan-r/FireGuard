import { useEffect, useState } from 'react'
import { decodeReceipt, matches, maxEvents, project, statusState, validRegistry } from './receipts'
import type { RuntimeReport, Session } from './receipts'
import type { useFeed } from './sessionFeed'

type Snapshot = {
  gateway?:string
  session:Session
  receipts:Record<string,Record<string,unknown>>
  report:RuntimeReport
}

export function useLocalFeed(password:string) {
  const [snapshot,setSnapshot] = useState<{
    gateway?:string; session:Session; report:RuntimeReport; view:NonNullable<ReturnType<typeof useFeed>['view']>
  }>()
  const [status,setStatus] = useState('Connecting')
  useEffect(()=>{
    let closed=false
    let timer:number
    let first:Session|undefined
    const controller=new AbortController()
    async function poll() {
      try {
        const response=await fetch('/api/fg3',{
          headers:{Authorization:'Bearer '+password}, credentials:'omit', cache:'no-store', redirect:'error',
          signal:AbortSignal.any([controller.signal,AbortSignal.timeout(3000)])
        })
        if(closed) return
        if(response.status===401) {
          setSnapshot(undefined)
          setStatus('Access denied')
          return
        }
        if(!response.ok) throw Error()
        const {session,receipts,report,gateway}:Snapshot=await response.json()
        if(session.fg3!==true || session.binding.destination!==undefined ||
            !validRegistry([{...session,fg3:undefined}],'operational') ||
            (first && (!matches(first,session.binding) || first.stream!==session.stream)) ||
            Object.keys(receipts).length>maxEvents || statusState(session,report,true,Date.now())==='Unavailable')
          throw Error()
        const events=await Promise.all(Object.entries(receipts).map(([id,data])=>decodeReceipt(session,id,data)))
        const result=project(session,events)
        if(closed) return
        first??=session
        const received=Date.now()
        setSnapshot({session,report,gateway,view:{...result,received,initial:received,advanced:{}}})
        setStatus('Connected')
      } catch {
        if(closed) return
        setStatus('Disconnected')
      }
      timer=window.setTimeout(poll,1000)
    }
    void poll()
    return ()=>{closed=true; controller.abort(); clearTimeout(timer)}
  },[password])
  const view=snapshot?.view
  const feed:ReturnType<typeof useFeed>={
    view, status, report:snapshot?.report, pageError:false,
    history:(field,room)=>({
      rows:field==='incident'?view?.incidents??[]:view?.rooms.find(r=>r.id===room)?.history.slice().reverse()??[],
      older:false, busy:false, load:undefined, latest:()=>{}
    })
  }
  return {session:snapshot?.session,feed,gateway:status==='Connected'?snapshot?.gateway:'Receiver disconnected'}
}
