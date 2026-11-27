import {act, fireEvent, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {MemoryRouter, Route, Routes, useLocation} from 'react-router';
import {AuthProvider, authApi, Login, RequireSession} from '../src/Auth';
import {CaptureCaseLayout} from '../src/CaptureCaseLayout';
import {MfaPreview} from '../src/MfaPreview';
import {CaseList, PatientSearch, ReviewQueue} from '../src/Screens';
import {api} from '../src/api';
import type {Case, CaseSummary, SelectedPatient, User} from '../src/types';
import {reviewItems} from './fixtures';
import {useCase} from '../src/useCase';

vi.mock('../src/api', () => ({api: {createPatient: vi.fn(), cases: vi.fn(), patients: vi.fn(), createCase: vi.fn(), getCase: vi.fn(), submit: vi.fn(), queue: vi.fn(), claim: vi.fn()}}));

const user: User = {username: 'mfa.demo', display_name: 'Maria Schmidt', role: 'mfa', practitioner_id: 'prac-mfa-demo'};
const patient: SelectedPatient = {id: 'pat-1', encounter_id: 'enc-1', patient_number: 'PN-1001', name: 'Erika Mustermann', birthDate: '1958-03-14', case_number: 'FALL-26-0001', ward: 'Internal Medicine A'};
function makeCase(): Case {
  return {
    id: 'CASE-STEP7', patient_id: patient.id, encounter_id: patient.encounter_id, patient,
    practitioner_id: user.practitioner_id, created_by: user, submitted_by: null, submitted_at: null,
    reviewed_by: null, review_lock_expires_at: null, approved_by: null, audit_log: [],
    created_at: '2026-11-27T10:00:00Z', started_at: '2026-11-27T10:00:00Z',
    approved_at: null, pages: [], items: reviewItems(), status: 'review', version: 2,
    transfer_ack: null, flags: [], identity_check: 'match', identity_found_text: null,
    identity_confirmed: false, identity_confirmed_at: null, identity_confirmed_by: null,
    ocr_pages: [], section_headings: [], review_completed_at: null,
    processing: {step: 'done', message: 'Processing complete'},
  };
}

beforeEach(() => {
  vi.resetAllMocks();
});
afterEach(() => {vi.unstubAllGlobals();vi.useRealTimers();});

describe('STEP 7 scanner screens', () => {
  it('creates a new FHIR patient from an empty directory and requires confirmation before scanning',async()=>{
    vi.mocked(api.patients).mockResolvedValue([]);
    vi.mocked(api.createPatient).mockResolvedValue(patient);
    vi.mocked(api.createCase).mockResolvedValue(makeCase());
    render(<MemoryRouter initialEntries={['/scan/patient']}><Routes><Route path="/scan/patient" element={<PatientSearch/>}/><Route path="/capture/:caseId/pages" element={<p>Ready to scan</p>}/></Routes></MemoryRouter>);
    await userEvent.click(screen.getByRole('button',{name:'New patient'}));
    await userEvent.type(screen.getByLabelText('Given name(s)'),'Erika');
    await userEvent.type(screen.getByLabelText('Family name'),'Mustermann');
    fireEvent.change(screen.getByLabelText('Birth date'),{target:{value:'1958-03-14'}});
    await userEvent.click(screen.getByRole('button',{name:'Save patient'}));
    expect(api.createPatient).toHaveBeenCalledWith(expect.objectContaining({given_name:'Erika',family_name:'Mustermann',birth_date:'1958-03-14',request_id:expect.any(String)}));
    expect(await screen.findByRole('button',{name:'Confirm patient'})).toBeInTheDocument();
    expect(api.createCase).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button',{name:'Confirm patient'}));
    expect(await screen.findByText('Ready to scan')).toBeInTheDocument();
    expect(api.createCase).toHaveBeenCalledWith(patient.id,patient.encounter_id);
  });

  it('keeps registration details and the same request ID when a save must be retried',async()=>{
    vi.mocked(api.patients).mockResolvedValue([]);
    vi.mocked(api.createPatient).mockRejectedValueOnce(new Error('FHIR unavailable. Retry.')).mockResolvedValue(patient);
    render(<MemoryRouter><PatientSearch/></MemoryRouter>);
    await userEvent.click(screen.getByRole('button',{name:'New patient'}));
    await userEvent.type(screen.getByLabelText('Given name(s)'),'Erika');
    await userEvent.type(screen.getByLabelText('Family name'),'Mustermann');
    fireEvent.change(screen.getByLabelText('Birth date'),{target:{value:'1958-03-14'}});
    await userEvent.click(screen.getByRole('button',{name:'Save patient'}));
    expect(await screen.findByText('FHIR unavailable. Retry.')).toBeInTheDocument();
    expect(screen.getByLabelText('Family name')).toHaveValue('Mustermann');
    await userEvent.click(screen.getByRole('button',{name:'Save patient'}));
    expect(await screen.findByRole('button',{name:'Confirm patient'})).toBeInTheDocument();
    const calls=vi.mocked(api.createPatient).mock.calls;
    expect(calls[0][0].request_id).toBe(calls[1][0].request_id);
  });
  it('resumes an MFA-owned approved draft in read-only preview rather than the physician-only summary',async()=>{
    const c=makeCase();
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({...user,expires_at:new Date(Date.now()+1800000).toISOString(),idle_timeout_seconds:1800})}));
    vi.mocked(api.cases).mockResolvedValue([{id:c.id,patient,status:'approved',created_by:user,created_at:c.created_at,submitted_by:user,submitted_at:c.created_at,reviewed_by:null,review_lock_expires_at:null,approved_by:null,approved_at:c.created_at,transfer_ack:null,page_count:1,item_count:6,blocked_count:0}]);
    render(<AuthProvider><MemoryRouter><CaseList kind="drafts"/></MemoryRouter></AuthProvider>);
    expect(await screen.findByRole('link',{name:'Resume'})).toHaveAttribute('href','/capture/CASE-STEP7/overview');
  });
  it('retains unsaved case fields when activity refreshes the shared session',async()=>{
    const physician={...user,username:'dr.demo',role:'physician' as const};
    vi.spyOn(authApi,'request').mockImplementation(async path=>({...physician,expires_at:new Date(Date.now()+(path==='activity'?1801000:1800000)).toISOString(),idle_timeout_seconds:1800}));
    vi.mocked(api.getCase).mockResolvedValue(makeCase());
    render(<AuthProvider><MemoryRouter initialEntries={['/capture/CASE-STEP7/editor']}><Routes><Route element={<RequireSession/>}><Route path="/capture/:caseId" element={<CaptureCaseLayout/>}><Route path="editor" element={<input aria-label="Unsaved field" defaultValue="5 mg"/>}/></Route></Route></Routes></MemoryRouter></AuthProvider>);
    const field=await screen.findByRole('textbox',{name:'Unsaved field'});
    fireEvent.change(field,{target:{value:'10 mg'}});
    await act(async()=>{fireEvent.pointerDown(window);});
    expect(authApi.request).toHaveBeenCalledWith('activity');
    expect(screen.getByRole('textbox',{name:'Unsaved field'})).toHaveValue('10 mg');
    expect(api.getCase).toHaveBeenCalledTimes(1);
    vi.restoreAllMocks();
  });

  it('refreshes an already-open physician queue when a new submission arrives',async()=>{
    vi.useFakeTimers();
    const c=makeCase();
    const summary={id:c.id,patient,status:'awaiting_review' as const,created_by:user,created_at:c.created_at,submitted_by:user,submitted_at:c.created_at,reviewed_by:null,review_lock_expires_at:null,approved_by:null,approved_at:null,transfer_ack:null,page_count:1,item_count:6,blocked_count:1};
    vi.mocked(api.queue).mockResolvedValueOnce([]).mockResolvedValue([summary]);
    await act(async()=>{render(<MemoryRouter><ReviewQueue/></MemoryRouter>);});
    expect(screen.getByText('No cases are awaiting review.')).toBeInTheDocument();
    await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
    expect(screen.getByText('Erika Mustermann')).toBeInTheDocument();
  });
  it('refreshes active reviews to retain the owner lease and notice ownership changes',async()=>{
    vi.useFakeTimers();
    const first={...makeCase(),status:'in_review' as const,reviewed_by:{...user,role:'physician' as const,username:'dr.demo'}};
    const next={...first,reviewed_by:{...first.reviewed_by,username:'dr.second'}};
    vi.mocked(api.getCase).mockResolvedValueOnce(first).mockResolvedValue(next);
    function ReviewOwner(){const {data}=useCase('CASE-STEP7');return <p>{data?.reviewed_by?.username || 'Loading'}</p>;}
    await act(async()=>{render(<ReviewOwner/>);});
    expect(screen.getByText('dr.demo')).toBeInTheDocument();
    await act(async()=>{await vi.advanceTimersByTimeAsync(20000);});
    expect(screen.getByText('dr.second')).toBeInTheDocument();
    expect(api.getCase).toHaveBeenCalledTimes(2);
  });
  it('shows demo logins and fills a selected demo account', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ok: false, json: async () => ({detail: 'Sign in'})}));
    render(<AuthProvider><MemoryRouter initialEntries={['/login']}><Routes><Route path="/login" element={<Login/>}/></Routes></MemoryRouter></AuthProvider>);
    await userEvent.click(screen.getByText('Demo accounts'));
    await userEvent.click(screen.getByRole('button', {name: /mfa\.demo · PIN 1111/}));
    expect(screen.getByLabelText('Username')).toHaveValue('mfa.demo');
    expect(screen.getByLabelText('PIN')).toHaveValue('1111');
  });

  it('requires explicit patient confirmation before case creation', async () => {
    vi.mocked(api.patients).mockResolvedValue([patient]);
    vi.mocked(api.createCase).mockResolvedValue({id: 'CASE-STEP7'} as Case);
    render(<MemoryRouter initialEntries={['/scan/patient']}><Routes>
      <Route path="/scan/patient" element={<PatientSearch/>}/>
      <Route path="/capture/:caseId/pages" element={<p>Capture case opened</p>}/>
    </Routes></MemoryRouter>);
    await userEvent.type(screen.getByLabelText('Patient search'), 'Erika');
    const result = await screen.findByRole('button', {name: /Erika Mustermann/});
    expect(result).toHaveTextContent('1958');
    expect(result).toHaveTextContent('FALL-26-0001');
    expect(screen.queryByRole('button', {name: 'Confirm patient'})).not.toBeInTheDocument();
    await userEvent.click(result);
    await userEvent.click(screen.getByRole('button', {name: 'Confirm patient'}));
    await waitFor(() => expect(api.createCase).toHaveBeenCalledWith('pat-1', 'enc-1'));
    expect(await screen.findByText('Capture case opened')).toBeInTheDocument();
  });

  it('shows MFA extraction as read-only and submits it to the physician queue', async () => {
    const data = makeCase();
    vi.mocked(api.getCase).mockResolvedValue(data);
    vi.mocked(api.submit).mockResolvedValue({...data, status: 'awaiting_review', submitted_by: user, submitted_at: '2026-11-27T10:01:00Z'});
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ok: true, json: async () => ({...user, expires_at: new Date(Date.now() + 1800000).toISOString(), idle_timeout_seconds: 1800})}));
    render(<AuthProvider><MemoryRouter initialEntries={['/capture/CASE-STEP7/overview']}><Routes>
      <Route path="/capture/:caseId/overview" element={<MfaPreview/>}/>
      <Route path="/capture/:caseId/submitted" element={<p>Submission complete</p>}/>
    </Routes></MemoryRouter></AuthProvider>);
    expect(await screen.findByText('Read-only extraction preview')).toBeInTheDocument();
    expect(screen.getByText('Patient identity:')).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Edit'})).not.toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Reject'})).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', {name: 'Submit for physician review'}));
    expect(api.submit).toHaveBeenCalledWith('CASE-STEP7');
    expect(await screen.findByText('Submission complete')).toBeInTheDocument();
  });

  it('opens another physician’s active review as read-only when claiming fails', async () => {
    const queued: CaseSummary = {
      id: 'CASE-LOCK', patient, status: 'in_review', created_by: user,
      created_at: '2026-11-27T09:00:00Z', submitted_by: user,
      submitted_at: '2026-11-27T09:30:00Z',
      reviewed_by: {username: 'dr.demo', display_name: 'Dr. Demo Clinician', role: 'physician', practitioner_id: 'prac-demo-1'},
      review_lock_expires_at: '2026-11-27T09:32:00Z', approved_by: null, approved_at: null,
      transfer_ack: null, page_count: 2, item_count: 5, blocked_count: 1,
    };
    vi.mocked(api.queue).mockResolvedValue([queued]);
    vi.mocked(api.claim).mockRejectedValue(new Error('This case is in review by Dr. Demo Clinician. You can view it read-only.'));
    function LockedCase() {
      const location = useLocation();
      return <p>{location.state?.readOnlyNotice}</p>;
    }
    render(<MemoryRouter initialEntries={['/queue']}><Routes>
      <Route path="/queue" element={<ReviewQueue/>}/>
      <Route path="/capture/:caseId/overview" element={<LockedCase/>}/>
    </Routes></MemoryRouter>);
    expect(await screen.findByText(/2 pages · 5 items · 1 blocked/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', {name: 'Open case'}));
    expect(await screen.findByText(/in review by Dr\. Demo Clinician/)).toBeInTheDocument();
  });
});
