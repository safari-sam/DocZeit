import {useCallback, useEffect, useState} from 'react';
import {api} from './api';
import type {Case} from './types';

export function useCase(caseId: string) {
  const [data, setData] = useState<Case>();
  const [error, setError] = useState('');
  const reload = useCallback(async () => {const c = await api.getCase(caseId); setData(c); return c;}, [caseId]);
  useEffect(() => {
    let active = true;
    setData(undefined); setError('');
    api.getCase(caseId).then(c => {if (active) setData(c);}).catch(e => {if (active) setError(e.message);});
    return () => {active = false;};
  }, [caseId]);
  useEffect(() => {
    if (!data || !['awaiting_review', 'in_review'].includes(data.status)) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const latest = await api.getCase(caseId);
        if (active) {setData(latest); setError('');}
      } catch(e) {if (active) setError((e as Error).message);}
      finally {if (active) timer = setTimeout(() => void poll(), 20000);}
    }
    timer = setTimeout(() => void poll(), 20000);
    return () => {active = false; clearTimeout(timer);};
  }, [caseId, data?.status]);
  return {data, setData, error, setError, reload};
}
