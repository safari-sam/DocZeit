import {t,useLanguage,locale} from './i18n';
import {useEffect, useRef, useState} from 'react';
import {Link, useBlocker, useNavigate, useOutletContext, useParams} from 'react-router';
import {api} from './api';
import {DemoFallbackBanner} from './DemoFallbackBanner';
import {IdentityBanner} from './IdentityBanner';
import {SourcePreview} from './SourcePreview';
import {noCode} from './IcdPicker';
import {useCase} from './useCase';
import {blocked, certaintyLabels, fieldLabels, flagLabel, identityMismatch, medicationFields, medicationStatuses} from './review';
import type {Case, Context, DiagnosisItem, FieldValue, Item, ItemFields, MedicationItem} from './types';

interface Draft { fields: Record<string, FieldValue>; med_status: MedicationItem['med_status']; certainty: DiagnosisItem['certainty']; icd: DiagnosisItem['icd'] }
function createDraft(item: Item, data: Case): Draft {
  const fields: Record<string, FieldValue> = {};
  if (item.type === 'medication') medicationFields.forEach(key => {fields[key] = {...item[key]};});
  else fields.text = {...item.text};
  fields.date_text={...(item.date_text || {value:null,state:'not_stated'})};
  // Retained OCR values are suggestions ready for explicit source review, including
  // older cases with blanket unreadable states. Save records the physician decision.
  Object.values(fields).forEach(field => {if(field.state==='unreadable' && field.value?.trim())field.state='stated';});
  return {fields, med_status: item.type === 'medication' ? item.med_status : 'unknown', certainty: item.type === 'diagnosis' ? item.certainty : 'G', icd: item.type === 'diagnosis' ? item.icd ?? noCode : noCode};
}
function original(item: Item, key: string): unknown {
  const entry = item.edit_history.find(h => h.field === key);
  return entry ? entry.old_value : (item as unknown as Record<string, unknown>)[key];
}
function display(value: unknown): string {
  if (value === null || value === undefined || value === '') return t('Not stated');
  if (typeof value === 'object' && !Array.isArray(value)) {
    const v = value as Record<string, unknown>;
    if ('state' in v) return v.state === 'not_stated' ? t('Not stated') : v.value ? String(v.value) : t('Unreadable');
    if ('code' in v) return `${v.code}${v.display ? ` - ${v.display}` : ''}`;
  }
  if (Array.isArray(value)) return value.map(v => flagLabel(String(v))).join('; ') || t('No flags');
  return String(value);
}

export function ItemEditor() {useLanguage();
  const {caseId = '', itemId = ''} = useParams();
  const {data, setData, error} = useCase(caseId);
  if (!data) return <section className="card"><h1>{t("Edit extracted item")}</h1><p role={error ? "alert" : "status"}>{error || t("Loading item...")}</p></section>;
  const item = data.items.find(i => i.id === itemId);
  if (!item) return <section className="card"><h1>{t("Item not found")}</h1><Link className="touch-link" to={`/capture/${caseId}/overview`}>{t("Back to review")}</Link></section>;
  if (identityMismatch(data)) return <IdentityBanner data={data}/>;
  return <EditorForm key={`${caseId}/${itemId}`} item={item} data={data} onUpdate={setData}/>;
}
function EditorForm({item, data, onUpdate}: {item: Item; data: Case; onUpdate: (c: Case) => void}) {useLanguage();
  const navigate = useNavigate();
  const context = useOutletContext<Context>();
  const [draft, setDraft] = useState(() => createDraft(item, data));
  const initial = useRef(JSON.stringify(createDraft(item, data)));
  const [reason, setReason] = useState(item.rejection_reason ?? '');
  const initialReason = useRef(reason);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [confirmReject, setConfirmReject] = useState(false);
  const allowLeave = useRef(false);
  const dirty = JSON.stringify(draft) !== initial.current || reason !== initialReason.current;
  const blocker = useBlocker(() => dirty && !allowLeave.current);
  const editable = !identityMismatch(data) && (context.user ? context.user.role === 'physician' && data.status === 'in_review' && data.reviewed_by?.username === context.user.username : data.status === 'review');
  useEffect(() => {
    function warn(e: BeforeUnloadEvent) {if (dirty && !allowLeave.current) {e.preventDefault(); e.returnValue = '';}}
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  function changeField(key: string, value: FieldValue) {setDraft(current => ({...current, fields: {...current.fields, [key]: value}}));}
  async function save() {
    setError('');
    for (const [key, field] of Object.entries(draft.fields)) {
      if (key!=='date_text' && field.state === 'stated' && !field.value?.trim()) {setError(`Enter ${fieldLabels[key]} or mark it Not stated.`); return;}
    }
    const fields: ItemFields = item.type === 'medication'
      ? {...draft.fields, med_status: draft.med_status}
      : {text: draft.fields.text,date_text:draft.fields.date_text, certainty: draft.certainty, icd: draft.icd};
    fields.date_text=draft.fields.date_text.value?.trim()?draft.fields.date_text:{value:null,state:'not_stated'};
    setBusy(true);
    try {
      await api.patchItem(data.id, item.id, 'confirmed', fields, true);
      allowLeave.current = true;
      navigate(`/capture/${data.id}/overview`);
    } catch(e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  async function reject() {
    setBusy(true); setError('');
    try {
      await api.patchItem(data.id, item.id, 'rejected', undefined, false, reason || undefined);
      allowLeave.current = true;
      navigate(`/capture/${data.id}/overview`);
    } catch(e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  return <div className="space-y-6 pb-48"><section className="card space-y-4"><p className="eyebrow">{t("Individual review")}</p><h1>{item.type === 'medication' ? t("Edit medication") : t("Edit diagnosis")}</h1><p className="text-sm text-slate-500">{t("Page")} {item.source.page}</p><SourcePreview caseId={data.id} item={item} large/><blockquote className="source-quote">{item.source.quote}</blockquote></section><DemoFallbackBanner flags={data.flags}/><IdentityBanner data={data} onUpdate={onUpdate}/>
    <section className="card space-y-5"><h2 className="text-xl font-semibold">{t("Review fields against the source")}</h2>{blocked(item) && <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 space-y-2"><p className="font-semibold">{t("Please check with the source.")}</p><p>{t("Extracted values are prefilled below. If correct, click Save to confirm. Edit only what needs changing, or reject an item you cannot verify.")}</p>{item.flags.filter(f => f.startsWith('block:')).map(flag => <p key={flag} className="text-sm">{flagLabel(flag)}</p>)}</div>}
    <fieldset disabled={!editable || busy} className="space-y-6">
      {Object.entries(draft.fields).map(([key, field]) => <div key={key}><label className="block font-medium" htmlFor={`field-${key}`}>{t(fieldLabels[key])}</label><input id={`field-${key}`} className={`mt-2 w-full ${field.state === 'unreadable' ? "border-red-400" : ""}`} value={field.value ?? ""} disabled={field.state === 'not_stated'} onChange={e => changeField(key, {value: e.target.value, state: 'stated'})}/><p className="mt-1 text-sm text-slate-500">{t("Extracted:")} <span className="whitespace-pre-wrap">{display(original(item, key))}</span></p>{field.state === 'unreadable' && <p className="text-sm text-red-700">{t("Unreadable - check the source and enter a value, or mark Not stated.")}</p>}<label className="flex items-center gap-3 min-h-12"><input type="checkbox" checked={field.state === 'not_stated'} onChange={e => changeField(key, e.target.checked ? {value: null, state: 'not_stated'} : {value: field.value ?? '', state: 'stated'})}/>{t("Not stated")}</label></div>)}
      {item.type === 'medication' ? <div><label htmlFor="med-status" className="block font-medium">{t("Medication status")}</label><select id="med-status" className="mt-2 w-full" value={draft.med_status} onChange={e => setDraft(d => ({...d, med_status: e.target.value as Draft['med_status']}))}>{Object.entries(medicationStatuses).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}</select><p className="text-sm text-slate-500 mt-1">{t("Extracted:")} {t(medicationStatuses[original(item, 'med_status') as Draft['med_status']])}</p></div> : <><div><label htmlFor="certainty" className="block font-medium">{t("Diagnosis certainty")}</label><select id="certainty" className="mt-2 w-full" value={draft.certainty} onChange={e => setDraft(d => ({...d, certainty: e.target.value as Draft['certainty']}))}>{Object.entries(certaintyLabels).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}</select><p className="text-sm text-slate-500 mt-1">{t("Extracted:")} {t(certaintyLabels[original(item, 'certainty') as Draft['certainty']])}</p></div><p className="text-sm">{draft.icd.source==='document' && draft.icd.code ? t("{0} - code from document",{"0":draft.icd.code}) : t("ICD coding is completed in the KIS intake worklist.")}</p></>}
      <label className="block">{t("Reason if rejecting (optional)")}<textarea className="w-full mt-2" maxLength={500} rows={2} value={reason} onChange={e => setReason(e.target.value)}/></label>
    </fieldset>{!editable && <p role="status">{t("This case has been approved. Items can no longer be changed.")}</p>}{error && <p role="alert">{t(error)}</p>}</section>
    <section className="card space-y-3"><h2 className="font-semibold text-lg">{t("Item history")}</h2>{!item.edit_history.length ? <p className="text-slate-500">{t("No review changes yet.")}</p> : <ol className="space-y-4">{item.edit_history.map((h, i) => <li key={i} className="border-l-2 border-clinical pl-4 text-sm"><p className="font-semibold">{t(fieldLabels[h.field] ?? (h.field === 'flags' ? 'Source review flags' : h.field === 'review_status' ? 'Review status' : h.field === 'rejection_reason' ? 'Rejection reason' : 'Review change'))}</p><p className="whitespace-pre-wrap break-words">{display(h.old_value)} → {display(h.new_value)}</p><p className="text-slate-500">{new Date(h.at).toLocaleString(locale())} · {h.by === context.practitioner.id ? context.practitioner.name : h.by}</p></li>)}</ol>}</section>
    <div className="action-bar"><div className="max-w-5xl mx-auto space-y-2"><p className="text-sm text-slate-600">{t("Save confirms this item and records changes. The original quote is kept unchanged.")}</p><div className="flex flex-wrap gap-3"><button disabled={!editable || busy} onClick={() => void save()}>{busy ? t("Saving...") : t("Save")}</button><button className="secondary" disabled={!editable || busy} onClick={() => JSON.stringify(draft) !== initial.current ? setConfirmReject(true) : void reject()}>{t("Reject")}</button><button className="secondary" disabled={busy} onClick={() => navigate(`/capture/${data.id}/overview`)}>{t("Cancel")}</button></div></div></div>
    {confirmReject && <div className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-5"><section role="alertdialog" aria-modal="true" aria-labelledby="reject-title" className="card max-w-md space-y-4"><h2 id="reject-title" className="font-semibold text-xl">{t("Reject and discard field edits?")}</h2><p>{t("Your unsaved field changes will be discarded. The rejection reason will be saved.")}</p><div className="flex flex-wrap gap-3"><button autoFocus className="secondary" disabled={busy} onClick={() => setConfirmReject(false)}>{t("Keep editing")}</button><button disabled={busy} onClick={() => {setConfirmReject(false); void reject();}}>{t("Reject item")}</button></div></section></div>}
    {blocker.state === 'blocked' && <div className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-5"><section role="alertdialog" aria-modal="true" aria-labelledby="unsaved-title" className="card max-w-md space-y-4"><h2 id="unsaved-title" className="font-semibold text-xl">{t("Discard unsaved changes?")}</h2><p>{t("Your edits have not been saved.")}</p><div className="flex flex-wrap gap-3"><button autoFocus onClick={() => blocker.reset()}>{t("Keep editing")}</button><button className="secondary" onClick={() => blocker.proceed()}>{t("Discard changes")}</button></div></section></div>}
  </div>;
}
