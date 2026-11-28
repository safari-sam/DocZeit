import {useState} from 'react';
import {act,render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach,expect,it,vi} from 'vitest';
import {createMemoryRouter,Outlet,RouterProvider} from 'react-router';
import {LanguageSwitch,setLanguage,t,useLanguage} from '../src/i18n';
import {PatientBanner} from '../src/PatientBanner';
import {MedicationStatus} from '../src/MedicationStatus';
import {SourcePreview} from '../src/SourcePreview';
import {CapturePages} from '../src/CapturePages';
import {api} from '../src/api';
import {reviewItems} from './fixtures';
import type {Case,Context} from '../src/types';

vi.mock('../src/api',()=>({api:{getCase:vi.fn(),labelPage:vi.fn(),pageImage:()=>'/api/pages/1/image',crop:()=>'/api/crop'}}));
vi.mock('react-zoom-pan-pinch',()=>({TransformWrapper:({children}:{children:(x:unknown)=>React.ReactNode})=>children({zoomIn:()=>{},zoomOut:()=>{},resetTransform:()=>{}}),TransformComponent:({children}:{children:React.ReactNode})=><div>{children}</div>}));
afterEach(()=>{act(()=>setLanguage('en'));localStorage.clear();vi.restoreAllMocks();});

it('switches UI and source controls without translating clinical data or losing edits',async()=>{
  const item=reviewItems()[0];if(item.type!=='medication')throw new Error('fixture');
  item.name.value='New';item.med_status='stopped';
  item.source.quote='New | 5 mg | 1-0-0 | V.a. unverändert';item.source.bbox=[.1,.2,.7,.4];
  const context={patient:{id:'test',name:'Home',birthDate:'1958-03-14',case_number:'case'},practitioner:{id:'doctor',name:'Fictional Doctor'}} as Context;
  function Review(){useLanguage();const [value,setValue]=useState('1-0-0');return <><LanguageSwitch/><PatientBanner context={context}/><h1>{t('Review fields against the source')}</h1><label>{t('Schema')}<input value={value} onChange={e=>setValue(e.target.value)}/></label><p>{item.name.value}</p><MedicationStatus item={item}/><SourcePreview caseId="test" item={item} compact/></>;}
  const router=createMemoryRouter([{element:<Outlet context={context}/>,children:[{path:'/',element:<Review/>}]}]);
  render(<RouterProvider router={router}/>);
  await userEvent.clear(screen.getByLabelText('Schema'));await userEvent.type(screen.getByLabelText('Schema'),'1-0-1');
  await userEvent.selectOptions(screen.getByLabelText('Language / Sprache'),'de');
  expect(screen.getByRole('heading',{name:'Felder mit der Quelle abgleichen'})).toBeInTheDocument();
  expect(screen.getByRole('heading',{name:'Home'})).toBeInTheDocument();
  expect(screen.getByText('New')).toBeInTheDocument();expect(screen.getByText('Abgesetzt')).toBeInTheDocument();
  expect(screen.getByLabelText('Einnahmeschema')).toHaveValue('1-0-1');
  await userEvent.click(screen.getByRole('button',{name:'Quelle'}));
  expect(screen.getByRole('dialog',{name:'Quellseite 1'})).toBeInTheDocument();
  expect(screen.getByText(item.source.quote)).toHaveClass('source-quote');
  expect(screen.getByLabelText('Markierter Quellenbereich')).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button',{name:'Schließen'}));
  expect(document.documentElement.lang).toBe('de');expect(localStorage.getItem('clinical-capture-language')).toBe('de');
  await userEvent.selectOptions(screen.getByLabelText('Language / Sprache'),'en');
  expect(screen.getByRole('heading',{name:'Review fields against the source'})).toBeInTheDocument();
  expect(screen.getByLabelText('Schema')).toHaveValue('1-0-1');expect(document.documentElement.lang).toBe('en');
});

it('displays German document labels while keeping API enum values in English',async()=>{
  let data={id:'test',status:'capturing',version:1,pages:[{page_no:1,filename:'file.png',content_type:'image/png',label:null,uploaded_at:new Date().toISOString(),job_status:'done',item_count:2}]} as Case;
  vi.mocked(api.getCase).mockImplementation(async()=>data);
  vi.mocked(api.labelPage).mockImplementation(async(_id,_n,label)=>{data={...data,version:2,pages:[{...data.pages[0],label}]};return data;});
  act(()=>setLanguage('de'));
  const router=createMemoryRouter([{path:'/capture/:caseId/pages',element:<CapturePages/>}],{initialEntries:['/capture/test/pages']});
  render(<RouterProvider router={router}/>);
  expect(await screen.findByRole('heading',{name:'Dokumente erfassen'})).toBeInTheDocument();
  const select=await screen.findByLabelText('Dokumenttyp für Seite 1');
  await userEvent.selectOptions(select,screen.getByRole('option',{name:'Entlassungsbrief'}));
  await waitFor(()=>expect(api.labelPage).toHaveBeenCalledWith('test',1,'Discharge letter'));
  expect(select).toHaveValue('Discharge letter');
  expect(screen.getByRole('button',{name:'Weitere Seite hinzufügen'})).toBeEnabled();
});

it('works without storage access and never translates message parameters',()=>{
  const storage=vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('storage unavailable');});
  act(()=>setLanguage('de'));
  expect(t('Page {0}',{'0':'New'})).toBe('Seite New');
  expect(t('Page 3: upload to done')).toBe('Seite 3: Upload bis Abschluss');
  expect(t('Capturing a new clinical quote')).toBe('Capturing a new clinical quote');
  expect(storage).toHaveBeenCalledWith('clinical-capture-language','de');
});
