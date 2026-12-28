"use client";

import { useState } from "react";
import { LockKeyhole } from "lucide-react";
import { splitPreview, type LabShareMode, type LabsRow, type RouteRules } from "@/lib/labs";

const SAFETY = ["Never rush a lab with gems", "Never cancel a running lab", "Pay only the price read on screen",
  "Keep 100 gems for Lab 2 until it is owned"];
const ORDER = ["Fixed safety rules", "Reserves: gems keep, Lab 2 reserve, lab coin jar", "Coin sharing", "Spend limits",
  "Lane blocks"];

function Tag({ live }: { live: boolean }): React.JSX.Element {
  return <span className={`ml-2 rounded-full border px-1.5 py-0.5 text-[10px] ${live ? "border-emerald-500/50 text-emerald-600" : "border-border text-muted-foreground"}`}>{live ? "Live" : "Planned"}</span>;
}

const field = "flex min-w-0 flex-col gap-1 text-xs";
const input = "min-h-11 min-w-0 w-full max-w-full rounded border border-border bg-background px-2 py-1";

/** `labList`: the labs lane is a ranked lab list - the only lane just-in-time saving plans for. */
export function StrategyRules({ rules, locked, rows, labList, onChange, rerollMode = true }: {
  rerollMode?: boolean; rules: RouteRules; locked: boolean; rows: LabsRow[]; labList: boolean; onChange: (rules: RouteRules) => void;
}): React.JSX.Element {
  const [worker, setWorker] = useState(rows[0]?.worker ?? "");
  const set = (next: RouteRules): void => { if (!locked) onChange(next); };
  const coins = rules.coins, labs = rules.labs, gems = rules.gems;
  const row = rows.find(item => item.worker === worker) ?? rows[0] ?? null;
  const slot1 = row?.plan?.slots[0] ?? null;
  const price = slot1?.automated && slot1.now.state !== "researching" ? slot1.next?.price ?? null : null;
  const split = row ? splitPreview(rules, row.wallet.coins, row.plan?.jar ?? 0, price, row.plan?.saving ?? null) : null;
  const nullable = (value: string): number | null => value === "" ? null : Number(value);

  return <section aria-label="Strategy rules" className="grid min-w-0 grid-cols-1 gap-4 py-4 sm:px-4 lg:grid-cols-[minmax(0,1fr)_280px] [overflow-wrap:anywhere]">
    <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2">
      <fieldset aria-label="Coins: Workshop vs Labs" disabled={locked} className="min-w-0 space-y-2 rounded-xl border border-border p-3">
        <legend className="max-w-full whitespace-normal px-1 text-sm font-semibold">Coins: Workshop vs Labs</legend>
        <label className={field}><span>Share coins with Labs<Tag live /></span>
          <select aria-label="Lab share mode" value={coins.lab_share.mode} className={input}
            onChange={event => set({ ...rules, coins: { ...coins, lab_share: { ...coins.lab_share, mode: event.target.value as LabShareMode } } })}>
            <option value="when_affordable">Start labs when affordable (today)</option>
            <option value="reserve_pct">General lab reserve</option>
            <option value="total_pct">Keep a share of all coins</option>
            <option value="save_pct">Save a share for the next lab</option>
            <option value="labs_first">Labs first: pause Workshop while a lab waits</option>
            <option value="just_in_time" disabled={!labList}>{labList ? "Just in time (save only what the next lab needs)"
              : "Just in time (needs a ranked lab list)"}</option></select></label>
        {["save_pct", "reserve_pct", "total_pct"].includes(coins.lab_share.mode) && <label className={field}>
          {coins.lab_share.mode === "reserve_pct" ? "Income saved from each completed run (%)" : coins.lab_share.mode === "total_pct" ? "Share of all coins Workshop leaves (%)" : "Share of spare coins saved each visit (%)"}
          <input aria-label="Lab share percent" type="number" min={5} max={90} value={coins.lab_share.pct} className={input}
            onChange={event => set({ ...rules, coins: { ...coins, lab_share: { ...coins.lab_share, pct: Number(event.target.value) } } })} /></label>}
        {coins.lab_share.mode === "reserve_pct" && <p className="text-xs text-muted-foreground">
          Saves a share of each completed run without a named goal or cap. Workshop cannot spend this reserve. Saving continues while automatic lab starts are paused.
        </p>}
        {coins.lab_share.mode === "just_in_time" && <>
          {(["S+", "S", "A", "B", "C"] as const).map(tier => <label key={tier} className={field}>
            <span>Save window {tier} (hours)<Tag live /></span>
            <input aria-label={`Save window ${tier} (hours)`} type="number" min={0} max={168} value={labs.saving.window_hours[tier]} className={input}
              onChange={event => set({ ...rules, labs: { ...labs, saving: { ...labs.saving,
                window_hours: { ...labs.saving.window_hours, [tier]: Number(event.target.value) } } } })} /></label>)}
          <label className={field}><span>Income safety margin (%)<Tag live /></span>
            <input aria-label="Income safety margin (%)" type="number" min={50} max={100} value={labs.saving.income_margin_pct} className={input}
              onChange={event => set({ ...rules, labs: { ...labs, saving: { ...labs.saving, income_margin_pct: Number(event.target.value) } } })} /></label>
          <label className="flex min-h-11 items-center gap-2 text-xs"><input type="checkbox" aria-label="Run fillers while saving" checked={labs.filler.enabled}
            onChange={event => set({ ...rules, labs: { ...labs, filler: { ...labs.filler, enabled: event.target.checked } } })} />Run fillers while saving<Tag live /></label>
          <label className={field}><span>Filler max price (% of wallet)<Tag live /></span>
            <input aria-label="Filler max price (% of wallet)" type="number" min={1} max={100} value={labs.filler.max_price_pct_of_wallet} className={input}
              onChange={event => set({ ...rules, labs: { ...labs, filler: { ...labs.filler, max_price_pct_of_wallet: Number(event.target.value) } } })} /></label>
          <label className={field}><span>Filler minimum length (hours)<Tag live /></span>
            <input aria-label="Filler minimum length (hours)" type="number" min={0.25} max={24} step={0.25} value={labs.filler.min_hours} className={input}
              onChange={event => set({ ...rules, labs: { ...labs, filler: { ...labs.filler, min_hours: Number(event.target.value) } } })} /></label>
        </>}
        <label className={field}><span>Workshop spend limit (% of coins after the jar)<Tag live /></span>
          <input aria-label="Workshop spend limit (%)" type="number" min={10} max={100} value={coins.workshop_spend_limit_pct} className={input}
            onChange={event => set({ ...rules, coins: { ...coins, workshop_spend_limit_pct: Number(event.target.value) } })} /></label>
        <label className={field}><span>Coins / Wave instead of Coins / Kill below best Tier 1 wave (0 = off)<Tag live /></span>
          <input aria-label="Coins / Kill minimum best wave" type="number" min={0} max={10000} value={coins.kill_bonus_min_best_wave ?? 60} className={input}
            onChange={event => set({ ...rules, coins: { ...coins, kill_bonus_min_best_wave: Number(event.target.value) } })} /></label>
      </fieldset>
      <fieldset aria-label="Labs" disabled={locked} className="min-w-0 space-y-2 rounded-xl border border-border p-3">
        <legend className="px-1 text-sm font-semibold">Labs</legend>
        <label className="flex min-h-11 items-center gap-2 text-xs"><input type="checkbox" aria-label="Start labs automatically" checked={labs.auto_start}
          onChange={event => set({ ...rules, labs: { ...labs, auto_start: event.target.checked } })} />Start labs automatically<Tag live /></label>
        <label className={field}><span>Auto research next level<Tag live /></span>
          <select aria-label="Auto research next level" value={labs.native_repeat ?? "unchanged"} className={input}
            onChange={event => set({ ...rules, labs: { ...labs, native_repeat: event.target.value as RouteRules["labs"]["native_repeat"] } })}>
            <option value="unchanged">Leave game setting unchanged</option><option value="enabled">On</option><option value="disabled">Off</option>
          </select>
          <span className="text-muted-foreground">Applies at the next lab visit. On repeats the same research and spends coins automatically, which can continue beyond this strategy’s target level or research order.</span>
        </label>
        <label className={field}><span>Pool selection<Tag live={false} /></span><select aria-label="Pool selection" value={labs.pool.selection} className={input}
          onChange={event => set({ ...rules, labs: { ...labs, pool: { ...labs.pool, selection: event.target.value as RouteRules["labs"]["pool"]["selection"] } } })}>
          <option value="cheapest">Cheapest</option><option value="ordered">In order</option><option value="shortest">Shortest</option></select></label>
        <label className={field}><span>Pool max price (% of wallet)<Tag live={false} /></span><input aria-label="Pool max price" type="number" min={1} max={100}
          value={labs.pool.max_price_pct_of_wallet ?? ""} className={input}
          onChange={event => set({ ...rules, labs: { ...labs, pool: { ...labs.pool, max_price_pct_of_wallet: nullable(event.target.value) } } })} /></label>
        <label className={field}><span>Pool max duration (seconds)<Tag live={false} /></span><input aria-label="Pool max duration" type="number" min={60}
          value={labs.pool.max_seconds ?? ""} className={input}
          onChange={event => set({ ...rules, labs: { ...labs, pool: { ...labs.pool, max_seconds: nullable(event.target.value) } } })} /></label>
        <label className={field}><span>When a slot has nothing to do<Tag live={false} /></span><select aria-label="Idle fill" value={labs.idle_fill} className={input}
          onChange={event => set({ ...rules, labs: { ...labs, idle_fill: event.target.value as RouteRules["labs"]["idle_fill"] } })}>
          <option value="leave_idle">Leave it idle</option><option value="shortest_under_30m">Shortest lab under 30 minutes</option></select></label>
      </fieldset>
      <fieldset aria-label="Gems" disabled={locked} className="min-w-0 space-y-2 rounded-xl border border-border p-3">
        <legend className="px-1 text-sm font-semibold">Gems</legend>
        <label className="flex min-h-11 items-center gap-2 text-xs"><input type="checkbox" aria-label="Unlock lab slots automatically" checked={gems.auto_unlock_lab_slots}
          onChange={event => set({ ...rules, gems: { ...gems, auto_unlock_lab_slots: event.target.checked } })} />Unlock lab slots automatically<Tag live /></label>
        <label className={field}><span>Keep gems (never spend below)<Tag live /></span><input aria-label="Keep gems" type="number" min={0} value={gems.keep} className={input}
          onChange={event => set({ ...rules, gems: { ...gems, keep: Number(event.target.value) } })} /></label>
        <label className={field}><span>Gem spend limit (%)<Tag live={false} /></span><input aria-label="Gem spend limit (%)" type="number" min={10} max={100}
          value={gems.spend_limit_pct} className={input}
          onChange={event => set({ ...rules, gems: { ...gems, spend_limit_pct: Number(event.target.value) } })} /></label>
      </fieldset>
      <fieldset aria-label="Fixed safety rules" disabled className="min-w-0 space-y-1 rounded-xl border border-border p-3 text-xs">
        <legend className="px-1 text-sm font-semibold">Fixed safety rules</legend>
        {(rerollMode ? SAFETY : SAFETY.slice(0, 3)).map(rule => <p key={rule} className="flex items-center gap-2"><LockKeyhole size={12} />{rule}</p>)}
      </fieldset>
    </div>
    <aside aria-label="Wallet split preview" className="min-w-0 space-y-2 rounded-xl border border-border p-3 text-xs">
      <h4 className="text-sm font-semibold">Wallet split</h4>
      {rows.length ? <label className={field}>Emulator<select aria-label="Preview emulator" value={row?.worker ?? ""} onChange={event => setWorker(event.target.value)} className={input}>
        {rows.map(item => <option key={item.worker} value={item.worker}>{item.worker}</option>)}</select></label>
        : <p className="text-muted-foreground">No emulator evidence to preview.</p>}
      {split && <>
        <p>{coins.lab_share.mode === "reserve_pct" || coins.lab_share.mode === "total_pct" ? `General lab reserve ${split.jar} coins`
          : `Lab jar ${split.jar} / ${split.price ?? "?"} coins`}</p>
        {split.progress !== null && <div className="h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: `${Math.round(split.progress * 100)}%` }} /></div>}
        <p>{split.paused ? "Workshop paused until Game Speed starts" : `Workshop may spend ${split.workshop} coins`}</p>
      </>}
      {row && !split && <p className="text-muted-foreground">Wallet not read yet.</p>}
      <h4 className="pt-2 text-sm font-semibold">Rule order</h4>
      <ol className="list-decimal space-y-0.5 pl-4">{(rerollMode ? ORDER : ORDER.map(item => item.replace("gems keep, Lab 2 reserve, lab coin jar", "gems keep, lab coin jar"))).map(item => <li key={item}>{item}</li>)}</ol>
    </aside>
  </section>;
}
