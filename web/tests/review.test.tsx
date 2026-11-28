import {act, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach, describe, expect, it, vi} from 'vitest';
import {createMemoryRouter, Outlet, RouterProvider} from 'react-router';
import {Overview} from '../src/Overview';
import {ItemEditor} from '../src/ItemEditor';
import {Summary} from '../src/Summary';
import {Done} from '../src/Done';
import {api} from '../src/api';
import type {Case, Context, Item} from '../src/types';
import {reviewItems} from './fixtures';

vi.mock('../src/api', () => ({api: {getCase: vi.fn(), claim: vi.fn(), confirmAll: vi.fn(), confirmIdentity: vi.fn(), patchItem: vi.fn(), createCase: vi.fn(), validateFhir: vi.fn(), fhirDownload: vi.fn(), approve: vi.fn(), transfer: vi.fn(), send: vi.fn(), submitIntake: vi.fn(), searchIcd: vi.fn()}}));
vi.mock('../src/SourcePreview', () => ({SourcePreview: () => <div>Source preview</div>}));

let number = 0;
const context: Context = {patient: {id: 'pat-demo-1', name: 'Erika Mustermann', birthDate: '1958-03-14', case_number: 'FALL-26-0001'}, practitioner: {id: 'prac-demo-1', name: 'Dr. Demo Clinician'}};
function makeCase(): Case {
  return {id: `CASE-UI-${++number}`, patient: {id: context.patient.id, encounter_id: 'enc-demo-1', patient_number: context.patient.id, name: context.patient.name, birthDate: context.patient.birthDate, case_number: context.patient.case_number, ward: 'Internal Medicine A'}, created_by: {username: 'dr.demo', display_name: context.practitioner.name, role: 'physician', practitioner_id: context.practitioner.id}, submitted_by: null, submitted_at: null, reviewed_by: null, review_lock_expires_at: null, approved_by: null, audit_log: [], patient_id: context.patient.id, practitioner_id: context.practitioner.id,
    created_at: '2026-11-27T10:00:00Z', started_at: '2026-11-27T10:00:00Z', approved_at: null, version: 2, status: 'review', pages: [],
    items: reviewItems(), flags: [], identity_check: 'match', identity_found_text: null,
    identity_confirmed: false, identity_confirmed_at: null, identity_confirmed_by: null, ocr_pages: [], section_headings: [], review_completed_at: null, processing: null};
}
function mount(c: Case, screenName: 'overview' | 'editor' | 'summary' = 'overview') {
  vi.mocked(api.getCase).mockResolvedValue(c);
  const editor = `/capture/${c.id}/items/${c.items[0].id}`;
  const router = createMemoryRouter([{element: <Outlet context={context}/>, children: [
    {path: '/capture/:caseId/overview', element: screenName === 'editor' ? <p>Review destination</p> : <Overview/>},
    {path: '/capture/:caseId/items/:itemId', element: <ItemEditor/>},
    {path: '/capture/:caseId/done', element: <Done/>},
    {path: '/capture/:caseId/summary', element: <Summary/>},
  ]}], {initialEntries: [screenName === 'editor' ? editor : `/capture/${c.id}/${screenName}`]});
  render(<RouterProvider router={router}/>);
  return router;
}
beforeEach(() => {vi.resetAllMocks();});

describe('compact clinical review',()=>{
  it('shows diagnoses before medications and places independent bulk actions after each section',async()=>{
    const c=makeCase();mount(c);
    const diagnosis=await screen.findByRole('button',{name:'Confirm all diagnoses (2)'});
    const medication=screen.getByRole('button',{name:'Confirm all medications (3)'});
    expect(diagnosis).toBeEnabled();expect(medication).toBeEnabled();
    const dxSection=screen.getByRole('heading',{name:'Diagnoses 2'}).closest('section')!;
    const medSection=screen.getByRole('heading',{name:'Medications 4'}).closest('section')!;
    expect(dxSection.compareDocumentPosition(medSection) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(dxSection).toContainElement(diagnosis);expect(medSection).toContainElement(medication);
    expect(screen.getByText('Please check with the source. Highlighted values need a closer look.')).toBeInTheDocument();
    const items=c.items.map(i=>({...i,review_status:i.type==='diagnosis'?'confirmed':i.review_status})) as Item[];
    vi.mocked(api.confirmAll).mockResolvedValue({items,skipped_item_ids:[],version:3});
    await userEvent.click(diagnosis);
    expect(api.confirmAll).toHaveBeenCalledWith(c.id,['dx-1','dx-2']);
    expect(await screen.findByRole('button',{name:'Confirm all diagnoses (0)'})).toBeDisabled();
    expect(screen.getByRole('button',{name:'Confirm all medications (3)'})).toBeEnabled();
  });
  it('accepts quality warnings while leaving unresolved source blocks for an individual review',async()=>{
    const c=makeCase();c.items[0].flags=['warn:low_ocr_confidence'];mount(c);
    const confirm=await screen.findByRole('button',{name:'Confirm all medications (3)'});
    expect(screen.getByRole('button',{name:'OK: Ramipril 5 mg'})).toBeEnabled();
    expect(screen.getByRole('button',{name:'OK: Unreadable'})).toBeEnabled();
    const items=c.items.map(i=>({...i,review_status:i.type==='medication' && !i.flags.some(f=>f.startsWith('block:'))?'confirmed':i.review_status})) as Item[];
    vi.mocked(api.confirmAll).mockResolvedValue({items,skipped_item_ids:['med-4'],version:3});
    await userEvent.click(confirm);
    expect(api.confirmAll).toHaveBeenCalledWith(c.id,['med-1','med-2','med-3','med-4']);
    expect(await screen.findByText(/Highlighted source blocks still need/)).toBeInTheDocument();
    expect(screen.queryByRole('link',{name:'Continue to summary'})).not.toBeInTheDocument();
  });
  it('offers one-item OK independently of bulk confirmation',async()=>{
    const c=makeCase();mount(c);
    const ok=await screen.findByRole('button',{name:'OK: Ramipril 5 mg'});
    vi.mocked(api.patchItem).mockResolvedValue({...c,items:c.items.map(i=>i.id==='med-1'?{...i,review_status:'confirmed'}:i) as Item[]});
    await userEvent.click(ok);expect(api.patchItem).toHaveBeenCalledWith(c.id,'med-1','confirmed',undefined,false,undefined,true);
    expect(screen.getByRole('button',{name:'OK: Ramipril 5 mg'})).toBeDisabled();
  });
  it('still requires explicit patient identity confirmation',async()=>{
    const c=makeCase();c.identity_check='not_found';mount(c);
    const confirm=await screen.findByRole('button',{name:'Confirm all medications (3)'});expect(confirm).toBeDisabled();
    vi.mocked(api.confirmIdentity).mockResolvedValue({...c,identity_confirmed:true,identity_confirmed_at:'2026-11-27T10:01:00Z',identity_confirmed_by:context.practitioner.id});
    await userEvent.click(screen.getByRole('checkbox',{name:/I confirm this document belongs/}));
    await userEvent.click(screen.getByRole('button',{name:'Confirm patient identity'}));
    await waitFor(()=>expect(confirm).toBeEnabled());
  });
  it('allows a reviewed mismatch to continue using the stored patient',async()=>{
    const c=makeCase();c.identity_check='mismatch';c.flags=['block:identity_mismatch'];mount(c);
    expect(await screen.findByRole('heading',{name:'Check patient details'})).toBeInTheDocument();
    const bulk=screen.getByRole('button',{name:'Confirm all medications (3)'});
    expect(bulk).toBeDisabled();
    vi.mocked(api.confirmIdentity).mockResolvedValue({...c,identity_confirmed:true,flags:['warn:identity_mismatch_reviewed'],identity_confirmed_at:'2026-11-27T10:01:00Z'});
    await userEvent.click(screen.getByRole('checkbox',{name:/I have checked the mismatch/}));
    await userEvent.click(screen.getByRole('button',{name:'Continue with stored patient'}));
    await waitFor(()=>expect(bulk).toBeEnabled());
    expect(api.confirmIdentity).toHaveBeenCalledWith(c.id);
  });
  it('offers summary once every item is checked or rejected',async()=>{
    const c=makeCase();c.items=c.items.map(i=>({...i,review_status:i.flags.some(f=>f.startsWith('block:'))?'rejected':'confirmed'})) as Item[];mount(c);
    expect(await screen.findByRole('link',{name:'Continue to summary'})).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Confirm all diagnoses (0)'})).toBeDisabled();
  });
});

describe('item editor', () => {
  it('prefills retained handwriting values so Save confirms without retyping', async () => {
    const c=makeCase();const item=c.items[0];
    if(item.type!=='medication')throw new Error('Invalid fixture');
    item.flags=['handwritten','block:handwritten_unclear'];
    item.name={value:'Colecalciferol',state:'unreadable'};
    item.schema={value:'Ix wöchentlich (sonntags)',state:'unreadable'};
    mount(c,'editor');
    expect(await screen.findByLabelText('Name')).toHaveValue('Colecalciferol');
    expect(screen.getByLabelText('Schema')).toHaveValue('Ix wöchentlich (sonntags)');
    vi.mocked(api.patchItem).mockResolvedValue(c);
    await userEvent.click(screen.getByRole('button',{name:'Save'}));
    expect(api.patchItem).toHaveBeenCalledWith(c.id,item.id,'confirmed',expect.objectContaining({schema:{value:'Ix wöchentlich (sonntags)',state:'stated'}}),true);
    expect(await screen.findByText('Review destination')).toBeInTheDocument();
  });
  it('warns for navigation and hard unload while dirty, and lets the user keep or discard edits', async () => {
    const c = makeCase(); mount(c, 'editor');
    const name = await screen.findByLabelText('Name');
    await userEvent.type(name, ' corrected');
    const unload = new Event('beforeunload', {cancelable: true});
    window.dispatchEvent(unload); expect(unload.defaultPrevented).toBe(true);
    await userEvent.click(screen.getByRole('button', {name: 'Cancel'}));
    expect(await screen.findByRole('alertdialog')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', {name: 'Keep editing'}));
    expect(name).toHaveValue('Ramipril corrected');
    await userEvent.click(screen.getByRole('button', {name: 'Cancel'}));
    await userEvent.click(await screen.findByRole('button', {name: 'Discard changes'}));
    expect(await screen.findByText('Review destination')).toBeInTheDocument();
  });

  it('saves as an explicit editor action, honors Not stated, and leaves without an unsaved dialog', async () => {
    const c = makeCase(); mount(c, 'editor');
    const route = await screen.findByLabelText('Route');
    const toggle = route.parentElement!.querySelector<HTMLInputElement>('input[type=checkbox]')!;
    await userEvent.click(toggle);
    expect(route).toBeDisabled();
    vi.mocked(api.patchItem).mockResolvedValue(c);
    await userEvent.click(screen.getByRole('button', {name: 'Save'}));
    expect(api.patchItem).toHaveBeenCalledWith(c.id, 'med-1', 'confirmed', expect.objectContaining({route: {value: null, state: 'not_stated'}}), true);
    expect(await screen.findByText('Review destination')).toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('shows the original extracted value after a previous edit', async () => {
    const c = makeCase(); const item = c.items[0];
    if (item.type !== 'medication') throw new Error('Invalid fixture');
    item.strength = {value: '10 mg', state: 'stated'};
    item.edit_history = [{field: 'strength', old_value: {value: '5 mg', state: 'stated'}, new_value: item.strength, at: c.created_at, by: c.practitioner_id}];
    mount(c, 'editor');
    expect(await screen.findByLabelText('Strength')).toHaveValue('10 mg');
    expect(screen.getByText('5 mg')).toBeInTheDocument();
    expect(screen.getByRole('heading', {name: 'Item history'})).toBeInTheDocument();
  });

  it('warns before rejection discards unsaved field edits', async () => {
    const c = makeCase(); mount(c, 'editor');
    const name = await screen.findByLabelText('Name');
    await userEvent.type(name, ' corrected');
    await userEvent.type(screen.getByLabelText('Reason if rejecting (optional)'), 'Cannot verify source');
    await userEvent.click(screen.getByRole('button', {name: 'Reject'}));
    expect(await screen.findByRole('alertdialog', {name: 'Reject and discard field edits?'})).toBeInTheDocument();
    expect(api.patchItem).not.toHaveBeenCalled();
    vi.mocked(api.patchItem).mockResolvedValue(c);
    await userEvent.click(screen.getByRole('button', {name: 'Reject item'}));
    expect(api.patchItem).toHaveBeenCalledWith(c.id, 'med-1', 'rejected', undefined, false, 'Cannot verify source');
    expect(await screen.findByText('Review destination')).toBeInTheDocument();
  });
});

it('shows only the clinical lists and one review checkbox before a single send action',async()=>{
  const c=makeCase();c.items=c.items.map(i=>({...i,review_status:i.flags.some(f=>f.startsWith('block:'))?'rejected':'confirmed'})) as Item[];
  mount(c,'summary');
  const send=await screen.findByRole('button',{name:'Send to KIS'});
  expect(send).toBeDisabled();expect(screen.queryByRole('button',{name:'Check FHIR'})).not.toBeInTheDocument();
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.getByRole('heading',{name:'Diagnoses 2'})).toBeInTheDocument();
  expect(screen.getByRole('heading',{name:'Medications 3'})).toBeInTheDocument();
  await userEvent.click(screen.getByRole('checkbox',{name:'I have reviewed all items'}));
  expect(send).toBeEnabled();
  vi.mocked(api.approve).mockResolvedValue({...c,status:'approved'});
  vi.mocked(api.submitIntake).mockRejectedValue(new Error('FHIR validation errors block transfer.'));
  await userEvent.click(send);
  expect(api.submitIntake).toHaveBeenCalledWith(c.id);
  expect(await screen.findByText('FHIR validation errors block transfer.')).toBeInTheDocument();
});

it('opens the clinical summary immediately after the send request is accepted',async()=>{
  const c=makeCase();c.items=c.items.map(i=>({...i,review_status:i.flags.some(f=>f.startsWith('block:'))?'rejected':'confirmed'})) as Item[];
  const pending={...c,status:'approved' as const,transfer_state:'sending' as const,intake_id:'test-intake',delivery_status:'sending' as const,document_date:'2026-10-30'};
  vi.mocked(api.submitIntake).mockResolvedValue(pending);
  const router=mount(c,'summary');
  await screen.findByRole('button',{name:'Send to KIS'});
  vi.mocked(api.getCase).mockResolvedValue(pending);
  await userEvent.click(screen.getByRole('checkbox',{name:'I have reviewed all items'}));
  await userEvent.click(screen.getByRole('button',{name:'Send to KIS'}));
  expect(await screen.findByRole('heading',{name:/Sent to KIS intake - captured and reviewed/})).toBeInTheDocument();
  expect(router.state.location.pathname).toBe(`/capture/${c.id}/done`);
  expect(screen.getByText('2026-10-30')).toBeInTheDocument();
  expect(screen.queryByText('Transfer ID')).not.toBeInTheDocument();
  expect(api.validateFhir).not.toHaveBeenCalled();
  expect(api.approve).not.toHaveBeenCalled();
  router.dispose();
});

it('shows Stopped on the pre-send summary',async()=>{
  const c=makeCase();c.items=c.items.map(i=>({...i,review_status:i.flags.some(f=>f.startsWith('block:'))?'rejected':'confirmed',...(i.id==='med-1'?{med_status:'stopped'}:{})})) as Item[];
  mount(c,'summary');
  expect(await screen.findByLabelText('Medication status: Stopped')).toHaveTextContent('Stopped');
});

it.each(['summary','overview'] as const)('opens the clinical summary for a transferred case from %s',async(entry)=>{
  const c=makeCase();c.status='transferred';c.document_date='2026-10-30';
  c.transfer_ack={transfer_id:'test-transfer',received_at:'2026-11-27T10:02:00Z',server_time:'2026-11-27T10:02:00Z',created:[],version:3,bundle_version:2};
  c.items=c.items.filter(i=>!i.flags.some(f=>f.startsWith('block:'))).map(i=>({...i,review_status:'confirmed',...(i.id==='med-1'?{med_status:'stopped'}:{})})) as Item[];
  const router=mount(c,entry);
  expect(await screen.findByRole('heading',{name:'Transferred to KIS'})).toBeInTheDocument();
  expect(screen.getByRole('heading',{name:'Diagnoses'})).toBeInTheDocument();
  expect(screen.getByRole('heading',{name:'Medications'})).toBeInTheDocument();
  expect(screen.getByLabelText('Medication status: Stopped')).toHaveTextContent('Stopped');
  expect(screen.getByText('2026-10-30')).toBeInTheDocument();
  expect(screen.queryByText('Transfer ID')).not.toBeInTheDocument();
  expect(screen.queryByText('Created resources')).not.toBeInTheDocument();
  expect(screen.queryByText(/Captured, reviewed and transferred in/)).not.toBeInTheDocument();
  expect(router.state.location.pathname).toBe(`/capture/${c.id}/done`);
  router.dispose();
});

it('separates handwritten bulk review from printed Confirm all',async()=>{
  const c=makeCase();c.items[0].flags=['handwritten','warn:handwritten_check_source'];mount(c);
  expect(await screen.findByText(/Handwritten notes detected in 2 items/)).toBeInTheDocument();
  expect(screen.getAllByText('Handwritten - check source').length).toBeGreaterThan(0);
  expect(screen.getByRole('button',{name:'Confirm all medications (2)'})).toBeEnabled();
  const hand=screen.getByRole('button',{name:'Confirm handwritten medications (1)'});
  expect(hand).toBeDisabled();
  vi.mocked(api.confirmAll).mockResolvedValue({items:c.items.map(i=>i.id==='med-1'?{...i,review_status:'confirmed'}:i) as Item[],skipped_item_ids:[],version:3});
  await userEvent.click(screen.getByRole('checkbox',{name:'I checked the handwritten medications against the source'}));
  await userEvent.click(hand);
  expect(api.confirmAll).toHaveBeenCalledWith(c.id,['med-1'],true);
});

it('records an individual OK acknowledgment without requiring an editor or extra checkbox',async()=>{
  const c=makeCase();c.items[0].flags=['handwritten','block:quote_not_found'];mount(c);
  const ok=await screen.findByRole('button',{name:'OK: Ramipril 5 mg'});
  expect(ok).toBeEnabled();
  expect(screen.getAllByText('Quote not found in source - check manually').length).toBeGreaterThan(0);
  vi.mocked(api.patchItem).mockResolvedValue({...c,items:c.items.map(i=>i.id==='med-1'?{...i,review_status:'confirmed',flags:['handwritten','warn:source_reviewed:quote_not_found','warn:source_reviewed']}:i) as Item[]});
  await userEvent.click(ok);
  expect(api.patchItem).toHaveBeenCalledWith(c.id,'med-1','confirmed',undefined,false,undefined,true);
  expect(await screen.findByRole('button',{name:'OK: Ramipril 5 mg'})).toBeDisabled();
  expect(screen.getAllByText('Quote not found in source - check manually').length).toBeGreaterThan(0);
});

it('lets a physician exclude unclear handwriting without changing source evidence',async()=>{
  const c=makeCase();c.items[3].flags.push('block:handwritten_unclear');mount(c);
  const exclude=await screen.findByRole('button',{name:'Exclude'});
  vi.mocked(api.patchItem).mockResolvedValue({...c,items:c.items.map(i=>i.id==='med-4'?{...i,review_status:'rejected'}:i) as Item[]});
  await userEvent.click(exclude);
  expect(api.patchItem).toHaveBeenCalledWith(c.id,'med-4','rejected');
});
