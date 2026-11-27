import type {Case,Item} from './types';
import {PageSource} from './SourcePreview';
import {Icon} from './Icon';

export function SecondReaderNotice({data}:{data:Case}){
  const reader=data.second_reader;
  if(!reader || reader.status==='disabled')return null;
  if(reader.status==='checking')return <p className="reader-status" role="status"><Icon name="spinner" className="icon-spin"/>Second reader checking... You can start reviewing.</p>;
  const missed=reader.findings.filter(f=>f.kind==='possible_missed');
  return <aside className={`reader-notice ${reader.findings.length?'has-findings':''}`} role="note"><strong>{reader.status==='unavailable'?'Second check unavailable':reader.status==='partial'?'Second reader checked some pages':reader.findings.length?'Second reader found items to check':'Second reader matched the checked values'}</strong>{reader.message && <p>{reader.message}</p>}{reader.late && <p>These results arrived after approval or sending started. They did not change the transfer.</p>}{reader.findings.some(f=>f.item_id) && <p>Check the comparisons on the affected cards against the original source.</p>}{missed.map(f=><div className="reader-missed" key={f.id}><strong>Possible missed item on page {f.page}</strong><blockquote className="source-quote">{f.quote}</blockquote><p>Hint only. Check the original page, then review or recapture any missed records.</p>{data.status!=='transferred' && <PageSource caseId={data.id} page={f.page} quote={f.quote}/>}</div>)}</aside>;
}

export function ReaderItemFindings({data,item}:{data:Case;item:Item}){
  const reader=data.second_reader;
  if(!reader || reader.status==='disabled' || reader.status==='checking')return null;
  const findings=reader.findings.filter(f=>f.item_id===item.id);
  if(!findings.length)return reader.checked_item_ids.includes(item.id)?<p className="reader-match">Second reader matched checked values</p>:null;
  return <div className="reader-comparisons">{findings.map(f=><section key={f.id} aria-label={`Second reader ${f.field} comparison`}><strong>{f.kind==='disagreement'?'Readers differ':'Second reader could not verify'}: {({schema:'Schedule',strength:'Strength',name:'Medication name',text:'Diagnosis wording',certainty:'Certainty'} as Record<string,string>)[f.field] || f.field}</strong><div className="reader-values"><div><span>First reader</span><p>{f.first || 'Not stated'}</p></div><div><span>Mistral reader</span><p>{f.second || 'Not verified'}</p></div></div><p className="reader-help">Use Source to check the highlighted original. Values are never changed automatically.</p></section>)}</div>;
}
