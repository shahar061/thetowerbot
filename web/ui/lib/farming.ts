import type { ExportContext } from './gameExport';

export type FarmingResource = 'coins' | 'cells' | 'gems' | 'shards' | 'stones';
export type FarmingIncome = { total: number | null; known_runs: number; total_runs: number };
export type FarmingTotals = Record<FarmingResource, FarmingIncome>;
export type FarmingTier = { tier: number; runs: number; best_recorded_wave: number | null;
  best_exported_wave: number | null; mean_coins_per_hour: number | null; median_coins_per_hour: number | null;
  mean_cells_per_hour: number | null; median_cells_per_hour: number | null; peak_coins_per_minute: number | null;
  coins_rate_runs: number; cells_rate_runs: number };
type PerkCohort = { runs: number; median_wave: number | null; median_coins_per_hour: number | null; rate_known_runs: number };
export type FarmingInsight = { kind: string; title: string; detail: string; href?: string; source_url?: string; comparison?: {
  tier: number; perk_id: number; early_wave: number; with: PerkCohort; without: PerkCohort } };
export type FarmingReport = { account_id: string; available: boolean; reason?: string; days: number;
  timezone: string; generated_at: number; source_exported_at: number | null; source_age_seconds: number | null;
  balances: Record<string, number | null> | null;
  daily: { date: string; runs: number; income: FarmingTotals }[]; totals: FarmingTotals;
  tiers: FarmingTier[]; insights: FarmingInsight[];
  coverage: { valid_reports: number; excluded_reports: number; eligible_perk_reports: number; stone_income_available: boolean } };

export async function fetchFarming(context: ExportContext, days: number, timezone: string,
  signal?: AbortSignal): Promise<FarmingReport> {
  if (!context.scope || !context.accountId) throw new Error('Select an account to view farming income.');
  const query = new URLSearchParams({ days: String(days), timezone });
  const response = await fetch(`/api/account/farming?${query}`, { cache: 'no-store', signal,
    headers: { accept: 'application/json', 'x-account-scope': context.scope, 'x-expected-account-id': context.accountId } });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Farming unavailable (${response.status})`);
  if (data.account_id !== context.accountId) throw new Error('Farming account changed; refresh account selection.');
  return data as FarmingReport;
}

export function incomeSeries(data: FarmingReport, resource: 'coins' | 'cells'): { date: string; income: number | null }[] {
  return data.daily.map(day => ({ date: day.date, income: day.income[resource].total }));
}
