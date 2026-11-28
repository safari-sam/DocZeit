import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {expect, it, vi} from 'vitest';
import {createMemoryRouter, Outlet, RouterProvider} from 'react-router';
import {SourcePreview} from '../src/SourcePreview';
import {reviewItems} from './fixtures';

vi.mock('../src/api',()=>({api:{crop:()=>'/api/crop',pageImage:()=>'/api/cases/test/pages/1/image'}}));
vi.mock('react-zoom-pan-pinch',()=>({TransformWrapper:({children}:{children:(a:unknown)=>React.ReactNode})=>children({zoomIn:()=>{},zoomOut:()=>{},resetTransform:()=>{}}),TransformComponent:({children}:{children:React.ReactNode})=><div>{children}</div>}));
it('loads a source page only when Source is clicked and preserves the original quote',async()=>{
  const item=reviewItems()[0];item.flags=['handwritten','warn:handwritten_check_source'];item.source.bbox=[.1,.2,.7,.4];
  const router=createMemoryRouter([{element:<Outlet context={{patient:{name:'Erika Mustermann',case_number:'TEST'}}}/>,children:[{path:'/',element:<SourcePreview caseId="test" item={item} compact/>}]}],{initialEntries:['/']});
  render(<RouterProvider router={router}/>);
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
  expect(screen.queryByText(item.source.quote)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button',{name:'Source'}));
  expect(screen.getByRole('dialog',{name:'Source page 1'})).toBeInTheDocument();
  expect(screen.getByText(item.source.quote)).toHaveClass('source-quote');
  expect(screen.getByLabelText('Highlighted source area')).toHaveStyle({left:'10%',top:'20%',width:'60%',height:'20%'});
  expect(screen.getByRole('img',{name:'Full source page 1'})).toHaveAttribute('src','/api/cases/test/pages/1/image');
  await userEvent.click(screen.getByRole('button',{name:'Close'}));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

it('opens each retained source with its own unchanged quote and highlight',async()=>{
  const item=reviewItems()[0];
  item.sources=[item.source,{page:2,quote:'Second original source',bbox:[.2,.3,.8,.5]}];
  const router=createMemoryRouter([{element:<Outlet context={{patient:{name:'Fictional Patient',case_number:'TEST'}}}/>,children:[{path:'/',element:<SourcePreview caseId="test" item={item} compact/>}]}],{initialEntries:['/']});
  render(<RouterProvider router={router}/>);
  await userEvent.click(screen.getByRole('button',{name:'Source page 2'}));
  expect(screen.getByRole('dialog',{name:'Source page 2'})).toBeInTheDocument();
  expect(screen.getByText('Second original source')).toHaveClass('source-quote');
  expect(screen.getByLabelText('Highlighted source area')).toHaveStyle({left:'20%',top:'30%'});
  await userEvent.click(screen.getByRole('button',{name:'Close'}));
  await userEvent.click(screen.getByRole('button',{name:'Source'}));
  expect(screen.getByRole('dialog',{name:'Source page 1'})).toBeInTheDocument();
  expect(screen.getByText(item.source.quote)).toBeInTheDocument();
});
