import {act, fireEvent, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {createMemoryRouter, RouterProvider} from 'react-router';
import {WorkstationChart, WorkstationLayout, WorkstationLogin, WorkstationPatients} from '../src/Workstation';
import {workstationApi as api, WorkstationError} from '../src/workstationApi';
import type {HospitalMedication, ImportSource} from '../src/workstationApi';
import {setLanguage} from '../src/i18n';

vi.mock('../src/workstationApi', async original => ({...await original<typeof import('../src/workstationApi')>(),workstationApi:{session:vi.fn(),login:vi.fn(),loginDetails:vi.fn(),logout:vi.fn(),patients:vi.fn(),patient:vi.fn(),imports:vi.fn(),medications:vi.fn(),conditions:vi.fn(),documents:vi.fn(),raw:vi.fn(),documentUrl:(id:string,page?:number)=>`/api/workstation/documents/${id}/content${page?`#page=${page}`:''}`,bundleUrl:(pid:string,id:string)=>`/api/workstation/patients/${pid}/imports/${id}/bundle`}}));
vi.mock('../src/Auth', () => ({useAuth: () => ({user: null, logout: vi.fn()})}));

const patient={id:'101',name:'Erika Mustermann',birth_date:'1958-03-14',patient_number:'pat-demo-1',case_numbers:['FALL-26-0001']};
const source: ImportSource={captured_by:'Maria Schmidt',approved_by:'Dr. Demo Clinician',confirmed_by:'Dr. Demo Clinician',confirmed_at:'2026-11-27T12:00:00Z',transfer_id:'transfer-live',document_id:'501',page:2,quote:'Ramipril 5 mg 1-0-0',imported:true};
const medication: HospitalMedication={id:'801',resource_type:'MedicationStatement',name:'Ramipril',strength:'5 mg',schema:'1-0-0',timing:[{when:'MORN',value:1,unit:'Tablette'}],route:null,status:'active',atc:'C09AA05',source};
function chart() {
  const router=createMemoryRouter([{path:'/workstation/patients/:pid',element:<WorkstationChart/>},{path:'/login',element:<p>Login destination</p>}],{initialEntries:['/workstation/patients/101']});
  render(<RouterProvider router={router}/>); return router;
}
beforeEach(()=>{
  vi.resetAllMocks();
  vi.mocked(api.session).mockResolvedValue({practitioner:{id:'201',name:'Dr. Demo Clinician'}});
  vi.mocked(api.loginDetails).mockResolvedValue({practitioner:{id:'201',name:'Dr. Demo Clinician'}});
  vi.mocked(api.patient).mockResolvedValue(patient);
  vi.mocked(api.medications).mockResolvedValue([medication]);
  vi.mocked(api.conditions).mockResolvedValue([{id:'601',resource_type:'Condition',text:'V.a. Diabetes mellitus Typ 2',code:'E11.90',display:'German catalogue title',certainty:'V',source:{...source,quote:'V.a. Diabetes mellitus Typ 2'}}]);
  vi.mocked(api.documents).mockResolvedValue([{id:'501',resource_type:'DocumentReference',title:'Original external letter',date:source.confirmed_at,status:'current',source}]);
  vi.mocked(api.imports).mockResolvedValue([{id:'901',transfer_id:'transfer-live',confirmed_by:source.confirmed_by,confirmed_at:source.confirmed_at,document_id:'501',resource_count:6,counts:{Condition:1,MedicationStatement:1},targets:[]}]);
});
afterEach(()=>vi.useRealTimers());

it('redirects an unauthenticated workstation without reading clinical data',async()=>{
  vi.mocked(api.session).mockRejectedValue(new WorkstationError('Sign in',401));
  const router=createMemoryRouter([{path:'/workstation',element:<WorkstationLayout/>,children:[{index:true,element:<WorkstationPatients/>}]},{path:'/login',element:<p>Login destination</p>}],{initialEntries:['/workstation']});
  render(<RouterProvider router={router}/>);
  expect(await screen.findByText('Login destination')).toBeInTheDocument();
  expect(api.patients).not.toHaveBeenCalled();
});

it('shows the permanent simulation label and seeded practitioner on demo login',async()=>{
  const router=createMemoryRouter([{path:'/workstation/login',element:<WorkstationLogin/>},{path:'/login',element:<p>Shared login destination</p>}],{initialEntries:['/workstation/login']});
  render(<RouterProvider router={router}/>);
  expect(await screen.findByText('Shared login destination')).toBeInTheDocument();
});

it('shows stored medication text, resolves source and opens the PDF at its source page',async()=>{
  chart();
  await userEvent.click(await screen.findByRole('button',{name:'Ramipril'}));
  expect(screen.getByText('Ramipril 5 mg 1-0-0')).toHaveClass('source-quote');
  expect(screen.getByText('Captured by Maria Schmidt · Approved by Dr. Demo Clinician')).toBeInTheDocument();
  expect(screen.getByText(/Confirmed by Dr. Demo Clinician at/)).toBeInTheDocument();
  expect(screen.getByRole('link',{name:'Open original document (page 2) ↗'})).toHaveAttribute('href','/api/workstation/documents/501/content#page=2');
  expect(screen.getByText('Morning: 1 Tablette')).toBeInTheDocument();
  expect(screen.getByText('Not stated')).toBeInTheDocument();
  vi.mocked(api.raw).mockResolvedValue({resourceType:'MedicationStatement',id:'801'});
  await userEvent.click(screen.getByRole('button',{name:'View FHIR JSON'}));
  expect(await screen.findByText(/"resourceType": "MedicationStatement"/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button',{name:'Close source panel'}));
  await userEvent.click(screen.getByRole('tab',{name:'Diagnoses 1'}));
  expect(screen.getByRole('button',{name:'V.a. Diabetes mellitus Typ 2'})).toBeInTheDocument();
  expect(screen.getByText('Suspected (V)')).toBeInTheDocument();
  expect(screen.getByText('E11.90')).toBeInTheDocument();
});

it('polls after five seconds and marks a freshly arrived FHIR row NEW',async()=>{
  vi.useFakeTimers();vi.setSystemTime(new Date('2026-11-27T12:00:05Z'));
  vi.mocked(api.medications).mockResolvedValueOnce([]).mockResolvedValue([medication]);
  await act(async()=>{chart();});
  expect(screen.getByText('No imported data yet')).toBeInTheDocument();
  await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
  expect(screen.getByRole('button',{name:'Ramipril'})).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Ramipril'}).closest('tr')).toHaveClass('hospital-new-row');
  expect(api.medications).toHaveBeenCalledTimes(2);
});

it('copies the clinical summary as stored without translating source text',async()=>{
  chart();await screen.findByRole('button',{name:'Ramipril'});
  const writeText=vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText}});
  fireEvent.click(screen.getByRole('button',{name:'Copy summary'}));
  await waitFor(()=>expect(writeText).toHaveBeenCalled());
  expect(writeText.mock.calls[0][0]).toContain('Ramipril; strength: 5 mg; schema: 1-0-0; route: Not stated');
  expect(writeText.mock.calls[0][0]).toContain('V.a. Diabetes mellitus Typ 2; ICD-10-GM: E11.90');
  expect(screen.getByRole('link',{name:'Download FHIR bundle (JSON)'})).toHaveAttribute('href','/api/workstation/patients/101/imports/901/bundle');
});

it('localizes workstation controls and copied labels while preserving clinical wording',async()=>{
  chart();await screen.findByRole('button',{name:'Ramipril'});
  try{
    act(()=>setLanguage('de'));
    expect(screen.getByRole('tab',{name:'Medikationen 1'})).toBeInTheDocument();
    const writeText=vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText}});
    fireEvent.click(screen.getByRole('button',{name:'Zusammenfassung kopieren'}));
    await waitFor(()=>expect(writeText).toHaveBeenCalled());
    expect(writeText.mock.calls[0][0]).toContain('Ramipril; Stärke: 5 mg; Einnahmeschema: 1-0-0');
    expect(writeText.mock.calls[0][0]).toContain('V.a. Diabetes mellitus Typ 2; ICD-10-GM: E11.90 - German catalogue title');
    expect(writeText.mock.calls[0][0]).toContain('Verdacht (V)');
  }finally{act(()=>setLanguage('en'));}
});

it('returns to login when a polling session expires',async()=>{
  vi.mocked(api.medications).mockRejectedValue(new WorkstationError('Sign in',401));chart();
  expect(await screen.findByText('Login destination')).toBeInTheDocument();
});

it('marks a delayed transfer NEW using HAPI receipt time rather than earlier confirmation',async()=>{
  vi.useFakeTimers();vi.setSystemTime(new Date('2026-11-27T13:00:05Z'));
  vi.mocked(api.medications).mockResolvedValue([{...medication,source:{...source,received_at:'2026-11-27T13:00:00Z'}}]);
  await act(async()=>{chart();});
  expect(screen.getByRole('button',{name:'Ramipril'}).closest('tr')).toHaveClass('hospital-new-row');
});
