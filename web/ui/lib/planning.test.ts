import { afterEach, expect, it, vi } from 'vitest';
import { fetchPlanning } from './planning';
afterEach(() => vi.unstubAllGlobals());
it('captures account headers and exact immutable selection', async () => {
 const request=vi.fn().mockResolvedValue({ok:true,json:async()=>({account_id:'A'})}); vi.stubGlobal('fetch',request);
 await fetchPlanning({scope:'worker:A',accountId:'A'},{id:'farm',version:3});
 expect(request.mock.calls[0][0]).toBe('/api/account/planner?strategy_id=farm&strategy_version=3');
 expect(request.mock.calls[0][1].headers['x-expected-account-id']).toBe('A');
});
it('rejects cross-account results and missing identity',async()=>{
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({account_id:'B'})}));
 await expect(fetchPlanning({scope:'worker:A',accountId:'A'})).rejects.toThrow(/account changed/);
 await expect(fetchPlanning({scope:null,accountId:null})).rejects.toThrow(/Select an account/);
});
