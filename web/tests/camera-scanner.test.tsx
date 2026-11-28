import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {CameraScanner} from '../src/CameraScanner';
import {captureVideoPage} from '../src/cameraCapture';
import * as detection from '../src/cameraDetection';

vi.mock('../src/cameraCapture',()=>({captureVideoPage:vi.fn()}));
let stop:ReturnType<typeof vi.fn>;
const props=()=>({onCapture:vi.fn().mockResolvedValue(undefined),onClose:vi.fn(),onNative:vi.fn(),busy:false,failure:false,pageCount:0,retake:false});
const tracks=()=>{const track={stop,onended:null};return{getTracks:()=>[track],getVideoTracks:()=>[track]};};
beforeEach(()=>{
  vi.resetAllMocks();stop=vi.fn();
  vi.stubGlobal('requestAnimationFrame',vi.fn(()=>1));vi.stubGlobal('cancelAnimationFrame',vi.fn());
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue();
  Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{getUserMedia:vi.fn().mockResolvedValue(tracks())}});
});
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals();});

it('opens the rear camera without audio and releases it on unmount',async()=>{
  const view=render(<CameraScanner {...props()}/>);
  await waitFor(()=>expect(screen.queryByText('Starting camera...')).not.toBeInTheDocument());
  expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledWith(expect.objectContaining({audio:false,video:expect.objectContaining({facingMode:{ideal:'environment'}})}));
  expect(screen.getByLabelText('Auto capture')).toBeChecked();
  expect(screen.getByRole('button',{name:'Capture page now'})).toBeEnabled();
  view.unmount();expect(stop).toHaveBeenCalledTimes(1);
});

it('stops a stream that resolves after the scanner has already closed',async()=>{
  let resolve!:(value:unknown)=>void;
  vi.mocked(navigator.mediaDevices.getUserMedia).mockReturnValue(new Promise(r=>{resolve=r;}) as Promise<MediaStream>);
  const view=render(<CameraScanner {...props()}/>);view.unmount();
  await act(async()=>{resolve(tracks());});expect(stop).toHaveBeenCalledTimes(1);
});

it('offers native camera fallback after permission denial',async()=>{
  vi.mocked(navigator.mediaDevices.getUserMedia).mockRejectedValue(new DOMException('private details','NotAllowedError'));
  const p=props();render(<CameraScanner {...p}/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('Camera access was denied.');
  expect(screen.queryByText('private details')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button',{name:'Use phone camera instead'}));expect(p.onNative).toHaveBeenCalledTimes(1);
});

it('releases an active camera before handing control to the native camera',async()=>{
  const p=props();p.onNative.mockImplementation(()=>{expect(stop).toHaveBeenCalledTimes(1);});
  const view=render(<CameraScanner {...p}/>);
  await waitFor(()=>expect(screen.queryByText('Starting camera...')).not.toBeInTheDocument());
  fireEvent.click(screen.getByRole('button',{name:'Use phone camera instead'}));
  expect(p.onNative).toHaveBeenCalledTimes(1);view.unmount();expect(stop).toHaveBeenCalledTimes(1);
});

it('passes a manual capture to the existing page pipeline and disables the shutter during upload',async()=>{
  const file=new File(['fictional'],'page.png',{type:'image/png'});vi.mocked(captureVideoPage).mockResolvedValue(file);
  const p=props(),view=render(<CameraScanner {...p}/>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page now'})).toBeEnabled());
  fireEvent.click(screen.getByRole('button',{name:'Capture page now'}));
  await waitFor(()=>expect(p.onCapture).toHaveBeenCalledWith(file));
  expect(captureVideoPage).toHaveBeenCalledWith(screen.getByLabelText('Live document camera'),null);
  view.rerender(<CameraScanner {...p} busy/>);expect(screen.getByRole('button',{name:'Capture page now'})).toBeDisabled();
  expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledTimes(1);
});

it('stops the camera and closes the scanner when the page becomes hidden',async()=>{
  const p=props();render(<CameraScanner {...p}/>);
  await waitFor(()=>expect(screen.queryByText('Starting camera...')).not.toBeInTheDocument());
  const hidden=vi.spyOn(document,'hidden','get').mockReturnValue(true);
  fireEvent(document,new Event('visibilitychange'));
  expect(stop).toHaveBeenCalledTimes(1);expect(p.onClose).toHaveBeenCalledTimes(1);hidden.mockRestore();
});

it('automatically captures a stable page, waits for a page change, then captures the next',async()=>{
  let tick!:FrameRequestCallback;
  vi.mocked(requestAnimationFrame).mockImplementation(callback=>{tick=callback;return 1;});
  vi.mocked(HTMLCanvasElement.prototype.getContext).mockReturnValue({drawImage:vi.fn(),getImageData:()=>({data:new Uint8ClampedArray(4)})} as unknown as CanvasRenderingContext2D);
  const good:detection.Detection={quad:[{x:.2,y:.1},{x:.8,y:.1},{x:.8,y:.9},{x:.2,y:.9}],ready:true,reason:'ready',brightness:230,blur:500,fingerprint:[.1,.2]};
  const detector=vi.spyOn(detection,'detectDocument').mockReturnValue(good);
  vi.mocked(captureVideoPage).mockResolvedValue(new File(['fictional'],'page.png',{type:'image/png'}));
  const p=props();render(<CameraScanner {...p}/>);
  await waitFor(()=>expect(screen.queryByText('Starting camera...')).not.toBeInTheDocument());
  const video=screen.getByLabelText('Live document camera');
  Object.defineProperties(video,{videoWidth:{value:640},videoHeight:{value:480},readyState:{value:4}});
  const base=performance.now();
  await act(async()=>{tick(base+1000);});await act(async()=>{tick(base+2300);});
  expect(p.onCapture).toHaveBeenCalledTimes(1);
  await act(async()=>{tick(base+4100);});expect(p.onCapture).toHaveBeenCalledTimes(1);
  detector.mockReturnValue({...good,quad:null,ready:false,reason:'find'});
  await act(async()=>{tick(base+4400);});await act(async()=>{tick(base+5200);});
  detector.mockReturnValue({...good,fingerprint:[.8,.9]});
  await act(async()=>{tick(base+5500);});await act(async()=>{tick(base+6900);});
  expect(p.onCapture).toHaveBeenCalledTimes(2);
});

it('keeps patient identity visible and pauses automatic capture for an early mismatch',async()=>{
  let tick!:FrameRequestCallback;vi.mocked(requestAnimationFrame).mockImplementation(callback=>{tick=callback;return 1;});
  vi.mocked(HTMLCanvasElement.prototype.getContext).mockReturnValue({drawImage:vi.fn(),getImageData:()=>({data:new Uint8ClampedArray(4)})} as unknown as CanvasRenderingContext2D);
  vi.spyOn(detection,'detectDocument').mockReturnValue({quad:[{x:.2,y:.1},{x:.8,y:.1},{x:.8,y:.9},{x:.2,y:.9}],ready:true,reason:'ready',brightness:230,blur:500,fingerprint:[.1,.2]});
  vi.mocked(captureVideoPage).mockResolvedValue(new File(['fictional'],'page.png',{type:'image/png'}));
  const p=props();render(<CameraScanner {...p} patientLabel="Selected Fictional Patient · 1958-03-14" identityWarning="This document appears to be for another fictional patient."/>);
  await waitFor(()=>expect(screen.queryByText('Starting camera...')).not.toBeInTheDocument());
  expect(screen.getByLabelText('Selected patient')).toHaveTextContent('Selected Fictional Patient');
  expect(screen.getByRole('alert')).toHaveTextContent('another fictional patient');
  const video=screen.getByLabelText('Live document camera');Object.defineProperties(video,{videoWidth:{value:640},videoHeight:{value:480},readyState:{value:4}});
  const base=performance.now();await act(async()=>{tick(base+1000);tick(base+2300);});
  expect(p.onCapture).not.toHaveBeenCalled();expect(screen.getByRole('button',{name:'Capture page now'})).toBeEnabled();
  fireEvent.click(screen.getByLabelText('I checked the selected patient. Continue automatic scanning.'));
  await act(async()=>{tick(base+2600);});await act(async()=>{tick(base+4000);});
  expect(p.onCapture).toHaveBeenCalledTimes(1);
});

it('keeps background OCR retake feedback visible inside the full-screen camera',async()=>{
  const p=props();render(<CameraScanner {...p} pageWarning="Page 2 is hard to read - retake now?"/>);
  expect(screen.getByRole('alert')).toHaveTextContent('Page 2 is hard to read');
  fireEvent.click(screen.getByRole('button',{name:'Review pages'}));expect(p.onClose).toHaveBeenCalledTimes(1);
});

it('keeps manual capture open across photos and finishes once uploads are ready',async()=>{
  vi.mocked(captureVideoPage).mockResolvedValue(new File(['fictional'],'page.png',{type:'image/png'}));
  const p=props(),finish=vi.fn(),view=render(<CameraScanner {...p} initialAuto={false} onFinish={finish} canFinish={false}/>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page now'})).toBeEnabled());
  expect(screen.getByLabelText('Auto capture')).not.toBeChecked();
  expect(screen.getByRole('button',{name:'OK, continue'})).toBeDisabled();
  for(let n=1;n<=2;n++){
    fireEvent.click(screen.getByRole('button',{name:'Capture page now'}));
    await waitFor(()=>expect(p.onCapture).toHaveBeenCalledTimes(n));
    await waitFor(()=>expect(screen.getByRole('button',{name:'Capture page now'})).toBeEnabled());
    expect(stop).not.toHaveBeenCalled();
  }
  expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledTimes(1);
  view.rerender(<CameraScanner {...p} initialAuto={false} onFinish={finish} canFinish pageCount={2}/>);
  fireEvent.click(screen.getByRole('button',{name:'OK, continue'}));
  expect(stop).toHaveBeenCalledTimes(1);expect(finish).toHaveBeenCalledTimes(1);
});

it('shows the quality decision inside the live camera rather than behind it',async()=>{
  const keep=vi.fn();render(<CameraScanner {...props()} initialAuto={false} busy qualityReview={<section role="alert"><p>This page may be hard to read</p><button onClick={keep}>Keep anyway</button></section>}/>);
  await waitFor(()=>expect(screen.getByRole('dialog')).toContainElement(screen.getByRole('alert')));
  fireEvent.click(screen.getByRole('button',{name:'Keep anyway'}));expect(keep).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('button',{name:'Capture page now'})).toBeDisabled();
});
