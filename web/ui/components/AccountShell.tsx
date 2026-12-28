"use client";

import Link from "next/link";
import { defaultWorkspacePath } from "@/lib/workspace";
import { usePathname } from "next/navigation";
import { RuntimeGate } from "./RuntimeGate";
import { EmulatorRecovery } from "./EmulatorRecovery";
import { LegacyWorkspaceRedirect } from "./LegacyWorkspaceRedirect";
import { workerControlUrl } from "@/lib/botControls";
import { useAccountSelection } from "@/lib/AccountSelection";

const HISTORY = new Set(["/", "/runs/", "/stats/", "/errors/", "/ledger/", "/account/", "/cards/", "/workshop/"]);
const REPORTS = new Set(["/planner/", "/farming/", "/perks/", "/ultimate-weapons/", "/workshop/", "/labs/", "/history/", "/runs/"]);

export function AccountShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { accounts, selected, loading, error, choose } = useAccountSelection();
  const destination = defaultWorkspacePath(pathname);
  const independent = pathname.startsWith("/fleet/") || pathname.startsWith("/strategy/") || pathname === "/guide/" || pathname === "/archives/" || pathname === "/milestones/" || pathname === "/settings/";
  const history = HISTORY.has(pathname);
  const controlUrl = workerControlUrl(selected);
  const localControl = pathname === "/control/" && controlUrl !== null && typeof window !== "undefined"
    && new URL(controlUrl).origin === window.location.origin;
  const remote = (selected?.running || pathname === "/control/") && controlUrl !== null && typeof window !== "undefined"
    && new URL(controlUrl).origin !== window.location.origin;

  if (destination) return <LegacyWorkspaceRedirect destination={destination} />;

  return <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto">
    {/* Pinned on desktop only: on a phone it would hold a quarter of the
        screen on every page. */}
    <header className="z-10 flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b bg-card px-3 py-2 md:sticky md:top-0 md:px-4 md:py-3" aria-label="Game account">
      <label htmlFor="game-account" className="sr-only text-sm font-semibold md:not-sr-only">Game account</label>
      <select id="game-account" value={selected?.key ?? ""} disabled={loading}
        onChange={event => choose(event.target.value)} className="w-full min-w-44 max-w-full rounded-md border bg-background px-3 py-2 text-sm md:w-auto">
        <option value="">Choose an account</option>
        {accounts.filter(account => account.running).map(account => <option key={account.key} value={account.key}>{account.account_id} · {account.instance} · Running</option>)}
        {accounts.some(account => !account.running) && <optgroup label="Archives">
          {accounts.filter(account => !account.running).map(account => <option key={account.key} value={account.key}>{account.kind === "unattributed" ? `Unattributed history${account.instance ? ` · ${account.instance}` : ""}` : `${account.account_id} · ${account.instance}`}</option>)}
        </optgroup>}
      </select>
      {selected && <span className="text-xs text-muted-foreground">{selected.running ? "Running account" : selected.kind === "unattributed" ? "History without verified account identity" : "Registered account · no running bot"}</span>}
      <Link href="/archives/" className="ml-auto text-sm text-primary underline">Archives</Link>
    </header>
    {error && <p role="alert" className="border-b px-4 py-2 text-sm text-danger">Could not refresh account list: {error}</p>}
    {independent ? <main className="min-w-0 flex-1 p-4">{children}</main>
      : loading ? <main className="p-6 text-sm">Loading accounts…</main>
      : !selected ? <main className="m-4 flex max-w-2xl flex-col gap-3 rounded-lg border p-6">
          <h1 className="text-lg font-semibold">No account selected</h1>
          <p className="text-sm text-muted-foreground">Choose a verified account above to view its data. Existing shared history remains in Unattributed archive.</p>
          <EmulatorRecovery />
        </main>
      : (remote && pathname === "/") || REPORTS.has(pathname) ? <main key={selected.key} className="min-w-0 flex-1 p-4">{children}</main>
      : remote ? <main key={selected.key} className="m-4 flex max-w-2xl flex-col gap-3 rounded-lg border p-6">
          <h1 className="text-lg font-semibold">{selected.account_id} {selected.running ? "is running" : "has bot controls"} on {selected.instance}</h1>
          <p className="text-sm text-muted-foreground">Open this worker&apos;s Bot controls to start, stop, pause, or resume its bot.</p>
          <div className="flex flex-wrap gap-3">
            <a href={controlUrl!} className="w-fit rounded-md bg-primary px-4 py-2 text-sm text-primary-foreground">Bot controls</a>
            <a href={selected.dashboard_url!} className="w-fit rounded-md bg-primary px-4 py-2 text-sm text-primary-foreground">Open worker dashboard</a>
            <a href={new URL("cards/", selected.dashboard_url!).href} className="w-fit rounded-md border px-4 py-2 text-sm">Open worker Cards</a>
            <a href={new URL("strategy/", selected.dashboard_url!).href} className="w-fit rounded-md border px-4 py-2 text-sm">Open worker Strategy</a>
          </div>
        </main>
      : localControl ? <RuntimeGate hostStatus><main key={selected.key} className="min-w-0 flex-1 p-4">{children}</main></RuntimeGate>
      : !selected.running && !history ? <main className="m-4 flex max-w-2xl flex-col gap-3 rounded-lg border p-6">
          <h1 className="text-lg font-semibold">No live bot for this account</h1>
          <p className="text-sm text-muted-foreground">This account is available in Archives. Its saved Runs, Stats, Errors, Ledger, and account evidence can be viewed, while live controls require a verified running worker.</p>
          <div className="flex gap-4 text-sm text-primary underline"><Link href="/runs/">View runs</Link><Link href="/stats/">View stats</Link></div>
          <EmulatorRecovery />
        </main>
      : selected.running ? <RuntimeGate><main key={selected.key} className="min-w-0 flex-1 p-4">{children}</main></RuntimeGate>
      : <main key={selected.key} className="min-w-0 flex-1 p-4">{children}</main>}
  </div>;
}
