import {t,useLanguage} from './i18n';
import {useState} from 'react';
import {api} from './api';
import type {SelectedPatient} from './types';

export function NewPatientForm({onCreated,onCancel}:{onCreated:(patient:SelectedPatient)=>void;onCancel:()=>void}){useLanguage();
  const [given,setGiven]=useState(''),[family,setFamily]=useState(''),[dob,setDob]=useState('');
  const [number,setNumber]=useState(''),[caseNumber,setCaseNumber]=useState(''),[ward,setWard]=useState('');
  const [requestId]=useState(()=>crypto.randomUUID());
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  async function save(e:React.FormEvent){
    e.preventDefault();setBusy(true);setError('');
    try{onCreated(await api.createPatient({given_name:given.trim(),family_name:family.trim(),birth_date:dob,patient_number:number.trim() || undefined,case_number:caseNumber.trim() || undefined,ward:ward.trim() || undefined,request_id:requestId}));}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <section className="card space-y-5" aria-labelledby="new-patient-heading"><div><p className="eyebrow">{t("Fresh capture")}</p><h2 id="new-patient-heading" className="text-xl font-semibold">{t("New patient")}</h2><p className="mt-2 text-sm text-slate-600">{t("Enter the patient's details exactly as shown on the document. This creates a patient and an active case in the test FHIR server.")}</p></div><form onSubmit={e=>void save(e)} className="space-y-4"><fieldset disabled={busy} className="space-y-4"><div className="grid sm:grid-cols-2 gap-4"><label className="block">{t("Given name(s)")}<input className="block w-full mt-2" required maxLength={120} autoComplete="off" value={given} onChange={e=>setGiven(e.target.value)}/></label><label className="block">{t("Family name")}<input className="block w-full mt-2" required maxLength={120} autoComplete="off" value={family} onChange={e=>setFamily(e.target.value)}/></label></div><label className="block">{t("Birth date")}<input className="block w-full mt-2" type="date" required max={new Date().toISOString().slice(0,10)} value={dob} onChange={e=>setDob(e.target.value)}/></label><label className="block">{t("Patient number (optional)")}<input className="block w-full mt-2" maxLength={100} autoComplete="off" placeholder={t("Generated automatically if blank")} value={number} onChange={e=>setNumber(e.target.value)}/></label><label className="block">{t("Case number (optional)")}<input className="block w-full mt-2" maxLength={100} autoComplete="off" placeholder={t("Generated automatically if blank")} value={caseNumber} onChange={e=>setCaseNumber(e.target.value)}/></label><label className="block">{t("Ward (optional)")}<input className="block w-full mt-2" maxLength={120} autoComplete="off" value={ward} onChange={e=>setWard(e.target.value)}/></label><div className="flex flex-wrap gap-3 pt-2"><button type="submit" disabled={!given.trim() || !family.trim() || !dob}>{busy ? t("Saving patient...") : t("Save patient")}</button><button type="button" className="secondary" onClick={onCancel}>{t("Cancel")}</button></div></fieldset>{error && <p role="alert">{t(error)}</p>}</form></section>;
}
