import {StructuredSummary} from './StructuredSummary';
import {t,useLanguage} from './i18n';
import {ProcessingTimes} from './ProcessingTimes';
import {MedicationStatus} from './MedicationStatus';
import {useState} from 'react';
import {Link, Navigate, useNavigate, useOutletContext, useParams} from 'react-router';
import {api} from './api';
import {DemoFallbackBanner} from './DemoFallbackBanner';
import {IdentityBanner} from './IdentityBanner';
import {Icon} from './Icon';
import {identityMismatch, medicationSchedule, reviewComplete, reviewValue} from './review';
import {useCase} from './useCase';
import type {Context} from './types';

export function Summary(){useLanguage();
  const {caseId=''}=useParams();
  const {data,setData,error}=useCase(caseId);
  const context=useOutletContext<Context>();
  const navigate=useNavigate();
  const [reviewed,setReviewed]=useState(false),[busy,setBusy]=useState(false),[failure,setFailure]=useState('');
  async function send(){
    if(!reviewed || busy)return;
    setBusy(true);setFailure('');
    try{
      await api.submitIntake(caseId);
      navigate(`/capture/${caseId}/done`,{replace:true});
    }catch(e){const err=e as Error;setFailure(err.message);try{setData(await api.getCase(caseId));}catch{}}
    finally{setBusy(false);}
  }
  if(!data)return <section className="card"><h1>{t("Review & transfer")}</h1><p role={error ? "alert" : "status"}>{error || t("Loading summary...")}</p></section>;
  if(data.status==='transferred')return <Navigate to={`/capture/${caseId}/done`} replace/>;
  const readOnly=context.user?.role==='mfa';
  if(!readOnly && identityMismatch(data))return <IdentityBanner data={data}/>;
  if(!readOnly && !reviewComplete(data))return <section className="card space-y-4"><h1>{t("Review is not complete")}</h1><p>{t("Review each item or use the section's Confirm all before continuing.")}</p><Link className="touch-link" to={`/capture/${caseId}/overview`}>{t("Back to review")}</Link></section>;

  const allowed=!context.user || (context.user.role==='physician' && (data.status==='approved' || data.reviewed_by?.username===context.user.username));
  return <div className="summary-page"><header className="review-intro"><p className="eyebrow">{t("03 / Ready to send")}</p><h1>{t("Review & transfer")}</h1><p>{t("Confirm the transcription. Coding and compatibility checks happen in the KIS.")}</p></header><DemoFallbackBanner flags={data.flags}/>
    {readOnly && <p className="review-source-note">{t("Read-only summary of confirmed items.")}</p>}<StructuredSummary data={data}/>{readOnly && <Link className="touch-link" to={`/capture/${caseId}/overview`}>{t("Back to review")}</Link>}
    <ProcessingTimes metrics={data.metrics} pages={data.page_metrics}/>{!readOnly && <section className="summary-consent"><label><input type="checkbox" checked={reviewed} disabled={busy || !allowed} onChange={e=>setReviewed(e.target.checked)}/><span>{t("I have reviewed all items")}</span></label>{!allowed && <p role="status">{t("This case is read-only while another physician reviews it.")}</p>}{failure && <p role="alert">{t(failure)}</p>}<button className="summary-send" disabled={!reviewed || busy || !allowed} onClick={()=>void send()}><Icon name={busy ? "spinner" : "arrow"} className={busy ? "icon-spin" : ""}/>{busy ? t("Starting send...") : t("Send to KIS")}</button><p className="summary-private"><Icon name="lock"/>{t("Source files are cleared from this capture after transfer.")}</p><Link className="touch-link" to={`/capture/${caseId}/overview`}>{t("Back to review")}</Link></section>}
  </div>;
}
