import {t,useLanguage,locale} from './i18n';
import {useEffect, useState} from 'react';
import {Link, useNavigate} from 'react-router';
import {api} from './api';
import {useAuth} from './Auth';
import {NewPatientForm} from './NewPatientForm';
import type {CaseSummary, SelectedPatient} from './types';

function birthDate(value: string) {
  return new Date(`${value}T12:00:00`).toLocaleDateString(locale());
}

function statusLabel(status: CaseSummary['status']) {
  return t(status.replaceAll('_', ' '));
}

function resumePath(item: CaseSummary, role?: string) {
  if (item.status === 'capturing') return `/capture/${item.id}/pages`;
  if (item.status === 'processing') return `/capture/${item.id}/processing`;
  if (item.status === 'awaiting_review') return `/capture/${item.id}/submitted`;
  if (item.status === 'transferred') return `/capture/${item.id}/done`;
  if (item.status === 'approved') return `/capture/${item.id}/${role === 'mfa' ? 'overview' : 'summary'}`;
  return `/capture/${item.id}/overview`;
}

export function Home() {useLanguage();
  const {user} = useAuth();
  const [drafts, setDrafts] = useState<CaseSummary[]>([]);
  const [transfers, setTransfers] = useState<CaseSummary[]>([]);
  const [queue, setQueue] = useState<CaseSummary[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    const requests = [api.cases('drafts'), api.cases('transfers')];
    if (user?.role === 'physician') requests.push(api.queue());
    Promise.all(requests).then(([d, t, q = []]) => {
      if (active) {setDrafts(d); setTransfers(t); setQueue(q);}
    }).catch(e => {if (active) setError((e as Error).message);});
    return () => {active = false;};
  }, [user?.role]);
  return <section className="space-y-6">
    <div><p className="eyebrow">Clinical Capture</p><h1>{t("Welcome,")} {user?.display_name}</h1><p className="mt-2 text-slate-600">{t("Your")} {user?.role === 'mfa' ? t("medical assistant") : t("physician")} {t("workspace")}</p></div>
    {error && <p role="alert">{t(error)}</p>}
    <div className="grid gap-4 sm:grid-cols-2">
      <Link to="/scan/patient" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">{t("Scan new document")}</span><span className="text-sm text-slate-600">{t("Search and confirm the patient before capturing pages.")}</span></Link>
      <Link to="/drafts" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">{t("My drafts")} <span className="chip bg-teal-50 text-clinical">{drafts.length}</span></span><span className="text-sm text-slate-600">{t("Continue your unfinished cases.")}</span></Link>
      {user?.role === 'physician' && <Link to="/queue" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">{t("Review queue")} <span className="chip bg-teal-50 text-clinical">{queue.length}</span></span><span className="text-sm text-slate-600">{t("Review cases submitted by medical assistants.")}</span></Link>}
      <Link to="/transfers" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">{t("Recent transfers")} <span className="chip bg-teal-50 text-clinical">{transfers.length}</span></span><span className="text-sm text-slate-600">{t("Open transferred cases and receipts.")}</span></Link>
    </div>
  </section>;
}

export function PatientSearch() {useLanguage();
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [patients, setPatients] = useState<SelectedPatient[]>([]);
  const [selected, setSelected] = useState<SelectedPatient>();
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      setLoading(true);
      api.patients(query).then(result => {if (active) {setPatients(result); setError('');}})
        .catch(e => {if (active) setError((e as Error).message);})
        .finally(() => {if (active) setLoading(false);});
    }, 250);
    return () => {active = false; clearTimeout(timer);};
  }, [query]);
  async function confirmPatient() {
    if (!selected) return;
    setBusy(true); setError('');
    try {
      const created = await api.createCase(selected.id, selected.encounter_id);
      navigate(`/capture/${created.id}/pages`);
    } catch (e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  return <section className="space-y-5">
    <div className="flex flex-wrap justify-between items-start gap-4"><div><p className="eyebrow">{t("New capture")}</p><h1>{t("Find a patient")}</h1><p className="mt-2 text-slate-600">{t("Search by name, birth date (dd.mm.yyyy), patient number or case number.")}</p></div>{!creating && <button onClick={()=>{setSelected(undefined);setCreating(true);setError('');}}>{t("New patient")}</button>}</div>
    {creating ? <NewPatientForm onCancel={()=>setCreating(false)} onCreated={patient=>{setCreating(false);setSelected(patient);setError('');}}/> : <>
    <label className="block font-medium">{t("Patient search")}<input className="mt-2 w-full" value={query} onChange={e => {setSelected(undefined); setQuery(e.target.value);}} maxLength={200} autoComplete="off" placeholder={t("e.g. Erika Mustermann")}/></label>
    {error && <p role="alert">{t(error)}</p>}
    {selected ? <section className="card space-y-4" aria-label={t("Confirm patient")}>
      <h2 className="text-xl font-semibold">{t("Scan documents for this patient?")}</h2>
      <PatientDetails patient={selected}/>
      <div className="flex flex-wrap gap-3"><button disabled={busy} onClick={() => void confirmPatient()}>{busy ? t("Creating case…") : t("Confirm patient")}</button><button className="secondary" disabled={busy} onClick={() => setSelected(undefined)}>{t("Choose another patient")}</button></div>
    </section> : <>
      {loading && <p role="status">{t("Searching patients…")}</p>}
      {!loading && !error && patients.length === 0 && <section className="card space-y-3"><p className="text-slate-600">{t("No active patients found. Check the spelling or create a new patient to start scanning.")}</p><button onClick={()=>setCreating(true)}>{t("Create new patient")}</button></section>}
      <ul className="grid gap-3">{patients.map(patient => <li key={`${patient.id}/${patient.encounter_id}`}><button type="button" className="card w-full text-left text-slate-800" onClick={() => setSelected(patient)}><PatientDetails patient={patient}/><span className="mt-4 inline-block text-clinical">{t("Select patient →")}</span></button></li>)}</ul>
    </>}
    </>}
  </section>;
}

function PatientDetails({patient}: {patient: SelectedPatient}) {useLanguage();
  return <div><p className="text-lg font-semibold">{patient.name}</p><dl className="mt-3 grid grid-cols-2 gap-3 text-left sm:grid-cols-3"><div><dt>{t("Birth date")}</dt><dd className="text-sm">{birthDate(patient.birthDate)}</dd></div><div><dt>{t("Patient number")}</dt><dd className="text-sm">{patient.patient_number}</dd></div><div><dt>{t("Case number")}</dt><dd className="text-sm">{patient.case_number}</dd></div><div><dt>{t("Ward")}</dt><dd className="text-sm">{patient.ward || t("Not stated")}</dd></div></dl></div>;
}

export function CaseList({kind}: {kind: 'drafts' | 'transfers'}) {useLanguage();
  const {user} = useAuth();
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    api.cases(kind).then(result => {if (active) setCases(result);}).catch(e => {if (active) setError((e as Error).message);});
    return () => {active = false;};
  }, [kind]);
  return <section className="space-y-5"><div><p className="eyebrow">{kind === 'drafts' ? t("Your work") : t("Completed work")}</p><h1>{kind === 'drafts' ? t("My drafts") : t("Recent transfers")}</h1></div>
    {error && <p role="alert">{t(error)}</p>}
    {!error && cases.length === 0 && <p className="card text-slate-600">{kind === 'drafts' ? t("You have no unfinished cases.") : t("You have no transferred cases yet.")}</p>}
    <ul className="space-y-3">{cases.map(item => <li key={item.id} className="card space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-lg font-semibold">{item.patient.name}</h2><p className="text-sm text-slate-600">{item.patient.case_number} · {item.patient.ward || t("Ward not stated")}</p></div><span className="chip bg-slate-100 capitalize">{statusLabel(item.status)}</span></div>
      <p className="text-sm text-slate-600">{item.page_count} {t("pages ·")} {item.item_count} {t("items ·")} {item.blocked_count} {t("blocked · Started")} {new Date(item.created_at).toLocaleString(locale())}</p>
      {kind === 'transfers' ? <div className="space-y-2 text-sm"><p className={`delivery-status ${item.delivery_status || "delivered"}`}>{item.delivery_status==='sending' ? t("Sending to KIS intake") : item.delivery_status==='failed' ? t("Delivery failed") : t("Delivered to KIS intake")}</p>{item.delivery_error && <p role="alert">{item.delivery_error}</p>}{item.delivery_status==='failed' && <Link className="touch-link" to={`/capture/${item.id}/done`}>{t("Retry")}</Link>}<p>{t("Transferred")} {item.transfer_ack ? new Date(item.transfer_ack.server_time || item.transfer_ack.received_at).toLocaleString(locale()) : t("Time not recorded")}</p><p>{t("Transfer ID:")} <span className="font-mono break-all">{item.transfer_ack?.transfer_id || t("Not recorded")}</span></p><p>{t("Approved by")} {item.approved_by?.display_name || t("Not recorded")} · {item.transfer_ack?.created.length ?? 0} {t("resources")}</p><Link className="primary-link" to={`/capture/${item.id}/done`}>{t("View summary")}</Link></div> : <Link className="primary-link" to={resumePath(item,user?.role)}>{t("Resume")}</Link>}
    </li>)}</ul>
  </section>;
}

export function ReviewQueue() {useLanguage();
  const navigate = useNavigate();
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    let active=true;let timer:ReturnType<typeof setTimeout>;
    async function refresh(){
      try{const result=await api.queue();if(active){setCases(result);setError('');}}
      catch(e){if(active)setError((e as Error).message);}
      finally{if(active)timer=setTimeout(()=>void refresh(),5000);}
    }
    void refresh();return()=>{active=false;clearTimeout(timer);};
  }, []);
  async function open(item: CaseSummary) {
    setBusy(item.id); setError('');
    try {
      await api.claim(item.id);
      navigate(`/capture/${item.id}/overview`);
    } catch (e) {
      const message = (e as Error).message;
      if (message.includes('in review')) navigate(`/capture/${item.id}/overview`, {state: {readOnlyNotice: message}});
      else setError(message);
    } finally {setBusy('');}
  }
  return <section className="space-y-5"><div><p className="eyebrow">{t("Physician workspace")}</p><h1>{t("Review queue")}</h1><p className="mt-2 text-slate-600">{t("Oldest submissions appear first. Cases being reviewed by another physician open read-only.")}</p></div>
    {error && <p role="alert">{t(error)}</p>}
    {!error && cases.length === 0 && <p className="card text-slate-600">{t("No cases are awaiting review.")}</p>}
    <ul className="space-y-3">{cases.map(item => <li key={item.id} className="card space-y-4">
      <div className="flex flex-wrap justify-between gap-3"><div><h2 className="text-lg font-semibold">{item.patient.name}</h2><p className="text-sm text-slate-600">{item.patient.case_number} · {item.patient.ward || t("Ward not stated")}</p></div><span className="chip bg-amber-50 text-amber-900">{item.status === 'in_review' ? t("In review by {0}",{"0":item.reviewed_by?.display_name || t("physician")}) : t("Awaiting review")}</span></div>
      <p>{item.page_count} {t("pages ·")} {item.item_count} {t("items ·")} {item.blocked_count} {t("blocked")}</p>
      <p className="text-sm text-slate-600">{t("Submitted by")} {item.submitted_by?.display_name || t("Not recorded")} {t("· Waiting")} {waiting(item.submitted_at)}</p>
      <button disabled={busy === item.id} onClick={() => void open(item)}>{busy === item.id ? t("Opening…") : item.status === 'in_review' ? t("Open case") : t("Review case")}</button>
    </li>)}</ul>
  </section>;
}

function waiting(value: string | null) {
  if (!value) return 'time unavailable';
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return `${hours} hr ${minutes % 60} min`;
}
