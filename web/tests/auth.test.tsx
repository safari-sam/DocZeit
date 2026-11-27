import {act, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {MemoryRouter, Outlet, Route, Routes, useOutletContext} from 'react-router';
import {AuthProvider, authApi, RequireSession, useAuth} from '../src/Auth';
import type {Context, User} from '../src/types';

const physician:User={username:'dr.demo',display_name:'Dr. Demo Clinician',role:'physician',practitioner_id:'prac-demo-1'};
const mfa:User={username:'mfa.demo',display_name:'Maria Schmidt',role:'mfa',practitioner_id:'prac-mfa-demo'};
const session=(user=physician,seconds=1800)=>({...user,expires_at:new Date(Date.now()+seconds*1000).toISOString(),idle_timeout_seconds:1800});
beforeEach(()=>vi.restoreAllMocks());
afterEach(()=>{vi.useRealTimers();vi.restoreAllMocks();});

it('preserves the case context through the physician guard used by editor and summary routes',async()=>{
  vi.spyOn(authApi,'request').mockResolvedValue(session());
  const context:Context={user:physician,practitioner:{id:physician.practitioner_id,name:physician.display_name},patient:{id:'max',name:'Max Mustermann',birthDate:'1961-07-02',case_number:'MAX-CASE'}};
  function CaseView(){const c=useOutletContext<Context>();return <p>{c.patient.name} · {c.practitioner.name}</p>;}
  render(<AuthProvider><MemoryRouter initialEntries={['/capture/test/summary']}><Routes><Route element={<Outlet context={context}/>}><Route element={<RequireSession physician/>}><Route path="/capture/:id/summary" element={<CaseView/>}/></Route></Route></Routes></MemoryRouter></AuthProvider>);
  expect(await screen.findByText('Max Mustermann · Dr. Demo Clinician')).toBeInTheDocument();
});

it('waits for session restoration before deciding whether to redirect a protected route',async()=>{
  let restore!:(value:ReturnType<typeof session>)=>void;
  vi.spyOn(authApi,'request').mockReturnValue(new Promise(resolve=>{restore=resolve;}));
  render(<AuthProvider><MemoryRouter initialEntries={['/home']}><Routes><Route element={<RequireSession/>}><Route path="/home" element={<p>Restored home</p>}/></Route><Route path="/login" element={<p>Login destination</p>}/></Routes></MemoryRouter></AuthProvider>);
  expect(screen.getByText('Checking session...')).toBeInTheDocument();
  await act(async()=>restore(session()));
  expect(screen.getByText('Restored home')).toBeInTheDocument();
  expect(screen.queryByText('Login destination')).not.toBeInTheDocument();
});

it('shows the one-minute idle warning and signs out without passive polling keeping the user active',async()=>{
  vi.useFakeTimers();vi.setSystemTime(new Date('2026-11-27T10:00:00Z'));
  const request=vi.spyOn(authApi,'request').mockResolvedValue(session(physician,60));
  function State(){const {user}=useAuth();return <p>{user?'Signed in':'Signed out'}</p>;}
  await act(async()=>{render(<AuthProvider><State/></AuthProvider>);});
  await act(async()=>{await vi.advanceTimersByTimeAsync(1000);});
  expect(screen.getByRole('alertdialog',{name:'Your session is about to end'})).toBeInTheDocument();
  expect(request).not.toHaveBeenCalledWith('activity');
  await act(async()=>{await vi.advanceTimersByTimeAsync(60000);});
  expect(request).toHaveBeenCalledWith('logout');
  expect(screen.getByText('Signed out')).toBeInTheDocument();
});

it('does not let a delayed startup session response replace a newer sign-in',async()=>{
  let restore!:(value:ReturnType<typeof session>)=>void;
  vi.spyOn(authApi,'request').mockImplementation(path=>path==='me'?new Promise(resolve=>{restore=resolve;}):Promise.resolve(session(mfa)));
  function Switch(){const {user,login}=useAuth();return <><p>{user?.display_name || 'Loading'}</p><button onClick={()=>void login('mfa.demo','1111')}>Switch account</button></>;}
  render(<AuthProvider><Switch/></AuthProvider>);
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Switch account'}));});
  expect(screen.getByText('Maria Schmidt')).toBeInTheDocument();
  await act(async()=>restore(session(physician)));
  expect(screen.getByText('Maria Schmidt')).toBeInTheDocument();
});
