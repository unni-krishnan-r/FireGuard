import {useEffect, useState, type FormEvent, type ReactNode} from 'react'
import {Eye, EyeOff, MailCheck} from 'lucide-react'
import {
  applyActionCode, confirmPasswordReset, createUserWithEmailAndPassword, onIdTokenChanged, parseActionCodeURL,
  sendEmailVerification, sendPasswordResetEmail, signInWithEmailAndPassword,
  updateProfile, verifyPasswordResetCode, type Auth, type User
} from 'firebase/auth'
import type {Firestore} from 'firebase/firestore'
import type {Session} from './receipts'
import {Button} from './ui'
import Memberships from './Memberships'
import {logout} from './pushRegistration'
import BuildingRecords from './BuildingRecords'
import './account.css'

const params = new URLSearchParams(location.search)
const emulator = params.get('mode') === 'emulator'
const home = emulator ? '?mode=emulator&accounts=1' : '?mode=operational'
const action = params.get(emulator ? 'action' : 'mode')
const code = params.get('oobCode') ?? ''
const settings = {url:location.origin + '/' + home}
const titles = {login:'Log in', signup:'Sign up', forgot:'Forgot password?', reset:'Reset password', verify:'Verify email'}
type Page = keyof typeof titles

function message(error:unknown) {
  switch ((error as {code?:string}).code) {
    case 'auth/email-already-in-use': return 'This email is already registered. Log in or choose Forgot password.'
    case 'auth/invalid-email': return 'Enter a valid email address.'
    case 'auth/user-disabled': return 'This account is disabled.'
    case 'auth/invalid-credential':
    case 'auth/user-not-found':
    case 'auth/wrong-password': return 'Incorrect email or password. Try again or reset your password.'
    case 'auth/weak-password':
    case 'auth/password-does-not-meet-requirements': return 'Choose a password with at least 8 characters.'
    case 'auth/expired-action-code':
    case 'auth/invalid-action-code': return 'This link has expired or was already used. Request a new email.'
    case 'auth/too-many-requests': return 'Too many attempts. Wait a few minutes and try again.'
    default: return 'Could not complete this step. Check your connection and try again.'
  }
}

function Password({confirm=false, login=false}) {
  const [visible, show] = useState(false)
  const name = confirm ? 'confirmation' : 'password'
  return <div className="form-field">
    <label htmlFor={name}>{confirm ? 'Confirm password' : login ? 'Password' : 'New password'}</label>
    <div className="password-entry">
      <input id={name} name={name} required type={visible?'text':'password'}
        autoComplete={login?'current-password':'new-password'} />
      <button type="button" onClick={()=>show(!visible)}
        aria-label={(visible?'Hide ':'Show ')+(confirm?'password confirmation':'password')}>
        {visible?<EyeOff size={19}/>:<Eye size={19}/>}
      </button>
    </div>
  </div>
}

function Entry({auth,brand,initial,start,finish,leave}:{
  leave:()=>Promise<void>
  auth:Auth; brand:ReactNode; initial:Page; start:()=>void; finish:(notice:string)=>void
}) {
  const [page,setPage] = useState(initial)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState(()=>params.get('done')==='reset'?'Password reset. Log in with your new password.':
    params.get('done')==='verified'?'Email verified. Log in to continue.':'')
  const [email,setEmail] = useState('')
  const [resetSent,setResetSent] = useState(false)
  const signup = page==='signup', login = page==='login', reset = page==='reset'
  function change(next:Page, feedback='') {
    setError('')
    setNotice(feedback)
    setResetSent(false)
    setPage(next)
    window.scrollTo(0,0)
  }
  async function submit(e:FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (busy) return
    const data = new FormData(e.currentTarget)
    const password = String(data.get('password'))
    const name = String(data.get('name')).trim()
    const address=email.trim()
    setNotice('')
    setError('')
    if (signup && !name) return setError('Enter your full name.')
    if (signup || reset) {
      if (password.length<8) return setError('Use at least 8 characters for your password.')
      if (password!==data.get('confirmation')) return setError('Passwords do not match. Enter the same password twice.')
    }
    setBusy(true)
    try {
      if (signup) {
        start()
        const {user}=await createUserWithEmailAndPassword(auth,address,password)
        let feedback=''
        try { await updateProfile(user,{displayName:name}) }
        catch { feedback='Your account was created, but your name could not be saved. ' }
        try { await sendEmailVerification(user,settings); feedback+='Verification email sent.' }
        catch (err) { feedback+='Email not sent. '+message(err) }
        finish(feedback)
      } else if (login) {
        await signInWithEmailAndPassword(auth,address,password)
      } else if (page==='forgot') {
        await sendPasswordResetEmail(auth,address,settings)
        change('login','If the address is registered, a reset link is on its way. Check your inbox and spam folder. Open the link and choose a new password of at least 8 characters.')
        setResetSent(true)
      } else {
        if (reset) {
          let resetCode=code
          if (!resetCode) {
            const link=String(data.get('link')).trim()
            const parsed=parseActionCodeURL(link)
            if (!parsed || parsed.operation!=='PASSWORD_RESET' || parsed.apiKey!==auth.app.options.apiKey ||
                !link.startsWith('https://'+auth.app.options.authDomain+'/__/auth/action?'))
              return setError('Paste the complete password reset link from your FireGuard email.')
            resetCode=parsed.code
          }
          await verifyPasswordResetCode(auth,resetCode)
          await confirmPasswordReset(auth,resetCode,password)
          await leave()
        } else {
          await applyActionCode(auth,code)
          if (auth.currentUser) {
            await auth.currentUser.reload()
            await auth.currentUser?.getIdToken(true)
          }
        }
        location.replace(home+'&done='+(reset?'reset':'verified'))
      }
    } catch(err) {
      if (signup) finish('')
      setError(message(err))
    } finally { setBusy(false) }
  }
  return <main className="login-screen account">
    <section className="panel login-panel">
      {brand}
      {emulator && <p>Local emulator · Use disposable details only</p>}
      <h1>{titles[page]}</h1>
      {notice && <p role="status">{notice}</p>}
      {page==='forgot' && <p className="muted">Enter your account email to get a reset link. Your new password must have at least 8 characters.</p>}
      {page==='verify' && <p className="muted">Confirm your email to continue to your buildings.</p>}
      <form key={page} onSubmit={submit}>
        {reset && !code && <label className="form-field">Reset link from your email
          <input name="link" type="url" autoCapitalize="none" autoComplete="off" spellCheck={false} required/></label>}
        {signup && <label className="form-field">Full name<input name="name" required autoComplete="name" maxLength={100}/></label>}
        {!reset && page!=='verify' && <label className="form-field">Email address
          <input name="email" value={email} onChange={e=>setEmail(e.target.value)} type="email" required
            autoCapitalize="none" autoComplete="username" spellCheck={false}/></label>}
        {(signup || reset) && <p className="muted">Use at least 8 characters. A long, unique passphrase works well.</p>}
        {(signup || login || reset) && <Password login={login}/>}
        {(signup || reset) && <Password confirm/>}
        {error && <p role="alert" className="text-alert">{error}</p>}
        {(login || (signup && error)) && <button className="account-link justify-self-end" type="button" disabled={busy} onClick={()=>change('forgot')}>Forgot password?</button>}
        <Button variant="primary" disabled={busy}>{busy?'Please wait…':page==='forgot'?'Send reset link':titles[page]}</Button>
      </form>
      {(page==='forgot' || (login && resetSent)) &&
        <button className="account-link" disabled={busy} onClick={()=>change('reset')}>Use a reset link here</button>}
      {login ? <div>New to FireGuard? <button className="account-link" disabled={busy} onClick={()=>change('signup')}>Sign up</button></div>
        : reset || page==='verify' ? <a className="account-link" href={home}>Back to FireGuard</a>
        : <button className="account-link" disabled={busy} onClick={()=>change('login')}>Back to log in</button>}
    </section>
  </main>
}

function Verification({user,notice}:{user:User; notice:string}) {
  const [feedback,setFeedback]=useState(notice)
  const [busy,setBusy]=useState(false)
  useEffect(()=>{
    // Firebase's hosted handler may return to this tab, or open a new one.
    async function refresh() {
      await user.reload()
      if (user.emailVerified) await user.getIdToken(true)
    }
    const check=()=>{ void refresh().catch(()=>setFeedback('Check your connection and try again.')) }
    window.addEventListener('focus',check)
    if (!notice) check()
    return ()=>window.removeEventListener('focus',check)
  },[user,notice])
  async function verify(resend:boolean) {
    setBusy(true)
    try {
      await user.reload()
      if (user.emailVerified) await user.getIdToken(true)
      else if (resend) {
        await sendEmailVerification(user,settings)
        setFeedback('Verification email sent. Check your spam folder too.')
      } else setFeedback('Still waiting for verification. Open the link in your email first.')
    } catch(err) { setFeedback(message(err)) }
    finally { setBusy(false) }
  }
  return <section className="panel p-5 grid gap-4">
    <MailCheck size={32} color="var(--orange)"/>
    <h1 className="text-2xl font-bold">Check your email</h1>
    <p>Open the verification link sent to <strong>{user.email}</strong> to create a building, join by invitation or see your memberships.</p>
    <p className="muted">Tap Complete verification, then Continue. If the link opens in another browser, return here after verifying.</p>
    {feedback && <p role="status">{feedback}</p>}
    <Button variant="primary" disabled={busy} onClick={()=>verify(false)}>I’ve verified my email</Button>
    <Button disabled={busy} onClick={()=>verify(true)}>Resend verification email</Button>
  </section>
}

export default function Account({auth,db,session,operator,brand,vapidKey}:{
  auth:Auth; db:Firestore; session:Session; operator:ReactNode; brand:ReactNode; vapidKey?:string
}) {
  const [state,setState]=useState<{user:User|null; verified:boolean; reader:boolean; assigned?:boolean}>()
  const [creating,setCreating]=useState(false)
  const [leaving,setLeaving]=useState(false)
  useEffect(()=>{
    // Install the handler without prompting for permission or enrolling a browser.
    if (vapidKey && window.isSecureContext && 'serviceWorker' in navigator)
      void navigator.serviceWorker.register('/fireguard-sw.js').catch(()=>{})
  },[vapidKey])
  const [notice,setNotice]=useState('')
  const [error,setError]=useState('')
  useEffect(()=>{
    let revision=0
    const stop=onIdTokenChanged(auth,async user=>{
      const current=++revision
      if (!user) return setState({user:null,verified:false,reader:false})
      if (params.has('done')) {
        params.delete('done')
        history.replaceState(null,'',home)
      }
      try {
        const {claims}=await user.getIdTokenResult()
        if (current===revision) setState({user, verified:claims.email_verified===true,
          assigned:claims.fireguard_buildings===true,
          reader:claims.fireguard_reader===true && claims.fireguard_stream===session.stream &&
            claims.fireguard_session===session.binding.demo_id})
      } catch { if (current===revision) setError('Unable to confirm your session. Reload to try again.') }
    })
    return ()=>{revision++;stop()}
  },[auth,session])
  if (error) return <p role="alert">{error} <a href={home}>Reload</a></p>
  if (!state) return <p role="status">Checking your account…</p>
  const {user,verified,reader}=state
  const initial = action==='resetPassword'?'reset':action==='verifyEmail'?'verify':'login'
  if (!user || creating || initial!=='login') return <Entry auth={auth} brand={brand} initial={initial} leave={()=>logout(db,session.site)} start={()=>setCreating(true)}
      finish={feedback=>{setCreating(false);setNotice(feedback)}}/>
  if (reader && verified && params.has('viewer')) return operator
  const assigned=verified && state.assigned && vapidKey
  const records=assigned && params.get('buildings')==='1'
  return <div className="account">
    <header className="topbar flex-wrap py-3">{brand}
      {records && <a href={home}>My buildings</a>}
      <Button disabled={leaving} onClick={()=>{
        setLeaving(true)
        setNotice('')
        logout(db,session.site).catch(()=>setError('Could not log out. Reload and try again.')).finally(()=>setLeaving(false))
      }}>{leaving?'Logging out…':'Log out'}</Button>
    </header>
    {records ? <BuildingRecords key={user.uid} db={db} uid={user.uid} assignedSite={session.site} vapidKey={vapidKey}/> :
    <main className="account-content" key={user.uid}>
      {verified ? <>
        <div className="page-head"><div><h1>My buildings</h1><p>{user.displayName || user.email}</p></div></div>
        {reader && <Button asChild><a href={home+'&viewer=1'}>Open session viewer</a></Button>}
        {assigned && <Button asChild><a href={home+'&buildings=1'}>Monitored building and alerts</a></Button>}
        <Memberships user={user} db={db} assigned={!!assigned}/>
      </> : <Verification user={user} notice={notice}/>}
    </main>}
  </div>
}
