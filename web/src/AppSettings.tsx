import {useEffect,useRef,useState,useSyncExternalStore} from 'react';
import {Icon} from './Icon';
import {t,useLanguage} from './i18n';

const key='clinical-capture-auto-camera';
function saved(){try{return localStorage.getItem(key)==='true';}catch{return false;}}
let enabled=saved();
const listeners=new Set<()=>void>();
export function setAutoCaptureEnabled(next:boolean){enabled=next;try{localStorage.setItem(key,String(next));}catch{/* Nonclinical preference still works in memory. */}listeners.forEach(listener=>listener());}
export function useAutoCaptureEnabled(){return useSyncExternalStore(listener=>{listeners.add(listener);return()=>{listeners.delete(listener);};},()=>enabled,()=>false);}

export function AppSettings(){
  useLanguage();const auto=useAutoCaptureEnabled(),[open,setOpen]=useState(false);
  const root=useRef<HTMLDivElement>(null),button=useRef<HTMLButtonElement>(null);
  useEffect(()=>{if(!open)return;
    function outside(event:PointerEvent){if(!root.current?.contains(event.target as Node))setOpen(false);}
    function escape(event:KeyboardEvent){if(event.key==='Escape'){setOpen(false);button.current?.focus();}}
    document.addEventListener('pointerdown',outside);document.addEventListener('keydown',escape);
    return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape);};
  },[open]);
  return <div className="app-settings" ref={root}><button ref={button} type="button" className="settings-button secondary" aria-label={t('Settings')} title={t('Settings')} aria-expanded={open} onClick={()=>setOpen(value=>!value)}><Icon name="settings" size={21}/></button>
    {open && <section className="settings-panel" aria-label={t('Camera settings')}><h2>{t('Settings')}</h2><label className="settings-toggle"><input type="checkbox" checked={auto} onChange={event=>setAutoCaptureEnabled(event.target.checked)}/><span>{t('Auto capture (experimental)')}</span></label><p>{t('Off: tap the shutter and keep scanning. On: use the document guide and automatic capture.')}</p><p className="settings-note">{t('Auto capture is still being calibrated. Continuous manual capture is the default.')}</p><button type="button" className="secondary" onClick={()=>{setOpen(false);button.current?.focus();}}>{t('Close')}</button></section>}
  </div>;
}
