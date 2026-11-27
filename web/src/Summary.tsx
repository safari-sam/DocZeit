import {useState} from 'react';
import {Link, useNavigate, useOutletContext, useParams} from 'react-router';
import {api} from './api';
import {DemoFallbackBanner} from './DemoFallbackBanner';
import {IdentityBanner} from './IdentityBanner';
import {Icon} from './Icon';
import {identityMismatch, medicationSchedule, reviewComplete, reviewValue} from './review';
import {useCase} from './useCase';
import type {Context, ValidationReport} from './types';

export function Summary(){
  const {caseId=''}=useParams();
  const {data,setData,error}=useCase(caseId);
  const context=useOutletContext<Context>();
  const navigate=useNavigate();
  const [reviewed,setReviewed]=useState(false),[busy,setBusy]=useState(false),[failure,setFailure]=useState(''),[report,setReport]=useState<ValidationReport|null>(null);
  async function send(){
    if(!reviewed || busy)return;
    setBusy(true);setFailure('');setReport(null);
    try{
      if(data?.status!=='approved')setData(await api.approve(caseId));
      // The transfer endpoint performs official validation before any FHIR write.
      await api.transfer(caseId);
      navigate(`/capture/${caseId}/done`,{replace:true});
    }catch(e){const err=e as Error & {validation?:ValidationReport};setFailure(err.message);if(err.validation)setReport(err.validation);try{setData(await api.getCase(caseId));}catch{}}
    finally{setBusy(false);}
  }
  if(!data)return <section className="card"><h1>Review &amp; transfer</h1><p role={error?'alert':'status'}>{error || 'Loading summary...'}</p></section>;
  if(data.status==='transferred')return <section className="card"><h1>Transferred to KIS</h1><Link className="touch-link" to={`/capture/${caseId}/done`}>View transfer receipt</Link></section>;
  if(identityMismatch(data))return <IdentityBanner data={data}/>;
  if(!reviewComplete(data))return <section className="card space-y-4"><h1>Review is not complete</h1><p>Review each item or use the section's Confirm all before continuing.</p><Link className="touch-link" to={`/capture/${caseId}/overview`}>Back to review</Link></section>;
  const accepted=data.items.filter(i=>['confirmed','edited'].includes(i.review_status));
  const allowed=!context.user || (context.user.role==='physician' && (data.status==='approved' || data.reviewed_by?.username===context.user.username));
  return <div className="summary-page"><header className="review-intro"><p className="eyebrow">03 / Ready to send</p><h1>Review &amp; transfer</h1><p>One final check before sending to the KIS.</p></header><DemoFallbackBanner flags={data.flags}/>
    {(['diagnosis','medication'] as const).map(type=><section className="summary-section" key={type}><h2><Icon name={type==='diagnosis'?'diagnosis':'pill'}/>{type==='diagnosis'?'Diagnoses':'Medications'}<span>{accepted.filter(i=>i.type===type).length}</span></h2><ul>{accepted.filter(i=>i.type===type).map(item=><li key={item.id}><Icon name="check"/><div><strong>{item.type==='diagnosis'?reviewValue(item.text):[reviewValue(item.name),item.strength.value].filter(Boolean).join(' ')}</strong>{item.type==='diagnosis'?item.icd?.code && <p>{item.icd.code} / {item.icd.display}</p>:<p>{medicationSchedule(item)}{item.route.value?` / ${item.route.value}`:''}</p>}</div></li>)}</ul>{!accepted.some(i=>i.type===type) && <p className="review-empty">No {type==='diagnosis'?'diagnoses':'medications'} to send.</p>}</section>)}
    <section className="summary-consent"><label><input type="checkbox" checked={reviewed} disabled={busy || !allowed} onChange={e=>setReviewed(e.target.checked)}/><span>I have reviewed all items</span></label>{!allowed && <p role="status">This case is read-only while another physician reviews it.</p>}{failure && <p role="alert">{failure}</p>}{report && <details className="summary-error"><summary>Validation: {report.errors.count} errors / {report.warnings.count} warnings</summary>{report.errors.messages.map((message,index)=><p key={index}>{message.message} {message.location}</p>)}</details>}<button className="summary-send" disabled={!reviewed || busy || !allowed} onClick={()=>void send()}><Icon name={busy?'spinner':'arrow'} className={busy?'icon-spin':''}/>{busy?'Checking and sending...':data.status==='approved'?'Retry send to KIS':'Approve and send to KIS'}</button><p className="summary-private"><Icon name="lock"/>Source files are cleared from this capture after transfer.</p><Link className="touch-link" to={`/capture/${caseId}/overview`}>Back to review</Link></section>
  </div>;
}
