import {useEffect, useState} from 'react';
import {Link, Navigate, useOutletContext, useParams} from 'react-router';
import {api} from './api';
import {DemoFallbackBanner} from './DemoFallbackBanner';
import {IdentityBanner} from './IdentityBanner';
import {SourcePreview} from './SourcePreview';
import {Icon} from './Icon';
import {useCase} from './useCase';
import {blocked, certaintyLabels, flagLabel, identityMismatch, identityResolved, medicationSchedule, needsDecision, reviewComplete, reviewValue, statedCode} from './review';
import type {Case, Context, Item} from './types';

const types=['diagnosis','medication'] as const;
const names={diagnosis:'diagnoses',medication:'medications'};
export function Overview(){const {caseId=''}=useParams();return <ReviewList key={caseId} caseId={caseId}/>;}
function ReviewList({caseId}:{caseId:string}){
  const {data,setData,error,setError}=useCase(caseId);
  const context=useOutletContext<Context>();
  const [busy,setBusy]=useState(false),[claiming,setClaiming]=useState(false),[notice,setNotice]=useState('');
  useEffect(()=>{
    if(!data || context.user?.role!=='physician' || !['review','awaiting_review'].includes(data.status))return;
    let active=true;setClaiming(true);
    api.claim(caseId).then(c=>{if(active){setClaiming(false);setData(c);}}).catch(async e=>{if(active){setClaiming(false);setError((e as Error).message);try{setData(await api.getCase(caseId));}catch{}}});
    return()=>{active=false;};
  },[caseId,context.user?.role,data?.status,setData,setError]);
  async function confirm(type:Item['type']){
    if(!data)return;setBusy(true);setError('');setNotice('');
    try{
      const result=await api.confirmAll(caseId,data.items.filter(i=>i.type===type && i.review_status==='pending').map(i=>i.id));
      setData({...data,items:result.items,version:result.version});
      setNotice(result.skipped_item_ids.length?'Confirmed the available items. Highlighted source blocks still need an individual source review.':`All ${names[type]} checked.`);
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function ok(item:Item){setBusy(true);setError('');try{setData(await api.patchItem(caseId,item.id,'confirmed'));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
  if(!data)return <section className="card"><h1>Review extracted information</h1><p role={error?'alert':'status'}>{error || 'Loading review...'}</p></section>;
  if(data.status==='transferred')return <Navigate to={`/capture/${caseId}/done`} replace/>;
  if(data.status==='capturing')return <Navigate to={`/capture/${caseId}/pages`} replace/>;
  if(data.status==='processing')return <Navigate to={`/capture/${caseId}/processing`} replace/>;
  const editable=!claiming && (context.user?context.user.role==='physician' && data.status==='in_review' && data.reviewed_by?.username===context.user.username:data.status==='review');
  const complete=reviewComplete(data);
  const reviewed=data.items.filter(i=>!needsDecision(i)).length;
  const blockedCount=data.items.filter(blocked).length;
  return <div className="review-page"><header className="review-intro"><p className="eyebrow">02 / Clinical review</p><h1>Review documents</h1><p>{data.items.filter(i=>i.type==='diagnosis').length} diagnoses / {data.items.filter(i=>i.type==='medication').length} medications / {data.pages.length} source pages</p></header>
    <div className="review-source-note"><Icon name="info"/><span>Please check with the source. Highlighted values need a closer look.</span></div><DemoFallbackBanner flags={data.flags}/>
    {(identityMismatch(data) || !identityResolved(data)) && <IdentityBanner data={data} onUpdate={setData}/>}
    {claiming && <p className="review-message" role="status">Opening your review...</p>}
    {!editable && data.reviewed_by && data.reviewed_by.username!==context.user?.username && <p className="review-message" role="status">In review by {data.reviewed_by.display_name}. This view is read-only.</p>}
    {error && <p role="alert">{error}</p>}{notice && <p className="review-message" role="status">{notice}</p>}
    {<><nav className="review-jumps" aria-label="Review sections"><a href="#diagnosis-section"><Icon name="diagnosis"/>Diagnoses</a><a href="#medication-section"><Icon name="pill"/>Medications</a></nav>
    {types.map(type=>{
      const section=data.items.filter(i=>i.type===type).sort((a,b)=>a.source.page-b.source.page || (a.source.bbox?.[1]??0)-(b.source.bbox?.[1]??0));
      const attention=section.filter(i=>needsDecision(i) && (i.flags.length>0 || Object.values(i).some(v=>v && typeof v==='object' && 'state' in v && v.state==='unreadable')));
      const normal=section.filter(i=>!attention.includes(i));
      const eligible=section.filter(i=>i.review_status==='pending' && !blocked(i)).length;
      return <section className="review-section" id={`${type}-section`} key={type} aria-labelledby={`${type}-heading`}><div className="review-section-heading"><div><p className="eyebrow">{type==='diagnosis'?'Step 1 of 2':'Step 2 of 2'}</p><h2 id={`${type}-heading`}>{type==='diagnosis'?'Diagnoses':'Medications'}<span>{section.length}</span></h2></div><Icon name={type==='diagnosis'?'diagnosis':'pill'} size={23}/></div>
      {!section.length && <p className="review-empty">No {names[type]} found in the document.</p>}
      {attention.length>0 && <div className="review-group"><p className="review-group-label">Needs attention / {attention.length}</p>{attention.map(item=><ReviewRow key={item.id} item={item} data={data} editable={editable && identityResolved(data)} busy={busy} onOk={()=>void ok(item)}/>)}</div>}
      {normal.length>0 && <div className="review-group">{attention.length>0 && <p className="review-group-label">Other entries / {normal.length}</p>}{normal.map(item=><ReviewRow key={item.id} item={item} data={data} editable={editable && identityResolved(data)} busy={busy} onOk={()=>void ok(item)}/>)}</div>}
      {editable && <div className="review-section-confirm"><p>{section.every(i=>!needsDecision(i))?`All ${names[type]} have been reviewed.`:eligible?`Confirm all accepts the displayed values, including scan-quality warnings.`:'Resolve highlighted source blocks in Edit, or reject the item.'}</p><button disabled={busy || !identityResolved(data) || !eligible} onClick={()=>void confirm(type)}><Icon name="check"/>{`Confirm all ${names[type]} (${eligible})`}</button></div>}
      </section>;
    })}<p className="review-footnote">Only documented values are shown. Missing details remain "Not stated". Original source wording is kept unchanged.</p>
    <footer className="review-footer"><div><div className="review-progress-label"><span>{reviewed} of {data.items.length} reviewed</span><span>{blockedCount?`${blockedCount} source checks`:'Source-linked review'}</span></div><progress max={Math.max(1,data.items.length)} value={reviewed} aria-label="Review progress"/>{complete && editable?<Link className="primary-link" to={`/capture/${caseId}/summary`}>Continue to summary<Icon name="arrow"/></Link>:<button disabled>{claiming?'Opening review...':!identityResolved(data)?'Confirm patient identity to continue':blockedCount?`Resolve ${blockedCount} source ${blockedCount===1?'check':'checks'} to continue`:`Review ${data.items.length-reviewed} remaining ${data.items.length-reviewed===1?'item':'items'}`}</button>}</div></footer></>}
  </div>;
}

export function ReviewRow({item,data,editable=false,busy=false,onOk,readOnly=false}:{item:Item;data:Case;editable?:boolean;busy?:boolean;onOk?:()=>void;readOnly?:boolean}){
  const verified=item.review_status==='confirmed' || item.review_status==='edited';
  const attention=!verified && item.review_status!=='rejected' && (item.flags.length>0 || blocked(item));
  const code=statedCode(item,data);
  const title=item.type==='medication'?[reviewValue(item.name),item.strength.value].filter(Boolean).join(' '):reviewValue(item.text);
  const note=blocked(item)?'Check the source, then use Edit to resolve this item.':attention?'Please check the highlighted values with the source.':'';
  return <article id={`review-${item.id}`} className={`review-row ${attention?'needs-check':''} ${verified?'is-checked':''} ${item.review_status==='rejected'?'is-rejected':''}`}>
    <div className="review-row-main"><div className="review-row-copy"><h3>{title}</h3>{item.type==='medication'?<><p className="review-row-detail">{[item.dose_form.value,medicationSchedule(item)].filter(Boolean).join(' / ')}</p>{item.route.value && <p className="review-row-meta">{item.route.value}</p>}{item.med_status!=='unknown' && <span className={`review-status med-${item.med_status}`}>{item.med_status==='new'?'New':item.med_status==='stopped'?'Stopped':item.med_status==='changed'?'Changed':'Unchanged'}</span>}</>:<><p className="review-row-detail">{code?`${code.code} / ${code.display}`:'No ICD code'}</p><span className={`review-status certainty-${item.certainty}`}>{certaintyLabels[item.certainty]}</span>{code?.source==='suggested' && <span className="review-row-meta"> Suggested code</span>}{code?.demo_subset && <span className="review-row-meta"> / Demo subset</span>}</>}
      <p className="review-row-meta">Page {item.source.page}{item.type==='medication' && item.table_dosage?.length?' / Dose copied from table columns':''}</p></div>
      <div className="review-row-actions">{!readOnly && <><button className={`review-action ${verified?'checked':'review-ok'}`} aria-label={`OK: ${title}`} disabled={!editable || busy || blocked(item) || item.review_status==='rejected' || verified} onClick={onOk}><Icon name={blocked(item)?'lock':'check'}/>{verified?'Checked':'OK'}</button><Link className={`review-action ${!editable || busy?'action-disabled':''}`} aria-disabled={!editable || busy} tabIndex={!editable || busy?-1:undefined} to={`/capture/${data.id}/items/${item.id}`}><Icon name="edit"/>Edit</Link></>}<SourcePreview caseId={data.id} item={item} compact/></div></div>
    {note && <div className="review-row-note"><Icon name="info"/><p>{note}</p></div>}{verified && attention && <span className="review-status">Checked</span>}{blocked(item) && <details className="review-block-details"><summary>Source check details</summary>{item.flags.filter(f=>f.startsWith('block:')).map(f=><p key={f}>{flagLabel(f)}</p>)}</details>}
  </article>;
}
