import {useSyncExternalStore} from 'react';
import {de} from './de';

export type Language='en'|'de';
const key='clinical-capture-language';
function saved():Language{try{return localStorage.getItem(key)==='de'?'de':'en';}catch{return 'en';}}
let language:Language=saved();
const listeners=new Set<()=>void>();
const subscribe=(listener:()=>void)=>{listeners.add(listener);return()=>{listeners.delete(listener);};};
export function useLanguage(){return useSyncExternalStore(subscribe,()=>language,()=> 'en' as Language);}
export function locale(){return language==='de'?'de-DE':'en-GB';}
export function setLanguage(next:Language){
  language=next;
  // Only a nonclinical preference is persisted. No document or patient data is stored.
  try{localStorage.setItem(key,next);}catch{/* Switching still works in memory. */}
  document.documentElement.lang=next;
  listeners.forEach(listener=>listener());
}
const patterns=Object.keys(de).filter(key=>/\{\w+\}/.test(key)).sort((a,b)=>b.replace(/\{\w+\}/g,'').length-a.replace(/\{\w+\}/g,'').length).map(key=>{
  const names:string[]=[];
  const expression=key.split(/(\{\w+\})/g).map(part=>{
    if(/^\{\w+\}$/.test(part)){names.push(part.slice(1,-1));return '(.*?)';}
    return part.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  }).join('');
  return {key,names,expression:new RegExp('^'+expression+'$')};
});
export function t(message:string|null|undefined,values:Record<string,string|number|null|undefined>={}):string{
  const text=message || '';
  let translated=language==='de'?(de[text] ?? text):text;
  let parameters=values;
  if(language==='de' && !(text in de)){
    for(const pattern of patterns){const found=pattern.expression.exec(text);if(!found)continue;
      translated=de[pattern.key];parameters={...Object.fromEntries(pattern.names.map((name,n)=>[name,found[n+1]])),...values};
      if(pattern.key==='Enter {0} or mark it Not stated.')parameters['0']=t(String(parameters['0']));
      break;
    }
  }
  // Parameter values are never translated: names, quotes and doses remain exact.
  return translated.replace(/\{(\w+)\}/g,(match,key)=>Object.prototype.hasOwnProperty.call(parameters,key)?String(parameters[key] ?? ''):match);
}
if(typeof document!=='undefined')document.documentElement.lang=language;

export function LanguageSwitch(){
  const current=useLanguage();
  return <label className="language-switch"><span>{current==='de'?'Sprache':'Language'}</span><select aria-label="Language / Sprache" value={current} onChange={event=>setLanguage(event.target.value as Language)}><option value="en">English</option><option value="de">Deutsch</option></select></label>;
}
