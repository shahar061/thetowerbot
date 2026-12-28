'use client';
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowDown, ArrowUp, Ban, Plus, X } from 'lucide-react';
import type { ExportContext, GameExportProjection } from '@/lib/gameExport';
import type { AccountPlanning } from '@/lib/planning';
import { usePlanning } from '@/lib/usePlanning';
import { useGameExport } from '@/lib/useGameExport';
import { PlanningHeader } from '@/components/planning/PlanningHeader';
import { createSingleStudioClient } from '@/lib/strategyClient';
import { perkPresentation } from '@/lib/perkPresentation';

type Perk = AccountPlanning['perks'][number];
type SelectedStrategy = NonNullable<AccountPlanning['selected_strategy']>;
type Preference = { priority: number[]; bans: number[] };
const buttonClass = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs disabled:cursor-not-allowed disabled:opacity-40';
const knownExportMapping = (data: GameExportProjection | null): boolean => data?.versions?.export === 1
  && data.versions.game === 1253 && data.versions.data === 31;
const errorMessage = (error: unknown): string => error instanceof Error ? error.message : 'The version could not be saved.';

function PerkCaption({ perk }: { perk: Perk }): React.JSX.Element {
  const pool = perk.pool === 'standard' || perk.pool === 'ultimate_weapon' || perk.pool === 'trade_off' ? perk.pool : null;
  const presentation = perkPresentation({ wave: 0, perk_id: perk.index, name: perk.name, pool });
  return <div className="min-w-0"><span className="font-medium">{perk.name || 'Unmapped perk'}</span>
    <p className="mt-1 text-xs text-muted-foreground">{presentation.typeLabel}{presentation.effects.length ? ` · ${presentation.base ? 'Base: ' : ''}${presentation.effects.join(' · ')}` : ''}</p></div>;
}

function ObservedPreferences({ data, perks }: { data: GameExportProjection | null; perks: Perk[] }): React.JSX.Element {
  const prefs = data?.available ? data.perk_preferences : null;
  const label = (index: number | null | undefined): string => index == null ? prefs ? 'None recorded' : 'Unknown'
    : knownExportMapping(data) ? perks.find(perk => perk.index === index)?.name || 'Unmapped perk' : 'Unmapped perk';
  return <section aria-label="Current game perk preferences" className="space-y-4 rounded-2xl border bg-card p-5">
    <div><h2 className="font-semibold">Current game preferences</h2><p className="mt-1 text-xs text-muted-foreground">Observed in the official game export{data?.exported_at == null ? ' · Export time unknown' : ` · ${new Date(data.exported_at * 1000).toLocaleString()}`}{data?.stale ? ' · Stale observation' : ''}.</p></div>
    <div className="grid gap-2 text-sm sm:grid-cols-2"><p>Ban slots: {prefs?.ban_slots ?? 'Unknown'}</p>
      <p>Auto-pick: {prefs?.auto_pick == null ? 'Unknown' : prefs.auto_pick ? 'On' : 'Off'} · {prefs?.auto_pick_unlocked == null ? 'Research unknown' : prefs.auto_pick_unlocked ? 'Research unlocked' : 'Research locked'}</p>
      <p>First choice: {label(prefs?.first_perk)}</p><p>First trade-off choice: {label(prefs?.first_tradeoff_perk)}</p></div>
    <div><h3 className="text-xs text-muted-foreground">Observed bans</h3><div className="mt-2 flex flex-wrap gap-2">{prefs?.bans == null ? <p className="text-sm">Unknown</p> : prefs.bans.length ? prefs.bans.map(index => <span key={index} className="rounded-full border px-3 py-1 text-sm">{label(index)}</span>) : <p className="text-sm">None recorded</p>}</div></div>
    <details className="text-sm"><summary className="cursor-pointer">Observed game order{prefs?.order == null ? '' : ` (${prefs.order.length})`}</summary>
      {prefs?.order == null ? <p className="mt-3 text-muted-foreground">Unknown</p> : <ol className="mt-3 grid list-inside list-decimal gap-2 text-muted-foreground sm:grid-cols-2">{prefs.order.map(index => <li key={index}>{label(index)}</li>)}</ol>}
    </details>
  </section>;
}

function PreferenceEditor({ data, strategy, exportData, context, targetId, disabled, onDirty, onBusy, onSaved, chooseLatest }: {
  data: AccountPlanning; strategy: SelectedStrategy; exportData: GameExportProjection | null;
  context: ExportContext; targetId: string | null; disabled: boolean; onDirty: (dirty: boolean) => void;
  onBusy: (busy: boolean) => void; onSaved: (version: number) => void; chooseLatest: (version: number) => void;
}): React.JSX.Element {
  const known = new Set(data.perks.map(perk => perk.index));
  const configured = data.perk_plan.configured;
  const observed = exportData?.available && knownExportMapping(exportData) ? exportData.perk_preferences : null;
  const [draft, setDraft] = useState<Preference>(() => {
    const bans = [...new Set((configured ? data.perk_plan.bans : observed?.bans ?? []).filter(index => known.has(index)))];
    const priority = [...new Set((configured ? data.perk_plan.priority : observed?.order ?? []).filter(index => known.has(index) && !bans.includes(index)))];
    return { priority, bans };
  });
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  const request = useRef(0);
  useEffect(() => { alive.current = true; return () => { alive.current = false; request.current += 1; onBusy(false); }; }, [onBusy]);
  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  const latest = data.strategies.find(item => item.id === strategy.id)?.latest_version;
  const outdated = latest == null || latest !== strategy.version;
  const legacy = strategy.kind === 'legacy';
  const builtin = ['opening', 'turtle', 'labs_gems'].includes(strategy.id);
  const source = strategy.source_template;
  const supportedSource = source === 'opening' || source === 'turtle' || source === 'labs_gems' || source === 'scratch';
  const canSave = !disabled && !saving && !legacy && !builtin && !outdated && supportedSource && (dirty || !configured);
  const available = data.perks.filter(perk => !draft.priority.includes(perk.index) && !draft.bans.includes(perk.index));
  const perk = (index: number): Perk | undefined => data.perks.find(item => item.index === index);
  const change = (next: Preference): void => { setDraft(next); setDirty(true); setError(null); };
  const move = (position: number, delta: number): void => {
    const priority = [...draft.priority];
    [priority[position], priority[position + delta]] = [priority[position + delta], priority[position]];
    change({ ...draft, priority });
  };
  const ban = (index: number): void => change({ priority: draft.priority.filter(value => value !== index), bans: [...draft.bans, index] });
  const unban = (index: number): void => change({ bans: draft.bans.filter(value => value !== index), priority: [...draft.priority, index] });
  const save = async (): Promise<void> => {
    if (!canSave || !supportedSource) return;
    const identity = ++request.current;
    setSaving(true); onBusy(true); setError(null);
    const client = createSingleStudioClient({ scope: context.scope, accountId: context.accountId, targetId, generation: null, epoch: null });
    try {
      const library = await client.saveVersion({ name: strategy.name, source_template: source,
        baseline: { ...strategy.baseline, perks: { priority: [...draft.priority], bans: [...draft.bans] } },
        strategy_id: strategy.id }, data.library_revision);
      if (!alive.current || request.current !== identity) return;
      const versions = [...library.strategies, ...library.templates].filter(item => item.id === strategy.id).map(item => item.version);
      const version = versions.length ? Math.max(...versions) : null;
      if (version == null || version <= strategy.version) throw new Error('The saved strategy version was not returned. Refresh before saving again.');
      setDirty(false); onSaved(version);
    } catch (failure) {
      if (alive.current && request.current === identity) setError(errorMessage(failure));
    } finally {
      if (alive.current && request.current === identity) { setSaving(false); onBusy(false); }
    }
  };
  return <section aria-label="Desired strategy perk preferences" className="space-y-5 rounded-2xl border bg-card p-5">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="font-semibold">Desired ranking and bans</h2>
      <p className="mt-1 text-xs text-muted-foreground">{strategy.name} · v{strategy.version}{strategy.applied ? ' · Assigned strategy' : ' · Preview strategy'}</p></div>
      <span className="rounded-full border px-3 py-1 text-xs">{configured ? 'Saved strategy plan' : 'Not configured'}</span></div>
    <p className="text-sm text-muted-foreground">{configured ? 'Edit the selected strategy’s saved preference plan.' : observed?.order ? 'Seeded from the current game order. This is a starting point, not an optimized recommendation.' : 'No verified current game order is available. Add desired perks below to create a plan.'}</p>
    <p className="rounded-lg border bg-muted/20 p-3 text-xs text-muted-foreground">Desired plan only; current automatic picker and game settings are unchanged.</p>
    {legacy && <p className="text-sm text-warn">Legacy strategies cannot preserve this policy through a native version save. Review a native strategy in Strategy Studio first.</p>}
    {builtin && <p className="text-sm text-warn">Built-in templates cannot be changed here. Create a copy in Strategy Studio, then select that saved strategy to edit its perk plan.</p>}
    {outdated && <div className="flex flex-wrap items-center gap-3 text-sm text-warn"><p>{latest == null ? 'This strategy version is unavailable in the current library. Save from a current library strategy.' : 'Choose the latest saved version before editing its next version to preserve newer strategy blocks.'}</p>
      {latest != null && <button className={buttonClass} disabled={saving} onClick={() => chooseLatest(latest)}>Choose latest v{latest}</button>}</div>}
    {!supportedSource && <p className="text-sm text-warn">Strategy source metadata is unavailable. Refresh before saving.</p>}
    {observed?.ban_slots != null && draft.bans.length > observed.ban_slots && <p className="rounded-lg border border-warn/30 p-3 text-sm text-warn">{draft.bans.length} desired bans exceed the {observed.ban_slots} observed ban slots. This plan can include future research; it does not change game bans.</p>}
    <fieldset disabled={saving || disabled || legacy || builtin || outdated} className="space-y-5">
      <div><h3 className="mb-3 text-sm font-medium">Priority · highest first</h3><ol aria-label="Desired perk priority" className="space-y-2">{draft.priority.map((index, position) => {
        const item = perk(index); if (!item) return null;
        return <li key={index} className="flex flex-wrap items-center gap-3 rounded-xl border p-3"><span className="w-6 text-center font-mono text-sm text-muted-foreground">{position + 1}</span>
          <div className="min-w-40 flex-1"><PerkCaption perk={item} /></div>
          <div className="flex gap-1"><button className={buttonClass} aria-label={`Move ${item.name} up`} disabled={position === 0} onClick={() => move(position, -1)}><ArrowUp size={14} aria-hidden /></button>
            <button className={buttonClass} aria-label={`Move ${item.name} down`} disabled={position === draft.priority.length - 1} onClick={() => move(position, 1)}><ArrowDown size={14} aria-hidden /></button>
            <button className={buttonClass} aria-label={`Ban ${item.name}`} onClick={() => ban(index)}><Ban size={14} aria-hidden />Ban</button></div>
        </li>;
      })}</ol>{!draft.priority.length && <p className="text-sm text-muted-foreground">No desired priority entries yet.</p>}</div>
      <div><h3 className="text-sm font-medium">Desired bans</h3><div className="mt-3 flex flex-wrap gap-2">{draft.bans.map(index => <button key={index} className={buttonClass} aria-label={`Remove ban for ${perk(index)?.name ?? 'Unmapped perk'}`} onClick={() => unban(index)}>{perk(index)?.name ?? 'Unmapped perk'}<X size={14} aria-hidden /></button>)}
        {!draft.bans.length && <p className="text-sm text-muted-foreground">No desired bans.</p>}</div></div>
      {!!available.length && <details><summary className="cursor-pointer text-sm font-medium">Add another perk ({available.length})</summary><ul className="mt-3 space-y-2">{available.map(item => <li className="flex flex-wrap items-center gap-3 rounded-xl border p-3" key={item.index}><div className="flex-1"><PerkCaption perk={item} /></div>
        <button className={buttonClass} aria-label={`Add ${item.name} to priority`} onClick={() => change({ ...draft, priority: [...draft.priority, item.index] })}><Plus size={14} aria-hidden />Add</button><button className={buttonClass} aria-label={`Ban ${item.name}`} onClick={() => ban(item.index)}><Ban size={14} aria-hidden />Ban</button></li>)}</ul></details>}
    </fieldset>
    {error && <p role="alert" className="text-sm text-danger">Could not save the new version: {error} Refresh the planner to review any library changes.</p>}
    <div className="flex flex-wrap items-center gap-3 border-t pt-4"><button className="min-h-11 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-40" disabled={!canSave} onClick={() => void save()}>{saving ? 'Saving new version…' : 'Save new strategy version'}</button>
      <Link href="/strategy/" className="text-sm text-muted-foreground underline">Review and apply in Strategy Studio</Link></div>
  </section>;
}

export function PerksWorkspace({ context, targetId }: { context: ExportContext; targetId: string | null }): React.JSX.Element {
  const { data: raw, error, loading, selection, setSelection, refresh } = usePlanning(context);
  const { data: exported, error: exportError } = useGameExport(context);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const data = raw?.account_id === context.accountId ? raw : null;
  const exportData = exported?.account_id === context.accountId && exported.source === 'game_export' ? exported : null;
  const strategy = data?.selected_strategy;
  const waitingForSeed = !!strategy && !data?.perk_plan.configured && !exportData && !exportError;
  return <main className="space-y-5"><fieldset disabled={busy} className="min-w-0">
    <PlanningHeader title="Perks" description="Rank and ban perks for the selected strategy, then save a new version for review."
      data={data} selection={selection} disabled={busy} onSelection={value => { if (!busy) { setNotice(null); setDirty(false); setSelection(value); } }} refresh={refresh} />
  </fieldset>
    {dirty && <p className="text-xs text-warn">Changing strategy discards these unsaved perk edits.</p>}
    {notice && <p role="status" className="rounded-xl border border-primary/30 bg-primary/5 p-4 text-sm">{notice}</p>}
    {error && <p role="alert" className="text-sm text-danger">Planner unavailable: {error}. Saving is disabled until it refreshes.</p>}
    {exportError && <p role="alert" className="text-sm text-warn">Official game export unavailable: {exportError}. Current game preferences may be unknown or stale.</p>}
    {data && strategy ? waitingForSeed ? <p role="status">Loading current game preferences…</p> : <PreferenceEditor key={`${strategy.id}:${strategy.version}`}
      data={data} strategy={strategy} exportData={exportData} context={context} targetId={targetId} disabled={!!error || loading}
      onDirty={setDirty} onBusy={setBusy} chooseLatest={version => { if (!busy) setSelection({ id: strategy.id, version }); }}
      onSaved={version => { setNotice(`Saved v${version}. Review and apply in Strategy Studio.`); setSelection({ id: strategy.id, version }); refresh(); }} />
      : <p role="status" className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">{loading ? 'Loading strategy preferences…' : data ? 'Select a saved strategy to plan perk preferences.' : 'No planning data for the selected account.'}</p>}
    <ObservedPreferences data={exportData} perks={data?.perks ?? []} />
  </main>;
}
