import React from 'react';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { ExportBattle } from '@/lib/gameExport';
import { RunReportComparison } from './RunReportComparison';
vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  BarChart: ({ data, children }: { data: unknown; children: React.ReactNode }) => <div><div data-testid="report-comparison-data">{JSON.stringify(data)}</div>{children}</div>,
  Bar: () => null, Cell: () => null, CartesianGrid: () => null,
  XAxis: () => null,
  YAxis: ({ orientation = 'left', yAxisId }: { orientation?: string; yAxisId?: string }) => <div data-testid={`axis-${orientation}`} data-series={yAxisId} />,
  Tooltip: () => null,
}));
afterEach(cleanup);
const run: ExportBattle = { id: 'selected', account_id: 'A', exported_at: 200,
  battle_at: 200, tier: 1, wave: 200, coins: 100, cells: 0, elapsed_seconds: 3600 };
it('compares chronological completed reports in the same tier and account with missing rates left null', () => {
  render(<RunReportComparison run={run} runs={[
    { ...run, id: 'older', battle_at: 100, elapsed_seconds: null }, run,
    { ...run, id: 'later', battle_at: 300 }, { ...run, id: 'other-tier', tier: 2 },
    { ...run, id: 'other-account', account_id: 'B' },
  ]} />);
  const data = JSON.parse(screen.getByTestId('report-comparison-data').textContent!);
  expect(data.map((point: { id: string }) => point.id)).toEqual(['older', 'selected']);
  expect(data[0].coinsPerHour).toBeNull();
  expect(data[0].cellsPerHour).toBeNull();
  expect(data[1].coinsPerHour).toBe(100);
  expect(data[1].cellsPerHour).toBe(0);
  expect(screen.getByTestId('axis-left')).toHaveAttribute('data-series', 'coins');
  expect(screen.getByTestId('axis-right')).toHaveAttribute('data-series', 'cells');
  expect(screen.getByText('Coins / h · left scale')).toBeInTheDocument();
  expect(screen.getByText('Cells / h · right scale')).toBeInTheDocument();
  expect(screen.getByText(/completed runs.*oldest to newest/i)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Cells / h' })).not.toBeInTheDocument();
});
it('keeps cells visible when coins are unknown and lists both rates without filling missing data', () => {
  const cellsOnly = { ...run, coins: null, cells: 8, elapsed_seconds: 7200 };
  render(<RunReportComparison run={cellsOnly} runs={[cellsOnly]} />);
  const [point] = JSON.parse(screen.getByTestId('report-comparison-data').textContent!);
  expect(point.coinsPerHour).toBeNull();
  expect(point.cellsPerHour).toBe(4);
  expect(screen.getByText(/— coins \/ h · 4 cells \/ h/)).toBeInTheDocument();
});
it('shows explicit unavailable comparison when no real duration is recorded', () => {
  render(<RunReportComparison run={{ ...run, elapsed_seconds: null }} runs={[]} />);
  expect(screen.getByText(/hourly comparison unavailable/i)).toBeInTheDocument();
  expect(screen.queryByTestId('report-comparison-data')).not.toBeInTheDocument();
});
