import {useEffect, useRef, useState} from 'react';
import {Link, useNavigate, useParams} from 'react-router';
import {api} from './api';
import type {ProcessingState} from './types';
import {DemoFallbackBanner} from './DemoFallbackBanner';

const steps = [{key: 'reading', label: 'Reading pages'}, {key: 'extracting', label: 'Extracting medications and diagnoses'}, {key: 'checking', label: 'Checking against source'}, {key: 'coding', label: 'Finding ICD-10-GM suggestions'}];
export function Processing() {
  const {caseId = ''} = useParams();
  const navigate = useNavigate();
  const [attempt, setAttempt] = useState(0);
  const [progress, setProgress] = useState<ProcessingState>({step: 'reading', message: 'Starting document processing.'});
  const [error, setError] = useState('');
  const [flags, setFlags] = useState<string[]>([]);
  const request = useRef<{id: string; attempt: number; promise: ReturnType<typeof api.getCase>} | null>(null);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    setError('');
    setProgress({step: 'reading', message: 'Starting document processing.'});
    if (!request.current || request.current.id !== caseId || request.current.attempt !== attempt) {
      request.current = {id: caseId, attempt, promise: api.getCase(caseId).then(c => {
        if (c.status !== 'capturing') return c;
        if (!c.pages.length) throw new Error('Capture at least one page before processing.');
        return api.process(caseId);
      })};
    }
    async function poll() {
      try {
        const state = await api.processing(caseId);
        if (!active) return;
        setProgress(state);
        if (state.step === 'error') {setError(state.message); return;}
        if (state.step === 'done') {navigate(`/capture/${caseId}/overview`, {replace: true}); return;}
        timer = setTimeout(poll, 750);
      } catch(e) {if (active) setError((e as Error).message);}
    }
    request.current.promise.then(c => {
      if (!active) return;
      setFlags(c.flags);
      if (['review', 'approved', 'transferred'].includes(c.status)) navigate(`/capture/${caseId}/overview`, {replace: true});
      else void poll();
    }).catch(e => {if (active) setError(e.message);});
    return () => {active = false; clearTimeout(timer);};
  }, [caseId, attempt, navigate]);
  const index = progress.step === 'done' ? steps.length : Math.max(0, steps.findIndex(s => s.key === progress.step));
  return <><DemoFallbackBanner flags={flags}/><section className="card space-y-5"><p className="eyebrow">02 / Processing</p><h1>Processing documents</h1><p className="text-sm text-slate-500 break-all">{caseId}</p><p className="text-slate-600" role="status">{progress.message}</p><ol className="space-y-4" aria-live="polite">{steps.map((s, i) => <li className="flex gap-4 items-center" key={s.key}><span className={`rounded-full w-10 h-10 flex items-center justify-center ${i <= index ? 'bg-clinical text-white' : 'bg-slate-100'}`}>{i < index ? '?' : i + 1}</span><div><p className="font-semibold">{s.label}</p><p className="text-sm text-slate-500">{error ? 'Paused' : i < index ? 'Complete' : i === index ? 'In progress' : 'Waiting'}</p></div></li>)}</ol>{error && <div role="alert"><p>{error}</p><div className="flex flex-wrap gap-3 mt-4"><button onClick={() => setAttempt(a => a + 1)}>Retry processing</button><Link className="touch-link" to={`/capture/${caseId}/pages`}>Back to pages</Link></div><p className="text-sm mt-3">Your uploaded pages are kept in this case.</p></div>}</section></>;
}
