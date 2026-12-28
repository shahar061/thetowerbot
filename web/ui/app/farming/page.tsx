'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useAccountSelection } from '@/lib/AccountSelection';
import { fetchFarming, incomeSeries, type FarmingIncome, type FarmingReport, type FarmingResource } from '@/lib/farming';

const RESOURCES: { key: FarmingResource; name: string }[] = [
  { key: 'coins', name: 'Coins' }, { key: 'cells', name: 'Cells' }, { key: 'gems', name: 'Gems' },
  { key: 'shards', name: 'Reroll shards' }, { key: 'stones', name: 'Stones' },
];
const count = (value: number | null): string => value === null ? 'Unknown'
  : new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(value);

const compactAmount = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
const fullAmount = new Intl.NumberFormat('en-US', { maximumFractionDigits: 20 });
function Amount({ value }: { value: number | null }): React.JSX.Element {
  return <span title={value === null ? undefined : fullAmount.format(value)}>
    {value === null ? 'Unknown' : compactAmount.format(value)}
  </span>;
}

function IncomeValue({ value }: { value: FarmingIncome }): React.JSX.Element {
  return <span title={`${value.known_runs} of ${value.total_runs} recorded reports include this earning counter.`}>
    <span className="font-mono tabular-nums"><Amount value={value.total} /></span>
    <span className="mt-1 block text-xs text-muted-foreground">{value.known_runs}/{value.total_runs} known</span>
  </span>;
}

function FarmingAccount({ scope, accountId }: { scope: string; accountId: string }): React.JSX.Element {
  const [days, setDays] = useState(14);
  const [timezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC');
  const [resource, setResource] = useState<'coins' | 'cells'>('coins');
  const [data, setData] = useState<FarmingReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const refresh = useRef<() => void>(() => {});

  useEffect(() => {
    let controller: AbortController | null = null;
    let active = true;
    let pending = false;
    setData(null);
    setError(null);
    const load = (): void => {
      if (!active || pending) return;
      pending = true;
      controller = new AbortController();
      setRefreshing(true);
      void fetchFarming({ scope, accountId }, days, timezone, controller.signal).then(result => {
        if (active && result.account_id === accountId) {
          setData(result);
          setError(null);
        }
      }).catch(reason => {
        if (active) setError(reason instanceof Error ? reason.message : 'Farming data unavailable.');
      }).finally(() => {
        pending = false;
        if (active) setRefreshing(false);
      });
    };
    refresh.current = load;
    load();
    const timer = window.setInterval(load, 30_000);
    return () => { active = false; controller?.abort(); window.clearInterval(timer); };
  }, [scope, accountId, days, timezone]);

  const insightNavigationDone = useRef(false);
  useEffect(() => {
    if (data?.available && !insightNavigationDone.current && window.location.hash === '#insights') {
      document.getElementById('insights')?.scrollIntoView({ block: 'start' });
      insightNavigationDone.current = true;
    }
  }, [data]);

  return <div className="min-w-0 space-y-6">
    <div className="flex flex-wrap items-center gap-3">
      <label className="flex items-center gap-2 text-sm">Reporting window
        <select aria-label="Reporting window" value={days} onChange={event => setDays(Number(event.target.value))}
          className="rounded-md border bg-background p-2">
          {[7, 14, 30, 90].map(value => <option key={value} value={value}>Last {value} days</option>)}
        </select>
      </label>
      <span className="text-sm text-muted-foreground">Calendar days in {timezone}</span>
      <button type="button" aria-label="Refresh farming data" disabled={refreshing} onClick={() => refresh.current()}
        className="rounded-md border px-3 py-2 text-sm disabled:opacity-50">{refreshing ? 'Refreshing…' : 'Refresh'}</button>
    </div>
    {error && <p role="alert" className="rounded-lg border p-4 text-sm text-danger">{data ? 'Refresh failed. Showing the last successful report. ' : ''}{error}</p>}
    {!data ? !error && <p role="status" className="text-sm text-muted-foreground">Loading recorded farming income…</p>
      : !data.available ? <p role="status" className="rounded-lg border border-dashed p-6 text-muted-foreground">{data.reason ?? 'Official export unavailable.'}</p>
      : <>
        <section aria-labelledby="daily-income-title" className="space-y-3">
          <div><h2 id="daily-income-title" className="font-heading text-lg font-semibold">Recorded daily income</h2>
            <p className="mt-1 text-sm text-muted-foreground">Known earnings from completed reports in this window. Missing counters remain unknown; incomplete coverage is shown for each resource.</p></div>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">{RESOURCES.map(({ key, name }) => <div key={key} className="rounded-lg border bg-card p-4">
            <h3 className="mb-2 text-xs font-medium text-muted-foreground">{name}</h3>
            <div className="text-xl"><IncomeValue value={data.totals[key]} /></div>
          </div>)}</div>
          <p className="text-sm text-muted-foreground">Stone income is unavailable: the export has no verified earned-stones counter. Wallet changes are not earnings.</p>
        </section>

        <section aria-labelledby="income-trend-title" className="min-w-0 rounded-lg border bg-card p-4 sm:p-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 id="income-trend-title" className="font-heading text-base font-semibold">Income by day</h2>
            <div className="flex gap-1" role="group" aria-label="Chart resource">{(['coins', 'cells'] as const).map(key => <button key={key}
              type="button" aria-label={`${key === 'coins' ? 'Coins' : 'Cells'} chart`} aria-pressed={resource === key}
              onClick={() => setResource(key)} className={`rounded-md border px-3 py-2 text-sm ${resource === key ? 'border-primary bg-primary/10 text-primary' : 'text-muted-foreground'}`}>
              {key === 'coins' ? 'Coins' : 'Cells'}</button>)}</div>
          </div>
          <figure aria-label={`${resource} recorded income by day`}>
            <div className="h-64 min-w-0"><ResponsiveContainer width="100%" height="100%">
              <LineChart data={incomeSeries(data, resource)} accessibilityLayer margin={{ top: 10, right: 10, bottom: 5, left: 0 }}>
                <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" tickFormatter={date => String(date).slice(5)} tick={{ fontSize: 11 }} minTickGap={24} />
                <YAxis width={60} tick={{ fontSize: 11 }} tickFormatter={value => compactAmount.format(Number(value))} />
                <Tooltip formatter={value => [count(typeof value === 'number' ? value : null), `Recorded ${resource}`]}
                  contentStyle={{ background: 'var(--card)', borderColor: 'var(--border)', borderRadius: 8 }} />
                <Line dataKey="income" name={resource} stroke="var(--chart-4)" strokeWidth={2} dot={{ r: 3 }} connectNulls={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer></div>
            <figcaption className="mt-2 text-xs text-muted-foreground">Each point sums known recorded earnings. Days with no known income remain gaps; the table shows coverage.</figcaption>
          </figure>
        </section>

        <section className="space-y-3"><h2 className="font-heading text-base font-semibold">Daily breakdown</h2>
          <div className="overflow-x-auto rounded-lg border"><table aria-label="Daily recorded income" className="w-full min-w-[680px] text-left text-sm">
            <thead className="border-b bg-muted/40"><tr><th className="p-3" scope="col">Day</th><th className="p-3" scope="col">Reports</th>
              {RESOURCES.map(({ key, name }) => <th key={key} className="p-3" scope="col">{name}</th>)}</tr></thead>
            <tbody>{data.daily.map(day => <tr key={day.date} className="border-b last:border-0">
              <th scope="row" className="p-3 font-normal">{day.date}</th><td className="p-3 font-mono">{day.runs}</td>
              {day.runs === 0 ? <td colSpan={5} className="p-3 text-muted-foreground">No reports</td>
                : RESOURCES.map(({ key }) => <td key={key} className="p-3"><IncomeValue value={day.income[key]} /></td>)}
            </tr>)}</tbody>
          </table></div>
        </section>

        <section className="space-y-3"><div><h2 className="font-heading text-base font-semibold">Tier performance</h2>
          <p className="mt-1 text-sm text-muted-foreground">All recorded completed reports, including tournaments. Rates use real duration where known. A few runs cannot establish an optimal farming tier.</p></div>
          {!data.tiers.length ? <p className="text-sm text-muted-foreground">No completed tier reports recorded.</p>
            : <div className="overflow-x-auto rounded-lg border"><table aria-label="Recorded tier performance" className="w-full min-w-[1050px] text-left text-sm">
              <thead className="border-b bg-muted/40"><tr>{['Tier', 'Runs', 'Recorded best', 'In-game high score', 'Mean coins / h', 'Median coins / h', 'Mean cells / h', 'Median cells / h', 'Peak coins / min'].map(label =>
                <th key={label} className="p-3" scope="col">{label}</th>)}</tr></thead>
              <tbody>{data.tiers.map(tier => <tr key={tier.tier} className="border-b last:border-0">
                <th className="p-3" scope="row">{tier.tier}</th><td className="p-3">{tier.runs}</td>
                <td className="p-3 font-mono">{count(tier.best_recorded_wave)}</td><td className="p-3 font-mono">{count(tier.best_exported_wave)}</td>
                {(['mean_coins_per_hour', 'median_coins_per_hour', 'mean_cells_per_hour', 'median_cells_per_hour'] as const).map(key => <td key={key} className="p-3 font-mono">
                  <Amount value={tier[key]} /><span className="mt-1 block font-sans text-xs text-muted-foreground">{key.includes('coins') ? tier.coins_rate_runs : tier.cells_rate_runs}/{tier.runs} known</span>
                </td>)}<td className="p-3 font-mono"><Amount value={tier.peak_coins_per_minute} /></td>
              </tr>)}</tbody>
            </table></div>}
        </section>

        <section id="insights" aria-labelledby="farming-insights-title" className="scroll-mt-20 space-y-3">
          <h2 id="farming-insights-title" className="font-heading text-base font-semibold">Run insights</h2>
          <div className="grid gap-3 lg:grid-cols-2">{data.insights.map((card, index) => <article key={`${card.kind}:${index}`} className="rounded-lg border bg-card p-4">
            <h3 className="text-sm font-semibold">{card.title}</h3><p className="mt-2 text-sm leading-relaxed text-muted-foreground">{card.detail}</p>
            {card.href && <Link href={card.href} className="mt-3 inline-block text-sm text-primary hover:underline">Review strategy priorities</Link>}
            {card.source_url && <p className="mt-2 text-xs"><a href={card.source_url} target="_blank" rel="noreferrer" className="text-primary hover:underline">Pinned enemy mapping source</a></p>}
            {card.comparison && <div className="mt-3 overflow-x-auto"><table className="w-full min-w-[440px] text-left text-xs" aria-label={`${card.title} cohorts`}>
              <thead><tr>{['By wave 600', 'Runs', 'Median wave', 'Median coins / h'].map(label => <th key={label} className="p-2" scope="col">{label}</th>)}</tr></thead>
              <tbody>{(['with', 'without'] as const).map(group => {
                const cohort = card.comparison![group];
                return <tr key={group}><th scope="row" className="p-2 font-normal">{group === 'with' ? 'Picked early' : 'Not picked early'}</th>
                  <td className="p-2">{cohort.runs}</td><td className="p-2">{count(cohort.median_wave)}</td>
                  <td className="p-2"><Amount value={cohort.median_coins_per_hour} /><span className="block text-muted-foreground">{cohort.rate_known_runs}/{cohort.runs} rates known</span></td></tr>;
              })}</tbody>
            </table></div>}
          </article>)}</div>
        </section>

        <section aria-label="Data coverage" className="rounded-lg border bg-muted/20 p-4 text-sm text-muted-foreground">
          <p>{data.coverage.valid_reports} valid completed reports retained; {data.coverage.excluded_reports} excluded for invalid dates, active runs or identity mismatch.</p>
          <p className="mt-1">{data.coverage.eligible_perk_reports} eligible matched perk reports. Recorded history may omit earlier runs and unobserved picks.</p>
          <p className="mt-1">Source export {data.source_age_seconds === null ? 'age unknown' : data.source_age_seconds >= 3600
            ? `${Math.floor(data.source_age_seconds / 3600)}h old` : `${Math.floor(data.source_age_seconds / 60)}m old`}.
            {data.source_exported_at !== null && ` Exported ${new Date(data.source_exported_at * 1000).toLocaleString()}.`}</p>
          {data.balances && <details className="mt-3"><summary className="cursor-pointer">Wallet balances — current holdings, not gross income</summary>
            <dl className="mt-2 flex flex-wrap gap-5">{Object.entries(data.balances).map(([name, amount]) => <div key={name}>
              <dt className="capitalize">{name}</dt><dd className="font-mono"><Amount value={amount} /></dd>
            </div>)}</dl>
          </details>}
        </section>
      </>}
  </div>;
}

export default function FarmingPage(): React.JSX.Element {
  const { selected } = useAccountSelection();
  return <main className="min-w-0 space-y-6">
    <header><h1 className="text-3xl font-semibold tracking-tight">Farming</h1>
      <p className="mt-2 text-sm text-muted-foreground">Recorded earnings, tier results and cautious run observations{selected ? ` for ${selected.instance ?? selected.key}` : ''}.</p></header>
    {selected?.account_id ? <FarmingAccount key={`${selected.key}:${selected.account_id}`} scope={selected.key} accountId={selected.account_id} />
      : <p role="status" className="rounded-lg border border-dashed p-8 text-center text-muted-foreground">Select an emulator to view its farming history.</p>}
  </main>;
}
