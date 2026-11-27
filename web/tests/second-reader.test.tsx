import {render,screen} from '@testing-library/react';
import {it,expect,vi} from 'vitest';
import {SecondReaderNotice,ReaderItemFindings} from '../src/SecondReader';
import {reviewItems} from './fixtures';
import type {Case,SecondReader} from '../src/types';
vi.mock('../src/SourcePreview',()=>({PageSource:({page}:{page:number})=><button>Source page {page}</button>}));
const reader=(changes:Partial<SecondReader>={}):SecondReader=>({status:'complete',findings:[],checked_item_ids:[],message:null,completed_at:null,late:false,...changes});
const data=(second_reader:SecondReader)=>({id:'test',status:'in_review',second_reader}) as Case;
it('shows a nonblocking checking indicator and unavailable status',()=>{
  const view=render(<SecondReaderNotice data={data(reader({status:'checking'}))}/>);
  expect(screen.getByRole('status')).toHaveTextContent('You can start reviewing.');
  view.rerender(<SecondReaderNotice data={data(reader({status:'unavailable'}))}/>);
  expect(screen.getByText('Second check unavailable')).toBeInTheDocument();
});
it('keeps disagreement readings separate and does not label absence as disagreement',()=>{
  const item=reviewItems()[0];
  const current=data(reader({findings:[{id:'r1',page:1,item_id:item.id,kind:'disagreement',field:'strength',first:'5 mg',second:'50 mg',quote:'Original second reading'}]}));
  const view=render(<ReaderItemFindings data={current} item={item}/>);
  expect(screen.getByText('Readers differ: Strength')).toBeInTheDocument();
  expect(screen.getByText('5 mg')).toBeInTheDocument();expect(screen.getByText('50 mg')).toBeInTheDocument();
  view.rerender(<ReaderItemFindings data={data(reader({findings:[{...current.second_reader!.findings[0],kind:'unverified',second:null}]}))} item={item}/>);
  expect(screen.getByText('Second reader could not verify: Strength')).toBeInTheDocument();
  expect(screen.queryByText('Readers differ: Strength')).not.toBeInTheDocument();
  expect(item.strength.value).toBe('5 mg');
});
it('shows missed-item hints with a source action and labels late results',()=>{
  render(<SecondReaderNotice data={data(reader({late:true,findings:[{id:'r2',page:2,item_id:null,kind:'possible_missed',field:'medication',first:null,second:'Metformin 500 mg',quote:'Metformin 500 mg'}]}))}/>);
  expect(screen.getByText('Possible missed item on page 2')).toBeInTheDocument();
  expect(screen.getByText('Metformin 500 mg')).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Source page 2'})).toBeInTheDocument();
  expect(screen.getByText(/arrived after approval/)).toBeInTheDocument();
});
it('renders nothing while the feature is disabled',()=>{
  const view=render(<SecondReaderNotice data={data(reader({status:'disabled'}))}/>);
  expect(view.container).toBeEmptyDOMElement();
});
