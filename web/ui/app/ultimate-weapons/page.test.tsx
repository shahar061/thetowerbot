import { render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import Page from './page';
import type { ExportUltimateWeapon, GameExportProjection } from '@/lib/gameExport';

const { selection, observation } = vi.hoisted(() => ({ selection: vi.fn(), observation: vi.fn() }));
vi.mock('@/lib/AccountSelection', () => ({ useAccountSelection: selection }));
vi.mock('@/lib/useGameExport', () => ({ useGameExport: observation }));
const weapon = (index: number, name: string, owned: boolean | null): ExportUltimateWeapon => ({
  index, id: `uw.${index}`, name, owned, enabled: true,
  stats: [{ index: index * 3, name: 'Multiplier', level: 0, base_value: 'x5.0' }],
  plus: { name: 'Golden Combo', unlocked: false, enabled: true, level: 0 },
});
const data = (): GameExportProjection => ({ available: true, source: 'game_export', account_id: 'a',
  exported_at: 1793377520, age_seconds: 20, stale: false,
  ultimate_weapons: { system_unlocked: true, mapping_verified: true, owned_count: 2,
    unlocked_index_raw: -1, selected_levels_raw: [],
    items: [weapon(0, 'Chain Lightning', false), weapon(5, 'Golden Tower', true), weapon(7, 'Black Hole', true)] } });

beforeEach(() => {
  selection.mockReturnValue({ selected: { key: 'worker:a', account_id: 'a' }, loading: false });
  observation.mockReturnValue({ data: data(), error: null });
});

it('shows owned zero-level UWs with marked base values and keeps enabled locked UWs separate', () => {
  render(<Page />);
  expect(observation).toHaveBeenCalledWith({ scope: 'worker:a', accountId: 'a' });
  expect(screen.getByText('2 owned')).toBeDefined();
  const owned = screen.getByRole('region', { name: 'Owned Ultimate Weapons' });
  expect(within(owned).getByRole('heading', { name: 'Golden Tower' })).toBeDefined();
  expect(within(owned).getByRole('heading', { name: 'Black Hole' })).toBeDefined();
  expect(within(owned).queryByText('Chain Lightning')).toBeNull();
  expect(screen.getAllByText('Level 0')).toHaveLength(2);
  expect(screen.getByText(/Before labs, modules and perks/)).toBeDefined();
  expect(screen.getByText('Locked weapons (1)')).toBeDefined();
  expect(screen.queryByRole('button', { name: /upgrade|buy|apply/i })).toBeNull();
});

it('retains stale observations and reports fetch errors without inventing current combat stats', () => {
  observation.mockReturnValue({ data: { ...data(), stale: true }, error: 'offline' });
  render(<Page />);
  expect(screen.getByText(/Stale observation/)).toBeDefined();
  expect(screen.getByRole('alert').textContent).toContain('offline');
  expect(screen.getByRole('heading', { name: 'Golden Tower' })).toBeDefined();
});

it('does not show a previous account or infer unknown observations as locked', () => {
  observation.mockReturnValue({ data: { ...data(), account_id: 'other' }, error: null });
  const { rerender } = render(<Page />);
  expect(screen.queryByText('Golden Tower')).toBeNull();
  const unknown = data();
  unknown.ultimate_weapons!.owned_count = null;
  unknown.ultimate_weapons!.items = [weapon(0, 'Chain Lightning', null)];
  observation.mockReturnValue({ data: unknown, error: null });
  rerender(<Page />);
  expect(screen.getByText('Ownership unknown')).toBeDefined();
  expect(screen.getByText('Unverified ownership (1)')).toBeDefined();
  expect(screen.queryByText('Locked weapons (1)')).toBeNull();
});

it('requires a verified selection and describes absent exports as unknown', () => {
  selection.mockReturnValue({ selected: null, loading: false });
  observation.mockReturnValue({ data: null, error: null });
  const { rerender } = render(<Page />);
  expect(screen.getByText('Select a verified account to view Ultimate Weapons.')).toBeDefined();
  selection.mockReturnValue({ selected: { key: 'worker:a', account_id: 'a' }, loading: false });
  observation.mockReturnValue({ data: { available: false, source: 'game_export', account_id: 'a' }, error: null });
  rerender(<Page />);
  expect(screen.getByText(/No official export available/)).toBeDefined();
  expect(screen.queryByText('0 owned')).toBeNull();
});
