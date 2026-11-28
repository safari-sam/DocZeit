import {useMemo,useState} from 'react';
import {t,useLanguage} from './i18n';
import type {Case,Item} from './types';
import {buildPatientSummary,entryLines,summaryText,type DateGroup} from './patientSummary';
import {ItemSourceDialog} from './SourcePreview';
import {MedicationStatus} from './MedicationStatus';
import {certaintyText,summarySchedule,summaryScheduleHelper} from './patientSummary';

export function StructuredSummary({data}:{data:Case}){
  const language=useLanguage(),[selected,setSelected]=useState<Item>(),[copied,setCopied]=useState(false),[fallback,setFallback]=useState(false);
  const model=useMemo(()=>buildPatientSummary(data),[data,language]);
  async function copy(){try{await navigator.clipboard.writeText(summaryText(model));setCopied(true);setFallback(false);}catch{setFallback(true);setCopied(false);}}
  function groups(values:DateGroup[]){return values.map(group=><section className="summary-date-group" key={group.key}><h4>{group.label}</h4><ul>{group.entries.map(entry=>{
    const {item}=entry,lines=entryLines(entry);
    return <li key={item.id}><button type="button" className="summary-entry" onClick={()=>setSelected(item)}>
      <strong>{lines[0]}</strong>
      {item.type==='diagnosis'?<><span className={`review-status certainty-${item.certainty}`}>{certaintyText(item)}</span>{entry.documentCode && <span className="summary-entry-code">{entry.documentCode} · {t('Code from document')}</span>}</>:<>
        <MedicationStatus item={item}/><span className="summary-entry-detail">{summarySchedule(item)}</span>{summaryScheduleHelper(item) && <span className="summary-entry-detail">{summaryScheduleHelper(item)}</span>}<span className="summary-entry-detail">{t('Route')}: {item.route.state==='stated'&&item.route.value?item.route.value:t('Not stated')}</span>
        {entry.dateText && <span className="summary-entry-detail">{entry.dateFromDocument?t('Date from document')+': ':''}{entry.dateText}</span>}<span className="summary-entry-detail">{t('Source page')}: {[...new Set(entry.sources.map(s=>s.page))].join(', ')}</span>
      </>}
      {item.type==='diagnosis' && <>{entry.dateText && <span className="summary-entry-detail">{entry.dateFromDocument?t('Date from document')+': ':''}{entry.dateText}</span>}<span className="summary-entry-detail">{t('Source page')}: {[...new Set(entry.sources.map(s=>s.page))].join(', ')}</span></>}
    </button></li>;
  })}</ul></section>);}
  return <section className="structured-summary" aria-label={t('Patient summary')}><h2>{t('Summary')}</h2>
    <header className="summary-patient-card"><h3>{model.patient.name}</h3><dl><div><dt>{t('Birth date')}</dt><dd>{model.patient.birthDate}</dd></div><div><dt>{t('Age')}</dt><dd>{model.age==null?t('Not stated'):t('{0} years',{'0':model.age})}</dd></div>{model.ageAtDocument!=null && <div><dt>{t('Age at document date')}</dt><dd>{t('{0} years',{'0':model.ageAtDocument})}</dd></div>}<div><dt>{t('Patient number')}</dt><dd>{model.patient.patient_number}</dd></div><div><dt>{t('Case number')}</dt><dd>{model.patient.case_number}</dd></div></dl></header>
    <div className="summary-document-line"><p>{model.labels.length?model.labels.map(label=>t(label)).join(' / '):t('Document type not stated')} · {model.documentDateText || t('Date not stated')} · {model.pageCount} {t('pages')}</p>{model.stayText && <p className="whitespace-pre-wrap">{model.stayText}</p>}</div>
    <section className="summary-clinical-section"><h3>{t('Diagnoses')} <span>{model.diagnoses.reduce((n,g)=>n+g.entries.length,0)}</span></h3>{groups(model.diagnoses)}{!model.diagnoses.length && <p>{t('No confirmed diagnoses.')}</p>}</section>
    <section className="summary-clinical-section"><h3>{t('Medications')} <span>{[...model.medications,...model.stopped].reduce((n,g)=>n+g.entries.length,0)}</span></h3>{groups(model.medications)}{model.stopped.length>0 && <section className="summary-stopped"><h3>{t('Stopped')}</h3>{groups(model.stopped)}</section>}{!model.medications.length&&!model.stopped.length && <p>{t('No confirmed medications.')}</p>}</section>
    <footer className="summary-copy"><p>{t('Built from {0} confirmed items · {1} rejected items not shown',{'0':model.confirmedCount,'1':model.rejectedCount})}</p><button className="secondary" type="button" onClick={()=>void copy()}>{t('Copy summary')}</button>{copied && <span role="status">{t('Summary copied')}</span>}{fallback && <label>{t('Select and copy the summary below.')}<textarea readOnly rows={12} value={summaryText(model)}/></label>}</footer>
    {selected && <ItemSourceDialog caseId={data.id} item={selected} onClose={()=>setSelected(undefined)}/>}
  </section>;
}
