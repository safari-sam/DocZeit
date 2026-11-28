import {t,useLanguage} from './i18n';
import {useEffect, useRef, useState} from 'react';
import {useNavigate, useParams} from 'react-router';
import {api} from './api';
import type {Case, Page, PageLabel} from './types';
import {Icon} from './Icon';
import {prepareImage} from './imageProcessing';
import {CameraScanner} from './CameraScanner';
import {useAutoCaptureEnabled} from './AppSettings';

type Row = {id: string; page?: Page; file?: File; prepared?: boolean; baseline?: string[]; url?: string; pdf: boolean; label: PageLabel | null; status: 'preparing' | 'uploading' | 'uploaded' | 'failed'; progress: number; error?: string};
const labels: PageLabel[] = ['Discharge letter', 'Medication list', 'Lab report', 'Other'];
const noImage = 'No image captured. Check camera permission or use Upload from gallery.';

export function CapturePages() {useLanguage();
  const {caseId = ''} = useParams();
  return <Pages key={caseId} caseId={caseId}/>;
}
function Pages({caseId}: {caseId: string}) {useLanguage();
  const autoCamera=useAutoCaptureEnabled();
  const navigate = useNavigate();
  const [rows, setRows] = useState<Row[]>([]);
  const current = useRef<Row[]>([]);
  const [data, setData] = useState<Case>();
  const latestVersion=useRef(-1);
  const [busy, setBusy] = useState(false);
  const working = useRef(false);
  const [error, setError] = useState('');
  const [helper, setHelper] = useState('');
  const [scannerOpen,setScannerOpen]=useState(false),[scannerTarget,setScannerTarget]=useState<string>();
  const [warning, setWarning] = useState<{id: string; messages: string[]; replacement?: string} | null>(null);
  const decision = useRef<((keep: boolean) => void) | null>(null);
  const warningCard = useRef<HTMLElement>(null);
  const camera = useRef<HTMLInputElement>(null), gallery = useRef<HTMLInputElement>(null);
  const replacing = useRef<string | undefined>(undefined);
  const queued = useRef<{files: File[]; replacement?: string}[]>([]);
  const urls = useRef(new Set<string>());
  const mounted = useRef(false);

  function update(next: Row[]) { current.current = next; if (mounted.current) setRows(next); }
  function change(id: string, patch: Partial<Row>) { update(current.current.map(r => r.id === id ? {...r, ...patch} : r)); }
  function revoke(url?: string) { if (url && urls.current.delete(url)) URL.revokeObjectURL(url); }
  function sync(c: Case,discover=false) {
    if(c.version<latestVersion.current)return;
    latestVersion.current=c.version;
    if (mounted.current) setData(c);
    update(current.current.map(row => {
      const page = row.page && c.pages.find(p => p.filename === row.page!.filename);
      return page ? {...row, page, label: page.label} : row;
    }));
    if(discover && !working.current){const known=new Set(current.current.flatMap(r=>r.page?[r.page.filename]:[]));update([...current.current,...c.pages.filter(p=>!known.has(p.filename)).map(page=>({id:page.filename,page,pdf:page.content_type==='application/pdf',label:page.label,status:'uploaded' as const,progress:100}))]);}
  }
  useEffect(() => {if (warning) warningCard.current?.scrollIntoView({block: 'center', behavior: 'smooth'});}, [warning]);
  useEffect(()=>{if(warning)setScannerOpen(false);},[warning]);
  useEffect(()=>{let active=true;let timer:ReturnType<typeof setTimeout>;
    async function poll(){try{if(!working.current){const c=await api.getCase(caseId);if(active && c.status==='capturing' && !working.current)sync(c,true);}}catch{/* Upload errors remain separate; a transient poll failure does not discard pages. */}finally{if(active)timer=setTimeout(()=>void poll(),1000);}}
    timer=setTimeout(()=>void poll(),1000);return()=>{active=false;clearTimeout(timer);};
  },[caseId]);
  useEffect(() => {
    mounted.current = true;
    let active = true;
    api.getCase(caseId).then(c => {
      if (!active) return;
      if (c.status !== 'capturing') {navigate(`/capture/${caseId}/${c.status === 'processing' ? 'processing' : 'overview'}`, {replace: true}); return;}
      sync(c,true);
    }).catch(e => {if (active) setError(e.message);});
    const cancel = () => {if (mounted.current) setHelper(noImage); replacing.current = undefined;};
    const cam = camera.current, gal = gallery.current;
    cam?.addEventListener('cancel', cancel); gal?.addEventListener('cancel', cancel);
    return () => {
      active = false; mounted.current = false;
      cam?.removeEventListener('cancel', cancel); gal?.removeEventListener('cancel', cancel);
      decision.current?.(false); decision.current = null;
      queued.current = [];
      urls.current.forEach(url => URL.revokeObjectURL(url)); urls.current.clear();
    };
  }, [caseId, navigate]);

  async function reorderToRows() {
    const pages = current.current.flatMap(row => row.page ? [row.page.page_no] : []);
    if (pages.some((page, index) => page !== index + 1)) sync(await api.orderPages(caseId, pages));
  }
  async function upload(row: Row) {
    if (!row.file) return;
    change(row.id, {status: 'uploading', progress: 0, error: undefined});
    try {
      const before = await api.getCase(caseId);
      const baseline = row.baseline ?? before.pages.map(p => p.filename);
      change(row.id, {baseline});
      const candidates = (c: Case) => c.pages.filter(p => !baseline.includes(p.filename) && !current.current.some(other => other.id !== row.id && other.page?.filename === p.filename));
      let result: Case;
      const existing = candidates(before);
      const validCount=(count:number)=>count===1 || (row.pdf && count>1);
      if (existing.length > 1 && !row.pdf) throw new Error('Upload could not be verified. Please reload the case before continuing.');
      if (validCount(existing.length)) result = before;
      else {
        try { result = await api.uploadPage(caseId, row.file, row.label, progress => change(row.id, {progress})); }
        catch (uploadError) {
          // Reconcile even after reconnecting, so a lost acknowledgment does not duplicate a page.
          const latest = await api.getCase(caseId).catch(() => null);
          if (!latest || !validCount(candidates(latest).length)) throw uploadError;
          result = latest;
        }
      }
      const added = candidates(result);
      const page = added[0];
      if (!validCount(added.length)) throw new Error('Upload could not be verified. Please reload the case before continuing.');
      change(row.id, {page, status: 'uploaded', progress: 100});
      if(added.length>1){const next=[...current.current];const position=next.findIndex(r=>r.id===row.id);next.splice(position+1,0,...added.slice(1).map(p=>({id:p.filename,page:p,pdf:true,label:p.label,status:'uploaded' as const,progress:100})));update(next);}
      sync(result);
      await reorderToRows();
    } catch(e) {change(row.id, {status: 'failed', error: (e as Error).message});}
  }
  async function exclusive(action: () => Promise<void>) {
    if (working.current) return;
    working.current = true; setBusy(true); setError('');
    try {await action();} catch(e) {if (mounted.current) setError((e as Error).message);}
    finally {
      working.current = false;
      const next = queued.current.shift();
      if (next && mounted.current) void addFiles(next.files, next.replacement);
      else if (mounted.current) setBusy(false);
    }
  }
  function choose(retake?: string) { replacing.current = retake;setScannerTarget(retake);setHelper('');setError('');setScannerOpen(true); }
  function nativeCamera(){setScannerOpen(false);camera.current?.click();}
  async function cameraPage(file:File){if(!mounted.current)return;const target=scannerTarget;if(target)setScannerOpen(false);await addFiles([file],target);}
  async function addFiles(files: File[], replacement?: string) {
    if (!files.length) {setHelper(noImage); return;}
    if (working.current) {queued.current.push({files, replacement}); return;}
    setHelper('');
    await exclusive(async () => {
      for (const raw of files) {
        if (!mounted.current) break;
        const id = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;
        const old = replacement ? current.current.find(r => r.id === replacement) : undefined;
        const row: Row = {id, file: raw, pdf: raw.type === 'application/pdf' || /\.pdf$/i.test(raw.name), label: old?.label ?? null, status: 'preparing', progress: 0};
        // Keep a visible row even when image preparation fails.
        update([...current.current, row]);
        try {
          const prepared = await prepareImage(raw);
          if (!mounted.current) break;
          const url = row.pdf ? undefined : URL.createObjectURL(prepared.file);
          if (url) urls.current.add(url);
          change(id, {file: prepared.file, url, prepared: true});
          if (prepared.quality?.warnings.length) {
            setWarning({id, messages: prepared.quality.warnings, replacement});
            const keep = await new Promise<boolean>(resolve => {decision.current = resolve;});
            decision.current = null;
            if (mounted.current) setWarning(null);
            if (!keep) {
              revoke(url); update(current.current.filter(r => r.id !== id));
              if (mounted.current) setHelper('Please capture this page again.');
              continue;
            }
          }
          if (old) {
            if (old.page) sync(await api.deletePage(caseId, old.page.page_no));
            const position = current.current.findIndex(r => r.id === old.id);
            const next = current.current.filter(r => r.id !== old.id && r.id !== id);
            next.splice(position, 0, current.current.find(r => r.id === id)!);
            revoke(old.url); update(next);
          }
          await upload(current.current.find(r => r.id === id)!);
        } catch(e) {change(id, {status: 'failed', error: (e as Error).message});}
      }
    });
  }
  async function retry(row: Row) {
    await exclusive(async () => {
      if (row.page) {
        await reorderToRows(); change(row.id, {status: 'uploaded', error: undefined}); return;
      }
      if (!row.prepared && row.file) {
        change(row.id, {status: 'preparing', error: undefined});
        try {
          const result = await prepareImage(row.file);
          if (!mounted.current) return;
          const url = row.pdf ? undefined : URL.createObjectURL(result.file);
          if (url) urls.current.add(url);
          revoke(row.url); change(row.id, {file: result.file, prepared: true, url});
          if (result.quality?.warnings.length) {
            setWarning({id: row.id, messages: result.quality.warnings});
            const keep = await new Promise<boolean>(resolve => {decision.current = resolve;});
            decision.current = null; if (mounted.current) setWarning(null);
            if (!keep) {revoke(url); update(current.current.filter(r => r.id !== row.id)); return;}
          }
        } catch(e) {change(row.id, {status: 'failed', error: (e as Error).message}); return;}
      }
      await upload(current.current.find(r => r.id === row.id)!);
    });
  }
  async function remove(row: Row) {
    await exclusive(async () => {
      if (row.page) sync(await api.deletePage(caseId, row.page.page_no));
      revoke(row.url); update(current.current.filter(r => r.id !== row.id));
    });
  }
  async function move(index: number, direction: number) {
    await exclusive(async () => {
      const next = [...current.current];
      [next[index], next[index + direction]] = [next[index + direction], next[index]];
      const order = next.flatMap(r => r.page ? [r.page.page_no] : []);
      const c = await api.orderPages(caseId, order);
      update(next); sync(c);
    });
  }
  async function label(row: Row, value: PageLabel | null) {
    await exclusive(async () => {
      if (row.page) sync(await api.labelPage(caseId, row.page.page_no, value));
      change(row.id, {label: value});
    });
  }
  async function startProcessing() {
    await exclusive(async () => {
      const latest = await api.getCase(caseId);
      const local = current.current;
      if (latest.status !== 'capturing' || latest.pages.length !== local.length || latest.pages.some((page, i) => page.filename !== local[i].page?.filename) || local.some(row => row.status !== 'uploaded')) {
        throw new Error('The saved pages differ from this screen. Reload the case and check every page before processing.');
      }
      navigate(`/capture/${caseId}/processing`);
    });
  }
  const ready = !!data && rows.length > 0 && rows.every(r => r.status === 'uploaded' && r.page?.job_status !== 'failed') && !busy && !error;
  const reason = !data ? 'Loading case...' : !rows.length ? 'Capture or upload at least one page.' : rows.some(r => r.status === 'failed') ? 'Retry or delete every failed page before processing.' : busy || rows.some(r => r.status !== 'uploaded') ? 'Wait until every page is checked and uploaded.' : rows.some(r => r.page?.job_status === 'failed') ? 'Retry or retake every page with a processing error.' : error ? 'Resolve the error or reload the case before processing.' : 'All pages uploaded. Ready to process.';
  const mismatch=data?.pages.find(p=>p.identity_check==='mismatch');
  const pageWarning=rows.find(row=>row.page?.needs_retake || row.page?.job_status==='failed')?.page;
  const qualityCard = warning && <section ref={warningCard} className="capture-quality" role="alert"><div className="flex gap-2 items-center"><Icon name="info"/><h2>{t("This page may be hard to read")}</h2></div>{current.current.find(r=>r.id===warning.id)?.url && <img className="h-32 w-full object-contain" src={current.current.find(r=>r.id===warning.id)!.url} alt={t("Page quality preview")}/>}<p>{t("Check that the text is readable before keeping this page.")}</p><details><summary>{t("Image quality details")}</summary>{warning.messages.map(m=><p key={m}>{t(m)}</p>)}</details><div className="flex flex-wrap gap-2"><button className="secondary" onClick={()=>{choose(warning.replacement);decision.current?.(false);}}>{t("Retake")}</button><button onClick={()=>decision.current?.(true)}>{t("Keep anyway")}</button></div></section>;
  return <div className="capture-page">{scannerOpen && <CameraScanner initialAuto={autoCamera} qualityReview={qualityCard} onFinish={()=>{setScannerOpen(false);void startProcessing();}} canFinish={ready} onCapture={cameraPage} onClose={()=>setScannerOpen(false)} onNative={nativeCamera} busy={busy} failure={!!error || (!scannerTarget && rows.some(row=>row.status==='failed' || row.page?.job_status==='failed'))} pageWarning={pageWarning?t(pageWarning.job_status==='failed'?'Page {0} could not be processed. Review your pages.':'Page {0} is hard to read - retake now?',{'0':pageWarning.page_no}):undefined} pageCount={rows.length} retake={!!scannerTarget} patientLabel={data?.patient?`${data.patient.name} · ${data.patient.birthDate}`:undefined} identityWarning={mismatch?t("This document appears to be for {0}. Check the patient before scanning more pages.",{"0":mismatch.identity_display || t("a different patient")}):undefined}/>}<section className="capture-intro"><p className="eyebrow">{t("01 / Capture")}</p><h1>{t("Capture documents")}</h1><p>{t("Pages are read in the background while you keep scanning. Process when all pages are added.")}</p>
    {mismatch && <div role="alert" className="capture-identity-warning">{t("This document appears to be for {0}. Check the patient before scanning more pages.",{"0":mismatch.identity_display || t("a different patient")})}</div>}
    {data?.pages.filter(page=>page.identity_notices?.length).map(page=><aside key={page.id || page.page_no} className="page-identity-notice" role="status"><strong>{t("Please recheck page {0}",{"0":page.page_no})}</strong><span>{page.identity_notices?.map(code=>t(({name_missing:"No patient name was detected.",dob_missing:"No date of birth was detected.",name_differs:"The patient name differs from the previous page.",dob_differs:"The date of birth differs from the previous page."})[code])).join(' ')} {t("Check the source page. You can continue scanning and processing.")}</span><button className="secondary" onClick={()=>window.open(api.pageImage(caseId,page.page_no),'_blank','noopener,noreferrer')}>{t("View page")}</button></aside>)}
    <input ref={camera} type="file" accept="image/*" capture="environment" className="hidden" aria-label={t("Camera capture")} onChange={e => {const files=Array.from(e.target.files ?? []);e.target.value='';const target=replacing.current;replacing.current=undefined;void addFiles(files,target);}}/>
    <input ref={gallery} type="file" accept="image/*,application/pdf" multiple className="hidden" aria-label={t("Gallery and files")} onChange={e=>{const files=Array.from(e.target.files ?? []);e.target.value='';void addFiles(files);}}/>
    <div className="capture-camera"><span className="capture-camera-icon"><Icon name="camera" size={31}/></span><h2>{rows.length ? t("{0} {1} added",{"0":rows.length,"1":rows.length===1 ? t("page") : t("pages")}) : t("Ready for your first page?")}</h2><p>{rows.length ? t("Capture page {0}, or process the pages below.",{"0":rows.length+1}) : t("Keep the full page in frame and use even lighting.")}</p><button disabled={!data || busy} onClick={()=>choose()}><Icon name={rows.length ? "plus" : "camera"}/>{rows.length ? t("Add another page") : t("Capture page")}</button><button className="capture-upload" disabled={!data || busy} onClick={()=>{setHelper('');gallery.current?.click();}}><Icon name="upload"/>{t("Upload from gallery or files")}</button></div>
    {helper && <p role="status" className="review-message">{t(helper)}</p>}{error && <p role="alert">{t(error)} <button className="secondary" onClick={()=>window.location.reload()}>{t("Reload case")}</button></p>}
  </section>
  {!scannerOpen && qualityCard}
  <section className="capture-pages"><div className="review-section-heading"><h2>{t("Pages in this case")}<span>{rows.length}</span></h2></div>{!rows.length && <p className="review-empty">{t("No pages yet. Capture a page or choose files to begin.")}</p>}
    <ol>{rows.map((row,index)=><li key={row.id} className="capture-page-row"><div className="capture-thumbnail">{row.pdf ? <Icon name="source" size={26}/> : row.url || row.page ? <img src={row.url ?? `${api.pageImage(caseId,row.page!.page_no)}?id=${row.page!.id ?? row.page!.filename}`} alt={t("Page {0} thumbnail",{"0":index+1})}/> : <Icon name="spinner" className="icon-spin"/>}</div><div className="capture-page-info"><h3>{t("Page")} {index+1}<span className={row.status==='failed' ? "upload-failed" : ""} role="status">{row.status==='uploaded' ? t("Uploaded") : row.status==='failed' ? t("Upload failed") : row.status==='preparing' ? t("Preparing...") : t("Uploading {0}%",{"0":row.progress})}</span></h3>{row.status==='uploading' && <progress className="w-full accent-clinical" max={100} value={row.progress} aria-label={t("Page {0} upload progress",{"0":index+1})}/>}<label className="sr-only" htmlFor={`label-${row.id}`}>{t("Document label for page")} {index+1}</label><select id={`label-${row.id}`} value={row.label ?? ""} disabled={busy} onChange={e=>void label(row,(e.target.value || null) as PageLabel | null)}><option value="">{t("Document type (optional)")}</option>{labels.map(l=><option key={l} value={l}>{t(l)}</option>)}</select>{row.page?.job_status && <span className={`page-job-chip ${row.page.needs_retake || row.page.job_status==='failed' ? "needs-attention" : " "}`} role="status">{row.page.needs_retake || row.page.job_status==='failed' ? t("Needs retake") : row.page.job_status==='done' ? t("Extracted {0} items",{"0":row.page.item_count ?? 0}) : row.page.job_status==='extracting' ? t("Extracting...") : row.page.job_status==='outdated' ? t("Refreshing...") : row.page.job_status==='queued' ? t("Queued") : t("Reading...")}</span>}{row.page?.needs_retake && <p className="page-quality-note">{t("Page")} {index+1} {t("is hard to read - retake now?")}</p>}{row.page?.job_status==='failed' && <p role="alert">{t(row.page.job_error)}<button className="secondary" disabled={busy} onClick={()=>void exclusive(async()=>sync(await api.retryPage(caseId,row.page!.page_no)))}>{t("Retry processing")}</button></p>}{row.error && <p role="alert">{t(row.error)}</p>}
    <div className="capture-row-actions">{row.status==='failed' && <button disabled={busy} onClick={()=>void retry(row)}>{t("Retry")}</button>}<button disabled={busy} onClick={()=>choose(row.id)}>{t("Retake")}</button><button aria-label={t("Delete page {0}",{"0":index+1})} disabled={busy} onClick={()=>void remove(row)}><Icon name="trash"/></button><button aria-label={t("Move page {0} up",{"0":index+1})} disabled={busy || index===0} onClick={()=>void move(index,-1)}><Icon name="up"/></button><button aria-label={t("Move page {0} down",{"0":index+1})} disabled={busy || index===rows.length-1} onClick={()=>void move(index,1)}><Icon name="down"/></button></div></div></li>)}</ol>
  </section><footer className="capture-actions"><p id="process-reason" role="status">{t(reason)}</p><div><button className="secondary" disabled={!data || busy} onClick={()=>choose()}><Icon name="plus"/>{t("Add page")}</button><button aria-describedby="process-reason" disabled={!ready} onClick={()=>void startProcessing()}><Icon name="arrow"/>{t("Process")} {rows.length} {rows.length===1 ? t("page") : t("pages")}</button></div></footer></div>;
}
