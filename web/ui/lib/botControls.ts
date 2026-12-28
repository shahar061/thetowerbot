import type { AccountChoice } from "./api";

/** Only registered worker identities carry an actionable bot dashboard. */
export function workerControlUrl(account: AccountChoice | null): string | null {
  if (account?.kind !== "worker" || !account.account_id || !account.dashboard_url) return null;
  try {
    const target = new URL("control/", account.dashboard_url);
    return target.protocol === "http:" || target.protocol === "https:" ? target.href : null;
  } catch {
    return null;
  }
}
