import { afterEach, expect, it, vi } from 'vitest';
import { fetchFarming, incomeSeries, type FarmingReport } from './farming';

afterEach(() => vi.unstubAllGlobals());

it('fetches a read-only window with explicit account identity and timezone', async () => {
  const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ account_id: 'A', available: true }) });
  vi.stubGlobal('fetch', request);
  const controller = new AbortController();
  await fetchFarming({ scope: 'worker:A', accountId: 'A' }, 14, 'America/New_York', controller.signal);
  expect(request).toHaveBeenCalledWith('/api/account/farming?days=14&timezone=America%2FNew_York', {
    cache: 'no-store', signal: controller.signal,
    headers: { accept: 'application/json', 'x-account-scope': 'worker:A', 'x-expected-account-id': 'A' },
  });
});

it('rejects responses for a different account', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ account_id: 'B', available: true }) }));
  await expect(fetchFarming({ scope: 'worker:A', accountId: 'A' }, 14, 'UTC')).rejects.toThrow(/account changed/i);
});

it('requires an explicit account and preserves API errors', async () => {
  const request = vi.fn().mockResolvedValue({ ok: false, status: 409, json: async () => ({ detail: 'selected_account_changed' }) });
  vi.stubGlobal('fetch', request);
  await expect(fetchFarming({ scope: null, accountId: null }, 14, 'UTC')).rejects.toThrow(/select/i);
  expect(request).not.toHaveBeenCalled();
  await expect(fetchFarming({ scope: 'worker:A', accountId: 'A' }, 14, 'UTC')).rejects.toThrow('selected_account_changed');
});

it('keeps missing observations as gaps and known zero as zero in charts', () => {
  const data = { daily: [
    { date: '2026-10-28', runs: 0, income: { coins: { total: null }, cells: { total: null } } },
    { date: '2026-10-29', runs: 1, income: { coins: { total: 0 }, cells: { total: 4 } } },
    { date: '2026-10-30', runs: 1, income: { coins: { total: 100 }, cells: { total: null } } },
  ] } as FarmingReport;
  expect(incomeSeries(data, 'coins')).toEqual([
    { date: '2026-10-28', income: null }, { date: '2026-10-29', income: 0 }, { date: '2026-10-30', income: 100 },
  ]);
  expect(incomeSeries(data, 'cells')[2].income).toBeNull();
});
