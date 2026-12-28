import {act,renderHook,waitFor} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {usePlanning} from './usePlanning';
const {fetcher}=vi.hoisted(()=>({fetcher:vi.fn()}));
vi.mock('./planning',()=>({fetchPlanning:fetcher}));
beforeEach(()=>{fetcher.mockReset();window.history.replaceState({},'','/');});
it('clears previous account and ignores its late response',async()=>{
 let finish:(value:unknown)=>void=()=>{};
 fetcher.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve;})).mockResolvedValueOnce({account_id:'B',recommendations:[]});
 const {result,rerender}=renderHook(({id})=>usePlanning({scope:`worker:${id}`,accountId:id}),{initialProps:{id:'A'}});
 rerender({id:'B'});
 await waitFor(()=>expect(result.current.data?.account_id).toBe('B'));
 await act(async()=>finish({account_id:'A',recommendations:[]}));
 expect(result.current.data?.account_id).toBe('B');
});
it('preserves same-version evidence with refresh errors and resets preview on account switch',async()=>{
 fetcher.mockResolvedValue({account_id:'A',recommendations:[]});
 const {result,rerender}=renderHook(({id})=>usePlanning({scope:`worker:${id}`,accountId:id}),{initialProps:{id:'A'}});
 await waitFor(()=>expect(result.current.data).not.toBeNull());
 await act(async()=>{result.current.setSelection({id:'farm',version:2});});
 await waitFor(()=>expect(result.current.data).not.toBeNull());
 fetcher.mockRejectedValueOnce(new Error('offline'));await act(async()=>{result.current.refresh();});
 await waitFor(()=>expect(result.current.error).toBe('offline'));expect(result.current.data?.account_id).toBe('A');
 fetcher.mockImplementation(()=>new Promise(()=>{}));rerender({id:'B'});expect(result.current.data).toBeNull();expect(result.current.selection).toBeNull();
});

it('opens an exact strategy preview from a cross-page link without requesting assigned advice',async()=>{
 window.history.replaceState({},'','/?strategy_id=alternative&strategy_version=4');
 fetcher.mockResolvedValue({account_id:'A',recommendations:[]});
 const {result}=renderHook(()=>usePlanning({scope:'worker:A',accountId:'A'}));
 await waitFor(()=>expect(result.current.data).not.toBeNull());
 expect(result.current.selection).toEqual({id:'alternative',version:4});
 expect(fetcher).toHaveBeenCalledWith({scope:'worker:A',accountId:'A'},{id:'alternative',version:4},expect.any(AbortSignal));
 expect(fetcher.mock.calls.every(call=>call[1]?.id==='alternative')).toBe(true);
});
