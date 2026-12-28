'use client';

import type { GameExportProjection } from '@/lib/gameExport';
import { formatReportCount, formatReportDuration, formatReportNumber } from '@/lib/runReports';
import { RunReports } from './RunReports';

export function GameExportOverview({ data }: { data: GameExportProjection }): React.JSX.Element {
  const run = data.current_run;
  const observedWave = run?.observed_wave ?? run?.wave;
  return <div className="space-y-5">
    <section aria-label="Current battle snapshot" className="rounded-xl border bg-muted/10 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Current battle</h3><span className="text-xs text-muted-foreground">{run?.active == null ? 'Activity unknown' : run.active ? 'Active at export' : 'No active battle'}{run?.tier == null ? '' : ` · Tier ${formatReportCount(run.tier)}`}</span></div>
      <p className="mt-1 text-xs text-muted-foreground">Latest exported observation · {formatReportDuration(run?.elapsed_seconds)} real time</p>
      <dl className="mt-4 grid grid-cols-3 gap-3">{[
        ['Observed wave', formatReportCount(observedWave)], ['Coins earned', formatReportNumber(run?.coins)], ['Cells earned', formatReportCount(run?.cells)],
      ].map(([label, value]) => <div key={label} className="min-w-0"><dt className="text-xs text-muted-foreground">{label}</dt><dd className="mt-1 break-words font-mono text-xl">{value}</dd></div>)}</dl>
    </section>
    <RunReports accountId={data.account_id} runs={data.runs ?? []} compact />
  </div>;
}
