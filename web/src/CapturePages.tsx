import {useEffect, useRef, useState} from 'react';
import {useNavigate, useParams} from 'react-router';
import {api} from './api';
import type {Case, Page, PageLabel} from './types';
import {Icon} from './Icon';
import {prepareImage} from './imageProcessing';

type Row = {id: string; page?: Page; file?: File; prepared?: boolean; baseline?: string[]; url?: string; pdf: boolean; label: PageLabel | null; status: 'preparing' | 'uploading' | 'uploaded' | 'failed'; progress: number; error?: string};
const labels: PageLabel[] = ['Discharge letter', 'Medication list', 'Lab report', 'Other'];
const noImage = 'No image captured. Check camera permission or use Upload from gallery.';

export function CapturePages() {
  const {caseId = ''} = useParams();
  return <Pages key={caseId} caseId={caseId}/>;
}
function Pages({caseId}: {caseId: string}) {
  const navigate = useNavigate();
  const [rows, setRows] = useState<Row[]>([]);
  const current = useRef<Row[]>([]);
  const [data, setData] = useState<Case>();
  const [busy, setBusy] = useState(false);
  const working = useRef(false);
  const [error, setError] = useState('');
  const [helper, setHelper] = useState('');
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
  function sync(c: Case) {
    if (mounted.current) setData(c);
    update(current.current.map(row => {
      const page = row.page && c.pages.find(p => p.filename === row.page!.filename);
      return page ? {...row, page, label: page.label} : row;
    }));
  }
  useEffect(() => {if (warning) warningCard.current?.scrollIntoView({block: 'center', behavior: 'smooth'});}, [warning]);
  useEffect(() => {
    mounted.current = true;
    let active = true;
    api.getCase(caseId).then(c => {
      if (!active) return;
      if (c.status !== 'capturing') {navigate(`/capture/${caseId}/${c.status === 'processing' ? 'processing' : 'overview'}`, {replace: true}); return;}
      setData(c);
      update(c.pages.map(page => ({id: page.filename, page, pdf: page.content_type === 'application/pdf', label: page.label, status: 'uploaded', progress: 100})));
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
      if (existing.length > 1) throw new Error('Upload could not be verified. Please reload the case before continuing.');
      if (existing.length === 1) result = before;
      else {
        try { result = await api.uploadPage(caseId, row.file, row.label, progress => change(row.id, {progress})); }
        catch (uploadError) {
          // Reconcile even after reconnecting, so a lost acknowledgment does not duplicate a page.
          const latest = await api.getCase(caseId).catch(() => null);
          if (!latest || candidates(latest).length !== 1) throw uploadError;
          result = latest;
        }
      }
      const added = candidates(result);
      const page = added[0];
      if (added.length !== 1) throw new Error('Upload could not be verified. Please reload the case before continuing.');
      change(row.id, {page, status: 'uploaded', progress: 100});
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
  function choose(retake?: string) { replacing.current = retake; setHelper(''); camera.current?.click(); }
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
  const ready = !!data && rows.length > 0 && rows.every(r => r.status === 'uploaded') && !busy && !error;
  const reason = !data ? 'Loading case...' : !rows.length ? 'Capture or upload at least one page.' : rows.some(r => r.status === 'failed') ? 'Retry or delete every failed page before processing.' : busy || rows.some(r => r.status !== 'uploaded') ? 'Wait until every page is checked and uploaded.' : error ? 'Resolve the error or reload the case before processing.' : 'All pages uploaded. Ready to process.';
  return <div className="capture-page"><section className="capture-intro"><p className="eyebrow">01 / Capture</p><h1>Capture documents</h1><p>Add every page, then process them together.</p>
    <input ref={camera} type="file" accept="image/*" capture="environment" className="hidden" aria-label="Camera capture" onChange={e => {const files=Array.from(e.target.files ?? []);e.target.value='';const target=replacing.current;replacing.current=undefined;void addFiles(files,target);}}/>
    <input ref={gallery} type="file" accept="image/*,application/pdf" multiple className="hidden" aria-label="Gallery and files" onChange={e=>{const files=Array.from(e.target.files ?? []);e.target.value='';void addFiles(files);}}/>
    <div className="capture-camera"><span className="capture-camera-icon"><Icon name="camera" size={31}/></span><h2>{rows.length?`${rows.length} ${rows.length===1?'page':'pages'} added`:'Ready for your first page?'}</h2><p>{rows.length?`Capture page ${rows.length+1}, or process the pages below.`:'Keep the full page in frame and use even lighting.'}</p><button disabled={!data || busy} onClick={()=>choose()}><Icon name={rows.length?'plus':'camera'}/>{rows.length?'Add another page':'Capture page'}</button><button className="capture-upload" disabled={!data || busy} onClick={()=>{setHelper('');gallery.current?.click();}}><Icon name="upload"/>Upload from gallery or files</button></div>
    {helper && <p role="status" className="review-message">{helper}</p>}{error && <p role="alert">{error} <button className="secondary" onClick={()=>window.location.reload()}>Reload case</button></p>}
  </section>
  {warning && <section ref={warningCard} className="capture-quality" role="alert"><div className="flex gap-2 items-center"><Icon name="info"/><h2>This page may be hard to read</h2></div>{current.current.find(r=>r.id===warning.id)?.url && <img className="h-32 w-full object-contain" src={current.current.find(r=>r.id===warning.id)!.url} alt="Page quality preview"/>}<p>Check that the text is readable before keeping this page.</p><details><summary>Image quality details</summary>{warning.messages.map(m=><p key={m}>{m}</p>)}</details><div className="flex flex-wrap gap-2"><button className="secondary" onClick={()=>{choose(warning.replacement);decision.current?.(false);}}>Retake</button><button onClick={()=>decision.current?.(true)}>Keep anyway</button></div></section>}
  <section className="capture-pages"><div className="review-section-heading"><h2>Pages in this case<span>{rows.length}</span></h2></div>{!rows.length && <p className="review-empty">No pages yet. Capture a page or choose files to begin.</p>}
    <ol>{rows.map((row,index)=><li key={row.id} className="capture-page-row"><div className="capture-thumbnail">{row.pdf?<Icon name="source" size={26}/>:row.url || row.page?<img src={row.url ?? `${api.pageImage(caseId,row.page!.page_no)}?v=${data?.version}`} alt={`Page ${index+1} thumbnail`}/>:<Icon name="spinner" className="icon-spin"/>}</div><div className="capture-page-info"><h3>Page {index+1}<span className={row.status==='failed'?'upload-failed':''} role="status">{row.status==='uploaded'?'Uploaded':row.status==='failed'?'Upload failed':row.status==='preparing'?'Preparing...':`Uploading ${row.progress}%`}</span></h3>{row.status==='uploading' && <progress className="w-full accent-clinical" max={100} value={row.progress} aria-label={`Page ${index+1} upload progress`}/>}<label className="sr-only" htmlFor={`label-${row.id}`}>Document label for page {index+1}</label><select id={`label-${row.id}`} value={row.label ?? ''} disabled={busy} onChange={e=>void label(row,(e.target.value || null) as PageLabel | null)}><option value="">Document type (optional)</option>{labels.map(l=><option key={l}>{l}</option>)}</select>{row.error && <p role="alert">{row.error}</p>}
    <div className="capture-row-actions">{row.status==='failed' && <button disabled={busy} onClick={()=>void retry(row)}>Retry</button>}<button disabled={busy} onClick={()=>choose(row.id)}>Retake</button><button aria-label={`Delete page ${index+1}`} disabled={busy} onClick={()=>void remove(row)}><Icon name="trash"/></button><button aria-label={`Move page ${index+1} up`} disabled={busy || index===0} onClick={()=>void move(index,-1)}><Icon name="up"/></button><button aria-label={`Move page ${index+1} down`} disabled={busy || index===rows.length-1} onClick={()=>void move(index,1)}><Icon name="down"/></button></div></div></li>)}</ol>
  </section><footer className="capture-actions"><p id="process-reason" role="status">{reason}</p><div><button className="secondary" disabled={!data || busy} onClick={()=>choose()}><Icon name="plus"/>Add page</button><button aria-describedby="process-reason" disabled={!ready} onClick={()=>void startProcessing()}><Icon name="arrow"/>Process {rows.length} {rows.length===1?'page':'pages'}</button></div></footer></div>;
}
