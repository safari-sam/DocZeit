import {fireEvent, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach, expect, it, vi} from 'vitest';
import {createMemoryRouter, RouterProvider} from 'react-router';
import {CapturePages} from '../src/CapturePages';
import {AppSettings,setAutoCaptureEnabled} from '../src/AppSettings';
import {api} from '../src/api';
import type {Case} from '../src/types';

vi.mock('../src/api',()=>({api:{getCase:vi.fn(),uploadPage:vi.fn(),pageImage:(id:string,p:number)=>`/api/cases/${id}/pages/${p}/image`,orderPages:vi.fn(),deletePage:vi.fn()}}));
vi.mock('../src/imageProcessing',()=>({prepareImage:async(file:File)=>({file,quality:{warnings:[]}})}));
vi.mock('../src/CameraScanner',()=>({CameraScanner:({onCapture,onClose,onFinish,canFinish,initialAuto,failure}:{onCapture:(file:File)=>Promise<void>;onClose:()=>void;onFinish?:()=>void;canFinish?:boolean;initialAuto?:boolean;failure:boolean})=><div role="dialog" aria-label="Live camera"><span>{initialAuto?"Automatic camera":"Manual camera"}</span><button disabled={failure} onClick={()=>void onCapture(new File(['fictional'],'camera-page.png',{type:'image/png'}))}>Simulate camera capture</button><button disabled={!!onFinish&&!canFinish} onClick={onFinish??onClose}>{onFinish?"OK, continue":"Done scanning"}</button><button onClick={onClose}>Close camera</button></div>}));
let current:Case;
beforeEach(()=>{
  vi.resetAllMocks();
  setAutoCaptureEnabled(false);
  current={id:'CAPTURE-TEST',status:'capturing',pages:[],version:1} as unknown as Case;
  vi.mocked(api.getCase).mockImplementation(async()=>current);
  vi.mocked(api.uploadPage).mockImplementation(async()=>{current={...current,version:current.version+1,pages:[...current.pages,{page_no:current.pages.length+1,filename:`page-${current.pages.length}.pdf`,content_type:'application/pdf',label:null,uploaded_at:new Date().toISOString()}]};return current;});
});
function mount(){const router=createMemoryRouter([{path:'/capture/:caseId/pages',element:<CapturePages/>},{path:'/capture/:caseId/processing',element:<p>Processing all pages</p>}],{initialEntries:['/capture/CAPTURE-TEST/pages']});return render(<><AppSettings/><RouterProvider router={router}/></>);}
it('opens continuous manual capture by default, with auto capture still opt-in',async()=>{
  mount();await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page'})).toBeEnabled());
  await userEvent.click(screen.getByRole('button',{name:'Capture page'}));
  expect(screen.getByText('Manual camera')).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'OK, continue'})).toBeDisabled();
  await userEvent.click(screen.getByRole('button',{name:'Close camera'}));
  await userEvent.click(screen.getByRole('button',{name:'Settings'}));
  expect(screen.getByLabelText('Auto capture (experimental)')).not.toBeChecked();
});
it('keeps adding pages to the same case and processes all uploaded pages together',async()=>{
  mount();
  await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page'})).toBeEnabled());
  const input=screen.getByLabelText('Gallery and files');
  await userEvent.upload(input,new File(['%PDF-1.4'],'one.pdf',{type:'application/pdf'}));
  expect(await screen.findByRole('button',{name:'Process 1 page'})).toBeEnabled();
  expect(screen.getByRole('button',{name:'Add another page'})).toBeEnabled();
  await userEvent.upload(input,new File(['%PDF-1.4'],'two.pdf',{type:'application/pdf'}));
  const process=await screen.findByRole('button',{name:'Process 2 pages'});
  await waitFor(()=>expect(process).toBeEnabled());
  expect(api.uploadPage).toHaveBeenCalledTimes(2);
  await userEvent.click(process);
  expect(await screen.findByText('Processing all pages')).toBeInTheDocument();
});

it('keeps the live scanner open while successive captured pages enter the upload flow',async()=>{
  mount();await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page'})).toBeEnabled());
  await userEvent.click(screen.getByRole('button',{name:'Capture page'}));
  await userEvent.click(screen.getByRole('button',{name:'Simulate camera capture'}));
  await waitFor(()=>expect(api.uploadPage).toHaveBeenCalledTimes(1));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Process 1 page'})).toBeEnabled());
  expect(screen.getByRole('dialog',{name:'Live camera'})).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button',{name:'Simulate camera capture'}));
  await waitFor(()=>expect(api.uploadPage).toHaveBeenCalledTimes(2));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Process 2 pages'})).toBeEnabled());
  await userEvent.click(screen.getByRole('button',{name:'OK, continue'}));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(await screen.findByText('Processing all pages')).toBeInTheDocument();
});
it('never silently processes only the successful page when another upload failed',async()=>{
  mount();await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page'})).toBeEnabled());
  const input=screen.getByLabelText('Gallery and files');
  await userEvent.upload(input,new File(['%PDF-1.4'],'one.pdf',{type:'application/pdf'}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Process 1 page'})).toBeEnabled());
  vi.mocked(api.uploadPage).mockRejectedValueOnce(new Error('Network unavailable'));
  await userEvent.upload(input,new File(['%PDF-1.4'],'two.pdf',{type:'application/pdf'}));
  expect(await screen.findByText('Upload failed')).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Process 2 pages'})).toBeDisabled();
  expect(screen.getByRole('button',{name:'Retry'})).toBeInTheDocument();
});

it('allows a failed page to be retaken through the live camera',async()=>{
  setAutoCaptureEnabled(true);
  mount();await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page'})).toBeEnabled());
  vi.mocked(api.uploadPage).mockRejectedValueOnce(new Error('Network unavailable'));
  await userEvent.upload(screen.getByLabelText('Gallery and files'),new File(['%PDF-1.4'],'failed.pdf',{type:'application/pdf'}));
  expect(await screen.findByText('Upload failed')).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button',{name:'Retake'}));
  expect(screen.getByRole('button',{name:'Simulate camera capture'})).toBeEnabled();
  await userEvent.click(screen.getByRole('button',{name:'Simulate camera capture'}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Process 1 page'})).toBeEnabled());
  expect(screen.queryByText('Upload failed')).not.toBeInTheDocument();
});

it('shows early identity and OCR quality feedback while a page is extracting',async()=>{
  current={...current,pages:[{page_no:1,filename:'page.pdf',content_type:'application/pdf',label:null,uploaded_at:new Date().toISOString(),job_status:'extracting',identity_check:'mismatch',identity_display:'Fictional Person, 01.01.1940',needs_retake:true}]};
  mount();
  expect(await screen.findByRole('alert')).toHaveTextContent('This document appears to be for Fictional Person, 01.01.1940. Check the patient before scanning more pages.');
  expect(screen.getByText('Page 1 is hard to read - retake now?')).toBeInTheDocument();
  expect(screen.getByText('Needs retake')).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Add another page'})).toBeEnabled();
});

it('polls background page status without interrupting capture',async()=>{
  current={...current,pages:[{page_no:1,filename:'page.pdf',content_type:'application/pdf',label:null,uploaded_at:new Date().toISOString(),job_status:'reading'}]};
  mount();expect(await screen.findByText('Reading...')).toBeInTheDocument();
  current={...current,version:2,pages:[{...current.pages[0],job_status:'done',item_count:4}]};
  expect(await screen.findByText('Extracted 4 items',{}, {timeout:2500})).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Add another page'})).toBeEnabled();
});

it('represents every split PDF page instead of losing extra pages',async()=>{
  vi.mocked(api.uploadPage).mockImplementation(async()=>{
    current={...current,version:2,pages:[1,2].map(n=>({page_no:n,filename:`part-${n}.pdf`,content_type:'application/pdf' as const,label:null,uploaded_at:new Date().toISOString(),job_status:'queued' as const}))};return current;
  });
  mount();await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page'})).toBeEnabled());
  await userEvent.upload(screen.getByLabelText('Gallery and files'),new File(['%PDF-1.4'],'two-pages.pdf',{type:'application/pdf'}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Process 2 pages'})).toBeEnabled());
  expect(api.uploadPage).toHaveBeenCalledTimes(1);
});

it('shows page identity notices without blocking scanning or processing',async()=>{
  current={...current,pages:[{page_no:1,filename:'fictional.pdf',content_type:'application/pdf',label:null,uploaded_at:new Date().toISOString(),job_status:'done',identity_notices:['name_missing','dob_differs']}]};
  mount();
  expect(await screen.findByText('Please recheck page 1')).toBeInTheDocument();
  expect(screen.getByText(/No patient name was detected/)).toHaveTextContent('The date of birth differs from the previous page.');
  expect(screen.getByRole('button',{name:'Add another page'})).toBeEnabled();
  expect(screen.getByRole('button',{name:'Process 1 page'})).toBeEnabled();
  expect(screen.getByRole('button',{name:'View page'})).toBeEnabled();
});
