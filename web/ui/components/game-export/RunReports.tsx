'use client';

import { ArrowUpRight, ChevronRight } from 'lucide-react';
import { useEffect, useId, useMemo, useRef, useState, type MouseEvent } from 'react';
import type { ExportBattle } from '@/lib/gameExport';
import { accountReports, formatReportCount, formatReportDate, formatReportDuration, formatReportNumber, hourly } from '@/lib/runReports';
import { RunReportDialog } from './RunReportDialog';

type SelectReport = (id: string, navigation: ExportBattle[], event: MouseEvent<HTMLAnchorElement>) => void;
type Selection = { id: string | null; fromHistory: boolean; navigationIds: string[] };
const PAGE_SIZE = 8;

function ReportRows({ reports, navigation = reports, onSelect }: { reports: ExportBattle[]; navigation?: ExportBattle[]; onSelect: SelectReport }): React.JSX.Element {
  return <ul className="divide-y">{reports.map(report => <li key={report.id}>
    <a href={`/runs/?report=${encodeURIComponent(report.id)}`} aria-haspopup="dialog"
      aria-label={`Open Tier ${formatReportCount(report.tier)} wave ${formatReportCount(report.wave)} report`}
      onClick={event => { if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; event.preventDefault(); onSelect(report.id, navigation, event); }}
      className="grid min-w-0 grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)_minmax(0,.65fr)_1rem] items-center gap-2 px-3 py-4 text-sm transition-colors hover:bg-accent/40 sm:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)_minmax(0,.65fr)_minmax(0,.85fr)_1rem] sm:gap-4 sm:px-4">
      <span className="min-w-0"><span className="block font-medium">Tier {formatReportCount(report.tier)} · Wave {formatReportCount(report.wave)}</span><span className="mt-1 block text-xs text-muted-foreground">{formatReportDate(report.battle_at)}</span></span>
      <span className="min-w-0"><span className="block font-mono" title={report.coins == null ? undefined : String(report.coins)}>{formatReportNumber(report.coins)}</span><span className="mt-1 block text-xs text-muted-foreground">coins · {formatReportNumber(hourly(report.coins, report.elapsed_seconds))} / h</span></span>
      <span className="min-w-0"><span className="block font-mono">{formatReportCount(report.cells)}</span><span className="mt-1 block text-xs text-muted-foreground">cells</span></span>
      <span className="hidden min-w-0 sm:block"><span className="block font-mono">{formatReportDuration(report.elapsed_seconds)}</span><span className="mt-1 block text-xs text-muted-foreground">real time</span></span>
      <ChevronRight size={16} className="text-muted-foreground" aria-hidden="true" />
    </a>
  </li>)}</ul>;
}

function ReportHistory({ reports, onSelect }: { reports: ExportBattle[]; onSelect: SelectReport }): React.JSX.Element {
  const id = useId();
  const [tier, setTier] = useState('all');
  const [page, setPage] = useState(0);
  const tiers = [...new Set(reports.flatMap(report => typeof report.tier === 'number' && Number.isFinite(report.tier) && report.tier > 0 ? [report.tier] : []))].sort((a, b) => a - b);
  const matching = tier === 'all' ? reports : reports.filter(report => String(report.tier) === tier);
  const lastPage = Math.max(0, Math.ceil(matching.length / PAGE_SIZE) - 1);
  const currentPage = Math.min(page, lastPage);
  const start = currentPage * PAGE_SIZE;
  return <section aria-label="Completed battle reports" className="space-y-4">
    <div className="flex flex-wrap items-center gap-3 text-sm"><label htmlFor={id} className="text-muted-foreground">Tier</label>
      <select id={id} value={tier} onChange={event => { setTier(event.target.value); setPage(0); }} className="min-h-10 rounded-md border bg-card px-3 py-2">
        <option value="all">All tiers</option>{tiers.map(value => <option key={value} value={String(value)}>Tier {value}</option>)}
      </select><span className="text-xs text-muted-foreground">{matching.length} retained {matching.length === 1 ? 'report' : 'reports'}</span></div>
    <div className="overflow-hidden rounded-xl border bg-card">{matching.length ? <ReportRows reports={matching.slice(start, start + PAGE_SIZE)} navigation={matching} onSelect={onSelect} />
      : <p className="p-5 text-sm text-muted-foreground">No reports match this tier.</p>}</div>
    <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-muted-foreground"><span>{matching.length ? `${start + 1}–${Math.min(start + PAGE_SIZE, matching.length)} of ${matching.length}` : '0 reports'}</span>
      <div className="flex gap-2"><button type="button" aria-label="Previous page" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)} className="min-h-10 rounded-md border px-3 py-2 text-foreground hover:bg-accent disabled:opacity-35">Previous</button>
        <button type="button" aria-label="Next page" disabled={currentPage >= lastPage} onClick={() => setPage(currentPage + 1)} className="min-h-10 rounded-md border px-3 py-2 text-foreground hover:bg-accent disabled:opacity-35">Next</button></div>
    </div>
  </section>;
}

export function RunReports(props: { accountId: string | null; runs: ExportBattle[]; compact?: boolean }): React.JSX.Element {
  return <AccountRunReports key={props.accountId ?? 'unselected'} {...props} />;
}

function AccountRunReports({ accountId, runs, compact = false }: { accountId: string | null; runs: ExportBattle[]; compact?: boolean }): React.JSX.Element {
  const reports = useMemo(() => accountReports(runs, accountId), [runs, accountId]);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [missingLink, setMissingLink] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const openedLink = useRef(false);
  const selected = selection?.id ? reports.find(report => report.id === selection.id) ?? null : null;
  const navigation = selection ? reports.filter(report => selection.navigationIds.includes(report.id)) : reports;
  const open = selection !== null && (selection.id === null || selected !== null);

  useEffect(() => {
    if (selection?.id && !selected) setSelection(null);
  }, [selection?.id, selected]);

  useEffect(() => {
    if (compact || openedLink.current || window.location.pathname.replace(/\/$/, '') !== '/runs') return;
    const id = new URLSearchParams(window.location.search).get('report');
    if (!id) return;
    if (!reports.some(report => report.id === id)) { setMissingLink(true); return; }
    openedLink.current = true;
    setMissingLink(false);
    setSelection({ id, fromHistory: false, navigationIds: reports.map(report => report.id) });
  }, [reports, compact]);

  const choose: SelectReport = (id, context, event) => {
    opener.current = event.currentTarget;
    setSelection({ id, fromHistory: false, navigationIds: context.map(report => report.id) });
  };
  const historyLink = <a href="/runs/" aria-haspopup="dialog" className="flex items-center gap-1 text-sm text-primary underline underline-offset-4" onClick={event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault(); opener.current = event.currentTarget;
    setSelection({ id: null, fromHistory: true, navigationIds: reports.map(report => report.id) });
  }}>View all runs <ArrowUpRight size={14} aria-hidden="true" /></a>;

  if (!accountId) return <p className="text-sm text-muted-foreground">Select a verified account to view its completed reports.</p>;
  if (!reports.length) return <p className="text-sm text-muted-foreground">No completed reports imported yet.</p>;
  return <>
    {missingLink && <p role="status" className="text-sm text-muted-foreground">The requested report is not available for this account.</p>}
    {compact ? <section aria-label="Recent completed runs" className="overflow-hidden rounded-xl border bg-card">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4"><div><h3 className="font-semibold">Recent runs</h3><p className="mt-1 text-xs text-muted-foreground">Latest {Math.min(3, reports.length)} completed battles</p></div>
        {historyLink}</header>
      <ReportRows reports={reports.slice(0, 3)} navigation={reports} onSelect={choose} />
    </section> : <div className="space-y-4"><div className="flex justify-end">{historyLink}</div><ReportHistory reports={reports} onSelect={choose} /></div>}
    <RunReportDialog open={open} run={selected} reports={reports} navigation={navigation}
      returnToHistory={selection?.fromHistory ?? false} returnLabel={compact ? 'Overview' : 'Run history'} finalFocus={opener}
      onClose={() => setSelection(null)} onSelect={id => setSelection(previous => previous ? { ...previous, id } : null)}
      history={<ReportHistory reports={reports} onSelect={(id, context) => setSelection({ id, fromHistory: true, navigationIds: context.map(report => report.id) })} />} />
  </>;
}
