import {AppSettings} from './AppSettings';
import {DocZeitBrand} from './DocZeitBrand';
import {t,useLanguage,LanguageSwitch} from './i18n';
import {createContext, useContext, useEffect, useRef, useState} from 'react';
import {Link, Navigate, Outlet, useLocation, useNavigate, useOutletContext} from 'react-router';
import type {Context, User} from './types';

interface Session extends User {expires_at:string; idle_timeout_seconds:number}
export const authApi={
  async request(path:string,body?:unknown):Promise<Session> {
    const response=await fetch(`/api/auth/${path}`,{method:body!==undefined || ['activity','logout'].includes(path)?'POST':'GET',credentials:'same-origin',cache:'no-store',...(body!==undefined?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
    const data=await response.json().catch(()=>null);
    if(!response.ok)throw new Error(typeof data?.detail==='string'?data.detail:'Your session has ended. Sign in again.');
    return data;
  },
};
interface AuthState {user:User|null|undefined; login:(username:string,pin:string)=>Promise<void>; logout:()=>Promise<void>; ended:boolean; logoutError:string}
const AuthContext=createContext<AuthState|undefined>(undefined);
export function useAuth(){const context=useContext(AuthContext);if(!context)throw new Error('Authentication provider missing');return context;}
export function AuthProvider({children}:{children:React.ReactNode}){useLanguage();
  const [session,setSession]=useState<Session|null>(),[ended,setEnded]=useState(false),[remaining,setRemaining]=useState(1800),[logoutError,setLogoutError]=useState('');
  const generation=useRef(0);
  const lastActivity=useRef(0),pending=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
  async function logout(){generation.current++;setSession(null);setEnded(true);setLogoutError('');try{await authApi.request('logout');}catch{setLogoutError('This device is signed out, but the server could not confirm that the session was revoked. Close this browser tab and contact support.');}}
  async function login(username:string,pin:string){const own=++generation.current;const next=await authApi.request('login',{username,pin});if(generation.current===own){setSession(next);setRemaining(next.idle_timeout_seconds);setEnded(false);setLogoutError('');}}
  useEffect(()=>{let active=true;const own=generation.current;authApi.request('me').then(s=>{if(active && own===generation.current)setSession(s);}).catch(()=>{if(active && own===generation.current)setSession(null);});return()=>{active=false;};},[]);
  useEffect(()=>{
    if(!session)return;
    let active=true;
    const own=generation.current;
    async function touch(){lastActivity.current=Date.now();try{const s=await authApi.request('activity');if(active && generation.current===own)setSession(s);}catch{if(active && generation.current===own)void logout();}}
    function activity(){if(Date.now()-lastActivity.current>15000)void touch();else if(!pending.current)pending.current=setTimeout(()=>{pending.current=undefined;void touch();},15000-(Date.now()-lastActivity.current));}
    function expired(){void logout();}
    for(const event of ['pointerdown','keydown','wheel','touchstart'])window.addEventListener(event,activity,{passive:true});
    window.addEventListener('clinical-session-ended',expired);
    const interval=setInterval(()=>{const seconds=Math.ceil((new Date(session.expires_at).getTime()-Date.now())/1000);setRemaining(seconds);if(seconds<=0)void logout();},1000);
    return()=>{active=false;clearInterval(interval);if(pending.current){clearTimeout(pending.current);pending.current=undefined;}for(const event of ['pointerdown','keydown','wheel','touchstart'])window.removeEventListener(event,activity);window.removeEventListener('clinical-session-ended',expired);};
  },[session?.expires_at]);
  return <AuthContext.Provider value={{user:session,login,logout,ended,logoutError}}>{children}{session && remaining<=60 && remaining>0 && <div className="fixed inset-0 z-50 bg-slate-950/50 grid place-items-center p-5"><section className="card max-w-md space-y-4" role="alertdialog" aria-modal="true" aria-labelledby="idle-heading"><h2 id="idle-heading" className="text-xl font-semibold">{t("Your session is about to end")}</h2><p>{t("You will be signed out in")} {remaining} {t("seconds after 30 minutes of inactivity.")}</p><button onClick={()=>void authApi.request('activity').then(s=>{setSession(s);setRemaining(1800);}).catch(()=>void logout())}>{t("Keep working")}</button><button className="secondary ml-3" onClick={()=>void logout()}>{t("Sign out")}</button></section></div>}</AuthContext.Provider>;
}
export function RequireSession({physician=false,coding=false}:{physician?:boolean;coding?:boolean}){useLanguage();
  const {user}=useAuth(),location=useLocation();
  const context=useOutletContext<Context|undefined>();
  if(user===undefined)return <main className="p-8" role="status">{t("Checking session...")}</main>;
  if(!user)return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace/>;
  if(coding && user.can_code!==true && user.role!=='physician')return <main className="p-6"><h1>{t("Coding access required")}</h1></main>;
  if(physician && user.role!=='physician')return <main className="max-w-3xl mx-auto p-6"><section className="card space-y-4"><h1>{t("Physician access required")}</h1><p>{t("The review queue and receiving workstation are available to physicians only.")}</p><Link className="touch-link" to="/home">{t("Go to Home")}</Link></section></main>;
  return <Outlet context={context}/>;
}
export function Login(){useLanguage();
  const {user,login,ended,logoutError}=useAuth(),navigate=useNavigate(),location=useLocation();
  const [username,setUsername]=useState(''),[pin,setPin]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const next=new URLSearchParams(location.search).get('next');const destination=next && /^\/(?:home|scan|capture|queue|drafts|transfers|workstation)(?:\/|$)/.test(next)?next:'/home';
  async function submit(e:React.FormEvent){e.preventDefault();setBusy(true);setError('');try{await login(username,pin);navigate(destination,{replace:true});}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
  if(user)return <Navigate to={destination} replace/>;
  return <main className="doczeit-login"><section className="doczeit-login-card card w-full space-y-5"><div className="flex justify-end gap-2"><LanguageSwitch/><AppSettings/></div><div className="doczeit-login-brand"><DocZeitBrand/><h1 className="sr-only">DocZeit</h1><p className="doczeit-promise">{t("Paper to PC in one click. Verified by doctors, protected by design.")}</p></div><p className="eyebrow">{t("Multi-user scanner workstation")}</p><p>{t("Sign in to scan documents or review a submitted case.")}</p>{ended && <p role="status" className="bg-amber-50 rounded-xl p-3">{t("Your session has ended. Sign in to continue.")}</p>}{logoutError && <p role="alert">{t(logoutError)}</p>}<form className="space-y-4" onSubmit={e=>void submit(e)}><label className="block">{t("Username")}<input className="block w-full mt-2" autoComplete="username" required value={username} onChange={e=>setUsername(e.target.value)}/></label><label className="block">{t("PIN")}<input className="block w-full mt-2" type="password" inputMode="numeric" autoComplete="off" required value={pin} onChange={e=>setPin(e.target.value)}/></label><button className="w-full" disabled={busy}>{busy ? t("Signing in...") : t("Sign in")}</button>{error && <p role="alert">{t(error)}</p>}</form><details className="border-t pt-4"><summary className="cursor-pointer text-sm font-semibold">{t("Demo accounts")}</summary><ul className="text-sm space-y-3 mt-4">{[['mfa.demo','Maria Schmidt','Medical assistant','1111'],['dr.demo','Dr. Demo Clinician','Physician','2222'],['dr.second','Dr. Jonas Weber','Physician','3333']].map(([name,display,role,p])=><li key={name}><button type="button" className="secondary w-full text-left p-3" onClick={()=>{setUsername(name);setPin(p);}}><span className="block">{display} · {t(role)}</span><span className="font-mono text-xs">{name} {t("· PIN")} {p}</span></button></li>)}</ul></details><p className="text-xs text-slate-500">{t("Fictional patients · Demo accounts · No connection to TUM systems")}</p></section></main>;
}
