import React from 'react';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { ExportBattle } from '@/lib/gameExport';
import { RunReportContent } from './RunReportContent';

vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  BarChart: ({ data }: { data: unknown }) => <div data-testid="report-comparison-data">{JSON.stringify(data)}</div>,
  Bar: () => null, Cell: () => null, CartesianGrid: () => null,
  XAxis: () => null, YAxis: () => null, Tooltip: () => null,
}));
afterEach(cleanup);
const report: ExportBattle = { id: 'r1', account_id: 'A', exported_at: 2000, battle_at: 1900,
  tier: 1, wave: 200, coins: 1200, cells: 0, elapsed_seconds: 3600, game_elapsed_seconds: 14400,
  killed_by: 1001, report: { WavesSkipped: 20, HighestCPM: 35, FreeAttackUpgrades: 2,
    FreeDefenseUpgrades: 0, CoinsFromGoldenTower: 1000, CoinsFromBlackHole: 900,
    CashEarned: 12.5, GemsThisRound: 0, GuardianRareModules: 3, OrbDamage: 100,
    DestroyedByOrbs: 4, TotalEnemies: 35, CustomNestedField: { value: true }, UnknownNativeEnum: 1001 } };

it('shows actual result tiles, preserving known zero and unknown duration rates', () => {
  render(<RunReportContent run={{ ...report, elapsed_seconds: null }} runs={[report]} />);
  const result = screen.getByRole('region', { name: 'Run result' });
  expect(within(result).getByText('Coins earned')).toBeInTheDocument();
  expect(within(result).getByText('Cells earned').closest('.rr-results > div')).toHaveTextContent('0');
  expect(within(result).getByText('Real duration').closest('.rr-results > div')).toHaveTextContent('Unknown');
  expect(within(result).getByText('Unknown coins / h')).toBeInTheDocument();
  expect(within(result).getByText('Unknown cells / h')).toBeInTheDocument();
  expect(within(result).getByText('20 waves skipped')).toBeInTheDocument();
  expect(screen.getByText('Free upgrades').parentElement).toHaveTextContent('Unknown');
});

it('supports accessible tab selection with arrow keys and linked panels', () => {
  render(<RunReportContent run={report} runs={[report]} />);
  const summary = screen.getByRole('tab', { name: 'Summary' });
  expect(summary).toHaveAttribute('aria-selected', 'true');
  for (const tab of screen.getAllByRole('tab')) {
    expect(document.getElementById(tab.getAttribute('aria-controls')!)).not.toBeNull();
  }
  fireEvent.keyDown(summary, { key: 'ArrowRight' });
  const economy = screen.getByRole('tab', { name: 'Economy' });
  expect(economy).toHaveFocus();
  expect(economy).toHaveAttribute('aria-selected', 'true');
  expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', economy.id);
  fireEvent.keyDown(economy, { key: 'End' });
  expect(screen.getByRole('tab', { name: 'Perks & upgrades' })).toHaveAttribute('aria-selected', 'true');
});

it('uses independent coin contribution bars and accurately named rewards', () => {
  render(<RunReportContent run={report} runs={[report]} />);
  fireEvent.click(screen.getByRole('tab', { name: 'Economy' }));
  expect(screen.getByText(/counters can overlap/i)).toBeInTheDocument();
  const bars = screen.getAllByRole('meter');
  expect(bars).toHaveLength(2);
  expect(screen.getByRole('meter', { name: 'Golden Tower' })).toHaveAttribute('aria-valuenow', '1000');
  expect(screen.getByRole('meter', { name: 'Black Hole' })).toHaveAttribute('aria-valuenow', '900');
  expect(screen.getByText('83.3%')).toBeInTheDocument();
  expect(screen.getByText('75%')).toBeInTheDocument();
  expect(screen.getByRole('meter', { name: 'Golden Tower' })).toHaveAttribute('aria-valuetext', '1K coins, 83.3% of total run coins');
  expect(screen.getByText(/percentages of total run coins can overlap/i)).toBeInTheDocument();
  expect(screen.getByText('Guardian rare modules').parentElement).toHaveTextContent('3');
  expect(screen.getByText('Cash').parentElement).toHaveTextContent('12.5');
  expect(screen.getByText('Gems from ads').parentElement).toHaveTextContent('Unknown');
});

it('retains contributions above 100% of the reported total', () => {
  render(<RunReportContent run={{ ...report, coins: 800 }} runs={[report]} />);
  fireEvent.click(screen.getByRole('tab', { name: 'Economy' }));
  expect(screen.getByText('125%')).toBeInTheDocument();
  expect(screen.getByText('112.5%')).toBeInTheDocument();
  expect(screen.getByRole('meter', { name: 'Golden Tower' })).toHaveAttribute('aria-valuenow', '1000');
});

it.each([null, 0])('marks percentages unavailable when total coins is %s', coins => {
  render(<RunReportContent run={{ ...report, coins }} runs={[report]} />);
  fireEvent.click(screen.getByRole('tab', { name: 'Economy' }));
  expect(screen.getAllByText('Percentage unavailable')).toHaveLength(2);
  expect(screen.getAllByTitle('Total run coins must be known and greater than zero to calculate a percentage.')).toHaveLength(2);
  expect(screen.queryByText(/^\d+(\.\d+)?%$/)).not.toBeInTheDocument();
  expect(screen.getByRole('meter', { name: 'Golden Tower' })).toHaveAttribute('aria-valuetext', '1K coins, percentage unavailable');
});

it('explains missing historical perk observations and distinguishes known versus missing free upgrades', () => {
  render(<RunReportContent run={report} runs={[report]} />);
  fireEvent.click(screen.getByRole('tab', { name: 'Perks & upgrades' }));
  expect(screen.getByText('No perk observations matched to this run')).toBeInTheDocument();
  expect(screen.getByText(/matching game exports are collected/)).toBeInTheDocument();
  expect(screen.getByText('Attack').parentElement).toHaveTextContent('2');
  expect(screen.getByText('Defence').parentElement).toHaveTextContent('0');
  expect(screen.getByText('Utility').parentElement).toHaveTextContent('Unknown');
});

it('shows damage and kill sources and retains numeric defeat codes without assigning an enemy', () => {
  render(<RunReportContent run={report} runs={[report]} />);
  fireEvent.click(screen.getByRole('tab', { name: 'Combat' }));
  const damage = screen.getByRole('region', { name: 'Damage sources' });
  expect(within(damage).getByRole('meter', { name: 'Orbs' })).toHaveAttribute('aria-valuenow', '100');
  const kills = screen.getByRole('region', { name: 'Kill sources' });
  expect(within(kills).getByRole('meter', { name: 'Orbs' })).toHaveAttribute('aria-valuenow', '4');
  expect(within(damage).getByRole('meter', { name: 'Orbs' })).toHaveAttribute('aria-valuetext', '100');
  expect(within(kills).getByRole('meter', { name: 'Orbs' })).toHaveAttribute('aria-valuetext', '4');
  expect(screen.queryByText(/percentage unavailable|^\d+(\.\d+)?%$/i)).not.toBeInTheDocument();
  expect(screen.getByText('Defeat cause').parentElement).toHaveTextContent('Unmapped code 1001');
  expect(screen.getByText('Bosses').parentElement).toHaveTextContent('Unknown');
});

it('exposes all original fields, including unknown enums and nested values', () => {
  render(<RunReportContent run={report} runs={[report]} />);
  fireEvent.click(screen.getByText(/View all.*exported fields/i));
  expect(screen.getByText('Unknown Native Enum')).toBeInTheDocument();
  expect(screen.getByText('UnknownNativeEnum')).toBeInTheDocument();
  expect(screen.getByText('{"value":true}')).toBeInTheDocument();
});


it('shows matched perk observations in export order with repeated picks and unknown identities', () => {
  const perks = { picks: [{ wave: 40, perk_id: 1, name: 'Damage', pool: 'standard' as const }, { wave: 40, perk_id: 999 },
    { wave: 80, perk_id: 1, name: 'Damage', pool: 'standard' as const }], reported_count: 3, levels: null, complete: true,
    association: 'snapshot_transition' as const, observed_at: 1850, observed_wave: 90, final: false as const };
  render(<RunReportContent run={{ ...report, perks }} runs={[report]} />);
  fireEvent.click(screen.getByRole('tab', { name: 'Perks & upgrades' }));
  const picks = within(screen.getByRole('list', { name: 'Recorded perk picks' })).getAllByRole('listitem');
  expect(picks).toHaveLength(3);
  expect(picks[0]).toHaveTextContent('Wave 40Damage');
  expect(picks[1]).toHaveTextContent('Wave 40Unknown perk');
  expect(picks[2]).toHaveTextContent('Wave 80Damage');
  expect(screen.queryByText(/^ID /)).not.toBeInTheDocument();
  expect(screen.getByText('Observed through wave 90')).toBeInTheDocument();
  expect(screen.getByText('Later picks may not have been captured')).toBeInTheDocument();
  expect(screen.getByText('Matched from game exports')).toBeInTheDocument();
});

it('distinguishes a matched zero-pick observation from an unreadable pick list', () => {
  const perks = { picks: [], reported_count: 0, levels: [], complete: true,
    association: 'snapshot_transition' as const, observed_at: 1850, observed_wave: 10, final: false as const };
  const { rerender } = render(<RunReportContent run={{ ...report, perks }} runs={[report]} />);
  fireEvent.click(screen.getByRole('tab', { name: 'Perks & upgrades' }));
  expect(screen.getByText('No perks picked at this observation')).toBeInTheDocument();
  rerender(<RunReportContent run={{ ...report, perks: { ...perks, complete: false, reported_count: null } }} runs={[report]} />);
  expect(screen.queryByText('No perks picked at this observation')).not.toBeInTheDocument();
  expect(screen.getByText('No readable perk picks in this observation')).toBeInTheDocument();
  expect(screen.getByText(/pick list could not be confirmed complete/)).toBeInTheDocument();
});
