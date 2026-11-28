/** Deterministic view model. No model calls, clinical inference or pending-item content. */
import type {Case,Item,MedicationItem,PartialDate,SourceRef} from './types';
import {t} from './i18n';
import {certaintyLabels,medicationSchedule,medicationStatuses,originalCertaintyMarker,schemaHelper} from './review';

export interface SummaryEntry{item:Item;dateText:string|null;dateFromDocument:boolean;date:PartialDate|null;sources:SourceRef[];documentCode:string|null}
export interface DateGroup{key:string;date:PartialDate|null;label:string;kind:'dated'|'unparsed'|'undated';entries:SummaryEntry[]}
export function partialISO(date:PartialDate){return String(date.year).padStart(4,'0')+(date.month!=null?'-'+String(date.month).padStart(2,'0'):'')+(date.day!=null?'-'+String(date.day).padStart(2,'0'):'');}
function isoDate(value:string|null|undefined):PartialDate|null{
  const match=value?.match(/^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/);if(!match)return null;
  const year=Number(match[1]),month=match[2]?Number(match[2]):null,day=match[3]?Number(match[3]):null;
  if(!year||month!=null&&(month<1||month>12)||day!=null&&(!month||day<1||day>new Date(Date.UTC(year,month,0)).getUTCDate()))return null;
  return{year,month,day};
}
export function ageAt(birthDate:string,reference:string):number|null{
  const birth=isoDate(birthDate),at=isoDate(reference);
  if(!birth?.month||!birth.day||!at?.month||!at.day)return null;
  const age=at.year-birth.year-(at.month<birth.month || at.month===birth.month&&at.day<birth.day?1:0);
  return age>=0?age:null;
}
export function todayISO(now=new Date()){return `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;}
const stated=(field:{state:string;value:string|null}|undefined)=>field?.state==='stated'?field.value:null;

export function buildPatientSummary(data:Case,asOf=todayISO()){
  const confirmed=data.items.filter(item=>item.review_status==='confirmed'||item.review_status==='edited');
  const documentDate=isoDate(data.document_date),documentText=data.document_date_text || data.document_date || null;
  const entries:SummaryEntry[]=confirmed.map(item=>{
    const own=stated(item.date_text),dateFromDocument=!own&&!!documentText;
    const sources=item.sources?.length?item.sources:[item.source];
    const code=item.type==='diagnosis'?(item.icd?.source==='document'?item.icd.code:item.icd10gm_suggestion?.code):null;
    return{item,dateText:own || (dateFromDocument?documentText:null),dateFromDocument,date:own?(item.parsed_date || null):dateFromDocument?documentDate:null,sources,
      documentCode:code&&sources.some(source=>source.quote.includes(code))?code:null};
  });
  function groups(type:Item['type'],stopped=false):DateGroup[]{
    const map=new Map<string,DateGroup>();
    for(const entry of entries.filter(e=>e.item.type===type && (type!=='medication'||(e.item.type==='medication'&&e.item.med_status==='stopped')===stopped))){
      const key=entry.date?partialISO(entry.date):entry.dateText?'unparsed':'undated';
      if(!map.has(key))map.set(key,{key,date:entry.date,label:entry.date?partialISO(entry.date):entry.dateText?t('Date as written'):t('No date stated'),kind:entry.date?'dated':entry.dateText?'unparsed':'undated',entries:[]});
      map.get(key)!.entries.push(entry);
    }
    return [...map.values()].sort((a,b)=>{
      const rank={dated:0,unparsed:1,undated:2};if(a.kind!==b.kind)return rank[a.kind]-rank[b.kind];
      if(a.date&&b.date)return b.date.year-a.date.year || (b.date.month||0)-(a.date.month||0) || (b.date.day||0)-(a.date.day||0);
      return 0;
    });
  }
  return{patient:data.patient,age:ageAt(data.patient.birthDate,asOf),ageAtDocument:documentDate?.day&&documentDate.month?ageAt(data.patient.birthDate,partialISO(documentDate)):null,
    documentDateText:documentText,stayText:data.stay_text||null,labels:[...new Set(data.pages.map(p=>p.label).filter((label):label is NonNullable<typeof label>=>!!label))],pageCount:data.pages.length,
    confirmedCount:confirmed.length,rejectedCount:data.items.filter(i=>i.review_status==='rejected').length,
    diagnoses:groups('diagnosis'),medications:groups('medication'),stopped:groups('medication',true)};
}
export type PatientSummaryModel=ReturnType<typeof buildPatientSummary>;
export function certaintyText(item:Item){if(item.type!=='diagnosis')return '';const marker=originalCertaintyMarker(item);return t(certaintyLabels[item.certainty])+(marker?` (${marker})`:'');}
export function summarySchedule(item:MedicationItem){return stated(item.schema)||t('Schedule not stated');}
export function summaryScheduleHelper(item:MedicationItem){
  const helper=stated(item.schema)?schemaHelper(item.schema):item.table_dosage?.map(d=>`${t(({MORN:'Morning',NOON:'Noon',EVE:'Evening',NIGHT:'Night'})[d.when])} ${d.value}`).join(' · ');
  return helper?.split(' · ').filter(part=>!/(?:^|\s)0(?:[.,]0+)?$/.test(part)).join(' · ')||null;
}
export function entryLines(entry:SummaryEntry):string[]{
  const {item}=entry;let lines:string[]=[];
  if(item.type==='diagnosis')lines=[stated(item.text)||t('Not stated'),certaintyText(item),...(entry.documentCode?[entry.documentCode]:[])];
  else{
    lines=[[stated(item.name),stated(item.strength)].filter(Boolean).join(' ')||t('Not stated'),summarySchedule(item)];
    const helper=summaryScheduleHelper(item);if(helper)lines.push(helper);
    lines.push(t('Route')+': '+(stated(item.route)||t('Not stated')));
    if(item.med_status!=='unknown')lines.push(t(medicationStatuses[item.med_status]));
  }
  if(entry.dateText)lines.push((entry.dateFromDocument?t('Date from document')+': ':'')+entry.dateText);
  lines.push(t('Source page')+': '+[...new Set(entry.sources.map(s=>s.page))].join(', '));
  return lines;
}
export function summaryText(model:PatientSummaryModel):string{
  const p=model.patient;
  const lines=[t('Summary'),p.name,t('Birth date')+': '+p.birthDate,t('Age')+': '+(model.age==null?t('Not stated'):String(model.age)),
    ...(model.ageAtDocument!=null?[t('Age at document date')+': '+model.ageAtDocument]:[]),t('Patient number')+': '+p.patient_number,t('Case number')+': '+p.case_number,
    (model.labels.length?model.labels.map(tLabel=>t(tLabel)).join(' / '):t('Document type not stated'))+' · '+(model.documentDateText||t('Date not stated'))+' · '+model.pageCount+' '+t('pages'),...(model.stayText?[model.stayText]:[])];
  for(const [label,groups] of [[t('Diagnoses'),model.diagnoses],[t('Medications'),model.medications],[t('Stopped'),model.stopped]] as [string,DateGroup[]][]){
    lines.push('',label);for(const group of groups){lines.push(group.label);for(const entry of group.entries)lines.push('- '+entryLines(entry).join(' · '));}
  }
  lines.push('',t('Built from {0} confirmed items · {1} rejected items not shown',{'0':model.confirmedCount,'1':model.rejectedCount}));return lines.join('\n');
}
