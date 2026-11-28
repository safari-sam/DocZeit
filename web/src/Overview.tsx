import {t,useLanguage} from './i18n';
import {HandwritingNotice} from './HandwritingNotice';
import {useEffect, useState} from 'react';
import {Link, Navigate, useOutletContext, useParams} from 'react-router';
import {api} from './api';
import {DemoFallbackBanner} from './DemoFallbackBanner';
import {IdentityBanner} from './IdentityBanner';
import {SourcePreview} from './SourcePreview';
import {Icon} from './Icon';
import {useCase} from './useCase';
import {blocked, handwritten, unclearHandwriting, certaintyLabels, flagLabel, identityMismatch, identityResolved, medicationSchedule, needsDecision, reviewComplete, reviewValue, statedCode} from './review';
import type {Case, Context, Item} from './types';

const types=['diagnosis','medication'] as const;
const names={diagnosis:'diagnoses',medication:'medications'};
export function Overview(){useLanguage();const {caseId=''}=useParams();return <ReviewList key={caseId} caseId={caseId}/>;}
function ReviewList({caseId}:{caseId:string}){useLanguage();
  const {data,setData,error,setError}=useCase(caseId);
  const context=useOutletContext<Context>();
  const [handChecked,setHandChecked]=useState<Record<string,boolean>>({});
  const [busy,setBusy]=useState(false),[claiming,setClaiming]=useState(false),[notice,setNotice]=useState('');
  useEffect(()=>{
    if(!data || context.user?.role!=='physician' || !['review','awaiting_review'].includes(data.status))return;
    let active=true;setClaiming(true);
    api.claim(caseId).then(c=>{if(active){setClaiming(false);setData(c);}}).catch(async e=>{if(active){setClaiming(false);setError((e as Error).message);try{setData(await api.getCase(caseId));}catch{}}});
    return()=>{active=false;};
  },[caseId,context.user?.role,data?.status,setData,setError]);
  async function confirm(type:Item['type'], handwritingReviewed=false){
    if(!data)return;setBusy(true);setError('');setNotice('');
    try{
      const ids=data.items.filter(i=>i.type===type && i.review_status==='pending' && (handwritingReviewed?handwritten(i) && !unclearHandwriting(i) && !blocked(i):true)).map(i=>i.id);
      const result=handwritingReviewed?await api.confirmAll(caseId,ids,true):await api.confirmAll(caseId,ids);
      setData({...data,items:result.items,version:result.version});
      setHandChecked(c=>({...c,[type]:false}));
      setNotice(result.skipped_item_ids.length?'Confirmed the available items. Highlighted source blocks still need an individual source review; handwritten items use the separate source check.':`All ${names[type]} checked.`);
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function ok(item:Item){setBusy(true);setError('');try{
    setData(await api.patchItem(caseId,item.id,'confirmed',undefined,false,undefined,true));
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}}

  async function exclude(item:Item){setBusy(true);setError('');try{setData(await api.patchItem(caseId,item.id,'rejected'));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
  if(!data)return <section className="card"><h1>{t("Review extracted information")}</h1><p role={error ? "alert" : "status"}>{error || t("Loading review...")}</p></section>;
  if(data.status==='transferred')return <Navigate to={`/capture/${caseId}/done`} replace/>;
  if(data.status==='capturing')return <Navigate to={`/capture/${caseId}/pages`} replace/>;
  if(data.status==='processing')return <Navigate to={`/capture/${caseId}/processing`} replace/>;
  const editable=!claiming && (context.user?context.user.role==='physician' && data.status==='in_review' && data.reviewed_by?.username===context.user.username:data.status==='review');
  const complete=reviewComplete(data);
  const reviewed=data.items.filter(i=>!needsDecision(i)).length;
  const blockedCount=data.items.filter(blocked).length;
  return <div className="review-page"><header className="review-intro"><p className="eyebrow">{t("02 / Clinical review")}</p><h1>{t("Review documents")}</h1><p>{data.items.filter(i=>i.type==='diagnosis').length} {t("diagnoses /")} {data.items.filter(i=>i.type==='medication').length} {t("medications /")} {data.pages.length} {t("source pages")}</p></header>
    <div className="review-source-note"><Icon name="info"/><span>{t("Please check with the source. Highlighted values need a closer look.")}</span></div><DemoFallbackBanner flags={data.flags}/><HandwritingNotice items={data.items}/>
    {(identityMismatch(data) || !identityResolved(data)) && <IdentityBanner data={data} onUpdate={setData}/>}
    {claiming && <p className="review-message" role="status">{t("Opening your review...")}</p>}
    {!editable && data.reviewed_by && data.reviewed_by.username!==context.user?.username && <p className="review-message" role="status">{t("In review by")} {data.reviewed_by.display_name}{t(". This view is read-only.")}</p>}
    {error && <p role="alert">{t(error)}</p>}{notice && <p className="review-message" role="status">{t(notice)}</p>}
    {<><nav className="review-jumps" aria-label={t("Review sections")}><a href="#diagnosis-section"><Icon name="diagnosis"/>{t("Diagnoses")}</a><a href="#medication-section"><Icon name="pill"/>{t("Medications")}</a></nav>
    {types.map(type=>{
      const section=data.items.filter(i=>i.type===type).sort((a,b)=>a.source.page-b.source.page || (a.source.bbox?.[1]??0)-(b.source.bbox?.[1]??0));
      const attention=section.filter(i=>needsDecision(i) && (i.flags.length>0 || Object.values(i).some(v=>v && typeof v==='object' && 'state' in v && v.state==='unreadable')));
      const normal=section.filter(i=>!attention.includes(i));
      const eligible=section.filter(i=>i.review_status==='pending' && !blocked(i) && !handwritten(i)).length;
      const handEligible=section.filter(i=>i.review_status==='pending' && handwritten(i) && !unclearHandwriting(i) && !blocked(i)).length;
      return <section className="review-section" id={`${type}-section`} key={type} aria-labelledby={`${type}-heading`}><div className="review-section-heading"><div><p className="eyebrow">{type==='diagnosis' ? t("Step 1 of 2") : t("Step 2 of 2")}</p><h2 id={`${type}-heading`}>{type==='diagnosis' ? t("Diagnoses") : t("Medications")}<span>{section.length}</span></h2></div><Icon name={type==='diagnosis' ? "diagnosis" : "pill"} size={23}/></div>
      {!section.length && <p className="review-empty">{t("No {0} found in the document.",{"0":t(names[type])})}</p>}
      {attention.length>0 && <div className="review-group"><p className="review-group-label">{t("Needs attention /")} {attention.length}</p>{attention.map(item=><ReviewRow key={item.id} item={item} data={data} editable={editable && identityResolved(data)} busy={busy} onOk={()=>void ok(item)} onExclude={()=>void exclude(item)}/>)}</div>}
      {normal.length>0 && <div className="review-group">{attention.length>0 && <p className="review-group-label">{t("Other entries /")} {normal.length}</p>}{normal.map(item=><ReviewRow key={item.id} item={item} data={data} editable={editable && identityResolved(data)} busy={busy} onOk={()=>void ok(item)} onExclude={()=>void exclude(item)}/>)}</div>}
      {editable && <div className="review-section-confirm"><p>{section.every(i=>!needsDecision(i)) ? t("All {0} have been reviewed.",{"0":t(names[type])}) : eligible ? t("Confirm all accepts printed items, including scan-quality warnings. Handwritten items need a separate source check.") : handEligible ? t("Use the handwritten source check below before confirming.") : t("Review each highlighted item with OK, Edit or Exclude.")}</p><button disabled={busy || !identityResolved(data) || !eligible} onClick={()=>void confirm(type)}><Icon name="check"/>{t("Confirm all {0} ({1})",{"0":t(names[type]),"1":eligible})}</button></div>}
      {editable && handEligible>0 && <div className="handwriting-confirm"><label><input type="checkbox" checked={!!handChecked[type]} disabled={busy || !identityResolved(data)} onChange={e=>setHandChecked(c=>({...c,[type]:e.target.checked}))}/><span>{t("I checked the handwritten")} {t(names[type])} {t("against the source")}</span></label><button disabled={busy || !identityResolved(data) || !handChecked[type]} onClick={()=>void confirm(type,true)}><Icon name="check"/>{t("Confirm handwritten")} {t(names[type])} ({handEligible})</button></div>}
      </section>;
    })}<p className="review-footnote">{t("Only documented values are shown. Missing details remain \"Not stated\". Original source wording is kept unchanged.")}</p>
    <footer className="review-footer"><div><div className="review-progress-label"><span>{reviewed} {t("of")} {data.items.length} {t("reviewed")}</span><span>{blockedCount ? t("{0} source checks",{"0":blockedCount}) : t("Source-linked review")}</span></div><progress max={Math.max(1,data.items.length)} value={reviewed} aria-label={t("Review progress")}/>{complete && editable ? <Link className="primary-link" to={`/capture/${caseId}/summary`}>{t("Continue to summary")}<Icon name="arrow"/></Link> : <button disabled>{claiming ? t("Opening review...") : !identityResolved(data) ? t("Confirm patient identity to continue") : blockedCount ? t("Resolve {0} source {1} to continue",{"0":blockedCount,"1":blockedCount===1 ? t("check") : t("checks")}) : t("Review {0} remaining {1}",{"0":data.items.length-reviewed,"1":data.items.length-reviewed===1 ? t("item") : t("items")})}</button>}</div></footer></>}
  </div>;
}

export function ReviewRow({item,data,editable=false,busy=false,onOk,onExclude,readOnly=false}:{item:Item;data:Case;editable?:boolean;busy?:boolean;onOk?:()=>void;onExclude?:()=>void;readOnly?:boolean}){useLanguage();

  const isHandwritten=handwritten(item),isUnclear=unclearHandwriting(item);
  const verified=item.review_status==='confirmed' || item.review_status==='edited';
  const attention=!verified && item.review_status!=='rejected' && (item.flags.length>0 || blocked(item));
  const code=statedCode(item,data);
  const title=item.type==='medication'?[reviewValue(item.name),item.strength.value].filter(Boolean).join(' '):reviewValue(item.text);
  const note=isUnclear && !verified?'Unclear handwriting. Check the highlighted source, then Edit or Exclude this item.':isHandwritten && !verified?'Handwritten - check the highlighted source before confirming.':blocked(item)?'Check the source, then use Edit to resolve this item.':attention?'Please check the highlighted values with the source.':'';
  return <article id={`review-${item.id}`} className={`review-row ${isUnclear && !verified ? "unclear-handwriting" : attention ? "needs-check" : ""} ${verified ? "is-checked" : ""} ${item.review_status==='rejected' ? "is-rejected" : ""}`}>
    <div className="review-row-main"><div className="review-row-copy"><h3>{title}</h3>{isHandwritten && <span className={`review-status handwriting-badge ${isUnclear && !verified ? "unclear" : ""}`}>{isUnclear && !verified ? t("Unclear handwriting") : verified ? t("Handwritten - source checked") : t("Handwritten - check source")}</span>}{item.type==='medication' ? <><p className="review-row-detail">{[item.dose_form.value,medicationSchedule(item)].filter(Boolean).join(' / ')}</p>{item.route.value && <p className="review-row-meta">{item.route.value}</p>}{item.med_status!=='unknown' && <span className={`review-status med-${item.med_status}`}>{item.med_status==='new' ? t("New") : item.med_status==='stopped' ? t("Stopped") : item.med_status==='changed' ? t("Changed") : t("Unchanged")}</span>}</> : <><p className="review-row-detail">{code?.source==='document' ? t("{0} - code from document",{"0":code.code}) : t("Coding happens in KIS")}</p><span className={`review-status certainty-${item.certainty}`}>{certaintyLabels[item.certainty]}</span>{code?.source==='suggested' && <span className="review-row-meta"> {t("Suggested code")}</span>}{code?.demo_subset && <span className="review-row-meta"> {t("/ Demo subset")}</span>}</>}
      {item.section && <p className="review-row-meta">{item.section}</p>}<p className="review-row-meta">{t("Page")} {item.source.page}{item.type==='medication' && item.table_dosage?.length ? t(" / Dose copied from table columns") : ""}</p></div>
      <div className="review-row-actions">{!readOnly && <><button className={`review-action ${verified ? "checked" : "review-ok"}`} aria-label={t("OK: {0}",{"0":title})} disabled={!editable || busy || item.review_status==='rejected' || verified} onClick={onOk}><Icon name="check"/>{verified ? t("Checked") : t("OK")}</button><Link className={`review-action ${!editable || busy ? "action-disabled" : ""}`} aria-disabled={!editable || busy} tabIndex={!editable || busy ? -1 : undefined} to={`/capture/${data.id}/items/${item.id}`}><Icon name="edit"/>{t("Edit")}</Link>{isUnclear && !verified && item.review_status!=='rejected' && <button className="review-action" disabled={!editable || busy} onClick={onExclude}>{t("Exclude")}</button>}</>}<SourcePreview caseId={data.id} item={item} compact/></div></div>


    {(note || item.flags.some(f=>f.startsWith("warn:source_reviewed:"))) && <div className="review-row-note"><Icon name="info"/><div><strong>{t("Source review note")}</strong>{item.flags.filter(f=>f.startsWith("block:") || (f.startsWith("warn:") && f!=="warn:source_reviewed")).map(f=><p key={f}>{flagLabel(f)}</p>)}<p>{t("Check the source. OK records your review and keeps the extracted values; use Edit if a correction is needed.")}</p></div></div>}{verified && attention && <span className="review-status">{t("Checked")}</span>}
  </article>;
}
