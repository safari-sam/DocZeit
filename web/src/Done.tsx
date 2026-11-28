import {t,useLanguage,locale} from './i18n';
import {ProcessingTimes} from './ProcessingTimes';
import {MedicationStatus} from './MedicationStatus';
import {useEffect, useState} from 'react';
import {Link, useParams} from 'react-router';
import {useCase} from './useCase';
import {api} from './api';
import {medicationSchedule, reviewValue} from './review';
import {Icon} from './Icon';

export function Done(){useLanguage();
  const {caseId=''}=useParams();
  const {data,error,reload,setData}=useCase(caseId);
  const [failure,setFailure]=useState(''),[busy,setBusy]=useState(false);
  useEffect(()=>{
    if(!data || data.status==='transferred' || data.transfer_state==='failed')return;
    const timer=setInterval(()=>void reload().catch(()=>setFailure('Connection interrupted. Refresh to check sending status.')),2000);
    return()=>clearInterval(timer);
  },[caseId,data?.status,data?.transfer_state,reload]);
  async function retry(){setBusy(true);setFailure('');try{await api.submitIntake(caseId);setData(await api.getCase(caseId));}catch(e){setFailure((e as Error).message);}finally{setBusy(false);}}
  if(!data)return <section className="card"><h1>{t("Clinical summary")}</h1><p role="status">{error || t("Loading summary...")}</p></section>;
  const sent=data.delivery_status==='delivered' || data.status==='transferred';
  const elapsed=Math.max(0,Math.floor((new Date(data.approved_at || data.created_at).getTime()-new Date(data.started_at).getTime())/1000));
  return <div className="summary-page"><header className="review-intro"><h1>{data.intake_id ? t("Sent to KIS intake - captured and reviewed in {0}:{1}",{"0":Math.floor(elapsed/60),"1":String(elapsed%60).padStart(2,'0')}) : sent ? t("Transferred to KIS") : t("Sending to KIS intake")}</h1>{!sent && <p role="status">{data.delivery_error || data.transfer_error || t("Intake delivery continues in the background. You can start a new case.")}</p>}{data.intake_id && <p className={`delivery-status ${data.delivery_status || "sending"}`} role="status">{data.delivery_status==='delivered' ? t("Delivered - awaiting coding in KIS") : data.delivery_status==='failed' ? t("Delivery failed - retry required") : t("Sending to KIS intake...")}</p>}</header>
    <section className="summary-section"><dl><dt>{t("Scanned on")}</dt><dd>{new Date(data.created_at).toLocaleString(locale())}</dd><dt>{t("Document / discharge summary date")}</dt><dd>{data.document_date || t("Not stated")}</dd></dl><p className="review-footnote">{t("The document date is the source date for the diagnoses and medications below; individual diagnosis or prescription dates may differ.")}</p></section>
    {(['diagnosis','medication'] as const).map(type=><section className="summary-section" key={type}><h2><Icon name={type==='diagnosis' ? "diagnosis" : "pill"}/>{type==='diagnosis' ? t("Diagnoses") : t("Medications")}</h2><ul>{data.items.filter(i=>i.type===type && ['confirmed','edited'].includes(i.review_status)).map(item=><li key={item.id}><Icon name="check"/><div><strong>{item.type==='diagnosis' ? reviewValue(item.text) : [reviewValue(item.name),item.strength.value].filter(Boolean).join(' ')}</strong>{item.type==='medication' && <><MedicationStatus item={item}/><p>{medicationSchedule(item)}</p></>}</div></li>)}</ul></section>)}
    <ProcessingTimes metrics={data.metrics} pages={data.page_metrics}/>{failure && <p role="alert">{t(failure)}</p>}{data.transfer_state==='failed' && <button disabled={busy} onClick={()=>void retry()}>{t("Retry sending")}</button>}<Link className="primary-link" to="/scan/patient">{t("New case")}</Link>
  </div>;
}
