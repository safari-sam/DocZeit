import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {createMemoryRouter,Outlet,RouterProvider} from 'react-router';
import {ageAt,buildPatientSummary,summaryText} from '../src/patientSummary';
import {StructuredSummary} from '../src/StructuredSummary';
import {Summary} from '../src/Summary';
import {api} from '../src/api';
import {setLanguage} from '../src/i18n';
import {reviewItems} from './fixtures';
import type {Case,Context,Item} from '../src/types';

vi.mock('../src/api',()=>({api:{getCase:vi.fn(),crop:()=>'/api/crop',pageImage:()=>'/api/pages/image',submitIntake:vi.fn()}}));
vi.mock('react-zoom-pan-pinch',()=>({TransformWrapper:({children}:{children:(x:unknown)=>React.ReactNode})=>children({zoomIn:()=>{},zoomOut:()=>{},resetTransform:()=>{}}),TransformComponent:({children}:{children:React.ReactNode})=><div>{children}</div>}));
afterEach(()=>{act(()=>setLanguage('en'));vi.restoreAllMocks();});
function fixture():Case{
  const items=reviewItems().map(i=>({...i,review_status:'confirmed' as const,flags:[]})) as Item[];
  const diagnoses=items.filter(i=>i.type==='diagnosis');
  diagnoses[0].date_text={value:'seit 2019',state:'stated'};diagnoses[0].parsed_date={year:2019};diagnoses[0].date_kind='since';
  diagnoses[1].date_text={value:'03/2024',state:'stated'};diagnoses[1].parsed_date={year:2024,month:3};diagnoses[1].date_kind='event';
  const meds=items.filter(i=>i.type==='medication');
  meds[0].date_text={value:'seit 10/2025',state:'stated'};meds[0].parsed_date={year:2025,month:10};meds[0].date_kind='since';
  meds[1].med_status='stopped';meds[1].date_text={value:'abgesetzt am 14.11.2025',state:'stated'};meds[1].parsed_date={year:2025,month:11,day:14};meds[1].date_kind='stopped';
  meds[2].review_status='rejected';meds[2].name.value='REJECTED SECRET';meds[3].review_status='pending';meds[3].name.value='PENDING SECRET';
  return{id:'summary-test',patient:{id:'test',encounter_id:'enc',name:'KIS Patient',birthDate:'1958-03-14',patient_number:'KIS-1',case_number:'CASE-1',ward:null},items,
    document_date:'2025-11-14',document_date_text:'14.11.2025',stay_text:'vom 02.11. bis 14.11.2025',pages:[{page_no:1,filename:'test.pdf',content_type:'application/pdf',label:'Discharge letter',uploaded_at:'2026-11-28'}],
    flags:[],status:'review',identity_check:'match',identity_confirmed:false,ocr_pages:[],version:1} as Case;
}

it('computes age from KIS birth date with birthdays and partial reference dates handled safely',()=>{
  expect(ageAt('1958-03-14','2026-03-13')).toBe(67);expect(ageAt('1958-03-14','2026-03-14')).toBe(68);
  expect(ageAt('1958-03-14','2025-11-14')).toBe(67);expect(ageAt('1958-03-14','2025')).toBeNull();
  expect(ageAt('1958','2026-11-28')).toBeNull();expect(ageAt('2030-01-01','2026-11-28')).toBeNull();
});

it('sorts dates newest first and excludes both pending and rejected content from UI and copy',()=>{
  const data=fixture(),model=buildPatientSummary(data,'2026-11-28');
  expect(model.diagnoses.map(g=>g.label)).toEqual(['2024-03','2019']);
  expect(model.confirmedCount).toBe(4);expect(model.rejectedCount).toBe(1);expect(model.age).toBe(68);expect(model.ageAtDocument).toBe(67);
  expect(model.stopped).toHaveLength(1);expect(model.stopped[0].entries[0].item.type).toBe('medication');
  const text=summaryText(model);expect(text).not.toContain('SECRET');expect(text).toContain('abgesetzt am 14.11.2025');
  expect(text).toContain('Morning 1');expect(text).toContain('KIS Patient');expect(text).toContain('Stopped');
});

it('uses document dates only with an explicit origin label and keeps undated and unparseable groups',()=>{
  const data=fixture(),diagnosis=data.items.find(i=>i.type==='diagnosis')!;
  diagnosis.date_text={value:null,state:'not_stated'};diagnosis.parsed_date=null;
  let model=buildPatientSummary(data);expect(model.diagnoses[0].entries[0].dateFromDocument).toBe(true);
  expect(summaryText(model)).toContain('Date from document: 14.11.2025');
  data.document_date=null;data.document_date_text=null;model=buildPatientSummary(data);
  expect(model.diagnoses.at(-1)?.label).toBe('No date stated');
  diagnosis.date_text={value:'seit ca. 2019',state:'stated'};model=buildPatientSummary(data);
  expect(model.diagnoses.at(-1)?.label).toBe('Date as written');expect(model.diagnoses.at(-1)?.entries[0].dateText).toBe('seit ca. 2019');
  expect(model.diagnoses.at(-1)?.entries[0].date).toBeNull();
});

it('does not expose a suggested or selected ICD code that is not a source-stated document code',()=>{
  const data=fixture(),diagnosis=data.items.find(i=>i.type==='diagnosis')!;if(diagnosis.type!=='diagnosis')throw new Error('fixture');
  diagnosis.icd={code:'PRIVATE-CODE',display:'Not a copied source code',source:'doctor_selected',catalogue_version:'2026'};
  expect(summaryText(buildPatientSummary(data))).not.toContain('PRIVATE-CODE');
  diagnosis.icd={...diagnosis.icd,source:'document'};diagnosis.source.quote+=' PRIVATE-CODE';
  expect(summaryText(buildPatientSummary(data))).toContain('PRIVATE-CODE');
});

function mount(data:Case,role:'mfa'|'physician'='physician',whole=false){
  const context={patient:data.patient,practitioner:{id:'doctor',name:'Fictional Doctor'},user:{username:'test',display_name:'Test',role,practitioner_id:'doctor'}} as Context;
  vi.mocked(api.getCase).mockResolvedValue(data);
  const router=createMemoryRouter([{element:<Outlet context={context}/>,children:[{path:'/capture/:caseId/summary',element:whole?<Summary/>:<StructuredSummary data={data}/>}]}],{initialEntries:['/capture/summary-test/summary']});
  return render(<RouterProvider router={router}/>);
}

it('opens the source crop from a summary entry and copies the same confirmed-only structure',async()=>{
  const data=fixture();data.items.find(i=>i.type==='diagnosis')!.source.bbox=[.1,.1,.8,.2];mount(data);expect(screen.queryByText('REJECTED SECRET')).not.toBeInTheDocument();
  const writeText=vi.fn().mockResolvedValue(undefined);Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText}});
  fireEvent.click(screen.getByRole('button',{name:'Copy summary'}));await waitFor(()=>expect(writeText).toHaveBeenCalled());
  expect(writeText.mock.calls[0][0]).not.toContain('SECRET');
  fireEvent.click(screen.getByRole('button',{name:/Arterielle Hypertonie/}));
  expect(screen.getByRole('dialog',{name:'Source page 1'})).toBeInTheDocument();
  expect(screen.getByRole('img',{name:'Source crop from page 1'})).toHaveAttribute('src','/api/crop');
  expect(screen.getByText(data.items.find(i=>i.type==='diagnosis')!.source.quote,{selector:'blockquote'})).toHaveClass('source-quote');
  fireEvent.click(screen.getByRole('button',{name:'View full page'}));expect(screen.getByLabelText('Highlighted source area')).toBeInTheDocument();
});

it('provides MFA a read-only confirmed-only preview without enabling send',async()=>{
  mount(fixture(),'mfa',true);
  expect(await screen.findByText('Read-only summary of confirmed items.')).toBeInTheDocument();
  expect(screen.queryByRole('button',{name:'Send to KIS'})).not.toBeInTheDocument();
  expect(screen.queryByText('PENDING SECRET')).not.toBeInTheDocument();expect(screen.getByRole('button',{name:'Copy summary'})).toBeInTheDocument();
});
