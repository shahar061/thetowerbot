'use client';

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { ExportBattle } from '@/lib/gameExport';
import { comparableReports, formatReportDate, formatReportNumber, hourly, reportNumber } from '@/lib/runReports';

export function RunReportComparison({ run, runs }: { run: ExportBattle; runs: ExportBattle[] }): React.JSX.Element {
  const reports = comparableReports(run, runs);
  const points = reports.map((report, index) => ({
    id: report.id, label: String(index + 1),
    description: `Wave ${report.wave ?? 'unknown'} · ${formatReportDate(report.battle_at)}`,
    coinsPerHour: hourly(reportNumber(report, 'coins'), reportNumber(report, 'elapsed_seconds')),
    cellsPerHour: hourly(reportNumber(report, 'cells'), reportNumber(report, 'elapsed_seconds')),
  }));
  const available = points.some(point => point.coinsPerHour !== null || point.cellsPerHour !== null);
  return <section className="rr-card" aria-label="Run performance comparison">
    <div className="rr-card-heading"><div><h3>How this run compares</h3>
      <p>{reports.length} recent Tier {run.tier ?? 'unknown'} reports · real-time hourly yield</p></div>
    </div>
    {available ? <>
      <div className="rr-comparison-scales"><span>Coins / h · left scale</span><span>Cells / h · right scale</span></div>
      <div className="rr-comparison-chart" role="img" aria-label="Coins and cells per real hour for completed runs, oldest to newest. Coins use the left scale; cells use the right scale. Values are listed below.">
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <BarChart data={points} margin={{ top: 16, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid yAxisId="coins" stroke="var(--border)" vertical={false} />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} />
            <YAxis yAxisId="coins" orientation="left" width={48} domain={[0, 'auto']} tickFormatter={value => formatReportNumber(value)} tickLine={false} axisLine={false}
              tick={{ fill: 'var(--chart-4)', fontSize: 11 }} />
            <YAxis yAxisId="cells" orientation="right" width={40} domain={[0, 'auto']} tickFormatter={value => formatReportNumber(value)} tickLine={false} axisLine={false}
              tick={{ fill: 'var(--chart-3)', fontSize: 11 }} />
            <Tooltip labelFormatter={(_label, payload) => payload[0]?.payload?.description ?? ''}
              formatter={(value, name) => [`${formatReportNumber(typeof value === 'number' ? value : null)} / h`, name === 'coinsPerHour' ? 'Coins' : 'Cells']}
              contentStyle={{ background: 'var(--popover)', border: '1px solid var(--border)', borderRadius: 8, color: 'var(--popover-foreground)', fontSize: 12 }}
              cursor={{ fill: 'var(--muted)', fillOpacity: 0.4 }} />
            <Bar dataKey="coinsPerHour" yAxisId="coins" fill="var(--chart-4)" radius={[3, 3, 0, 0]} maxBarSize={32} isAnimationActive={false}>
              {points.map(point => <Cell key={point.id} fillOpacity={point.id === run.id ? 1 : 0.35} />)}
            </Bar>
            <Bar dataKey="cellsPerHour" yAxisId="cells" fill="var(--chart-3)" radius={[3, 3, 0, 0]} maxBarSize={32} isAnimationActive={false}>
              {points.map(point => <Cell key={point.id} fillOpacity={point.id === run.id ? 1 : 0.35} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="rr-chart-caption">Completed runs · oldest to newest</p>
      <p className="rr-chart-emphasis">Solid bars: this run · Faded bars: earlier runs. Each metric has its own scale.</p>
      <details className="rr-comparison-values"><summary>Comparison values</summary>
        <ol>{points.map(point => <li key={point.id}>{point.description}: {formatReportNumber(point.coinsPerHour)} coins / h · {formatReportNumber(point.cellsPerHour)} cells / h{point.id === run.id ? ' · This run' : ''}</li>)}</ol>
      </details>
    </> : <p className="rr-empty-note">Hourly comparison unavailable. A known payout and positive real duration are required.</p>}
    <p className="rr-hint">Up to 10 retained reports at or before this battle. Missing measurements remain unknown.</p>
  </section>;
}
