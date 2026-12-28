import { describe, expect, it } from 'vitest';
import type { ExportPerkPick } from './gameExport';
import { perkPresentation } from './perkPresentation';

const pick = (perk_id: number, pool: ExportPerkPick['pool'] = 'standard'): ExportPerkPick => ({
  wave: 200, perk_id, name: 'Known perk', pool,
});

describe('perkPresentation', () => {
  it('shows the fixed Bounce Shot effect without a research disclaimer', () => {
    expect(perkPresentation(pick(4))).toEqual({
      kind: 'standard', typeLabel: 'Standard', effects: ['+2 bounces'], base: false,
    });
  });

  it('shows fixed Black Hole duration with its Ultimate Weapon type', () => {
    expect(perkPresentation(pick(27, 'ultimate_weapon'))).toEqual({
      kind: 'ultimate_weapon', typeLabel: 'Ultimate Weapon', effects: ['+12s duration'], base: false,
    });
  });

  it('keeps a trade-off benefit and penalty separate and marks its base benefit', () => {
    expect(perkPresentation(pick(47, 'trade_off'))).toEqual({
      kind: 'trade_off', typeLabel: 'Trade-off',
      effects: ['×8 health regeneration', '−60% max health'], base: true,
    });
  });

  it.each([
    [0, '×1.20 max health'], [1, '×1.15 damage'], [12, '+1 max game speed'],
  ])('labels research-scaled standard perk %s as a base effect', (id, effect) => {
    expect(perkPresentation(pick(id))).toMatchObject({ effects: [effect], base: true });
  });

  it.each([
    [7, 'standard', '+1 orb'],
    [11, 'standard', 'Unlock a random Ultimate Weapon'],
    [23, 'ultimate_weapon', 'Extra set of Inner Land Mines'],
  ] as const)('does not invent research scaling for fixed or grant perk %s', (id, pool, effect) => {
    expect(perkPresentation(pick(id, pool))).toMatchObject({ effects: [effect], base: false });
  });

  it('keeps the ranged-enemy flag qualitative and its penalty fixed', () => {
    expect(perkPresentation(pick(44, 'trade_off'))).toMatchObject({
      effects: ['Reduced ranged enemy attack distance', '×3 ranged enemy damage'], base: false,
    });
  });

  it.each([
    pick(9999), pick(-1), pick(Number.NaN), pick(4.5),
    pick(4, 'trade_off'), pick(27, 'standard'), pick(4, null),
    { ...pick(4), name: null }, { ...pick(4), name: undefined },
    { ...pick(4), name: '  ' },
  ])('keeps unsupported IDs, mismatched pools and unverified names neutral: %j', (value) => {
    expect(perkPresentation(value)).toEqual({
      kind: 'unknown', typeLabel: 'Unknown', effects: [], base: false,
    });
  });

  it('presents repeated picks independently without calculating combined benefits', () => {
    const repeated = [pick(0), { ...pick(0), wave: 400 }].map(perkPresentation);
    expect(repeated.map(value => value.effects)).toEqual([
      ['×1.20 max health'], ['×1.20 max health'],
    ]);
    repeated[0].effects.push('changed by caller');
    expect(perkPresentation(pick(0)).effects).toEqual(['×1.20 max health']);
    expect(repeated[1].effects).toEqual(['×1.20 max health']);
  });
});
