import {t,useLanguage} from './i18n';
import {useEffect, useState} from 'react';
import {api} from './api';
import type {ICDSelection} from './types';

export const noCode: ICDSelection = {code: null, display: null, source: 'none', catalogue_version: '2026'};
export function IcdPicker({value, onChange}: {value: ICDSelection; onChange: (value: ICDSelection) => void}) {useLanguage();
  const [open, setOpen] = useState(false), [query, setQuery] = useState('');
  const [results, setResults] = useState<ICDSelection[]>([]), [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    let active = true;
    setResults([]); setError('');
    if (!open || !query.trim()) {setLoading(false); return;}
    setLoading(true);
    const timer = setTimeout(() => {api.searchIcd(query).then(rows => {if (active) setResults(rows);}).catch(e => {if (active) setError(e.message);}).finally(() => {if (active) setLoading(false);});}, 300);
    return () => {active = false; clearTimeout(timer);};
  }, [query, open]);
  return <div className="space-y-3"><p className="font-medium">{t("ICD-10-GM")}</p><p>{value.code ? `${value.code} - ${value.display} (${value.source === 'doctor_selected' ? 'doctor selected' : value.source})` : t("No code")}</p>{value.demo_subset && <p className="text-sm text-amber-800">{t("Demo subset · ICD-10-GM")} {value.catalogue_version}</p>}<button type="button" className="secondary" onClick={() => setOpen(v => !v)}>{t("Change code")}</button>{open && <div className="space-y-3 rounded-xl border p-4"><label className="block">{t("Search code or German diagnosis")}<input className="w-full mt-2" value={query} onChange={e => setQuery(e.target.value)} maxLength={500}/></label><button type="button" className="secondary" onClick={() => {onChange(noCode); setOpen(false);}}>{t("No code")}</button>{loading && <p role="status">{t("Searching catalogue...")}</p>}{error && <p role="alert">{t(error)}</p>}<ul className="space-y-2">{results.map(row => <li key={row.code}><button type="button" className="secondary w-full text-left" onClick={() => {onChange({...row, source: 'doctor_selected'}); setOpen(false);}}>{row.code} - {row.display}{row.demo_subset && <span className="block text-sm">{t("Demo subset")}</span>}</button></li>)}</ul>{!loading && query && !results.length && !error && <p>{t("No matching codes found.")}</p>}</div>}</div>;
}
