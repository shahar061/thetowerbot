import { describe, expect, it } from 'vitest';
import type { ExportBattle } from './gameExport';
import { accountReports, comparableReports, formatReportCount, formatReportDate, formatReportDuration, formatReportNumber, hourly, reportFields, reportNumber } from './runReports';

function battle(id: string, values: Partial<ExportBattle> = {}): ExportBattle {
  return { id, account_id: 'A', exported_at: 9999, tier: 4, battle_at: 100, ...values };
}

describe('account report selection', () => {
  it('scopes exactly, sorts known battle times newest first, and keeps unknown times stable', () => {
    const runs = [battle('unknown', { battle_at: null }), battle('early'), battle('other', { account_id: 'B', battle_at: 900 }), battle('late', { battle_at: 200 }), battle('invalid', { battle_at: NaN }), battle('tied', { battle_at: 200 })];
    expect(accountReports(runs, 'A').map(run => run.id)).toEqual(['late', 'tied', 'early', 'unknown', 'invalid']);
    expect(accountReports(runs, null)).toEqual([]);
    expect(runs[0].id).toBe('unknown');
  });
  it('never substitutes the export timestamp for an unknown battle time', () => {
    expect(accountReports([battle('unknown', { battle_at: undefined, exported_at: 999999 }), battle('known')], 'A').map(run => run.id)).toEqual(['known', 'unknown']);
  });
});

describe('report measurements', () => {
  it('prefers a plain report object and falls back to raw only for malformed report containers', () => {
    expect(reportFields(battle('r', { report: { Coins: 0 }, raw: { Coins: 10 } }))).toEqual({ Coins: 0 });
    expect(reportFields(battle('r', { report: [] as unknown as Record<string, unknown>, raw: { Cells: 5 } }))).toEqual({ Cells: 5 });
    expect(reportFields(battle('r', { report: new Date() as unknown as Record<string, unknown> }))).toEqual({});
    expect(reportFields(battle('r'))).toEqual({});
  });
  it('preserves zero and reads normalized fields or exact recorded report keys', () => {
    const run = battle('r', { coins: 0, report: { coins: 12, 'Coins From Golden Tower': 23, Cells: 0 } });
    expect(reportNumber(run, 'coins')).toBe(0);
    expect(reportNumber(run, 'Coins From Golden Tower')).toBe(23);
    expect(reportNumber(run, 'Cells')).toBe(0);
    expect(reportNumber(run, 'missing')).toBeNull();
  });
  it('falls back only for missing normalized measurements and rejects malformed present values', () => {
    expect(reportNumber(battle('r', { coins: null, report: { coins: 8 } }), 'coins')).toBe(8);
    expect(reportNumber(battle('r', { coins: NaN, report: { coins: 8 } }), 'coins')).toBeNull();
    expect(reportNumber(battle('r', { coins: -1, report: { coins: 8 } }), 'coins')).toBeNull();
  });
  it.each([true, false, '123', -1, Infinity, NaN, null, undefined])('rejects invalid counters: %s', value => {
    expect(reportNumber(battle('r', { report: { value } }), 'value')).toBeNull();
  });
  it('calculates real hourly rates, preserving zero without accepting invalid durations', () => {
    expect(hourly(0, 3600)).toBe(0);
    expect(hourly(5, 1800)).toBe(10);
    for (const seconds of [0, -1, null, undefined, NaN, Infinity]) expect(hourly(5, seconds)).toBeNull();
    for (const value of [-1, null, undefined, NaN, Infinity]) expect(hourly(value, 3600)).toBeNull();
    expect(hourly(Number.MAX_VALUE, Number.MIN_VALUE)).toBeNull();
  });
});

describe('report comparisons', () => {
  it('uses the latest ten same-account and tier reports no later than the selected battle, in chronological order', () => {
    const runs = Array.from({ length: 15 }, (_, i) => battle(`r${i}`, { battle_at: i + 1 }));
    const selected = runs[12];
    const invalid = [battle('other', { account_id: 'B' }), battle('tier', { tier: 5 }), battle('unknown', { battle_at: null })];
    expect(comparableReports(selected, [...runs, ...invalid]).map(run => run.id)).toEqual(Array.from({ length: 10 }, (_, i) => `r${i + 3}`));
  });
  it('retains the selected report when more than ten reports share its timestamp', () => {
    const runs = Array.from({ length: 12 }, (_, i) => battle(`r${i}`));
    expect(comparableReports(runs[11], runs)).toHaveLength(10);
    expect(comparableReports(runs[11], runs).map(run => run.id)).toContain('r11');
  });
  it('does not invent comparison dates or tiers and accepts a recorded epoch timestamp', () => {
    const runs = [battle('r')];
    for (const tier of [undefined, null, NaN, 0, -1]) expect(comparableReports(battle('r', { tier }), runs)).toEqual([]);
    expect(comparableReports(battle('r', { battle_at: null }), runs)).toEqual([]);
    expect(comparableReports(battle('epoch', { battle_at: 0 }), [battle('epoch', { battle_at: 0 })])).toHaveLength(1);
  });
});

describe('safe report formatting', () => {
  it('compacts large values and preserves zero while formatting normal counts to two decimals', () => {
    expect(formatReportNumber(1234000)).toBe('1.23M');
    expect(formatReportNumber(0)).toBe('0');
    expect(formatReportCount(1234.567)).toBe('1,234.57');
    expect(formatReportCount(0)).toBe('0');
    for (const value of [null, undefined, NaN, Infinity, -1, true, '12']) {
      expect(formatReportNumber(value)).toBe('—');
      expect(formatReportCount(value)).toBe('—');
    }
  });
  it('formats duration without turning missing or invalid values into a zero observation', () => {
    expect(formatReportDuration(14580)).toBe('4h 03m');
    expect(formatReportDuration(65)).toBe('1m 05s');
    expect(formatReportDuration(0)).toBe('0m 00s');
    for (const value of [null, undefined, -1, NaN, Infinity, true, '60']) expect(formatReportDuration(value)).toBe('—');
  });
  it('uses local date and time for known timestamps and labels unknown times explicitly', () => {
    const seconds = 1735689600;
    expect(formatReportDate(seconds)).toBe(new Date(seconds * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' }));
    expect(formatReportDate(0)).not.toBe('Unknown time');
    for (const value of [null, undefined, NaN, Infinity, -1, true, '123', Number.MAX_VALUE]) expect(formatReportDate(value)).toBe('Unknown time');
  });
});
