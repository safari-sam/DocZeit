import {t,useLanguage} from './i18n';
import {HandwritingNotice} from './HandwritingNotice';
import {useState} from 'react';
import {Link, Navigate, useNavigate, useParams} from 'react-router';
import {api} from './api';
import {useAuth} from './Auth';
import {DemoFallbackBanner} from './DemoFallbackBanner';
import {useCase} from './useCase';
import type {Item} from './types';
import {ReviewRow} from './Overview';
import {fieldText, flagLabel} from './review';

function itemLabel(item: Item) {
  return item.type === 'medication' ? fieldText(item.name) : fieldText(item.text);
}

export function MfaPreview() {useLanguage();
  const {caseId = ''} = useParams();
  const navigate = useNavigate();
  const {data, error, setData} = useCase(caseId);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState('');
  async function submit() {
    setBusy(true); setFailure('');
    try {setData(await api.submit(caseId)); navigate(`/capture/${caseId}/submitted`, {replace: true});}
    catch (e) {setFailure((e as Error).message);} finally {setBusy(false);}
  }
  if (!data) return <section className="card"><h1>{t("Extraction preview")}</h1><p role={error ? "alert" : "status"}>{error || t("Loading case…")}</p></section>;
  if (data.status === 'capturing') return <Navigate to={`/capture/${caseId}/pages`} replace/>;
  if (data.status === 'processing') return <Navigate to={`/capture/${caseId}/processing`} replace/>;
  if (data.status === 'transferred') return <Navigate to={`/capture/${caseId}/done`} replace/>;
  return <section className="review-page">
    <DemoFallbackBanner flags={data.flags}/><HandwritingNotice items={data.items}/>
    <section className="card space-y-3"><p className="eyebrow">{t("Read-only extraction preview")}</p><h1>{t("Check the extracted information")}</h1><p>{t("Review the items and source flags. Medical assistants cannot edit or confirm extracted information.")}</p><p><strong>{t("Patient identity:")}</strong> {data.identity_check === 'match' ? t("Match") : data.identity_check === 'mismatch' ? t("Mismatch — physician review required") : data.identity_check === 'not_found' ? t("Not found") : t("Not checked")}</p>{data.identity_found_text && <blockquote className="source-quote">{data.identity_found_text}</blockquote>}</section>
    <Link className="touch-link" to={`/capture/${caseId}/summary`}>{t("View summary")}</Link>
    {(['diagnosis','medication'] as const).map(type=><section className="review-section" key={type}><div className="review-section-heading"><h2>{type==='diagnosis' ? t("Diagnoses") : t("Medications")}<span>{data.items.filter(i=>i.type===type).length}</span></h2></div><div className="review-group">{data.items.filter(i=>i.type===type).map(item=><ReviewRow key={item.id} item={item} data={data} readOnly/>)}</div></section>)}
    {data.flags.length > 0 && <section className="card"><h2 className="font-semibold">{t("Case flags")}</h2><ul className="mt-2 list-disc pl-5">{data.flags.map(flag => <li key={flag}>{flagLabel(flag)}</li>)}</ul></section>}
    {failure && <p role="alert">{t(failure)}</p>}
    {data.status === 'review' ? <button className="w-full" disabled={busy || data.processing?.step !== 'done'} onClick={() => void submit()}>{busy ? t("Submitting…") : t("Submit for physician review")}</button> : <section className="card space-y-3" role="status"><h2 className="font-semibold">{t("Submitted for physician review")}</h2><p>{data.status === 'approved' ? t("Approved by {0}. Waiting for transfer.",{"0":data.approved_by?.display_name || t("a physician")}) : data.status === 'in_review' ? t("In review by {0}.",{"0":data.reviewed_by?.display_name || t("a physician")}) : t("Your case is waiting in the physician review queue.")}</p><Link className="touch-link" to="/home">{t("Back to home")}</Link></section>}
  </section>;
}

export function Submitted() {useLanguage();
  const {caseId = ''} = useParams();
  const {data, error} = useCase(caseId);
  const {user} = useAuth();
  if (!data) return <section className="card"><h1>{t("Submission status")}</h1><p role={error ? "alert" : "status"}>{error || t("Loading case…")}</p></section>;
  if (data.status === 'transferred') return <Navigate to={`/capture/${caseId}/done`} replace/>;
  return <section className="card space-y-4" role="status"><p className="eyebrow">{t("Submitted")}</p><h1>{t("Sent for physician review")}</h1><p>{data.patient.name} · {data.patient.case_number}</p><p>{data.status === 'approved' ? t("Approved by {0}. Waiting for transfer.",{"0":data.approved_by?.display_name || t("a physician")}) : data.status === 'in_review' ? t("In review by {0}.",{"0":data.reviewed_by?.display_name || t("a physician")}) : t("The case is in the physician review queue.")}</p><p className="text-sm text-slate-600">{t("Submitted by")} {data.submitted_by?.display_name || user?.display_name || t("you")}.</p><Link className="primary-link" to="/home">{t("Back to home")}</Link></section>;
}
