import {useEffect, useRef, useState} from 'react';
import {Link, Navigate, Outlet, useNavigate, useParams} from 'react-router';
import {workstationApi as api, WorkstationError} from './workstationApi';
import type {HospitalCondition, HospitalDocument, HospitalImport, HospitalMedication, HospitalPatient, HospitalRow, Practitioner} from './workstationApi';
import {useAuth} from './Auth';

const notice = 'Simulated hospital workstation - test FHIR server, not connected to TUM systems';
const value = (text: string | null | undefined) => text || 'Not stated';
const dateTime = (text: string | null | undefined) => text ? new Date(text).toLocaleString('en-GB') : 'Not recorded';
const birthDate = (text: string | null) => text ? new Date(`${text}T12:00:00`).toLocaleDateString('en-GB') : 'Not stated';
const certainty: Record<string,string> = {G:'Confirmed (G)',V:'Suspected (V)',Z:'History (Z)',A:'Excluded (A)'};
const times: Record<string,string> = {MORN:'Morning',NOON:'Noon',EVE:'Evening',NIGHT:'Night'};
const statuses: Record<string,string> = {active:'Active',stopped:'Stopped',unknown:'Unknown',completed:'Completed','not-taken':'Not taken','on-hold':'On hold','entered-in-error':'Entered in error',intended:'Intended'};
export const timingSummary = (row: HospitalMedication) => row.timing.map(t => `${times[t.when] || t.when}: ${t.value}${t.unit ? ` ${t.unit}` : ''}`).join(' · ') || 'Not stated';
function isRecent(time: string | null | undefined) {const age=Date.now()-new Date(time || '').getTime(); return age>=0 && age<10*60*1000;}
function isNew(row: HospitalRow) {return row.source.imported && isRecent(row.source.received_at || row.source.confirmed_at);}

function Frame({practitioner, onSignOut, children}: {practitioner?: Practitioner; onSignOut?: () => void; children: React.ReactNode}) {
  return <div className="hospital-shell"><div className="hospital-warning"><span aria-hidden="true">●</span>{notice}</div><header className="hospital-header"><Link className="hospital-brand" to="/workstation"><span className="hospital-mark" aria-hidden="true">+</span><span>Clinical workstation<small>Receiving hospital · Demo KIS</small></span></Link><div className="flex items-center gap-5"><Link className="text-sm" to="/workstation/intake">Incoming documents</Link><Link className="text-sm" to="/scan/patient">Phone capture</Link>{practitioner && <><div className="hospital-user"><span className="hospital-avatar" aria-hidden="true">DC</span><span>{practitioner.name}<small>Signed in · Physician</small></span></div><button className="secondary" onClick={onSignOut}>Sign out</button></>}</div></header>{children}</div>;
}

export function WorkstationLogin() {
  return <Navigate to="/login?next=%2Fworkstation" replace/>;
}

export function WorkstationLayout() {
  const navigate = useNavigate();
  const {user, logout} = useAuth();
  if (!user || (user.role !== 'physician' && !user.can_code)) return <Navigate to="/login?next=%2Fworkstation" replace/>;
  const practitioner = {id: user.practitioner_id, name: user.display_name};
  return <Frame practitioner={practitioner} onSignOut={() => void logout().then(() => navigate('/login',{replace:true}))}><Outlet/></Frame>;
}

function useHospitalError() {
  const navigate = useNavigate();
  const [error,setError] = useState('');
  function fail(e: unknown) {if (e instanceof WorkstationError && e.status===401) {window.dispatchEvent(new Event('clinical-session-ended')); navigate('/login?next=%2Fworkstation',{replace:true});} else setError((e as Error).message);}
  return {error,setError,fail};
}

export function WorkstationPatients() {
  const [patients,setPatients] = useState<HospitalPatient[]>();
  const [search,setSearch] = useState(''), [birth,setBirth] = useState(''), [number,setNumber] = useState('');
  const [attempt,setAttempt] = useState(0), [loading,setLoading] = useState(true);
  const {error,setError,fail} = useHospitalError();
  useEffect(() => {let active=true; setLoading(true); const timer=setTimeout(() => {api.patients(search,birth,number).then(result=>{if (active) {setPatients(result);setError('');}}).catch(e=>{if(active)fail(e);}).finally(()=>{if(active)setLoading(false);});},250); return()=>{active=false;clearTimeout(timer);};},[search,birth,number,attempt]);
  return <main className="hospital-content space-y-6"><div className="flex justify-between items-start gap-4"><div><p className="eyebrow">Test FHIR server</p><h1>Patients</h1><p className="text-slate-500 mt-2">Select a patient to review received clinical information.</p></div><button className="secondary" onClick={()=>setAttempt(a=>a+1)}>Refresh patients</button></div><section className="card space-y-5"><div className="grid md:grid-cols-3 gap-4"><label>Patient name<input className="mt-2 w-full" value={search} maxLength={200} onChange={e=>setSearch(e.target.value)} placeholder="Search patients"/></label><label>Birth date<input className="mt-2 w-full" type="date" value={birth} onChange={e=>setBirth(e.target.value)}/></label><label>Patient number<input className="mt-2 w-full" maxLength={200} value={number} onChange={e=>setNumber(e.target.value)} placeholder="Patient number"/></label></div>{error && <p role="alert">{error}</p>}{loading && <p role="status">Loading patients from FHIR...</p>}{!loading && patients?.length===0 && <Empty text="No patients match your search. The demo patient appears once the test FHIR server has been seeded."/>}<div className="hospital-table-scroll"><table className="hospital-table"><thead><tr><th>Patient</th><th>Birth date</th><th>Patient number</th><th>Case number</th><th/></tr></thead><tbody>{patients?.map(p=><tr key={p.id}><td><Link className="font-semibold" to={`/workstation/patients/${p.id}`}>{p.name}</Link></td><td>{birthDate(p.birth_date)}</td><td>{value(p.patient_number)}</td><td>{p.case_numbers.join(', ') || 'Not stated'}</td><td><Link className="touch-link" to={`/workstation/patients/${p.id}`}>Open chart →</Link></td></tr>)}</tbody></table></div></section></main>;
}

function Empty({text}: {text?: string}) {return <div className="hospital-empty"><span className="hospital-empty-icon" aria-hidden="true">↥</span><h2>No imported data yet</h2><p>{text || 'Capture, review and transfer a fictional document from the phone. New records will appear here automatically after they reach the test FHIR server.'}</p></div>;}

interface Chart {patient: HospitalPatient; imports: HospitalImport[]; medications: HospitalMedication[]; conditions: HospitalCondition[]; documents: HospitalDocument[]}
export function WorkstationChart() {
  const {pid=''} = useParams();
  return <PatientChart key={pid} pid={pid}/>;
}
function PatientChart({pid}: {pid: string}) {
  const [chart,setChart] = useState<Chart>();
  const [tab,setTab] = useState<'medications'|'conditions'|'documents'>('medications');
  const [selected,setSelected] = useState<HospitalRow>();
  const [filter,setFilter] = useState<string | null>(null);
  const [updated,setUpdated] = useState(''), [copyStatus,setCopyStatus] = useState('');
  const [refreshing,setRefreshing] = useState(false), [attempt,setAttempt] = useState(0);
  const {error,setError,fail} = useHospitalError();
  const latestRequest = useRef(0);
  useEffect(() => {
    let active=true; let timer: ReturnType<typeof setTimeout>;
    const requestId=++latestRequest.current;
    async function refresh() {
      setRefreshing(true);
      try {
        const [patient,imports,medications,conditions,documents] = await Promise.all([api.patient(pid),api.imports(pid),api.medications(pid),api.conditions(pid),api.documents(pid)]);
        if (active && requestId===latestRequest.current) {setChart({patient,imports,medications,conditions,documents}); setUpdated(new Date().toLocaleTimeString('en-GB'));setError('');}
      } catch(e) {if(active)fail(e);} finally {if(active) {setRefreshing(false); timer=setTimeout(()=>void refresh(),5000);}}
    }
    void refresh();
    return()=>{active=false;clearTimeout(timer);};
  },[pid,attempt]);
  async function copy() {
    if (!chart) return;
    const lines = ['Medications',...chart.medications.map(m=>`- ${value(m.name)}; strength: ${value(m.strength)}; schema: ${value(m.schema)}; route: ${value(m.route)}; status: ${statuses[m.status] || m.status}`),'','Diagnoses',...chart.conditions.map(d=>`- ${value(d.text)}${d.code ? `; ICD-10-GM: ${d.code}${d.display ? ` - ${d.display}` : ''}` : ''}; ${certainty[d.certainty || ''] || 'Certainty not stated'}`)];
    try {await navigator.clipboard.writeText(lines.join('\n'));setCopyStatus('Summary copied');} catch {setCopyStatus('Clipboard access was refused. Allow clipboard access and retry.');}
  }
  const selectedCurrent = selected && chart ? [...chart.medications,...chart.conditions,...chart.documents].find(row=>row.resource_type===selected.resource_type && row.id===selected.id) || selected : selected;
  if (!chart) return <main className="hospital-content"><Link to="/workstation">← Patients</Link><h1>Patient chart</h1><p role={error?'alert':'status'}>{error || 'Loading chart from the test FHIR server...'}</p>{error && <button className="secondary mt-4" onClick={()=>setAttempt(a=>a+1)}>Retry</button>}</main>;
  const p=chart.patient;
  const filtered=<T extends HospitalRow,>(rows: T[]) => filter ? rows.filter(row=>row.source.transfer_id===filter) : rows;
  const rows=filtered<HospitalRow>(chart[tab]);
  return <main className={`hospital-content ${selectedCurrent ? 'has-source-panel' : ''}`}><div className="hospital-breadcrumb"><Link to="/workstation">Patients</Link><span>/</span><span>Patient chart</span></div><section className="hospital-patient" aria-label="Patient banner"><div className="flex items-center gap-4"><span className="hospital-patient-avatar" aria-hidden="true">{p.name.split(' ').map(n=>n[0]).slice(0,2).join('')}</span><div><p className="eyebrow">Selected patient</p><h1>{p.name}</h1></div></div><dl className="hospital-patient-details"><div><dt>Birth date</dt><dd>{birthDate(p.birth_date)}</dd></div><div><dt>Patient number</dt><dd>{value(p.patient_number)}</dd></div><div><dt>Case number</dt><dd>{p.case_numbers.join(', ') || 'Not stated'}</dd></div></dl></section>
    <p className="intake-awaiting-banner"><Link to={`/workstation/intake?patient=${pid}`}>{p.awaiting_coding || 0} documents awaiting coding</Link></p><div className="hospital-chart-heading"><div><h2>Received clinical information</h2><p><span className={`hospital-live-dot ${error?'offline':''}`}/>{error ? 'Connection interrupted' : 'Live from test FHIR server'} · Refreshes every 5 seconds{updated && ` · Updated ${updated}`}</p></div><div className="flex flex-wrap gap-2"><button className="secondary" disabled={refreshing} onClick={()=>setAttempt(a=>a+1)}>{refreshing?'Refreshing...':'Refresh'}</button><button className="secondary" onClick={()=>void copy()}>Copy summary</button>{chart.imports[0] && <a className="hospital-download" href={api.bundleUrl(pid,chart.imports[0].id)} download>Download FHIR bundle (JSON)</a>}</div></div>{copyStatus && <p className="my-3 text-sm" role="status">{copyStatus}</p>}{error && <p className="mb-4" role="alert">{error} Displaying the last successful FHIR response.</p>}
    <div className="hospital-chart-grid"><aside className="hospital-imports"><div className="flex items-center justify-between"><h2>Imports</h2><span className="hospital-count">{chart.imports.length}</span></div><p className="text-xs text-slate-500 mt-2 mb-5">Confirmed transfers · newest first</p>{chart.imports.length ? <><button className={`hospital-import-all ${!filter?'selected':''}`} onClick={()=>setFilter(null)}>All imports</button><ul className="space-y-3 mt-3">{chart.imports.map(item=><li key={item.id}><button className={`hospital-import-card ${filter===item.transfer_id?'selected':''}`} onClick={()=>setFilter(item.transfer_id)}><div className="flex justify-between gap-2"><strong>{dateTime(item.received_at || item.confirmed_at)}</strong>{isRecent(item.received_at || item.confirmed_at) && <span className="hospital-new">NEW</span>}</div><p className="mt-2">{value(item.confirmed_by)}</p><p className="text-xs text-slate-500 mt-2 break-all">{item.transfer_id}</p><p className="text-xs mt-3">{item.counts.MedicationStatement || 0} medications · {item.counts.Condition || 0} diagnoses</p><p className="text-xs text-slate-500 mt-1">{item.resource_count} FHIR resources</p></button></li>)}</ul></> : <p className="text-sm text-slate-500">No confirmed imports on the test FHIR server.</p>}</aside>
      <section className="hospital-records"><div className="hospital-tabs" role="tablist" aria-label="Clinical information">{(['medications','conditions','documents'] as const).map(key=><button key={key} role="tab" id={`tab-${key}`} aria-controls="clinical-panel" aria-selected={tab===key} onClick={()=>{setTab(key);setSelected(undefined);}}>{key==='conditions'?'Diagnoses':key==='medications'?'Medications':'Documents'}<span>{chart[key].length}</span></button>)}</div><div id="clinical-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>{filter && <div className="hospital-filter">Showing selected import<button onClick={()=>setFilter(null)}>Show all</button></div>}{rows.length===0 ? <Empty text={filter?'This import has no records in this tab. Choose another tab or show all imports.':undefined}/> : <div className="hospital-table-scroll"><table className="hospital-table"><thead><tr>{(tab==='medications'?['Medication / strength','Schema / structured timing','Route','Status / ATC','Source']:tab==='conditions'?['Original diagnosis','ICD-10-GM','Certainty','Source']:['Document','Received','Status','Source']).map(label=><th key={label}>{label}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.id} className={`${isNew(row)?'hospital-new-row':''} ${selected?.id===row.id && selected.resource_type===row.resource_type?'hospital-selected-row':''}`} onClick={()=>setSelected(row)}>
      {row.resource_type==='MedicationStatement'?<><td><button className="hospital-row-link" onClick={e=>{e.stopPropagation();setSelected(row);}}>{value(row.name)}</button><p className="mt-1 text-sm text-slate-500 whitespace-pre-wrap">{value(row.strength)}</p><ImportTag row={row}/></td><td><p className="font-mono whitespace-pre-wrap">{value(row.schema)}</p><p className="text-xs text-slate-500 mt-2">{timingSummary(row)}</p></td><td className="whitespace-pre-wrap">{value(row.route)}</td><td><span className={`hospital-status ${row.status==='stopped'?'stopped':''}`}>{statuses[row.status] || row.status}</span><p className="text-xs text-slate-500 mt-2">{row.atc ? `ATC ${row.atc}`:'ATC not stated'}</p></td><td><Page row={row}/></td></> : row.resource_type==='Condition'?<><td><button className="hospital-row-link whitespace-pre-wrap" onClick={e=>{e.stopPropagation();setSelected(row);}}>{value(row.text)}</button><ImportTag row={row}/></td><td><p className="font-mono">{row.code || 'No code'}</p>{row.display && <p className="text-xs text-slate-500 mt-2">{row.display}</p>}</td><td><span className={`hospital-status certainty-${row.certainty}`}>{certainty[row.certainty || ''] || 'Not stated'}</span></td><td><Page row={row}/></td></> : <><td><button className="hospital-row-link" onClick={e=>{e.stopPropagation();setSelected(row);}}>{row.title || 'Original document'}</button><p className="text-xs text-slate-500 mt-1">PDF · Source evidence</p><ImportTag row={row}/></td><td>{dateTime(row.source.received_at || row.date)}</td><td>{row.status==='current'?'Current':row.status}</td><td><a className="touch-link" target="_blank" rel="noreferrer" href={api.documentUrl(row.id)} onClick={e=>e.stopPropagation()}>Open PDF ↗</a></td></>}
      </tr>)}</tbody></table></div>}</div><p className="hospital-records-footer">Clinical information is read directly from HAPI FHIR. Source wording is preserved.</p></section></div>{selectedCurrent && <SourcePanel key={`${selectedCurrent.resource_type}/${selectedCurrent.id}`} row={selectedCurrent} onClose={()=>setSelected(undefined)}/>}</main>;
}
function ImportTag({row}: {row: HospitalRow}) {return <div className="flex flex-wrap gap-2 mt-3">{row.source.imported && <span className="hospital-scan-tag">↥ Imported from scan</span>}{isNew(row) && <span className="hospital-new">NEW</span>}</div>;}
function Page({row}: {row: HospitalRow}) {return <span className="text-sm text-slate-500">{row.source.page ? `Page ${row.source.page}`:'Not recorded'}</span>;}
function SourcePanel({row,onClose}: {row: HospitalRow;onClose:()=>void}) {
  const [json,setJson] = useState<Record<string,unknown>>(), [error,setError] = useState(''), [loading,setLoading] = useState(false);
  const {fail} = useHospitalError();
  const closeRef=useRef<HTMLButtonElement>(null);
  useEffect(()=>{const previous=document.activeElement as HTMLElement | null; closeRef.current?.focus(); const key=(e: KeyboardEvent)=>{if(e.key==='Escape')onClose();}; window.addEventListener('keydown',key); return()=>{window.removeEventListener('keydown',key);previous?.focus();};},[]);
  async function raw() {setLoading(true);setError('');try {setJson(await api.raw(row));} catch(e) {setError((e as Error).message);if(e instanceof WorkstationError && e.status===401)fail(e);} finally {setLoading(false);}}
  const source=row.source;
  return <aside className="hospital-source-panel" role="region" aria-labelledby="source-heading"><div className="flex justify-between items-center gap-3"><div><p className="eyebrow">Source &amp; verification</p><h2 id="source-heading">Imported record</h2></div><button ref={closeRef} className="secondary" onClick={onClose} aria-label="Close source panel">×</button></div><div className="mt-6"><h3 className="font-semibold">Source quote</h3>{source.quote ? <blockquote className="source-quote">{source.quote}</blockquote>:<p className="text-sm text-slate-500 mt-2">A source quote was not recorded for this import.</p>}</div><div className="hospital-verification"><span className="hospital-status">{source.imported?'Imported from scan':'FHIR record'}</span><p className="mt-3">Captured by {source.captured_by || 'Not recorded'} · Approved by {source.approved_by || source.confirmed_by || 'Not recorded'}</p><p className="mt-1">Confirmed by {source.approved_by || source.confirmed_by || 'Not recorded'} at {dateTime(source.confirmed_at)}</p></div><dl className="space-y-4 my-6"><div><dt>Transfer ID</dt><dd className="text-sm break-all font-mono">{source.transfer_id || 'Not recorded'}</dd></div><div><dt>Source page</dt><dd className="text-sm">{source.page || 'Not recorded'}</dd></div></dl>{(source.document_id || row.resource_type==='DocumentReference') && <a className="primary-link w-full text-center" target="_blank" rel="noreferrer" href={api.documentUrl(source.document_id || row.id,source.page)}>Open original document{source.page ? ` (page ${source.page})`:''} ↗</a>}<button className="secondary w-full mt-3" disabled={loading} onClick={()=>void raw()}>{loading?'Loading FHIR JSON...':'View FHIR JSON'}</button>{error && <p role="alert">{error}</p>}{json && <div className="mt-5"><div className="flex items-center justify-between"><h3 className="font-semibold">FHIR JSON</h3><button className="hospital-text-button" onClick={()=>setJson(undefined)}>Hide JSON</button></div><pre className="hospital-json" tabIndex={0}>{JSON.stringify(json,null,2)}</pre></div>}</aside>;
}
