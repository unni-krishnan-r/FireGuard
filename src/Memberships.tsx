import {useEffect, useState, type FormEvent} from 'react'
import {Building2, ChevronRight, Copy, Plus, Ticket} from 'lucide-react'
import type {User} from 'firebase/auth'
import {
  collection, doc, onSnapshot, runTransaction, serverTimestamp, setDoc, writeBatch, type Firestore
} from 'firebase/firestore'
import {Button} from './ui'
import {NotificationCheck} from './PushSettings'

const root='environments/operational/'
type Membership={id:string; name:string; role:'owner'|'occupant'}
type Task='create'|'join'|'invite'

export default function Memberships({user,db,assigned}:{user:User; db:Firestore; assigned:boolean}) {
  const [members,setMembers]=useState<Membership[]>()
  const [selected,setSelected]=useState('')
  const [task,setTask]=useState<Task>()
  const [invite,setInvite]=useState('')
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [copied,setCopied]=useState(false)
  const membershipPath=root+'accounts/'+user.uid+'/memberships'
  const site=members?.find(item=>item.id===selected)

  useEffect(()=>onSnapshot(collection(db,membershipPath),{includeMetadataChanges:true},snapshot=>{
    if (snapshot.metadata.hasPendingWrites) return
    if (snapshot.metadata.fromCache) return setMembers(undefined)
    setMembers(snapshot.docs.map(d=>({id:d.id,name:d.get('name'),role:d.get('role')})))
  },()=>setError('Could not load your memberships. Check your connection and reload.')),[db,membershipPath])

  function choose(id='',next?:Task) {
    setTask(next)
    setSelected(id)
    setInvite('')
    setCopied(false)
    setError('')
  }
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const value=String(new FormData(event.currentTarget).get('value')).trim()
    if (!value) return setError('Please fill in this field.')
    setBusy(true)
    setError('')
    try {
      if (task==='create') {
        const building=doc(collection(db,root+'userBuildings'))
        const batch=writeBatch(db)
        batch.set(building,{name:value,owner:user.uid})
        batch.set(doc(db,membershipPath,building.id),{role:'owner',name:value})
        await batch.commit()
        choose(building.id)
      } else if (task==='invite' && site?.role==='owner') {
        if (value.toLowerCase()===user.email?.toLowerCase()) return setError('You already own this building.')
        const code=crypto.randomUUID().replace(/-/g,'')
        await setDoc(doc(db,root+'invitations',code),{
          site:site.id,name:site.name,email:value.toLowerCase(),createdAt:serverTimestamp()
        })
        setInvite(code)
        setTask(undefined)
      } else if (task==='join') {
        const code=value.toLowerCase()
        if (!/^[a-f0-9]{32}$/.test(code)) return setError('Paste the full 32-character invitation code from the owner.')
        const ref=doc(db,root+'invitations',code)
        const id=await runTransaction(db,async tx=>{
          const invitation=await tx.get(ref)
          const {site,name}=invitation.data()!
          const membership=doc(db,membershipPath,site)
          if ((await tx.get(membership)).exists()) throw Error('Already joined')
          tx.set(membership,{name,role:'occupant',code})
          tx.delete(ref)
          return site
        })
        choose(id)
      }
    } catch(err) {
      setError(task==='join' && (err as {code?:string}).code==='permission-denied'
        ? 'This invitation is invalid, expired, used or for another email. Check your account or ask the owner for a new code.'
        : (err as Error).message==='Already joined'?'You already belong to this building.'
        : 'Unable to save. Check your connection and try again.')
    } finally {setBusy(false)}
  }
  const label=task==='create'?'Building name':task==='join'?'Invitation code':'Invitee’s email address'
  return <>
    {!members && !error && <p role="status">Connecting to your buildings…</p>}
    {members && <>
      {!members.length && <p className="muted">Create a building you manage or ask the owner for an invitation.</p>}
      <div className="building-actions">
        <Button variant="primary" disabled={busy} onClick={()=>choose('','create')}><Plus size={18}/>Create building</Button>
        <Button disabled={busy} onClick={()=>choose('','join')}><Ticket size={18}/>Join building</Button>
      </div>
      {!!members.length && <section className="panel" aria-label="Memberships">
        {members.map(m=><button key={m.id} className="membership" disabled={busy}
          aria-pressed={m.id===selected} onClick={()=>choose(m.id)}>
          <Building2 size={21}/><span>{m.name}<small>{m.role==='owner'?'Owner':'Occupant'}</small></span>
          <ChevronRight size={18}/>
        </button>)}
      </section>}
      {site && <section className="panel grid gap-3 p-5">
        <h2>{site.name}</h2>
        <p>{site.role==='owner'?'You own this building.':'You joined as an occupant.'} No monitoring devices are connected.</p>
        {site.role==='owner' && !task && !invite &&
          <Button onClick={()=>choose(site.id,'invite')}>Invite occupant</Button>}
        {invite && <>
          <p>Share this one-time code privately with the invitee. It expires in 7 days. No email is sent automatically.</p>
          <code className="invite-code">{invite}</code>
          <Button onClick={async()=>{
            try { await navigator.clipboard.writeText(invite);setCopied(true) }
            catch {setError('Select and copy the code above.')}
          }}><Copy size={16}/>{copied?'Copied':'Copy code'}</Button>
          <Button onClick={()=>choose(site.id)}>Done</Button>
        </>}
      </section>}
      {task && <form key={task} className="panel p-5" onSubmit={submit}>
        <h2>{task==='create'?'Create a building':task==='join'?'Join a building':'Invite an occupant'}</h2>
        {task==='join' && <p className="muted">Use a code the building owner issued for {user.email}.</p>}
        {task==='invite' && <p className="muted">Only someone who verifies this email can use the code.</p>}
        <label className="form-field">{label}
          <input required name="value" type={task==='invite'?'email':'text'} maxLength={task==='create'?60:254}
            autoCapitalize={task==='create'?'words':'none'} autoComplete="off" spellCheck={false}/>
        </label>
        <Button variant="primary" disabled={busy}>{busy?'Saving…':task==='create'?'Create':task==='join'?'Accept invitation':'Create invitation'}</Button>
        <Button type="button" disabled={busy} onClick={()=>choose(selected)}>Cancel</Button>
      </form>}
    </>}
    {error && <p role="alert" className="text-alert">{error}</p>}
    <NotificationCheck assigned={assigned}/>
    <p className="muted">Experimental service · No emergency dispatch</p>
  </>
}
