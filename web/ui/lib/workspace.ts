/** Match a workspace boundary, including URLs without a trailing slash. */
export function isRerollPath(pathname: string): boolean {
  return pathname === "/fleet/reroll" || pathname.startsWith("/fleet/reroll/");
}

/** Pages that use the fleet rail and shell: the reroll workspace, plus the
 * fleet-wide Fleet State page that lives outside it. */
export function isFleetWorkspacePath(pathname: string): boolean {
  return isRerollPath(pathname) || pathname === "/fleet/state" || pathname.startsWith("/fleet/state/");
}

const ACCOUNT_PAGES: Record<string, string> = {
  labs: "/labs/", history: "/history/", workshop: "/workshop/", cards: "/cards/",
  stats: "/stats/", runs: "/runs/", ledger: "/ledger/", strategies: "/strategy/",
  progression: "/milestones/", settings: "/settings/",
};

/** Keep saved workspace links usable after removing the mode switch. */
export function defaultWorkspacePath(pathname: string): string | null {
  const route = pathname.replace(/\/$/, "");
  if (route === "/fleet/history") return "/history/";
  if (route === "/fleet/how-it-works") return "/guide/";
  if (route === "/fleet/reroll/strategies/guide") return "/strategy/guide/";
  if (!isFleetWorkspacePath(pathname)) return null;
  if (!isRerollPath(pathname)) return "/";
  const page = pathname.slice("/fleet/reroll".length).split("/").filter(Boolean)[0];
  return ACCOUNT_PAGES[page] ?? "/";
}
