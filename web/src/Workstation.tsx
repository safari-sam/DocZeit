import {AppSettings} from './AppSettings';
import {t,useLanguage,LanguageSwitch,locale} from './i18n';
import {useEffect, useRef, useState} from 'react';
import {Link, Navigate, Outlet, useNavigate, useParams} from 'react-router';
import {workstationApi as api, WorkstationError} from './workstationApi';
import type {HospitalCondition, HospitalDocument, HospitalImport, HospitalMedication, HospitalPatient, HospitalRow, Practitioner} from './workstationApi';
import {useAuth} from './Auth';

const notice = 'Simulated hospital workstation - test FHIR server, not connected to TUM systems';
const value = (text: string | null | undefined) => text || t('Not stated');
const dateTime = (text: string | null | undefined) => text ? new Date(text).toLocaleString(locale()) : t('Not recorded');
const birthDate = (text: string | null) => text ? new Date(`${text}T12:00:00`).toLocaleDateString(locale()) : t('Not stated');
const certainty: Record<string,string> = {G:'Confirmed (G)',V:'Suspected (V)',Z:'History (Z)',A:'Excluded (A)'};
const times: Record<string,string> = {MORN:'Morning',NOON:'Noon',EVE:'Evening',NIGHT:'Night'};
const statuses: Record<string,string> = {active:'Active',stopped:'Stopped',unknown:'Unknown',completed:'Completed','not-taken':'Not taken','on-hold':'On hold','entered-in-error':'Entered in error',intended:'Intended'};
export const timingSummary = (row: HospitalMedication) => row.timing.map(d => `${t(times[d.when] || d.when)}: ${d.value}${d.unit ? ` ${d.unit}` : ''}`).join(' · ') || t('Not stated');
function isRecent(time: string | null | undefined) {const age=Date.now()-new Date(time || '').getTime(); return age>=0 && age<10*60*1000;}
function isNew(row: HospitalRow) {return row.source.imported && isRecent(row.source.received_at || row.source.confirmed_at);}

function Frame({practitioner, onSignOut, children}: {practitioner?: Practitioner; onSignOut?: () => void; children: React.ReactNode}) {useLanguage();
  return <div className="hospital-shell"><div className="hospital-warning"><span aria-hidden="true">●</span>{t(notice)}</div><header className="hospital-header"><Link className="hospital-brand" to="/workstation"><span className="hospital-mark" aria-hidden="true">+</span><span>{t("Clinical workstation")}<small>{t("Receiving hospital · Demo KIS")}</small></span></Link><div className="flex flex-wrap items-center gap-5"><LanguageSwitch/><AppSettings/><Link className="text-sm" to="/workstation/intake">{t("Incoming documents")}</Link><Link className="text-sm" to="/scan/patient">{t("Phone capture")}</Link>{practitioner && <><div className="hospital-user"><span className="hospital-avatar" aria-hidden="true">{t("DC")}</span><span>{practitioner.name}<small>{t("Signed in · Physician")}</small></span></div><button className="secondary" onClick={onSignOut}>{t("Sign out")}</button></>}</div></header>{children}</div>;
}

export function WorkstationLogin() {useLanguage();
  return <Navigate to="/login?next=%2Fworkstation" replace/>;
}

export function WorkstationLayout() {useLanguage();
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

export function WorkstationPatients() {useLanguage();
  const [patients,setPatients] = useState<HospitalPatient[]>();
  const [search,setSearch] = useState(''), [birth,setBirth] = useState(''), [number,setNumber] = useState('');
  const [attempt,setAttempt] = useState(0), [loading,setLoading] = useState(true);
  const {error,setError,fail} = useHospitalError();
  useEffect(() => {let active=true; setLoading(true); const timer=setTimeout(() => {api.patients(search,birth,number).then(result=>{if (active) {setPatients(result);setError('');}}).catch(e=>{if(active)fail(e);}).finally(()=>{if(active)setLoading(false);});},250); return()=>{active=false;clearTimeout(timer);};},[search,birth,number,attempt]);
  return <main className="hospital-content space-y-6"><div className="flex justify-between items-start gap-4"><div><p className="eyebrow">{t("Test FHIR server")}</p><h1>{t("Patients")}</h1><p className="text-slate-500 mt-2">{t("Select a patient to review received clinical information.")}</p></div><button className="secondary" onClick={()=>setAttempt(a=>a+1)}>{t("Refresh patients")}</button></div><section className="card space-y-5"><div className="grid md:grid-cols-3 gap-4"><label>{t("Patient name")}<input className="mt-2 w-full" value={search} maxLength={200} onChange={e=>setSearch(e.target.value)} placeholder={t("Search patients")}/></label><label>{t("Birth date")}<input className="mt-2 w-full" type="date" value={birth} onChange={e=>setBirth(e.target.value)}/></label><label>{t("Patient number")}<input className="mt-2 w-full" maxLength={200} value={number} onChange={e=>setNumber(e.target.value)} placeholder={t("Patient number")}/></label></div>{error && <p role="alert">{t(error)}</p>}{loading && <p role="status">{t("Loading patients from FHIR...")}</p>}{!loading && patients?.length===0 && <Empty text="No patients match your search. The demo patient appears once the test FHIR server has been seeded."/>}<div className="hospital-table-scroll"><table className="hospital-table"><thead><tr><th>{t("Patient")}</th><th>{t("Birth date")}</th><th>{t("Patient number")}</th><th>{t("Case number")}</th><th/></tr></thead><tbody>{patients?.map(p=><tr key={p.id}><td><Link className="font-semibold" to={`/workstation/patients/${p.id}`}>{p.name}</Link></td><td>{birthDate(p.birth_date)}</td><td>{value(p.patient_number)}</td><td>{p.case_numbers.join(', ') || t("Not stated")}</td><td><Link className="touch-link" to={`/workstation/patients/${p.id}`}>{t("Open chart →")}</Link></td></tr>)}</tbody></table></div></section></main>;
}

function Empty({text}: {text?: string}) {useLanguage();return <div className="hospital-empty"><span className="hospital-empty-icon" aria-hidden="true">↥</span><h2>{t("No imported data yet")}</h2><p>{text ? t(text) : t("Capture, review and transfer a fictional document from the phone. New records will appear here automatically after they reach the test FHIR server.")}</p></div>;}

interface Chart {patient: HospitalPatient; imports: HospitalImport[]; medications: HospitalMedication[]; conditions: HospitalCondition[]; documents: HospitalDocument[]}
export function WorkstationChart() {useLanguage();
  const {pid=''} = useParams();
  return <PatientChart key={pid} pid={pid}/>;
}
function PatientChart({pid}: {pid: string}) {useLanguage();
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
        if (active && requestId===latestRequest.current) {setChart({patient,imports,medications,conditions,documents}); setUpdated(new Date().toLocaleTimeString(locale()));setError('');}
      } catch(e) {if(active)fail(e);} finally {if(active) {setRefreshing(false); timer=setTimeout(()=>void refresh(),5000);}}
    }
    void refresh();
    return()=>{active=false;clearTimeout(timer);};
  },[pid,attempt]);
  async function copy() {
    if (!chart) return;
    const lines = [t('Medications'),...chart.medications.map(m=>`- ${value(m.name)}; ${t('strength')}: ${value(m.strength)}; ${t('schema')}: ${value(m.schema)}; ${t('route')}: ${value(m.route)}; ${t('status')}: ${t(statuses[m.status] || m.status)}`),'',t('Diagnoses'),...chart.conditions.map(d=>`- ${value(d.text)}${d.code ? `; ICD-10-GM: ${d.code}${d.display ? ` - ${d.display}` : ''}` : ''}; ${t(certainty[d.certainty || ''] || 'Certainty not stated')}`)];
    try {await navigator.clipboard.writeText(lines.join('\n'));setCopyStatus('Summary copied');} catch {setCopyStatus('Clipboard access was refused. Allow clipboard access and retry.');}
  }
  const selectedCurrent = selected && chart ? [...chart.medications,...chart.conditions,...chart.documents].find(row=>row.resource_type===selected.resource_type && row.id===selected.id) || selected : selected;
  if (!chart) return <main className="hospital-content"><Link to="/workstation">{t("← Patients")}</Link><h1>{t("Patient chart")}</h1><p role={error ? "alert" : "status"}>{error || t("Loading chart from the test FHIR server...")}</p>{error && <button className="secondary mt-4" onClick={()=>setAttempt(a=>a+1)}>{t("Retry")}</button>}</main>;
  const p=chart.patient;
  const filtered=<T extends HospitalRow,>(rows: T[]) => filter ? rows.filter(row=>row.source.transfer_id===filter) : rows;
  const rows=filtered<HospitalRow>(chart[tab]);
  return <main className={`hospital-content ${selectedCurrent ? "has-source-panel" : ""}`}><div className="hospital-breadcrumb"><Link to="/workstation">{t("Patients")}</Link><span>/</span><span>{t("Patient chart")}</span></div><section className="hospital-patient" aria-label={t("Patient banner")}><div className="flex items-center gap-4"><span className="hospital-patient-avatar" aria-hidden="true">{p.name.split(' ').map(n=>n[0]).slice(0,2).join('')}</span><div><p className="eyebrow">{t("Selected patient")}</p><h1>{p.name}</h1></div></div><dl className="hospital-patient-details"><div><dt>{t("Birth date")}</dt><dd>{birthDate(p.birth_date)}</dd></div><div><dt>{t("Patient number")}</dt><dd>{value(p.patient_number)}</dd></div><div><dt>{t("Case number")}</dt><dd>{p.case_numbers.join(', ') || t("Not stated")}</dd></div></dl></section>
    <p className="intake-awaiting-banner"><Link to={`/workstation/intake?patient=${pid}`}>{p.awaiting_coding || 0} {t("documents awaiting coding")}</Link></p><div className="hospital-chart-heading"><div><h2>{t("Received clinical information")}</h2><p><span className={`hospital-live-dot ${error ? "offline" : ""}`}/>{error ? t("Connection interrupted") : t("Live from test FHIR server")} {t("· Refreshes every 5 seconds")}{updated && ` · Updated ${updated}`}</p></div><div className="flex flex-wrap gap-2"><button className="secondary" disabled={refreshing} onClick={()=>setAttempt(a=>a+1)}>{refreshing ? t("Refreshing...") : t("Refresh")}</button><button className="secondary" onClick={()=>void copy()}>{t("Copy summary")}</button>{chart.imports[0] && <a className="hospital-download" href={api.bundleUrl(pid,chart.imports[0].id)} download>{t("Download FHIR bundle (JSON)")}</a>}</div></div>{copyStatus && <p className="my-3 text-sm" role="status">{t(copyStatus)}</p>}{error && <p className="mb-4" role="alert">{t(error)} {t("Displaying the last successful FHIR response.")}</p>}
    <div className="hospital-chart-grid"><aside className="hospital-imports"><div className="flex items-center justify-between"><h2>{t("Imports")}</h2><span className="hospital-count">{chart.imports.length}</span></div><p className="text-xs text-slate-500 mt-2 mb-5">{t("Confirmed transfers · newest first")}</p>{chart.imports.length ? <><button className={`hospital-import-all ${!filter ? "selected" : ""}`} onClick={()=>setFilter(null)}>{t("All imports")}</button><ul className="space-y-3 mt-3">{chart.imports.map(item=><li key={item.id}><button className={`hospital-import-card ${filter===item.transfer_id ? "selected" : ""}`} onClick={()=>setFilter(item.transfer_id)}><div className="flex justify-between gap-2"><strong>{dateTime(item.received_at || item.confirmed_at)}</strong>{isRecent(item.received_at || item.confirmed_at) && <span className="hospital-new">{t("NEW")}</span>}</div><p className="mt-2">{value(item.confirmed_by)}</p><p className="text-xs text-slate-500 mt-2 break-all">{item.transfer_id}</p><p className="text-xs mt-3">{item.counts.MedicationStatement || 0} {t("medications ·")} {item.counts.Condition || 0} {t("diagnoses")}</p><p className="text-xs text-slate-500 mt-1">{item.resource_count} {t("FHIR resources")}</p></button></li>)}</ul></> : <p className="text-sm text-slate-500">{t("No confirmed imports on the test FHIR server.")}</p>}</aside>
      <section className="hospital-records"><div className="hospital-tabs" role="tablist" aria-label={t("Clinical information")}>{(['medications','conditions','documents'] as const).map(key=><button key={key} role="tab" id={`tab-${key}`} aria-controls="clinical-panel" aria-selected={tab===key} onClick={()=>{setTab(key);setSelected(undefined);}}>{key==='conditions' ? t("Diagnoses") : key==='medications' ? t("Medications") : t("Documents")}<span>{chart[key].length}</span></button>)}</div><div id="clinical-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>{filter && <div className="hospital-filter">{t("Showing selected import")}<button onClick={()=>setFilter(null)}>{t("Show all")}</button></div>}{rows.length===0 ? <Empty text={filter ? "This import has no records in this tab. Choose another tab or show all imports." : undefined}/> : <div className="hospital-table-scroll"><table className="hospital-table"><thead><tr>{(tab==='medications'?['Medication / strength','Schema / structured timing','Route','Status / ATC','Source']:tab==='conditions'?['Original diagnosis','ICD-10-GM','Certainty','Source']:['Document','Received','Status','Source']).map(label=><th key={label}>{t(label)}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.id} className={`${isNew(row)?'hospital-new-row':''} ${selected?.id===row.id && selected.resource_type===row.resource_type?'hospital-selected-row':''}`} onClick={()=>setSelected(row)}>
      {row.resource_type==='MedicationStatement' ? <><td><button className="hospital-row-link" onClick={e=>{e.stopPropagation();setSelected(row);}}>{value(row.name)}</button><p className="mt-1 text-sm text-slate-500 whitespace-pre-wrap">{value(row.strength)}</p><ImportTag row={row}/></td><td><p className="font-mono whitespace-pre-wrap">{value(row.schema)}</p><p className="text-xs text-slate-500 mt-2">{timingSummary(row)}</p></td><td className="whitespace-pre-wrap">{value(row.route)}</td><td><span className={`hospital-status ${row.status==='stopped'?'stopped':''}`}>{statuses[row.status] || row.status}</span><p className="text-xs text-slate-500 mt-2">{row.atc ? t("ATC {0}",{"0":row.atc}) : t("ATC not stated")}</p></td><td><Page row={row}/></td></> : row.resource_type==='Condition' ? <><td><button className="hospital-row-link whitespace-pre-wrap" onClick={e=>{e.stopPropagation();setSelected(row);}}>{value(row.text)}</button><ImportTag row={row}/></td><td><p className="font-mono">{row.code || t("No code")}</p>{row.display && <p className="text-xs text-slate-500 mt-2">{row.display}</p>}</td><td><span className={`hospital-status certainty-${row.certainty}`}>{certainty[row.certainty || ''] || t("Not stated")}</span></td><td><Page row={row}/></td></> : <><td><button className="hospital-row-link" onClick={e=>{e.stopPropagation();setSelected(row);}}>{row.title || t("Original document")}</button><p className="text-xs text-slate-500 mt-1">{t("PDF · Source evidence")}</p><ImportTag row={row}/></td><td>{dateTime(row.source.received_at || row.date)}</td><td>{row.status==='current' ? t("Current") : row.status}</td><td><a className="touch-link" target="_blank" rel="noreferrer" href={api.documentUrl(row.id)} onClick={e=>e.stopPropagation()}>{t("Open PDF ↗")}</a></td></>}
      </tr>)}</tbody></table></div>}</div><p className="hospital-records-footer">{t("Clinical information is read directly from HAPI FHIR. Source wording is preserved.")}</p></section></div>{selectedCurrent && <SourcePanel key={`${selectedCurrent.resource_type}/${selectedCurrent.id}`} row={selectedCurrent} onClose={()=>setSelected(undefined)}/>}</main>;
}
function ImportTag({row}: {row: HospitalRow}) {useLanguage();return <div className="flex flex-wrap gap-2 mt-3">{row.source.imported && <span className="hospital-scan-tag">{t("↥ Imported from scan")}</span>}{isNew(row) && <span className="hospital-new">{t("NEW")}</span>}</div>;}
function Page({row}: {row: HospitalRow}) {useLanguage();return <span className="text-sm text-slate-500">{row.source.page ? t("Page {0}",{"0":row.source.page}) : t("Not recorded")}</span>;}
function SourcePanel({row,onClose}: {row: HospitalRow;onClose:()=>void}) {useLanguage();
  const [json,setJson] = useState<Record<string,unknown>>(), [error,setError] = useState(''), [loading,setLoading] = useState(false);
  const {fail} = useHospitalError();
  const closeRef=useRef<HTMLButtonElement>(null);
  useEffect(()=>{const previous=document.activeElement as HTMLElement | null; closeRef.current?.focus(); const key=(e: KeyboardEvent)=>{if(e.key==='Escape')onClose();}; window.addEventListener('keydown',key); return()=>{window.removeEventListener('keydown',key);previous?.focus();};},[]);
  async function raw() {setLoading(true);setError('');try {setJson(await api.raw(row));} catch(e) {setError((e as Error).message);if(e instanceof WorkstationError && e.status===401)fail(e);} finally {setLoading(false);}}
  const source=row.source;
  return <aside className="hospital-source-panel" role="region" aria-labelledby="source-heading"><div className="flex justify-between items-center gap-3"><div><p className="eyebrow">{t("Source & verification")}</p><h2 id="source-heading">{t("Imported record")}</h2></div><button ref={closeRef} className="secondary" onClick={onClose} aria-label={t("Close source panel")}>×</button></div><div className="mt-6"><h3 className="font-semibold">{t("Source quote")}</h3>{source.quote ? <blockquote className="source-quote">{source.quote}</blockquote> : <p className="text-sm text-slate-500 mt-2">{t("A source quote was not recorded for this import.")}</p>}</div><div className="hospital-verification"><span className="hospital-status">{source.imported ? t("Imported from scan") : t("FHIR record")}</span><p className="mt-3">{t("Captured by")} {source.captured_by || t("Not recorded")} {t("· Approved by")} {source.approved_by || source.confirmed_by || t("Not recorded")}</p><p className="mt-1">{t("Confirmed by")} {source.approved_by || source.confirmed_by || t("Not recorded")} {t("at")} {dateTime(source.confirmed_at)}</p></div><dl className="space-y-4 my-6"><div><dt>{t("Transfer ID")}</dt><dd className="text-sm break-all font-mono">{source.transfer_id || t("Not recorded")}</dd></div><div><dt>{t("Source page")}</dt><dd className="text-sm">{source.page || t("Not recorded")}</dd></div></dl>{(source.document_id || row.resource_type==='DocumentReference') && <a className="primary-link w-full text-center" target="_blank" rel="noreferrer" href={api.documentUrl(source.document_id || row.id,source.page)}>{t("Open original document")}{source.page ? t(" (page {0})",{"0":source.page}) : ""} ↗</a>}<button className="secondary w-full mt-3" disabled={loading} onClick={()=>void raw()}>{loading ? t("Loading FHIR JSON...") : t("View FHIR JSON")}</button>{error && <p role="alert">{t(error)}</p>}{json && <div className="mt-5"><div className="flex items-center justify-between"><h3 className="font-semibold">{t("FHIR JSON")}</h3><button className="hospital-text-button" onClick={()=>setJson(undefined)}>{t("Hide JSON")}</button></div><pre className="hospital-json" tabIndex={0}>{JSON.stringify(json,null,2)}</pre></div>}</aside>;
}
