import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach, expect, it, vi} from 'vitest';
import {IcdPicker} from '../src/IcdPicker';
import {api} from '../src/api';

vi.mock('../src/api', () => ({api: {searchIcd: vi.fn()}}));
beforeEach(() => vi.resetAllMocks());

it('keeps German catalogue titles and selects a verified result as doctor selected', async () => {
  const change = vi.fn();
  vi.mocked(api.searchIcd).mockResolvedValue([{code:'I10.90', display:'Essentielle Hypertonie', source:'suggested', catalogue_version:'2026', demo_subset:true, score:99}]);
  render(<IcdPicker value={{code:null,display:null,source:'none',catalogue_version:'2026'}} onChange={change}/>);
  await userEvent.click(screen.getByRole('button',{name:'Change code'}));
  await userEvent.type(screen.getByRole('textbox',{name:'Search code or German diagnosis'}),'Hypertonie');
  await userEvent.click(await screen.findByRole('button',{name:/I10.90 - Essentielle Hypertonie/}));
  expect(api.searchIcd).toHaveBeenLastCalledWith('Hypertonie');
  expect(change).toHaveBeenCalledWith(expect.objectContaining({code:'I10.90',source:'doctor_selected',catalogue_version:'2026'}));
});

it('supports No code without changing the diagnosis wording', async () => {
  const change = vi.fn();
  render(<IcdPicker value={{code:'I10.90',display:'Essentielle Hypertonie',source:'suggested',catalogue_version:'2026'}} onChange={change}/>);
  await userEvent.click(screen.getByRole('button',{name:'Change code'}));
  await userEvent.click(screen.getByRole('button',{name:'No code'}));
  expect(change).toHaveBeenCalledWith({code:null,display:null,source:'none',catalogue_version:'2026'});
  expect(api.searchIcd).not.toHaveBeenCalled();
});
