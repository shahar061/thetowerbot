import type { ExportBattle } from './gameExport';

function measurement(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
}

function timestamp(value: unknown): number | null {
  const seconds = measurement(value);
  return seconds !== null && Number.isFinite(new Date(seconds * 1000).getTime()) ? seconds : null;
}

function plainObject(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== 'object') return false;
  const prototype = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null;
}

export function accountReports(runs: ExportBattle[], accountId: string | null): ExportBattle[] {
  if (accountId === null) return [];
  return runs.filter(run => run.account_id === accountId).sort((left, right) => {
    const a = timestamp(left.battle_at);
    const b = timestamp(right.battle_at);
    if (a === null) return b === null ? 0 : 1;
    return b === null ? -1 : b - a;
  });
}

export function reportFields(run: ExportBattle): Record<string, unknown> {
  if (plainObject(run.report)) return run.report;
  return plainObject(run.raw) ? run.raw : {};
}

/** Normalized observations take precedence, including zero; missing fields use exact report keys. */
export function reportNumber(run: ExportBattle, field: string): number | null {
  const normalized = Object.hasOwn(run, field) ? (run as unknown as Record<string, unknown>)[field] : undefined;
  return measurement(normalized ?? reportFields(run)[field]);
}

export function hourly(value: number | null | undefined, seconds: number | null | undefined): number | null {
  const amount = measurement(value);
  const duration = measurement(seconds);
  if (amount === null || duration === null || duration === 0) return null;
  return measurement(amount / duration * 3600);
}

export function comparableReports(run: ExportBattle, runs: ExportBattle[]): ExportBattle[] {
  const selectedTime = timestamp(run.battle_at);
  const tier = measurement(run.tier);
  if (selectedTime === null || tier === null || tier === 0) return [];
  const candidates = accountReports(runs, run.account_id).filter(candidate => {
    const time = timestamp(candidate.battle_at);
    return candidate.tier === tier && time !== null && time <= selectedTime;
  });
  const latest = candidates.slice(0, 10);
  const selected = candidates.find(candidate => candidate.id === run.id);
  if (selected && !latest.some(candidate => candidate.id === run.id)) latest[latest.length - 1] = selected;
  return latest.sort((left, right) => timestamp(left.battle_at)! - timestamp(right.battle_at)!);
}

export function formatReportNumber(value: unknown): string {
  const number = measurement(value);
  return number === null ? '—' : new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 2 }).format(number);
}

export function formatReportCount(value: unknown): string {
  const number = measurement(value);
  return number === null ? '—' : new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(number);
}

export function formatReportDuration(seconds: unknown): string {
  const duration = measurement(seconds);
  if (duration === null) return '—';
  const hours = Math.floor(duration / 3600);
  const minutes = Math.floor(duration % 3600 / 60);
  if (hours > 0) return `${hours}h ${String(minutes).padStart(2, '0')}m`;
  return `${minutes}m ${String(Math.floor(duration % 60)).padStart(2, '0')}s`;
}

export function formatReportDate(seconds: unknown): string {
  const time = timestamp(seconds);
  return time === null ? 'Unknown time' : new Date(time * 1000).toLocaleString(undefined, {
    month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit',
  });
}
