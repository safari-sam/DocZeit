import {fireEvent, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach, expect, it, vi} from 'vitest';
import {createMemoryRouter, RouterProvider} from 'react-router';
import {CapturePages} from '../src/CapturePages';
import {api} from '../src/api';
import type {Case} from '../src/types';

vi.mock('../src/api',()=>({api:{getCase:vi.fn(),uploadPage:vi.fn(),pageImage:(id:string,p:number)=>`/api/cases/${id}/pages/${p}/image`,orderPages:vi.fn(),deletePage:vi.fn()}}));
vi.mock('../src/imageProcessing',()=>({prepareImage:async(file:File)=>({file,quality:{warnings:[]}})}));
let current:Case;
beforeEach(()=>{
  vi.resetAllMocks();
  current={id:'CAPTURE-TEST',status:'capturing',pages:[],version:1} as unknown as Case;
  vi.mocked(api.getCase).mockImplementation(async()=>current);
  vi.mocked(api.uploadPage).mockImplementation(async()=>{current={...current,version:current.version+1,pages:[...current.pages,{page_no:current.pages.length+1,filename:`page-${current.pages.length}.pdf`,content_type:'application/pdf',label:null,uploaded_at:new Date().toISOString()}]};return current;});
});
function mount(){const router=createMemoryRouter([{path:'/capture/:caseId/pages',element:<CapturePages/>},{path:'/capture/:caseId/processing',element:<p>Processing all pages</p>}],{initialEntries:['/capture/CAPTURE-TEST/pages']});return render(<RouterProvider router={router}/>);}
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
