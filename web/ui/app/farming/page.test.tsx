import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import FarmingPage from './page';
import type { FarmingReport } from '@/lib/farming';

const state = vi.hoisted(() => ({ selected: { key: 'worker:A', account_id: 'A', instance: 'Air82' } as
  { key: string; account_id: string; instance: string } | null, fetch: vi.fn() }));
vi.mock('@/lib/AccountSelection', () => ({ useAccountSelection: () => ({ selected: state.selected }) }));
vi.mock('@/lib/farming', async original => ({ ...await original<typeof import('@/lib/farming')>(), fetchFarming: state.fetch }));
vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  LineChart: ({ data }: { data: unknown }) => <div data-testid="income-series">{JSON.stringify(data)}</div>,
  Line: () => null, CartesianGrid: () => null, XAxis: () => null, YAxis: () => null, Tooltip: () => null,
}));

const known = (total: number | null, count = 1) => ({ total, known_runs: total === null ? 0 : count, total_runs: count });
const income = { coins: known(1200), cells: known(0), gems: known(5), shards: known(null), stones: known(null) };
const report: FarmingReport = {
  account_id: 'A', available: true, days: 14, timezone: 'UTC', generated_at: 10000,
  source_exported_at: 6000, source_age_seconds: 4000, balances: { coins: 9000, stones: 40 },
  daily: [{ date: '2026-10-29', runs: 0, income: Object.fromEntries(Object.keys(income).map(key => [key, known(null, 0)])) as typeof income },
    { date: '2026-10-30', runs: 1, income }], totals: income,
  tiers: [{ tier: 1, runs: 1, best_recorded_wave: 2470, best_exported_wave: 3365,
    mean_coins_per_hour: 1200, median_coins_per_hour: 1200, mean_cells_per_hour: 0,
    median_cells_per_hour: 0, peak_coins_per_minute: 40, coins_rate_runs: 1, cells_rate_runs: 1 }],
  insights: [{ kind: 'coverage', title: 'More matched perk observations needed',
    detail: '1 eligible matched reports. Comparisons require at least 3 runs with and 3 without an early perk.' }],
  coverage: { valid_reports: 1, excluded_reports: 0, eligible_perk_reports: 1, stone_income_available: false },
};

beforeEach(() => {
  state.selected = { key: 'worker:A', account_id: 'A', instance: 'Air82' };
  vi.clearAllMocks();
  state.fetch.mockReset();
  state.fetch.mockResolvedValue(report);
});

it('shows recorded income, unknown stone income, separate wallet and distinct high scores', async () => {
  render(<FarmingPage />);
  expect(await screen.findByRole('heading', { name: 'Recorded daily income' })).toBeInTheDocument();
  expect(screen.getByText(/stone income is unavailable/i)).toBeInTheDocument();
  const daily = screen.getByRole('table', { name: 'Daily recorded income' });
  expect(within(daily).getByText('2026-10-29').closest('tr')).toHaveTextContent('No reports');
  expect(within(daily).getByText('2026-10-30').closest('tr')).toHaveTextContent('1.2K');
  expect(within(daily).getByText('2026-10-30').closest('tr')).toHaveTextContent('Unknown');
  const tiers = screen.getByRole('table', { name: 'Recorded tier performance' });
  expect(within(tiers).getByRole('columnheader', { name: 'Recorded best' })).toBeInTheDocument();
  expect(within(tiers).getByRole('columnheader', { name: 'In-game high score' })).toBeInTheDocument();
  expect(within(tiers).getByText('2,470')).toBeInTheDocument();
  expect(within(tiers).getByText('3,365')).toBeInTheDocument();
  expect(screen.getByText(/1 eligible matched reports/)).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Run insights' })).toHaveAttribute('id', 'insights');
  expect(screen.getByText(/wallet balances.*not gross income/i)).toBeInTheDocument();
  expect(screen.getByText(/1h.*old/i)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /apply|start bot|buy/i })).not.toBeInTheDocument();
});

it('switches chart resource and reloads the chosen reporting window', async () => {
  render(<FarmingPage />);
  await screen.findByTestId('income-series');
  expect(screen.getByTestId('income-series')).toHaveTextContent('"income":1200');
  fireEvent.click(screen.getByRole('button', { name: 'Cells chart' }));
  expect(screen.getByTestId('income-series')).toHaveTextContent('"income":0');
  expect(screen.getByTestId('income-series')).not.toHaveTextContent('"income":1200');
  fireEvent.change(screen.getByRole('combobox', { name: 'Reporting window' }), { target: { value: '30' } });
  await waitFor(() => expect(state.fetch).toHaveBeenLastCalledWith(
    { scope: 'worker:A', accountId: 'A' }, 30, expect.any(String), expect.any(AbortSignal)));
});

it('shows observational cohort sizes and links repeated defeats to strategy review with a pinned source', async () => {
  state.fetch.mockResolvedValueOnce({ ...report, insights: [
    { kind: 'perk_comparison', title: 'Tier 1: early Damage', detail: 'Observational comparison; other run conditions are uncontrolled.',
      comparison: { tier: 1, perk_id: 1, early_wave: 600,
        with: { runs: 3, median_wave: 1500, median_coins_per_hour: 200, rate_known_runs: 3 },
        without: { runs: 4, median_wave: 1000, median_coins_per_hour: null, rate_known_runs: 0 } } },
    { kind: 'defeat_pattern', title: 'Tier 1: 3 recorded Ray defeats', detail: 'Review Health, Defense and Damage priorities.',
      href: '/planner/', source_url: 'https://github.com/TmRxJD/TheTowerSDK/blob/f2afe6dddc41115b243889f9872ba87e478609e5/src/save/killed-by/read.ts' },
  ] });
  render(<FarmingPage />);
  const cohorts = await screen.findByRole('table', { name: 'Tier 1: early Damage cohorts' });
  expect(within(cohorts).getByText('Picked early').closest('tr')).toHaveTextContent('31,5002003/3 rates known');
  expect(within(cohorts).getByText('Not picked early').closest('tr')).toHaveTextContent('41,000Unknown0/4 rates known');
  expect(screen.getByRole('link', { name: 'Review strategy priorities' })).toHaveAttribute('href', '/planner/');
  expect(screen.getByRole('link', { name: 'Pinned enemy mapping source' })).toHaveAttribute('href', expect.stringContaining('f2afe6dddc41115b243889f9872ba87e478609e5'));
});

it('refreshes income and keeps the last successful totals visible after a refresh failure', async () => {
  render(<FarmingPage />);
  await screen.findByRole('heading', { name: 'Recorded daily income' });
  state.fetch.mockRejectedValueOnce(new Error('Collector temporarily unavailable'));
  fireEvent.click(screen.getByRole('button', { name: 'Refresh farming data' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Collector temporarily unavailable');
  expect(screen.getByRole('table', { name: 'Daily recorded income' })).toBeInTheDocument();
  expect(screen.getAllByText('1.2K').length).toBeGreaterThan(0);
  state.fetch.mockResolvedValueOnce({ ...report, totals: { ...income, coins: known(1300) } });
  fireEvent.click(screen.getByRole('button', { name: 'Refresh farming data' }));
  expect(await screen.findByText('1.3K')).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

it('polls every 30 seconds and prevents overlapping refresh requests', async () => {
  vi.useFakeTimers();
  let finish: (value: FarmingReport) => void = () => {};
  try {
    render(<FarmingPage />);
    await act(async () => {});
    expect(state.fetch).toHaveBeenCalledTimes(1);
    state.fetch.mockReturnValueOnce(new Promise<FarmingReport>(resolve => { finish = resolve; }));
    await act(async () => { vi.advanceTimersByTime(30_000); });
    expect(state.fetch).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('button', { name: 'Refresh farming data' })).toBeDisabled();
    await act(async () => { vi.advanceTimersByTime(30_000); });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh farming data' }));
    expect(state.fetch).toHaveBeenCalledTimes(2);
    await act(async () => { finish({ ...report, totals: { ...income, coins: known(1400) } }); });
    expect(screen.getByText('1.4K')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Refresh farming data' })).not.toBeDisabled();
  } finally {
    vi.useRealTimers();
  }
});

it('clears old account data and ignores late replies after switching accounts', async () => {
  let finish: (value: FarmingReport) => void = () => {};
  state.fetch.mockReturnValueOnce(new Promise<FarmingReport>(resolve => { finish = resolve; }));
  const view = render(<FarmingPage />);
  state.selected = { key: 'worker:B', account_id: 'B', instance: 'Other' };
  state.fetch.mockResolvedValueOnce({ ...report, account_id: 'B', daily: [], tiers: [], insights: [], totals: { ...income, coins: known(77) } });
  view.rerender(<FarmingPage />);
  await screen.findByText('77');
  finish(report);
  await waitFor(() => expect(screen.queryByText('1.2K')).not.toBeInTheDocument());
  expect(screen.getByText(/Other/)).toBeInTheDocument();
});

it('asks for account selection and shows unavailable source reasons', async () => {
  state.selected = null;
  const view = render(<FarmingPage />);
  expect(screen.getByText(/select an emulator/i)).toBeInTheDocument();
  expect(state.fetch).not.toHaveBeenCalled();
  state.selected = { key: 'worker:A', account_id: 'A', instance: 'Air82' };
  state.fetch.mockResolvedValueOnce({ ...report, available: false, reason: 'Official export unavailable.' });
  view.rerender(<FarmingPage />);
  expect(await screen.findByText('Official export unavailable.')).toBeInTheDocument();
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
});

it('opens the insights deep link after asynchronous data arrives without jumping on refresh', async () => {
  window.history.replaceState({}, '', '/farming/#insights');
  const previous = Element.prototype.scrollIntoView;
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  try {
    render(<FarmingPage />);
    await screen.findByRole('region', { name: 'Run insights' });
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll.mock.instances[0]).toHaveAttribute('id', 'insights');
    fireEvent.click(screen.getByRole('button', { name: 'Refresh farming data' }));
    await waitFor(() => expect(state.fetch).toHaveBeenCalledTimes(2));
    expect(scroll).toHaveBeenCalledTimes(1);
  } finally {
    Element.prototype.scrollIntoView = previous;
    window.history.replaceState({}, '', '/');
  }
});
