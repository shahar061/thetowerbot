import React from 'react';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { GameExportPanel } from './GameExportPanel';
import type { GameExportProjection } from '@/lib/gameExport';
afterEach(cleanup);
const projection = { available: true, account_id: 'A', source: 'game_export', exported_at: 1000,
  captured_at: 1001, age_seconds: 700, stale: true, source_online: false,
  current_run: { active: true, tier: 3, wave: 100, observed_wave: 100, estimated_wave: null },
} as GameExportProjection;
it('makes missing official evidence explicit without showing fabricated zero values', () => {
  render(<GameExportPanel data={{ available: false, account_id: 'A', source: 'game_export' }} section="workshop" />);
  expect(screen.getByText(/no official game export/i)).toBeInTheDocument();
  expect(screen.queryByText(/level 0/i)).not.toBeInTheDocument();
});
it('shows exporter age and keeps observed wave distinct from a safe estimate', () => {
  render(<GameExportPanel data={{ ...projection, stale: false, source_online: true, age_seconds: 20,
    current_run: { ...projection.current_run!, estimated_wave: 104 } }} section="tracker" />);
  expect(screen.getByText(/20s old/i)).toBeInTheDocument();
  expect(screen.getByText('Observed wave')).toBeInTheDocument();
  expect(screen.getByText('Estimated wave')).toBeInTheDocument();
});
it('never renders an estimated wave for stale or disconnected source', () => {
  render(<GameExportPanel data={{ ...projection, current_run: { ...projection.current_run!, estimated_wave: 999 } }} section="tracker" />);
  expect(screen.getByText(/stale/i)).toBeInTheDocument();
  expect(screen.getByText(/offline/i)).toBeInTheDocument();
  expect(screen.queryByText('999')).not.toBeInTheDocument();
});
it('exposes full completed report fields including fractional and unknown native values in the report modal', async () => {
  render(<GameExportPanel data={{ ...projection, runs: [{ id: 'r1', account_id: 'A', exported_at: 1000,
    battle_at: 900, tier: 3, wave: 100, coins: 12.75,
    report: { BossDamage: 1.125, UnknownNativeEnum: 1001, CustomReportMetric: 8.5 } }] }} section="runs" />);
  fireEvent.click(screen.getByRole('link', { name: /Open Tier 3 wave 100 report/ }));
  await screen.findByRole('dialog');
  fireEvent.click(screen.getByText(/View all 3 exported fields/));
  expect(screen.getByText('BossDamage')).toBeInTheDocument();
  expect(screen.getByText('1.125')).toBeInTheDocument();
  expect(screen.getByText('UnknownNativeEnum')).toBeInTheDocument();
  expect(screen.getByText('1,001')).toBeInTheDocument();
});

it('keeps Overview to the current snapshot and three recent runs without rendering full inventories or report dumps', () => {
  render(<GameExportPanel data={{ ...projection,
    runs: Array.from({ length: 6 }, (_, i) => ({ id: `run-${i}`, account_id: 'A', exported_at: 1000, battle_at: i, tier: 1, wave: i + 100 })),
    workshop: { upgrades: [{ index: 1, id: 'damage', name: 'Damage inventory', level: 99 }] },
    journal: [{ id: 'journal', account_id: 'A', kind: 'change', summary: 'Old journal change' }],
  }} section="overview" />);
  expect(screen.getByRole('heading', { name: 'Current battle' })).toBeInTheDocument();
  expect(screen.getAllByRole('link', { name: /^Open Tier/ })).toHaveLength(3);
  expect(screen.queryByLabelText('Search exported inventory')).not.toBeInTheDocument();
  expect(screen.queryByText('Damage inventory')).not.toBeInTheDocument();
  expect(screen.queryByText('Old journal change')).not.toBeInTheDocument();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});
it('distinguishes sampled journal intervals from exact completed lab timestamps', () => {
  render(<GameExportPanel data={{ ...projection, journal: [
    { id: 'one', account_id: 'A', kind: 'snapshot_change', summary: 'Workshop changed between exports', observed_from: 900, observed_to: 1000, changes: { level: [1, 2] } },
    { id: 'two', account_id: 'A', kind: 'lab_completed', summary: 'Lab completion confirmed', occurred_at: 950, changes: {} },
  ] }} section="journal" />);
  expect(screen.getByText(/Observed between/)).toBeInTheDocument();
  expect(screen.getByText(/Game event:/)).toBeInTheDocument();
});
it('expires a cached estimate after the 300-second projection horizon even before stale threshold', () => {
  render(<GameExportPanel data={{ ...projection, source_online: true, stale: false, age_seconds: 301,
    current_run: { active: true, observed_wave: 100, estimated_wave: 150 } }} section="tracker" />);
  expect(screen.queryByText('Estimated wave')).not.toBeInTheDocument();
});
it('shows collector activation diagnostics when official evidence is unavailable', () => {
  render(<GameExportPanel data={{ available: false, account_id: 'A', source: 'game_export',
    reason: 'export_source_changed', collection_error: 'Worker source scope is missing; reload the worker' }} section="tracker" />);
  expect(screen.getByRole('alert')).toHaveTextContent('Worker source scope is missing');
});
it('computes statistics only from retained reports belonging to this account', () => {
  render(<GameExportPanel data={{ ...projection, runs: [
    { id: 'one', account_id: 'A', exported_at: 1000, wave: 55, coins: 12.75 },
    { id: 'other', account_id: 'OTHER', exported_at: 1000, wave: 999, coins: 1e9 },
  ] }} section="stats" />);
  expect(screen.getByText('Imported battle statistics')).toBeInTheDocument();
  expect(screen.getByText('Highest reported wave')).toBeInTheDocument();
  expect(screen.getByText('55')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /wave 55 report/ })).toBeInTheDocument();
  expect(screen.queryByText('999')).not.toBeInTheDocument();
  expect(screen.getByText(/Totals cover retained imported reports, not lifetime/)).toBeInTheDocument();
});
it('uses readable inventory labels, Yes/No booleans and explicit unknown identities', () => {
  render(<GameExportPanel data={{ ...projection, cards: { slots: 5, items: [
    { index: 1, id: 'damage', name: 'Damage', level: 2, count: 5, unlocked: true, active: false, mastery_unlocked: false },
    { index: 10, id: null, name: null, level: 0, unlocked: null, active: null },
  ] } }} section="cards" />);
  for (const label of ['Level', 'Spare copies', 'Owned', 'Equipped', 'Mastery']) expect(screen.getByRole('columnheader', { name: label })).toBeInTheDocument();
  expect(screen.getByText('Yes')).toBeInTheDocument();
  expect(screen.getAllByText('No')).toHaveLength(2);
  expect(screen.getByText('Unmapped entry')).toBeInTheDocument();
  expect(screen.getByText('Identity unavailable · Native index 10')).toBeInTheDocument();
});
it('formats verified research fractions as percentages while leaving unsupported values explicit', () => {
  render(<GameExportPanel data={{ ...projection, labs: { slots: [], research: [
    { index: 1, id: 'damage', name: 'Damage research', percent_complete: 0.215 },
    { index: 2, id: 'health', name: 'Health research', percent_complete: 50 },
  ] } }} section="labs" />);
  expect(screen.getByText('21.5%')).toBeInTheDocument();
  expect(screen.getByText('Unknown (raw 50)')).toBeInTheDocument();
});


it('shows the current perk observation on Runs without assigning it to a historical report', async () => {
  render(<GameExportPanel data={{ ...projection, current_run: { active: true, observed_wave: 100,
    perks: { picks: [{ wave: 20, perk_id: 8, name: 'Current-only perk' }], reported_count: 1, levels: null, complete: true } },
    runs: [{ id: 'r1', account_id: 'A', exported_at: 900, tier: 3, wave: 90 }],
  }} section="runs" />);
  const current = screen.getByRole('region', { name: 'Current battle perks' });
  expect(within(current).getByText('Current-only perk')).toBeInTheDocument();
  expect(within(current).getByText('Observed through wave 100')).toBeInTheDocument();
  expect(within(current).getByText('Active at export')).toBeInTheDocument();
  expect(within(current).getByText(/Exported/)).toHaveTextContent(new Date(1000 * 1000).toLocaleString());
  expect(screen.getByText(/Stale/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('link', { name: /Open Tier 3 wave 90 report/ }));
  const dialog = await screen.findByRole('dialog');
  fireEvent.click(within(dialog).getByRole('tab', { name: 'Perks & upgrades' }));
  expect(within(dialog).queryByText('Current-only perk')).not.toBeInTheDocument();
  expect(within(dialog).getByText('No perk observations matched to this run')).toBeInTheDocument();
});

it('describes inactive exports and omits the current perk section when there is no current run', () => {
  const { rerender } = render(<GameExportPanel data={{ ...projection, current_run: { active: false, wave: 15,
    perks: { picks: [], reported_count: 0, levels: [], complete: true } } }} section="runs" />);
  const current = screen.getByRole('region', { name: 'Current battle perks' });
  expect(within(current).getByText('No active battle at export')).toBeInTheDocument();
  expect(within(current).getByText('No perks picked at this observation')).toBeInTheDocument();
  rerender(<GameExportPanel data={{ ...projection, current_run: undefined }} section="runs" />);
  expect(screen.queryByRole('region', { name: 'Current battle perks' })).not.toBeInTheDocument();
});
