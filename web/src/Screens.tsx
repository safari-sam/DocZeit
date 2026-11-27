import {useEffect, useState} from 'react';
import {Link, useNavigate} from 'react-router';
import {api} from './api';
import {useAuth} from './Auth';
import {NewPatientForm} from './NewPatientForm';
import type {CaseSummary, SelectedPatient} from './types';

function birthDate(value: string) {
  return new Date(`${value}T12:00:00`).toLocaleDateString('en-GB');
}

function statusLabel(status: CaseSummary['status']) {
  return status.replaceAll('_', ' ');
}

function resumePath(item: CaseSummary, role?: string) {
  if (item.status === 'capturing') return `/capture/${item.id}/pages`;
  if (item.status === 'processing') return `/capture/${item.id}/processing`;
  if (item.status === 'awaiting_review') return `/capture/${item.id}/submitted`;
  if (item.status === 'transferred') return `/capture/${item.id}/done`;
  if (item.status === 'approved') return `/capture/${item.id}/${role === 'mfa' ? 'overview' : 'summary'}`;
  return `/capture/${item.id}/overview`;
}

export function Home() {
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
    <div><p className="eyebrow">Clinical Capture</p><h1>Welcome, {user?.display_name}</h1><p className="mt-2 text-slate-600">Your {user?.role === 'mfa' ? 'medical assistant' : 'physician'} workspace</p></div>
    {error && <p role="alert">{error}</p>}
    <div className="grid gap-4 sm:grid-cols-2">
      <Link to="/scan/patient" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">Scan new document</span><span className="text-sm text-slate-600">Search and confirm the patient before capturing pages.</span></Link>
      <Link to="/drafts" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">My drafts <span className="chip bg-teal-50 text-clinical">{drafts.length}</span></span><span className="text-sm text-slate-600">Continue your unfinished cases.</span></Link>
      {user?.role === 'physician' && <Link to="/queue" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">Review queue <span className="chip bg-teal-50 text-clinical">{queue.length}</span></span><span className="text-sm text-slate-600">Review cases submitted by medical assistants.</span></Link>}
      <Link to="/transfers" className="card flex min-h-40 flex-col justify-between no-underline"><span className="text-xl font-semibold text-slate-900">Recent transfers <span className="chip bg-teal-50 text-clinical">{transfers.length}</span></span><span className="text-sm text-slate-600">Open transferred cases and receipts.</span></Link>
    </div>
  </section>;
}

export function PatientSearch() {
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
    <div className="flex flex-wrap justify-between items-start gap-4"><div><p className="eyebrow">New capture</p><h1>Find a patient</h1><p className="mt-2 text-slate-600">Search by name, birth date (dd.mm.yyyy), patient number or case number.</p></div>{!creating && <button onClick={()=>{setSelected(undefined);setCreating(true);setError('');}}>New patient</button>}</div>
    {creating ? <NewPatientForm onCancel={()=>setCreating(false)} onCreated={patient=>{setCreating(false);setSelected(patient);setError('');}}/> : <>
    <label className="block font-medium">Patient search<input className="mt-2 w-full" value={query} onChange={e => {setSelected(undefined); setQuery(e.target.value);}} maxLength={200} autoComplete="off" placeholder="e.g. Erika Mustermann"/></label>
    {error && <p role="alert">{error}</p>}
    {selected ? <section className="card space-y-4" aria-label="Confirm patient">
      <h2 className="text-xl font-semibold">Scan documents for this patient?</h2>
      <PatientDetails patient={selected}/>
      <div className="flex flex-wrap gap-3"><button disabled={busy} onClick={() => void confirmPatient()}>{busy ? 'Creating case…' : 'Confirm patient'}</button><button className="secondary" disabled={busy} onClick={() => setSelected(undefined)}>Choose another patient</button></div>
    </section> : <>
      {loading && <p role="status">Searching patients…</p>}
      {!loading && !error && patients.length === 0 && <section className="card space-y-3"><p className="text-slate-600">No active patients found. Check the spelling or create a new patient to start scanning.</p><button onClick={()=>setCreating(true)}>Create new patient</button></section>}
      <ul className="grid gap-3">{patients.map(patient => <li key={`${patient.id}/${patient.encounter_id}`}><button type="button" className="card w-full text-left text-slate-800" onClick={() => setSelected(patient)}><PatientDetails patient={patient}/><span className="mt-4 inline-block text-clinical">Select patient →</span></button></li>)}</ul>
    </>}
    </>}
  </section>;
}

function PatientDetails({patient}: {patient: SelectedPatient}) {
  return <div><p className="text-lg font-semibold">{patient.name}</p><dl className="mt-3 grid grid-cols-2 gap-3 text-left sm:grid-cols-3"><div><dt>Birth date</dt><dd className="text-sm">{birthDate(patient.birthDate)}</dd></div><div><dt>Patient number</dt><dd className="text-sm">{patient.patient_number}</dd></div><div><dt>Case number</dt><dd className="text-sm">{patient.case_number}</dd></div><div><dt>Ward</dt><dd className="text-sm">{patient.ward || 'Not stated'}</dd></div></dl></div>;
}

export function CaseList({kind}: {kind: 'drafts' | 'transfers'}) {
  const {user} = useAuth();
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    api.cases(kind).then(result => {if (active) setCases(result);}).catch(e => {if (active) setError((e as Error).message);});
    return () => {active = false;};
  }, [kind]);
  return <section className="space-y-5"><div><p className="eyebrow">{kind === 'drafts' ? 'Your work' : 'Completed work'}</p><h1>{kind === 'drafts' ? 'My drafts' : 'Recent transfers'}</h1></div>
    {error && <p role="alert">{error}</p>}
    {!error && cases.length === 0 && <p className="card text-slate-600">{kind === 'drafts' ? 'You have no unfinished cases.' : 'You have no transferred cases yet.'}</p>}
    <ul className="space-y-3">{cases.map(item => <li key={item.id} className="card space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-lg font-semibold">{item.patient.name}</h2><p className="text-sm text-slate-600">{item.patient.case_number} · {item.patient.ward || 'Ward not stated'}</p></div><span className="chip bg-slate-100 capitalize">{statusLabel(item.status)}</span></div>
      <p className="text-sm text-slate-600">{item.page_count} pages · {item.item_count} items · {item.blocked_count} blocked · Started {new Date(item.created_at).toLocaleString('en-GB')}</p>
      {kind === 'transfers' ? <div className="space-y-2 text-sm"><p className={`delivery-status ${item.delivery_status || 'delivered'}`}>{item.delivery_status==='sending'?'Sending to KIS intake':item.delivery_status==='failed'?'Delivery failed':'Delivered to KIS intake'}</p>{item.delivery_error && <p role="alert">{item.delivery_error}</p>}{item.delivery_status==='failed' && <Link className="touch-link" to={`/capture/${item.id}/done`}>Retry</Link>}<p>Transferred {item.transfer_ack ? new Date(item.transfer_ack.server_time || item.transfer_ack.received_at).toLocaleString('en-GB') : 'Time not recorded'}</p><p>Transfer ID: <span className="font-mono break-all">{item.transfer_ack?.transfer_id || 'Not recorded'}</span></p><p>Approved by {item.approved_by?.display_name || 'Not recorded'} · {item.transfer_ack?.created.length ?? 0} resources</p><Link className="primary-link" to={`/capture/${item.id}/done`}>View summary</Link></div> : <Link className="primary-link" to={resumePath(item,user?.role)}>Resume</Link>}
    </li>)}</ul>
  </section>;
}

export function ReviewQueue() {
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
  return <section className="space-y-5"><div><p className="eyebrow">Physician workspace</p><h1>Review queue</h1><p className="mt-2 text-slate-600">Oldest submissions appear first. Cases being reviewed by another physician open read-only.</p></div>
    {error && <p role="alert">{error}</p>}
    {!error && cases.length === 0 && <p className="card text-slate-600">No cases are awaiting review.</p>}
    <ul className="space-y-3">{cases.map(item => <li key={item.id} className="card space-y-4">
      <div className="flex flex-wrap justify-between gap-3"><div><h2 className="text-lg font-semibold">{item.patient.name}</h2><p className="text-sm text-slate-600">{item.patient.case_number} · {item.patient.ward || 'Ward not stated'}</p></div><span className="chip bg-amber-50 text-amber-900">{item.status === 'in_review' ? `In review by ${item.reviewed_by?.display_name || 'physician'}` : 'Awaiting review'}</span></div>
      <p>{item.page_count} pages · {item.item_count} items · {item.blocked_count} blocked</p>
      <p className="text-sm text-slate-600">Submitted by {item.submitted_by?.display_name || 'Not recorded'} · Waiting {waiting(item.submitted_at)}</p>
      <button disabled={busy === item.id} onClick={() => void open(item)}>{busy === item.id ? 'Opening…' : item.status === 'in_review' ? 'Open case' : 'Review case'}</button>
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
