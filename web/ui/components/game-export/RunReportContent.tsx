'use client';

import { useId, useRef, useState } from 'react';
import { Clock3, Coins, Hexagon, Waves } from 'lucide-react';
import type { ExportBattle } from '@/lib/gameExport';
import { formatReportCount as countLabel, formatReportDuration as durationLabel, formatReportNumber as numberLabel, hourly, reportFields, reportNumber } from '@/lib/runReports';
import { RunPerks } from './RunPerks';
import { RunReportComparison } from './RunReportComparison';

type Fact = [string, string];
type Source = readonly [label: string, field: string];
const TABS = ['Summary', 'Economy', 'Combat', 'Perks & upgrades'];
const formatReportNumber = (value: number | null): string => value === null ? 'Unknown' : numberLabel(value);
const formatReportCount = (value: number | null): string => value === null ? 'Unknown' : countLabel(value);
const formatReportDuration = (value: number | null): string => value === null ? 'Unknown' : durationLabel(value);
const COIN_SOURCES: Source[] = [
  ['Coin bonuses', 'CoinsFromCoinBonuses'], ['Coin upgrade', 'CoinsFromCoinUpgrade'], ['Golden Tower', 'CoinsFromGoldenTower'],
  ['Coins / wave', 'CoinsEarnedCPW'], ['Wave skip', 'CoinsEarnedWaveSkip'], ['Critical Coin', 'CoinsFromCritCoin'],
  ['Black Hole', 'CoinsFromBlackHole'], ['Golden Bot', 'GoldenBotCoinsEarned'], ['Death Wave', 'CoinsFromDeathWave'], ['Spotlight', 'CoinsFromSpotlight'],
];
const DAMAGE_SOURCES: Source[] = [
  ['Orbs', 'OrbDamage'], ['Thorns', 'ThornDamage'], ['Projectiles', 'ProjectilesDamage'], ['Black Hole', 'BlackHoleDamage'],
  ['Death Wave', 'DeathWaveDamage'], ['Chain Lightning', 'ChainLightningDamage'], ['Smart Missiles', 'SmartMissileDamage'],
  ['Death Ray', 'DeathRayDamage'], ['Land mines', 'LandMineDamage'],
];
const KILL_SOURCES: Source[] = [
  ['Orbs', 'DestroyedByOrbs'], ['Projectiles', 'DestroyedByProjectiles'], ['Thorns', 'DestroyedByThorns'],
  ['Black Hole', 'DestroyedByBlackHole'], ['Death Wave', 'DestroyedByDeathWave'],
];

function Facts({ rows }: { rows: Fact[] }): React.JSX.Element {
  return <dl className="rr-facts">{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

function SourceBars({ run, sources, color = 'var(--chart-4)', percentageTotal }: {
  run: ExportBattle; sources: Source[]; color?: string; percentageTotal?: number | null;
}): React.JSX.Element {
  const rows = sources.map(([label, key]) => ({ label, value: reportNumber(run, key) }))
    .filter((row): row is { label: string; value: number } => row.value !== null && row.value > 0)
    .sort((a, b) => b.value - a.value);
  const max = Math.max(1, ...rows.map(row => row.value));
  return rows.length ? <div className="rr-source-bars">{rows.map(row => {
    const percentage = percentageTotal != null && percentageTotal > 0 ? row.value / percentageTotal * 100 : null;
    const percentageLabel = percentage !== null && Number.isFinite(percentage)
      ? `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(percentage)}%` : null;
    const valueText = percentageTotal === undefined ? formatReportNumber(row.value)
      : `${formatReportNumber(row.value)} coins, ${percentageLabel === null ? 'percentage unavailable' : `${percentageLabel} of total run coins`}`;
    return <div className="rr-source-row" key={row.label}>
    <div><span>{row.label}</span><span><span className="font-mono" title={String(row.value)}>{formatReportNumber(row.value)}</span>
      {percentageTotal !== undefined && <span className="ml-2 text-xs text-muted-foreground"
        aria-label={percentageLabel === null ? 'Percentage unavailable' : `${percentageLabel} of total run coins`}
        title={percentageLabel === null ? 'Total run coins must be known and greater than zero to calculate a percentage.' : 'Percentage of total run coins; contribution counters can overlap.'}>
        {percentageLabel ?? 'Percentage unavailable'}
      </span>}
    </span></div>
    <div role="meter" aria-label={row.label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={row.value}
      aria-valuetext={valueText} className="rr-source-track">
      <div style={{ width: `${Math.max(0.4, row.value / max * 100)}%`, background: color }} />
    </div>
  </div>; })}</div> : <p className="rr-empty-note">No positive counters recorded for these sources. Zero and missing counters remain visible in the exported fields.</p>;
}

function rawValue(value: unknown): string {
  if (value == null) return 'Unknown';
  if (typeof value === 'number') return Number.isFinite(value) ? value.toLocaleString(undefined, { maximumFractionDigits: 20 }) : String(value);
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return typeof value === 'object' ? JSON.stringify(value) : String(value);
}

function humanLabel(key: string): string {
  return key.replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z])([A-Z][a-z])/g, '$1 $2').replaceAll('_', ' ');
}

export function RunReportContent({ run, runs }: { run: ExportBattle; runs: ExportBattle[] }): React.JSX.Element {
  const [tab, setTab] = useState(0);
  const id = useId();
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const fields = reportFields(run);
  const number = (key: string): number | null => reportNumber(run, key);
  const count = (key: string): string => formatReportCount(number(key));
  const amount = (key: string): string => formatReportNumber(number(key));
  const coins = number('coins');
  const cells = number('cells');
  const elapsed = number('elapsed_seconds');
  const upgradeCounts = ['FreeAttackUpgrades', 'FreeDefenseUpgrades', 'FreeUtilityUpgrades'].map(number);
  const freeUpgrades = upgradeCounts.every(value => value !== null) ? upgradeCounts.reduce<number>((total, value) => total + value!, 0) : null;
  const defeat = run.killed_by ?? fields.KilledBy;
  const defeatLabel = defeat == null ? 'Unknown' : typeof defeat === 'number' || /^\d+$/.test(String(defeat)) ? `Unmapped code ${defeat}` : String(defeat);
  const rewards = [
    { label: 'Coins earned', value: formatReportNumber(coins), sub: `${formatReportNumber(hourly(coins, elapsed))} coins / h`, Icon: Coins },
    { label: 'Cells earned', value: formatReportCount(cells), sub: `${formatReportNumber(hourly(cells, elapsed))} cells / h`, Icon: Hexagon },
    { label: 'Real duration', value: formatReportDuration(elapsed), sub: `${formatReportDuration(number('game_elapsed_seconds'))} game time`, Icon: Clock3 },
    { label: 'Final wave', value: count('wave'), sub: `${count('WavesSkipped')} waves skipped`, Icon: Waves },
  ];
  const summary: Fact[] = [
    ['Run type', run.is_tournament == null ? 'Unknown' : run.is_tournament ? 'Tournament' : 'Standard battle'],
    ['Peak coins / minute', amount('HighestCPM')], ['Gems earned', count('GemsThisRound')], ['Reroll shards', count('RerollShardsEarned')],
    ['Enemies defeated', count('TotalEnemies')], ['Elite enemies', count('TotalElites')], ['Free upgrades', formatReportCount(freeUpgrades)],
  ];
  const economy: Fact[] = [
    ['Coins', formatReportNumber(coins)], ['Cells', formatReportCount(cells)], ['Gems', count('GemsThisRound')], ['Gems from ads', count('AdGemsThisRound')],
    ['Reroll shards', count('RerollShardsEarned')], ['Cash', amount('CashEarned')], ['Interest', amount('InterestEarned')],
    ['Cash from Golden Tower', amount('CashFromGoldenTower')], ['Guardian common modules', count('GuardianCommonModules')], ['Guardian rare modules', count('GuardianRareModules')],
  ];
  const combat: Fact[] = [
    ['Defeat cause', defeatLabel], ['Damage dealt', amount('DamageDealt')], ['Damage taken', amount('DamageTaken')], ['Defence % blocked', amount('DefensePercentBlocked')],
    ['Lifesteal', amount('Lifesteal')], ['Recovery packages', count('RecoveryPackages')], ['Enemies defeated', count('TotalEnemies')],
    ['Basic enemies', count('TotalBasic')], ['Fast enemies', count('TotalFast')], ['Ranged enemies', count('TotalRanged')], ['Tank enemies', count('TotalTank')],
    ['Bosses', count('TotalBoss')], ['Elite enemies', count('TotalElites')], ['Vampires', count('TotalVampires')], ['Rays', count('TotalRays')], ['Scatters', count('TotalScatters')],
  ];
  return <div className="rr-report-content">
    <section className="rr-results" aria-label="Run result">{rewards.map(({ label, value, sub, Icon }) => <div key={label}>
      <div className="rr-result-label"><Icon size={15} aria-hidden="true" />{label}</div>
      <div className="rr-result-value">{value}</div><div className="rr-result-sub">{sub}</div>
    </div>)}</section>
    <div role="tablist" aria-label="Run details" className="rr-report-tabs">{TABS.map((label, index) => <button
      key={label} type="button" role="tab" id={`${id}-tab-${index}`} aria-selected={tab === index} aria-controls={`${id}-panel-${index}`}
      tabIndex={tab === index ? 0 : -1} ref={element => { tabRefs.current[index] = element; }} onClick={() => setTab(index)}
      onKeyDown={event => {
        const next = event.key === 'ArrowRight' ? (index + 1) % TABS.length : event.key === 'ArrowLeft' ? (index + TABS.length - 1) % TABS.length
          : event.key === 'Home' ? 0 : event.key === 'End' ? TABS.length - 1 : null;
        if (next !== null) { event.preventDefault(); setTab(next); tabRefs.current[next]?.focus(); }
      }}>{label}</button>)}</div>
    <div role="tabpanel" id={`${id}-panel-0`} aria-labelledby={`${id}-tab-0`} tabIndex={0} hidden={tab !== 0} className="rr-report-panel">
      {tab === 0 && <>
        <div className="rr-report-columns"><RunReportComparison run={run} runs={runs} /><section className="rr-card"><div className="rr-card-heading"><div><h3>Run details</h3><p>Results and real-world pace</p></div></div><Facts rows={summary} /></section></div>
        <p className="rr-soft-note"><strong>Looking for a wave-by-wave replay?</strong> This game report contains final totals. No matching recorded progression is attached to this battle.</p>
      </>}
    </div>
    <div role="tabpanel" id={`${id}-panel-1`} aria-labelledby={`${id}-tab-1`} tabIndex={0} hidden={tab !== 1} className="rr-report-panel">
      {tab === 1 && <div className="rr-report-columns"><section className="rr-card"><div className="rr-card-heading"><div><h3>Coin contributions</h3><p>Bonuses and mechanics recorded in this run</p></div></div>
        <SourceBars run={run} sources={COIN_SOURCES} percentageTotal={coins} /><p className="rr-hint">Contribution counters can overlap. Percentages of total run coins can overlap and may exceed 100%. Each bar is independent; these values are not additive shares of total coins.</p>
      </section><section className="rr-card"><div className="rr-card-heading"><div><h3>Rewards & economy</h3><p>Exported end-of-run totals</p></div></div><Facts rows={economy} /></section></div>}
    </div>
    <div role="tabpanel" id={`${id}-panel-2`} aria-labelledby={`${id}-tab-2`} tabIndex={0} hidden={tab !== 2} className="rr-report-panel">
      {tab === 2 && <div className="rr-report-columns"><div className="rr-card rr-combat-sources">
        <section aria-label="Damage sources"><div className="rr-card-heading"><div><h3>What dealt the damage</h3><p>Independent damage counters by source</p></div></div><SourceBars run={run} sources={DAMAGE_SOURCES} color="var(--chart-1)" /></section>
        <section aria-label="Kill sources"><div className="rr-card-heading"><div><h3>What defeated enemies</h3><p>Recorded kill counters by source</p></div></div><SourceBars run={run} sources={KILL_SOURCES} color="var(--chart-1)" /></section>
      </div><section className="rr-card"><div className="rr-card-heading"><div><h3>Combat totals</h3><p>Recorded battle statistics</p></div></div><Facts rows={combat} /></section></div>}
    </div>
    <div role="tabpanel" id={`${id}-panel-3`} aria-labelledby={`${id}-tab-3`} tabIndex={0} hidden={tab !== 3} className="rr-report-panel">
      {tab === 3 && <div className="rr-report-columns"><RunPerks mode="historical" perks={run.perks} /><section className="rr-card"><div className="rr-card-heading"><div><h3>Free upgrades & skips</h3><p>Counts recorded in this report</p></div></div><Facts rows={[
        ['Attack', count('FreeAttackUpgrades')], ['Defence', count('FreeDefenseUpgrades')], ['Utility', count('FreeUtilityUpgrades')],
        ['Attack level skips', count('AttackLevelSkips')], ['Health level skips', count('HealthLevelSkips')], ['Largest wave skip', count('LargestWaveSkip')],
      ]} /></section></div>}
    </div>
    <details className="rr-all-fields"><summary>View all {Object.keys(fields).length} exported fields</summary>
      <dl>{Object.entries(fields).sort(([a], [b]) => a.localeCompare(b)).map(([key, value]) => <div key={key}>
        <dt>{humanLabel(key)}<code>{key}</code></dt><dd>{rawValue(value)}</dd>
      </div>)}</dl>
    </details>
    <p className="rr-report-footer">{run.account_id} · End-of-run totals · Dates use your local time zone</p>
  </div>;
}
