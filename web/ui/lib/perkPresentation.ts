import type { ExportPerkPick } from './gameExport';

type PerkKind = 'standard' | 'ultimate_weapon' | 'trade_off' | 'unknown';
type PerkPresentation = { kind: PerkKind; typeLabel: string; effects: string[]; base: boolean };
type CatalogEntry = { kind: Exclude<PerkKind, 'unknown'>; effects: readonly string[]; base: boolean };

// Captions: https://github.com/TmRxJD/TheTowerSDK/blob/f2afe6dddc41115b243889f9872ba87e478609e5/src/save/catalogs/perks.ts
// Research scaling: the same pinned revision's src/mechanics/perks/benefit.ts.
// These are base effects for one pick, never reconstructed historical benefits.
const CATALOG = new Map<number, CatalogEntry>([
  [0, { kind: 'standard', effects: ['×1.20 max health'], base: true }],
  [1, { kind: 'standard', effects: ['×1.15 damage'], base: true }],
  [2, { kind: 'standard', effects: ['×1.75 health regeneration'], base: true }],
  [3, { kind: 'standard', effects: ['×1.15 all coin bonuses'], base: true }],
  [4, { kind: 'standard', effects: ['+2 bounces'], base: false }],
  [5, { kind: 'standard', effects: ['×1.50 interest'], base: true }],
  [6, { kind: 'standard', effects: ['×3.50 Land Mine damage'], base: true }],
  [7, { kind: 'standard', effects: ['+1 orb'], base: false }],
  [8, { kind: 'standard', effects: ['+5 percentage points to all free upgrade chances'], base: true }],
  [9, { kind: 'standard', effects: ['+4 percentage points to defense'], base: true }],
  [10, { kind: 'standard', effects: ['−20% perk wave requirement'], base: true }],
  [11, { kind: 'standard', effects: ['Unlock a random Ultimate Weapon'], base: false }],
  [12, { kind: 'standard', effects: ['+1 max game speed'], base: true }],
  [13, { kind: 'standard', effects: ['×1.15 cash bonus'], base: true }],
  [14, { kind: 'standard', effects: ['×1.15 Defense Absolute'], base: true }],
  [20, { kind: 'ultimate_weapon', effects: ['+4 Smart Missiles'], base: false }],
  [21, { kind: 'ultimate_weapon', effects: ['×1.50 radius'], base: false }],
  [22, { kind: 'ultimate_weapon', effects: ['+1 Death Wave'], base: false }],
  [23, { kind: 'ultimate_weapon', effects: ['Extra set of Inner Land Mines'], base: false }],
  [24, { kind: 'ultimate_weapon', effects: ['×1.50 bonus'], base: false }],
  [25, { kind: 'ultimate_weapon', effects: ['×2 damage'], base: false }],
  [26, { kind: 'ultimate_weapon', effects: ['+5s duration'], base: false }],
  [27, { kind: 'ultimate_weapon', effects: ['+12s duration'], base: false }],
  [28, { kind: 'ultimate_weapon', effects: ['×1.50 damage bonus'], base: false }],
  [40, { kind: 'trade_off', effects: ['×1.50 tower damage', '×8 boss health'], base: true }],
  [41, { kind: 'trade_off', effects: ['×1.80 coins', '−70% max health'], base: true }],
  [42, { kind: 'trade_off', effects: ['−50% enemy health', '−90% regeneration and lifesteal'], base: true }],
  [43, { kind: 'trade_off', effects: ['−50% enemy damage', '−50% tower damage'], base: true }],
  [44, { kind: 'trade_off', effects: ['Reduced ranged enemy attack distance', '×3 ranged enemy damage'], base: false }],
  [45, { kind: 'trade_off', effects: ['−40% enemy speed', '×2.50 enemy damage'], base: true }],
  [46, { kind: 'trade_off', effects: ['×12 cash per wave', 'No cash from enemy kills'], base: true }],
  [47, { kind: 'trade_off', effects: ['×8 health regeneration', '−60% max health'], base: true }],
  [48, { kind: 'trade_off', effects: ['−70% boss health', '+50% boss speed'], base: true }],
  [49, { kind: 'trade_off', effects: ['×2.50 lifesteal', '−70% knockback force'], base: true }],
]);

const TYPE_LABELS = { standard: 'Standard', ultimate_weapon: 'Ultimate Weapon', trade_off: 'Trade-off' };

export function perkPresentation(pick: ExportPerkPick): PerkPresentation {
  const entry = CATALOG.get(pick.perk_id);
  if (!entry || !pick.name?.trim() || pick.pool !== entry.kind) {
    return { kind: 'unknown', typeLabel: 'Unknown', effects: [], base: false };
  }
  return { kind: entry.kind, typeLabel: TYPE_LABELS[entry.kind], effects: [...entry.effects], base: entry.base };
}
