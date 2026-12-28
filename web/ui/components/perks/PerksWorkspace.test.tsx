import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { PerksWorkspace } from './PerksWorkspace';
import type { GameExportProjection } from '@/lib/gameExport';

const { planning, official, saveVersion, makeClient, select, refresh } = vi.hoisted(() => ({
  planning: vi.fn(), official: vi.fn(), saveVersion: vi.fn(), makeClient: vi.fn(), select: vi.fn(), refresh: vi.fn(),
}));
vi.mock('@/lib/usePlanning', () => ({ usePlanning: planning }));
vi.mock('@/lib/useGameExport', () => ({ useGameExport: official }));
vi.mock('@/lib/strategyClient', () => ({ createSingleStudioClient: makeClient }));
vi.mock('@/components/planning/PlanningHeader', () => ({ PlanningHeader: ({ onSelection, disabled }: { onSelection: (value: {id: string; version: number}) => void; disabled: boolean }) =>
  <button disabled={disabled} onClick={() => onSelection({ id: 'other', version: 1 })}>Choose another strategy</button> }));

const baseline = { workshop: { blocks: [{ id: 'keep', type: 'wait' }] }, battle: { blocks: [] },
  gems: { keep_gems: 321 }, labs: { enabled: false } };
const result = () => ({ account_id: 'a', library_revision: 4,
  selected_strategy: { id: 'blender', name: 'Blender', version: 23, applied: true, baseline,
    source_template: 'scratch', kind: 'native' },
  strategies: [{ id: 'blender', name: 'Blender', latest_version: 23, versions: [22, 23] }],
  perk_plan: { configured: false, priority: [], bans: [] }, recommendations: [],
  perks: [{ index: 0, name: 'Max health', pool: 'standard' }, { index: 3, name: 'Coin bonus', pool: 'standard' },
    { index: 5, name: 'Interest', pool: 'standard' }],
});
const exported = (): GameExportProjection => ({ available: true, source: 'game_export', account_id: 'a',
  versions: { export: 1, game: 1253, data: 31 }, stale: false,
  perk_preferences: { order: [3, 0, 5, 999], bans: [5], first_perk: null, first_tradeoff_perk: null,
    auto_pick: false, ban_slots: 1, first_choice_unlocked: false, auto_pick_unlocked: false } });
beforeEach(() => {
  vi.clearAllMocks();
  planning.mockReturnValue({ data: result(), error: null, loading: false, selection: null, setSelection: select, refresh });
  official.mockReturnValue({ data: exported(), error: null });
  makeClient.mockReturnValue({ saveVersion });
  saveVersion.mockResolvedValue({ revision: 5, templates: [], strategies: [{ id: 'blender', version: 24 }] });
});
const mount = () => render(<PerksWorkspace context={{ scope: 'worker:a', accountId: 'a' }} targetId="Air82" />);

it('seeds an unconfigured plan from observed order and keeps game preferences separate', () => {
  mount();
  expect(screen.getByText(/Seeded from the current game order/)).toBeDefined();
  expect(screen.getByText('Blender · v23 · Assigned strategy')).toBeDefined();
  const desired = screen.getByRole('list', { name: 'Desired perk priority' });
  expect(within(desired).getAllByRole('listitem').map(item => item.textContent)).toEqual([
    expect.stringContaining('Coin bonus'), expect.stringContaining('Max health')]);
  expect(within(desired).queryByText('Interest')).toBeNull();
  const actual = screen.getByRole('region', { name: 'Current game perk preferences' });
  expect(within(actual).getAllByText('Interest')).toHaveLength(2);
  expect(within(actual).getByText('Ban slots: 1')).toBeDefined();
  expect(within(actual).getByText('Auto-pick: Off · Research locked')).toBeDefined();
  expect(screen.getByText(/Desired plan only; current automatic picker and game settings are unchanged/)).toBeDefined();
  expect(screen.queryByText('999')).toBeNull();
});

it('reorders, bans and saves a new immutable version while preserving the other strategy blocks', async () => {
  mount();
  fireEvent.click(screen.getByRole('button', { name: 'Move Max health up' }));
  fireEvent.click(screen.getByRole('button', { name: 'Ban Coin bonus' }));
  expect(screen.getByText(/2 desired bans exceed the 1 observed ban slots/)).toBeDefined();
  fireEvent.click(screen.getByRole('button', { name: 'Save new strategy version' }));
  await screen.findByText('Saved v24. Review and apply in Strategy Studio.');
  expect(makeClient).toHaveBeenCalledWith({ scope: 'worker:a', accountId: 'a', targetId: 'Air82', generation: null, epoch: null });
  expect(saveVersion).toHaveBeenCalledWith({ name: 'Blender', source_template: 'scratch', strategy_id: 'blender',
    baseline: { ...baseline, perks: { priority: [0], bans: [5, 3] } } }, 4);
  expect(select).toHaveBeenCalledWith({ id: 'blender', version: 24 });
  expect(refresh).toHaveBeenCalledTimes(1);
});

it('preserves edited ordering when the same strategy version polls again', () => {
  const view = mount();
  fireEvent.click(screen.getByRole('button', { name: 'Move Max health up' }));
  planning.mockReturnValue({ data: { ...result(), library_revision: 5 }, error: null, loading: false,
    selection: null, setSelection: select, refresh });
  view.rerender(<PerksWorkspace context={{ scope: 'worker:a', accountId: 'a' }} targetId="Air82" />);
  const items = within(screen.getByRole('list', { name: 'Desired perk priority' })).getAllByRole('listitem');
  expect(items[0].textContent).toContain('Max health');
  expect(screen.getByText(/Changing strategy discards these unsaved perk edits/)).toBeDefined();
});

it('blocks saves for legacy or older versions and offers the latest version', () => {
  const old = result(); old.selected_strategy.version = 22;
  planning.mockReturnValue({ data: old, error: null, loading: false, selection: null, setSelection: select, refresh });
  const view = mount();
  expect(screen.getByRole('button', { name: 'Save new strategy version' })).toHaveProperty('disabled', true);
  fireEvent.click(screen.getByRole('button', { name: 'Choose latest v23' }));
  expect(select).toHaveBeenCalledWith({ id: 'blender', version: 23 });
  planning.mockReturnValue({ data: { ...result(), selected_strategy: { ...result().selected_strategy, kind: 'legacy' } },
    error: null, loading: false, selection: null, setSelection: select, refresh });
  view.rerender(<PerksWorkspace context={{ scope: 'worker:a', accountId: 'a' }} targetId="Air82" />);
  expect(screen.getByText(/Legacy strategies cannot preserve/)).toBeDefined();
  expect(screen.getByRole('button', { name: 'Save new strategy version' })).toHaveProperty('disabled', true);
});

it('guides built-in template edits through a Strategy Studio copy', () => {
  const template = result();
  template.selected_strategy.id = 'opening';
  template.strategies[0].id = 'opening';
  planning.mockReturnValue({ data: template, error: null, loading: false, selection: null, setSelection: select, refresh });
  mount();
  expect(screen.getByText(/Built-in templates cannot be changed here/)).toBeDefined();
  expect(screen.getByRole('button', { name: 'Save new strategy version' })).toHaveProperty('disabled', true);
  expect(saveVersion).not.toHaveBeenCalled();
});

it('blocks selection while saving and ignores a late response after unmount', async () => {
  let finish!: (value: unknown) => void;
  saveVersion.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const view = mount();
  fireEvent.click(screen.getByRole('button', { name: 'Save new strategy version' }));
  expect(screen.getByRole('button', { name: 'Choose another strategy' })).toHaveProperty('disabled', true);
  view.unmount();
  await act(async () => finish({ revision: 5, strategies: [{ id: 'blender', version: 24 }], templates: [] }));
  expect(select).not.toHaveBeenCalled();
  expect(refresh).not.toHaveBeenCalled();
});

it('releases selection when a polled assignment replaces the editor during a pending save', async () => {
  let finish!: (value: unknown) => void;
  saveVersion.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const view = mount();
  fireEvent.click(screen.getByRole('button', { name: 'Save new strategy version' }));
  const next = result(); next.selected_strategy.version = 24; next.strategies[0].latest_version = 24;
  planning.mockReturnValue({ data: next, error: null, loading: false, selection: null, setSelection: select, refresh });
  view.rerender(<PerksWorkspace context={{ scope: 'worker:a', accountId: 'a' }} targetId="Air82" />);
  expect(screen.getByRole('button', { name: 'Choose another strategy' })).toHaveProperty('disabled', false);
  await act(async () => finish({ revision: 5, strategies: [{ id: 'blender', version: 24 }], templates: [] }));
  expect(select).not.toHaveBeenCalled();
});

it('keeps the edited draft visible after a revision conflict without retrying or applying', async () => {
  saveVersion.mockRejectedValue(new Error('Library revision changed'));
  mount();
  fireEvent.click(screen.getByRole('button', { name: 'Move Max health up' }));
  fireEvent.click(screen.getByRole('button', { name: 'Save new strategy version' }));
  await screen.findByText(/Library revision changed/);
  expect(saveVersion).toHaveBeenCalledTimes(1);
  expect(select).not.toHaveBeenCalled();
  expect(within(screen.getByRole('list', { name: 'Desired perk priority' })).getAllByRole('listitem')[0].textContent).toContain('Max health');
});

it('shows unknown export preferences and disables writes on planning errors or account mismatch', () => {
  official.mockReturnValue({ data: null, error: 'export offline' });
  planning.mockReturnValue({ data: result(), error: 'planner offline', loading: false, selection: null, setSelection: select, refresh });
  const view = mount();
  expect(screen.getByText('Ban slots: Unknown')).toBeDefined();
  expect(screen.getByRole('button', { name: 'Save new strategy version' })).toHaveProperty('disabled', true);
  planning.mockReturnValue({ data: { ...result(), account_id: 'other' }, error: null, loading: false,
    selection: null, setSelection: select, refresh });
  view.rerender(<PerksWorkspace context={{ scope: 'worker:a', accountId: 'a' }} targetId="Air82" />);
  expect(screen.queryByRole('button', { name: 'Save new strategy version' })).toBeNull();
});
