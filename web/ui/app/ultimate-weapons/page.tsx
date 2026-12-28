'use client';
import { Zap } from 'lucide-react';
import { useAccountSelection } from '@/lib/AccountSelection';
import { useGameExport } from '@/lib/useGameExport';
import type { ExportUltimateWeapon } from '@/lib/gameExport';

const label = (weapon: ExportUltimateWeapon): string => weapon.name ?? `Weapon slot ${weapon.index + 1}`;
const state = (value: boolean | null): string => value == null ? 'Unknown' : value ? 'On' : 'Off';

function OwnedWeapon({ weapon }: { weapon: ExportUltimateWeapon }): React.JSX.Element {
  return <article className="overflow-hidden rounded-2xl border border-primary/20 bg-card">
    <header className="flex flex-wrap items-start justify-between gap-3 border-b bg-primary/5 p-5">
      <div className="flex items-center gap-3"><span className="rounded-xl bg-primary/10 p-3 text-primary"><Zap size={23} aria-hidden /></span>
        <div><p className="text-xs uppercase tracking-widest text-muted-foreground">Owned weapon</p>
          <h2 className="mt-1 text-lg font-semibold">{label(weapon)}</h2></div></div>
      <p className="rounded-full border bg-background px-3 py-1 text-xs">Toggle preference: {state(weapon.enabled)}</p>
    </header>
    <div className="space-y-5 p-5"><dl className="grid gap-3 sm:grid-cols-3">
      {weapon.stats.map(stat => <div key={stat.index} className="rounded-xl border bg-muted/20 p-4">
        <dt className="text-sm text-muted-foreground">{stat.name ?? `Stat ${stat.index + 1}`}</dt>
        <dd className="mt-2 font-mono text-2xl">{stat.base_value ?? 'Unknown'}</dd>
        <dd className="mt-1 text-xs text-muted-foreground">{stat.level == null ? 'Purchased level unknown' : `Level ${stat.level}`}</dd>
      </div>)}
    </dl>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4 text-sm">
        <span className="font-medium">UW+{weapon.plus.name ? ` · ${weapon.plus.name}` : ''}</span>
        <span className="text-muted-foreground">{weapon.plus.unlocked === true
          ? `Unlocked · Purchased level ${weapon.plus.level ?? 'unknown'} · Toggle ${state(weapon.plus.enabled)}`
          : weapon.plus.unlocked === false ? 'Locked' : 'Unlock status unknown'}</span>
      </div>
    </div>
  </article>;
}

export default function UltimateWeaponsPage(): React.JSX.Element {
  const { selected, loading } = useAccountSelection();
  const { data, error } = useGameExport({ scope: selected?.key ?? null, accountId: selected?.account_id ?? null });
  if (loading) return <p role="status">Loading account…</p>;
  if (!selected?.account_id) return <p role="status">Select a verified account to view Ultimate Weapons.</p>;
  const observation = data?.account_id === selected.account_id && data.source === 'game_export' ? data : null;
  const weapons = observation?.available ? observation.ultimate_weapons : null;
  const owned = weapons?.items.filter(weapon => weapon.owned === true) ?? [];
  const locked = weapons?.items.filter(weapon => weapon.owned === false) ?? [];
  const unknown = weapons?.items.filter(weapon => weapon.owned == null) ?? [];
  return <main className="space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-3"><div>
      <p className="text-xs uppercase tracking-widest text-muted-foreground">Account progression</p>
      <h1 className="mt-1 text-2xl font-semibold">Ultimate Weapons</h1>
      <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Your permanent collection and purchased upgrades from the official game export.</p>
    </div>{weapons && <span className="rounded-full border bg-card px-4 py-2 text-sm font-medium">{weapons.owned_count == null ? 'Ownership unknown' : `${weapons.owned_count} owned`}</span>}</header>
    {error && <p role="alert" className="rounded-xl border border-danger/30 p-3 text-sm text-danger">Official export refresh failed: {error}. Showing saved observations when available.</p>}
    {observation?.available ? <section aria-label="Ultimate Weapons export source" className="rounded-xl border bg-card p-4 text-xs text-muted-foreground">
      <p>Official game export · Account {selected.account_id} · Exported {observation.exported_at == null ? 'Unknown' : new Date(observation.exported_at * 1000).toLocaleString()}</p>
      <p className="mt-1">{observation.stale ? 'Stale observation' : 'Saved observation'} · {observation.age_seconds == null ? 'Age unknown' : `${Math.round(observation.age_seconds)}s old`}{error || observation.source_online === false ? ' · Source offline' : ''}</p>
      {!!observation.warnings?.length && <details className="mt-2"><summary className="cursor-pointer">Export warnings ({observation.warnings.length})</summary><ul className="mt-2 space-y-1">{observation.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul></details>}
    </section> : <p role="status" className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">{data && data.account_id !== selected.account_id ? 'Export account changed; waiting for the selected account.' : observation ? 'No official export available. Ownership and upgrades are unknown.' : error ? 'No official export available. Ownership and upgrades are unknown.' : 'Loading official game export…'}</p>}
    {weapons ? <>
      <div className="rounded-xl border border-primary/20 bg-primary/5 p-4 text-sm"><p className="font-medium">Base stats · purchased levels</p>
        <p className="mt-1 text-muted-foreground">Before labs, modules and perks. These values describe the base upgrade ladder; effective battle stats can differ.</p>
        {!weapons.mapping_verified && <p className="mt-2 text-warn">This export version has no verified weapon mapping. Names and base values are unknown.</p>}
      </div>
      <section aria-label="Owned Ultimate Weapons" className="space-y-4">
        {owned.map(weapon => <OwnedWeapon key={weapon.index} weapon={weapon} />)}
        {!owned.length && <p className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">{weapons.owned_count === 0 ? 'No owned Ultimate Weapons recorded in this export.' : 'Owned weapon observations are unavailable.'}</p>}
      </section>
      {!!locked.length && <details className="rounded-xl border bg-card p-4"><summary className="cursor-pointer text-sm font-medium">Locked weapons ({locked.length})</summary>
        <ul className="mt-3 grid gap-2 sm:grid-cols-2">{locked.map(weapon => <li key={weapon.index} className="rounded-lg border bg-muted/20 p-3 text-sm">{label(weapon)}<span className="float-right text-xs text-muted-foreground">Locked</span></li>)}</ul>
      </details>}
      {!!unknown.length && <details className="rounded-xl border bg-card p-4"><summary className="cursor-pointer text-sm font-medium">Unverified ownership ({unknown.length})</summary>
        <ul className="mt-3 space-y-2 text-sm text-muted-foreground">{unknown.map(weapon => <li key={weapon.index}>{label(weapon)} · Ownership unknown</li>)}</ul>
      </details>}
      <p className="text-xs text-muted-foreground">Toggle preferences do not establish ownership or whether a weapon is currently firing. Temporary weapons from run perks are separate from this permanent collection.</p>
    </> : observation?.available && <p role="status" className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">Ultimate Weapon observations are unavailable in this export.</p>}
  </main>;
}
