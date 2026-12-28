import React from 'react';
import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { RunPerks } from './RunPerks';

afterEach(cleanup);

it('keeps readable picks in a partial observation and never treats them as final effects', () => {
  render(<RunPerks mode="current" observedWave={70} exportedAt={1000} active={true} perks={{
    picks: [{ wave: 30, perk_id: 999, name: null, pool: null }, { wave: 30, perk_id: 999, name: '' }],
    reported_count: 3, levels: [null, 2], complete: false,
  }} />);
  const picks = within(screen.getByRole('list', { name: 'Recorded perk picks' })).getAllByRole('listitem');
  expect(picks).toHaveLength(2);
  for (const pick of picks) {
    expect(pick).toHaveTextContent('Wave 30');
    expect(pick).toHaveTextContent('Unknown perk');
    expect(pick).not.toHaveTextContent('999');
  }
  expect(screen.getByText('2 recorded picks · 3 reported')).toBeInTheDocument();
  expect(screen.getByText(/pick list could not be confirmed complete/)).toBeInTheDocument();
  expect(screen.queryByText(/Later picks/)).not.toBeInTheDocument();
  expect(screen.queryByText(/effect/i)).not.toBeInTheDocument();
});

it('shows typed perk cards with fixed effects and clearly marked research-dependent base effects', () => {
  render(<RunPerks mode="current" perks={{ picks: [
    { wave: 200, perk_id: 4, name: 'Bounce shot', pool: 'standard' },
    { wave: 400, perk_id: 27, name: 'Black Hole duration', pool: 'ultimate_weapon' },
    { wave: 600, perk_id: 47, name: 'More health regeneration, lower max health', pool: 'trade_off' },
    { wave: 800, perk_id: 1, name: 'Damage', pool: 'standard' },
  ], reported_count: 4, levels: null, complete: true }} />);
  const cards = within(screen.getByRole('list', { name: 'Recorded perk picks' })).getAllByRole('listitem');
  expect(within(cards[0]).getByText('Standard')).toBeInTheDocument();
  expect(within(cards[0]).getByText('+2 bounces')).toBeInTheDocument();
  expect(within(cards[0]).queryByText('Base effect')).not.toBeInTheDocument();
  expect(within(cards[1]).getByText('Ultimate Weapon')).toBeInTheDocument();
  expect(within(cards[1]).getByText('+12s duration')).toBeInTheDocument();
  expect(within(cards[2]).getByText('Trade-off')).toBeInTheDocument();
  expect(within(cards[2]).getByText('Base effect')).toBeInTheDocument();
  expect(within(cards[2]).getByText('×8 health regeneration')).toBeInTheDocument();
  expect(within(cards[2]).getByText('−60% max health')).toBeInTheDocument();
  expect(within(cards[3]).getByText('×1.15 damage')).toBeInTheDocument();
  expect(within(cards[3]).getByText('Base effect')).toBeInTheDocument();
  expect(screen.getByText('Base effects exclude research bonuses.')).toBeInTheDocument();
  expect(screen.queryByText(/^ID /)).not.toBeInTheDocument();
});

it('labels missing snapshot metadata and perk observations as unknown', () => {
  render(<RunPerks mode="current" perks={null} />);
  expect(screen.getByText('Battle status unknown at export')).toBeInTheDocument();
  expect(screen.getByText('Observed wave unknown')).toBeInTheDocument();
  expect(screen.getByText('Exported at an unknown time')).toBeInTheDocument();
  expect(screen.getByText('Perk observations unavailable for this export')).toBeInTheDocument();
  expect(screen.queryByText('No perks picked at this observation')).not.toBeInTheDocument();
  expect(screen.queryByRole('list')).not.toBeInTheDocument();
});

it('shows the matched observation timestamp without claiming a complete run history', () => {
  render(<RunPerks mode="historical" perks={{
    picks: [], reported_count: 0, levels: [], complete: true,
    association: 'snapshot_transition', observed_at: 1000, observed_wave: 10, final: false,
  }} />);
  expect(screen.getByText('No perks picked at this observation')).toBeInTheDocument();
  expect(screen.getByText('Later picks may not have been captured')).toBeInTheDocument();
  const timestamp = screen.getByText(new Date(1000 * 1000).toLocaleString());
  expect(timestamp).toHaveAttribute('datetime', new Date(1000 * 1000).toISOString());
});
