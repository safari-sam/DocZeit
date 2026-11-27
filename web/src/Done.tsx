import {MedicationStatus} from './MedicationStatus';
import {useEffect, useState} from 'react';
import {Link, useParams} from 'react-router';
import {useCase} from './useCase';
import {api} from './api';
import {medicationSchedule, reviewValue} from './review';
import {Icon} from './Icon';

export function Done(){
  const {caseId=''}=useParams();
  const {data,error,reload,setData}=useCase(caseId);
  const [failure,setFailure]=useState(''),[busy,setBusy]=useState(false);
  useEffect(()=>{
    if(!data || data.status==='transferred' || data.transfer_state==='failed')return;
    const timer=setInterval(()=>void reload().catch(()=>setFailure('Connection interrupted. Refresh to check sending status.')),2000);
    return()=>clearInterval(timer);
  },[caseId,data?.status,data?.transfer_state,reload]);
  async function retry(){setBusy(true);setFailure('');try{setData(await api.send(caseId));}catch(e){setFailure((e as Error).message);}finally{setBusy(false);}}
  if(!data)return <section className="card"><h1>Clinical summary</h1><p role="status">{error || 'Loading summary...'}</p></section>;
  const sent=data.status==='transferred' && !!data.transfer_ack;
  return <div className="summary-page"><header className="review-intro"><h1>{sent?'Transferred to KIS':data.transfer_state==='failed'?'Sending needs attention':'Sending to KIS'}</h1>{!sent && <p role="status">{data.transfer_error || 'Sending continues in the background. You can start a new case.'}</p>}</header>
    <section className="summary-section"><dl><dt>Scanned on</dt><dd>{new Date(data.created_at).toLocaleString('en-GB')}</dd><dt>Document / discharge summary date</dt><dd>{data.document_date || 'Not stated'}</dd></dl><p className="review-footnote">The document date is the source date for the diagnoses and medications below; individual diagnosis or prescription dates may differ.</p></section>
    {(['diagnosis','medication'] as const).map(type=><section className="summary-section" key={type}><h2><Icon name={type==='diagnosis'?'diagnosis':'pill'}/>{type==='diagnosis'?'Diagnoses':'Medications'}</h2><ul>{data.items.filter(i=>i.type===type && ['confirmed','edited'].includes(i.review_status)).map(item=><li key={item.id}><Icon name="check"/><div><strong>{item.type==='diagnosis'?reviewValue(item.text):[reviewValue(item.name),item.strength.value].filter(Boolean).join(' ')}</strong>{item.type==='medication' && <><MedicationStatus item={item}/><p>{medicationSchedule(item)}</p></>}</div></li>)}</ul></section>)}
    {failure && <p role="alert">{failure}</p>}{data.transfer_state==='failed' && <button disabled={busy} onClick={()=>void retry()}>Retry sending</button>}<Link className="primary-link" to="/scan/patient">New case</Link>
  </div>;
}
