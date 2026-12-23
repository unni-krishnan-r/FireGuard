import {useEffect, useState} from 'react'
import {collection, doc, getDocsFromServer, limit, onSnapshot, orderBy, query, startAfter, where} from 'firebase/firestore'
import type {Firestore, QueryDocumentSnapshot, Unsubscribe} from 'firebase/firestore'
import {indexed, matches, pageSize, project} from './receipts'
import type {Receipt, RuntimeReport, Series, Session} from './receipts'

type View = ReturnType<typeof project> & {received:number; initial:number; advanced:Record<string,number>}
type Window = {rows:Receipt[]; cursor?:QueryDocumentSnapshot}
type Windows = Record<string,Window>
type Page = Window & {key:string}

export function useFeed(db:Firestore, session:Session) {
  const [view,setView] = useState<View>()
  const [report,setReport] = useState<RuntimeReport>()
  const [status,setStatus] = useState('Connecting')
  const [pages,setPages] = useState<Record<string,Page>>({})
  const [paging,setPaging] = useState('')
  const [pageError,setPageError] = useState(false)
  const [tails,setTails] = useState<Windows>({})
  const base = 'environments/'+session.binding.environment+'/streams/'+session.stream+'/sessions/'+session.binding.demo_id
  const events = collection(db,base+'/events')

  useEffect(()=>{
    const stops:Unsubscribe[] = []
    const windows:Windows = {}
    const confirmed = new Set<string>()
    const expected = session.rooms.length*2+3 // samples, state, incidents, marker, status
    let closed = false
    let previous:View|undefined
    function cleanup() {
      closed = true
      stops.forEach(stop=>stop())
    }
    function fail(error:{code?:string}) {
      if (closed) return
      cleanup()
      setStatus(error.code==='session-missing'?'No live session yet':
        error.code==='permission-denied'?'Access denied':'Unavailable · invalid session or listener')
      setView(undefined)
      setReport(undefined)
      setPages({})
      setTails({})
    }
    function online(key:string, cached:boolean) {
      if (cached) {
        confirmed.delete(key)
        setStatus('Disconnected · cached data stale')
        return false
      }
      confirmed.add(key)
      return true
    }
    function refresh() {
      if (closed || confirmed.size!==expected) return
      const next = project(session,Object.values(windows).flatMap(w=>w.rows))
      const now=Date.now()
      const advanced={...previous?.advanced}
      for (const {id,last} of next.rooms) {
        const old=previous?.rooms.find(r=>r.id===id)?.last
        if (!last || (old && last.at<old.at)) delete advanced[id]
        else if (previous && (!old || last.at>old.at)) advanced[id]=now
      }
      previous={...next,advanced,initial:previous?.initial??now,received:now}
      setView(previous)
      setTails({...windows})
      setStatus('Connected')
    }
    const options = {includeMetadataChanges:true}
    stops.push(onSnapshot(doc(db,base),options,s=>{
      if (closed || !online('marker',s.metadata.fromCache)) return
      if (!s.exists() && session.binding.environment==='operational') return fail({code:'session-missing'})
      if (!matches(session,s.data())) return fail({})
      refresh()
    },fail))
    stops.push(onSnapshot(doc(db,base+'/runtime/current'),options,s=>{
      if (closed || !online('runtime',s.metadata.fromCache)) return
      setReport(s.data() as RuntimeReport|undefined)
      refresh()
    },fail))
    function listen(field:Series, room?:string) {
      const key=field+(room??'')
      const q=query(events,where(field,'==',room??true),orderBy('at','desc'),limit(field==='state_room'?1:pageSize))
      let revision=0
      stops.push(onSnapshot(q,options,s=>{
        const version=++revision
        if (closed || s.metadata.fromCache) {
          if (!closed) online(key,true)
          return
        }
        const docs=s.docs
        Promise.all(docs.map(d=>indexed(session,d.id,d.data(),field,room))).then(rows=>{
          if (closed || revision!==version) return
          windows[key]={rows,cursor:docs.length===pageSize?docs[pageSize-1]:undefined}
          online(key,false)
          refresh()
        }).catch(()=>fail({}))
      },fail))
    }
    for (const room of session.rooms) {
      listen('state_room',room)
      listen('sample_room',room)
    }
    listen('incident')
    return cleanup
  },[db,session])

  function history(field:'sample_room'|'incident',room?:string) {
    const key=field+(room??'')
    const page=pages[key]
    const current=page??tails[key]
    const cursor=current?.cursor
    return {
      rows:current?.rows??[], older:!!page, busy:!!paging,
      latest:()=>{setPages(old=>{const next={...old}; delete next[key]; return next});setPageError(false)},
      load:!cursor || paging || status!=='Connected' ? undefined : async()=>{
        setPaging(key)
        setPageError(false)
        try {
          const q=query(events,where(field,'==',room??true),orderBy('at','desc'),startAfter(cursor),limit(pageSize))
          const docs=(await getDocsFromServer(q)).docs
          const rows=await Promise.all(docs.map(d=>indexed(session,d.id,d.data(),field,room)))
          setPages(old=>({...old,[key]:{key,rows,cursor:docs.length===pageSize?docs[pageSize-1]:undefined}}))
        } catch {setPageError(true)}
        finally {setPaging('')}
      }
    }
  }
  return {view,report,status,history,pageError}
}
