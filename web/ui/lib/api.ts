import type { AccountSnapshot, ClaimSnapshot, ConceptCatalog, StatsCollection } from "./account";
import type {
  AdvisorSnapshot,
  AdvisorDraftResult,
  AutopilotPreset,
  AutopilotCommand,
  AutopilotSnapshot,
  Upgrade,
  BotStatus,
  ControlPayload,
  DirectorPlanPayload,
  LedgerPayload,
  RunPurchasePayload,
  RunRow,
  RunUpgradesPayload,
  Snapshot,
  StatsPayload,
  WorkshopLevels,
  WorkshopPurchaseSummary,
  StatusPayload,
  Strategy,
  StrategyList,
  StoredEvent,
} from "./types";
import { checkRuntimeCompatibility } from "./runtimeCompatibility";
import { accountScope } from "./accountScope";
import type { FleetJob, FleetPreview, FleetSnapshot, FleetSetup, RerollSnapshot, RerollJournal, RerollRunSummary } from "./fleet";
import type { MilestoneRoadmap } from "./milestoneRoadmap";
import type { AccountMetrics } from "./accountMetrics";
import type { TelegramMode, TelegramProfile, TelegramSettingsResponse } from "./telegram";
import type { BuildRouteDocument, BuildRoutePreview, BuildRouteRevisions, BuildRouteRebindPreview, WorkshopPlanResponse } from "./buildRoute";
import type { SaveStrategyInput, StrategyLedger, StrategyLibrary } from "./strategyStudio";
import type { LabsSnapshot, RehearsedLabRow, StarterRolloutRow, UnlockRolloutRow } from "./labs";
import type { FleetStatePayload } from "./fleetState";
import type { RecoverySettings, RecoverySettingsResponse } from "./recovery";
import type { SingleAccountState, LabSavingsSettings, LabSavingsInput } from "./singleAccount";

/** An HTTP failure that kept its status code.
 *
 * A bare Error flattens every rejection into one string, leaving callers to
 * match on prose to tell an expected answer from a real fault - a 409 from
 * /api/bot/start ("another tab already started one") means refresh, a 503
 * ("no emulator") means failure. The status is the only stable way to say
 * which is which. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function getJson<T>(path: string, init?: RequestInit, scoped = true): Promise<T> {
  const scope = scoped ? accountScope() : null;
  const response = await fetch(path, { ...init, headers: {
    accept: "application/json", ...(scope ? { "x-account-scope": scope } : {}), ...init?.headers,
  } });
  // Parsed before the ok check and flattened through the same describeDetail
  // as the writes below: the server takes real trouble to distinguish
  // 404-absent from 422-corrupt with a message, and a read that reported
  // only "/api/strategies/crit -> 422" threw that reason away.
  const parsed = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(
      response.status,
      (parsed && describeDetail(parsed.detail)) ?? `${path} -> ${response.status}`,
    );
  }
  return parsed as T;
}

export const fetchStatus = () => getJson<StatusPayload>("/api/status", { cache: "no-store" });
export const fetchHostStatus = () => getJson<StatusPayload>("/api/status", { cache: "no-store" }, false);
export const fetchTelegramSettings = (mode: TelegramMode) =>
  getJson<TelegramSettingsResponse>(`/api/telegram/settings?mode=${mode}`, { cache: "no-store" }, false);
export const saveTelegramSettings = (mode: TelegramMode, profile: TelegramProfile) =>
  send<TelegramSettingsResponse>(`/api/telegram/settings?mode=${mode}`, "PUT", profile, "telegram");
export const previewTelegramMessage = (mode: TelegramMode, profile: TelegramProfile) =>
  send<{ message: string }>(`/api/telegram/preview?mode=${mode}`, "POST", profile, "telegram");
export type AccountChoice = { key: string; account_id: string | null; instance: string | null;
  kind: "worker" | "unattributed"; running: boolean; dashboard_url: string | null; run_numbers?: number[] };
export type AccountCatalog = { accounts: AccountChoice[]; active: string | null };
export const fetchAccounts = () => getJson<AccountCatalog>("/api/accounts", { cache: "no-store" })
  .then((catalog) => ({ ...catalog, accounts: catalog.accounts.map((account) => ({
    ...account, dashboard_url: account.dashboard_url && reachableDashboardUrl(account.dashboard_url, window.location),
  })) }));

const LOOPBACK = new Set(["127.0.0.1", "localhost", "[::1]"]);

// Workers report where they listen, which is always loopback. From a phone on
// the tailnet that address is the phone itself, so keep the worker's port and
// swap in the host this page was loaded from (Tailscale Serve exposes each
// worker port there, see tools/tailscale-serve.sh).
export function reachableDashboardUrl(url: string, here: Pick<Location, "protocol" | "hostname">): string {
  const target = new URL(url);
  if (!LOOPBACK.has(target.hostname) || LOOPBACK.has(here.hostname)) return url;
  target.protocol = here.protocol;
  target.hostname = here.hostname;
  return target.href;
}
export const fetchMilestoneRoadmap = () => getJson<MilestoneRoadmap>("/api/milestone-roadmap", { cache: "no-store" });
export const fetchAccountMetrics = () => getJson<AccountMetrics>("/api/account-metrics", { cache: "no-store" });
export const fetchFleet = () => getJson<FleetSnapshot>("/api/fleet", { cache: "no-store" });
export const fetchReroll = () => getJson<RerollSnapshot>("/api/fleet/reroll", { cache: "no-store" }, false);
export const fetchFleetLabs = () => getJson<LabsSnapshot>("/api/fleet/labs", { cache: "no-store" }, false);
export const resetLabUnlockRollout = (slot: number) =>
  send<{ unlock_rollout: UnlockRolloutRow[] }>(`/api/fleet/labs/unlock-rollout/${slot}/reset`, "POST", undefined, "fleet");
type StarterSnapshot = { starter_rollout: StarterRolloutRow[]; rehearsed_labs: RehearsedLabRow[] };
export const resetLabStarterRollout = (key: string) =>
  send<StarterSnapshot>(`/api/fleet/labs/starter-rollout/${encodeURIComponent(key)}/reset`, "POST", undefined, "fleet");
export const labStarterAction = (labId: string, action: "reset" | "accept") =>
  send<StarterSnapshot>(`/api/fleet/labs/rehearsed/${encodeURIComponent(labId)}/${action}`, "POST", undefined, "fleet");
export const fetchFleetState = () => getJson<FleetStatePayload>("/api/fleet/state", { cache: "no-store" }, false);
export const fetchSingleAccountState = () => getJson<SingleAccountState>("/api/account/state", { cache: "no-store" });
export const fetchLabSavings = () => getJson<LabSavingsSettings>("/api/account/lab-savings", { cache: "no-store" });
export async function saveLabSavings(input: LabSavingsInput): Promise<LabSavingsSettings> {
  // Keep the write attached to the account edited, even if the selector changes
  // while the host compatibility request is in flight.
  const scope = accountScope();
  if (!scope) throw new ApiError(409, "Select an account before changing lab savings.");
  const headers = await preflight("account_savings");
  return getJson<LabSavingsSettings>("/api/account/lab-savings", {
    method: "PUT", body: JSON.stringify(input),
    headers: { ...headers, "content-type": "application/json", "x-account-scope": scope },
  });
}
export const fetchRecoverySettings = () => getJson<RecoverySettingsResponse>(
  "/api/fleet/recovery/settings", { cache: "no-store" }, false);
export const saveRecoverySettings = (settings: RecoverySettings, shadowWorker: string | null,
  expectedSettingsRevision: number, expectedPolicyRevision: number) => send<RecoverySettingsResponse>("/api/fleet/recovery/settings", "PUT", {
    settings, shadow_worker: shadowWorker, expected_settings_revision: expectedSettingsRevision,
    expected_policy_revision: expectedPolicyRevision,
  }, "fleet");
export const fetchBuildRoute = () => getJson<BuildRouteDocument>("/api/fleet/reroll/route", { cache: "no-store" }, false);
export interface FleetTiming { menu_interval: number }
export interface FleetTimingSaved extends FleetTiming { workers_updated: number; workers_not_running: number }
export const fetchFleetTiming = () => getJson<FleetTiming>("/api/fleet/reroll/timing", { cache: "no-store" }, false);
export const saveFleetTiming = (timing: FleetTiming) =>
  send<FleetTimingSaved>("/api/fleet/reroll/timing", "PUT", timing, "fleet");
export const fetchFleetStrategies = () => getJson<StrategyLibrary>("/api/fleet/reroll/strategies", { cache: "no-store" }, false);
export const saveFleetStrategy = (input: SaveStrategyInput, expectedRevision: number) =>
  send<StrategyLibrary>("/api/fleet/reroll/strategies", "POST", { ...input, expected_revision: expectedRevision }, "fleet");
export const fetchStrategyLedger = () =>
  getJson<StrategyLedger>("/api/fleet/reroll/strategies/ledger", { cache: "no-store" }, false);
export const assignFleetStrategy =(strategyId: string, strategyVersion: number,
  workers: { worker: string; account_id: string }[], expectedRevision: number) =>
  send<BuildRouteDocument>("/api/fleet/reroll/strategies/assign", "POST", {
    strategy_id: strategyId, strategy_version: strategyVersion, workers, expected_revision: expectedRevision,
  }, "fleet");
export const previewBuildRoute = (route: BuildRouteDocument, expectedRevision: number) =>
  send<BuildRoutePreview>("/api/fleet/reroll/route/preview", "POST",
    { route, expected_revision: expectedRevision }, "fleet");
export const publishBuildRoute = (route: BuildRouteDocument, expectedRevision: number) =>
  send<BuildRouteDocument>("/api/fleet/reroll/route", "PUT",
    { route, expected_revision: expectedRevision, actor: "strategy_studio" }, "fleet");
export const fetchBuildRouteRevisions = () =>
  getJson<BuildRouteRevisions>("/api/fleet/reroll/route/revisions", { cache: "no-store" }, false);
export const rollbackBuildRoute = (revision: number, expectedRevision: number) =>
  send<BuildRouteDocument>("/api/fleet/reroll/route/rollback", "POST",
    { revision, expected_revision: expectedRevision, actor: "strategy_studio" }, "fleet");
export const previewBuildRouteRebind = (route: BuildRouteDocument, expectedRevision: number,
  worker: string, oldAccountId: string, newAccountId: string) =>
  send<BuildRouteRebindPreview>("/api/fleet/reroll/route/rebind-preview", "POST",
    { route, expected_revision: expectedRevision, worker,
      old_account_id: oldAccountId, new_account_id: newAccountId }, "fleet");
export const setRerollConcurrency = (limit: number) =>
  send<RerollSnapshot>("/api/fleet/reroll/concurrency", "PATCH", { limit }, "fleet");
export const addRerollMembers = (names: string[]) =>
  send<RerollSnapshot>("/api/fleet/reroll/members", "POST", { names }, "fleet");
/** The emulator shuts down and can be added back. */
export const removeRerollMember = (name: string) =>
  send<RerollSnapshot>(`/api/fleet/reroll/members/${encodeURIComponent(name)}`, "DELETE", undefined, "fleet");
/** Dashboard only: the workers and emulators keep running. */
export const hideRerollMembers = (names: string[]) =>
  send<RerollSnapshot>("/api/fleet/reroll/hidden", "POST", { names }, "fleet");
export const restoreRerollMembers = (names: string[]) =>
  send<RerollSnapshot>("/api/fleet/reroll/hidden", "DELETE", { names }, "fleet");
export const startNewReroll = (value: { keep: string[]; add: string[]; name?: string }) =>
  send<RerollSnapshot>("/api/fleet/reroll/runs", "POST", value, "fleet");
export const listRerolls = () =>
  getJson<{ runs: RerollRunSummary[] }>("/api/fleet/reroll/runs", { cache: "no-store" }, false);
export const startReroll = (name?: string) =>
  send<RerollSnapshot>(name ? `/api/fleet/reroll/members/${encodeURIComponent(name)}/start` : "/api/fleet/reroll/start", "POST", undefined, "fleet");
export const pauseReroll = (name?: string) =>
  send<RerollSnapshot>(name ? `/api/fleet/reroll/members/${encodeURIComponent(name)}/pause` : "/api/fleet/reroll/pause", "POST", undefined, "fleet");
export const fetchRerollJournal = () =>
  getJson<RerollJournal>("/api/fleet/reroll/journal", { cache: "no-store" }, false);
export type FleetInstance = { name: string; endpoint: string; state: string; template: boolean };
export type FleetInstances = { instances: FleetInstance[]; can_start: boolean };
export const fetchFleetInstances = () => getJson<FleetInstances>("/api/fleet/instances", { cache: "no-store" });
export const startFleetInstance = (name: string) =>
  send<FleetInstances>("/api/fleet/instances/start", "POST", { name }, "fleet");
export const fetchFleetSetup = () => getJson<FleetSetup>("/api/fleet/setup", { cache: "no-store" });
export const saveFleetSetup = (value: { capacity: number; name_prefix: string; qualification_id: string }) =>
  send<FleetSetup>("/api/fleet/setup", "POST", value, "fleet");
export const startFleetSource = () =>
  send<FleetSnapshot>("/api/fleet/setup/start-source", "POST", {}, "fleet");
export const fetchFleetPreview = (mode: "fresh" | "clone", source: string | null, count: number) => {
  const params = new URLSearchParams({ mode, count: String(count) });
  if (source !== null) params.set("source", source);
  return getJson<FleetPreview>(`/api/fleet/preview?${params}`, { cache: "no-store" });
};
export const requestFleetProvision = (preview: FleetPreview) =>
  send<FleetJob>("/api/fleet/requests", "POST", {
    mode: preview.mode, source: preview.source, count: preview.count, targets: preview.targets,
  }, "fleet");
export const resolveFleetTarget = (jobId: string, index: number, action: "retry" | "quarantine" | "dismiss") =>
  send<FleetJob>(`/api/fleet/requests/${encodeURIComponent(jobId)}/targets/${index}/${action}`,
    "POST", {}, "fleet");
export const resumeFleetFirstLaunch = (jobId: string, index: number) =>
  send<{ state: string }>(`/api/fleet/requests/${encodeURIComponent(jobId)}/targets/${index}/resume-first-launch`,
    "POST", {}, "fleet");
export const fetchUpgrades = () => getJson<Upgrade[]>("/api/upgrades");
export const fetchAutopilot = () => getJson<AutopilotSnapshot>("/api/autopilot");
export const fetchAutopilotPresets = () => getJson<AutopilotPreset[]>("/api/autopilot/presets");
export const postAutopilotCommand = (command: AutopilotCommand) =>
  send<{ queued: boolean }>("/api/autopilot/command", "POST", command, "autopilot");
export const fetchRuns = (limit = 30) => getJson<RunRow[]>(`/api/runs?limit=${limit}`);
export const fetchRunEvents = (id: number) => getJson<StoredEvent[]>(`/api/runs/${id}/events`);
export const fetchRunPurchases = (id: number) =>
  getJson<RunPurchasePayload>(`/api/runs/${id}/purchases`, { cache: "no-store" });
/** Shared Fleet reads name the worker explicitly; the top account selection
 * must never change which worker's purchases a row belongs to. */
const workerRead = <T>(path: string, accountKey: string, expectedAccountId?: string): Promise<T> =>
  getJson<T>(path, { cache: "no-store", headers: {
    "x-account-scope": accountKey,
    ...(expectedAccountId ? { "x-expected-account-id": expectedAccountId } : {}),
  } }, false);
export const fetchAccountRoadmap = (accountKey: string) =>
  workerRead<MilestoneRoadmap>("/api/milestone-roadmap", accountKey);
export const fetchAccountSnapshot = (accountKey: string) =>
  workerRead<AccountSnapshot>("/api/account", accountKey);
export const fetchAccountWorkshopPurchases = (accountKey: string, before?: number, expectedAccountId?: string) =>
  workerRead<LedgerPayload>(
    `/api/ledger?kind=WORKSHOP_BUY&limit=100${before !== undefined ? `&before=${before}` : ""}`,
    accountKey, expectedAccountId,
  );
export const fetchAccountRuns = (accountKey: string, expectedAccountId?: string) =>
  workerRead<RunRow[]>("/api/runs?limit=1", accountKey, expectedAccountId);
export const fetchAccountRunHistory = (accountKey: string, expectedAccountId?: string, limit = 200) =>
  workerRead<RunRow[]>(`/api/runs?limit=${limit}`, accountKey, expectedAccountId);
export const fetchAccountRunUpgrades = (accountKey: string, runId: number, expectedAccountId?: string) =>
  workerRead<RunUpgradesPayload | null>(`/api/runs/${runId}/upgrades`, accountKey, expectedAccountId);
export const fetchAccountRunPurchases = (accountKey: string, runId: number, expectedAccountId?: string) =>
  workerRead<RunPurchasePayload>(`/api/runs/${runId}/purchases`, accountKey, expectedAccountId);
export const fetchUnknown = () => getJson<Snapshot[]>("/api/unknown");
export const fetchStats = () => getJson<StatsPayload>("/api/stats");
export const fetchAccountStats = (accountKey: string, expectedAccountId: string) =>
  workerRead<StatsPayload>("/api/stats", accountKey, expectedAccountId);
export const fetchAccountWorkshopSummary = (accountKey: string, expectedAccountId: string) =>
  workerRead<WorkshopPurchaseSummary>("/api/workshop-purchases/summary", accountKey, expectedAccountId);
export const fetchAccountWorkshopLevels = (accountKey: string, expectedAccountId: string) =>
  workerRead<WorkshopLevels>("/api/workshop-levels", accountKey, expectedAccountId);
export const fetchAccountWorkshopPlan = (accountKey: string, expectedAccountId: string) =>
  workerRead<WorkshopPlanResponse>("/api/workshop-plan", accountKey, expectedAccountId);
export const fetchErrors = (limit = 100) => getJson<StoredEvent[]>(`/api/errors?limit=${limit}`);

export type LedgerQuery = {
    includeRehearsals?: boolean;
    before?: number;
    /** A single kind, matching the route - not a list. */
    kind?: string;
    currency?: string;
};
function ledgerPath(opts: LedgerQuery): string {
  const params = new URLSearchParams();
  if (opts.includeRehearsals) params.set("include_rehearsals", "true");
  if (opts.before !== undefined) params.set("before", String(opts.before));
  if (opts.kind) params.set("kind", opts.kind);
  if (opts.currency) params.set("currency", opts.currency);
  const query = params.toString();
  return `/api/ledger${query ? `?${query}` : ""}`;
}
export const fetchLedger = (opts: LedgerQuery = {}) => getJson<LedgerPayload>(ledgerPath(opts));
export const fetchAccountLedger = (accountKey: string, expectedAccountId: string, opts: LedgerQuery = {}) =>
  workerRead<LedgerPayload>(ledgerPath(opts), accountKey, expectedAccountId);

export const fetchControl = () => getJson<ControlPayload>("/api/control");
export const fetchDirector = () => getJson<DirectorPlanPayload>("/api/director");
export const fetchAdvisor = (profile: string) =>
  getJson<AdvisorSnapshot>(`/api/advisor?profile=${encodeURIComponent(profile)}`);
export const importAdvisor = (body: { profile: string; filename: string; content: string }) =>
  send<AdvisorSnapshot>("/api/advisor/import", "POST", body, "advisor");
export const stageAdvisor = (body: { profile: string; import_id: string; recommendation_id: string; draft: Strategy }) =>
  send<AdvisorDraftResult>("/api/advisor/draft", "POST", body, "advisor");

/** FastAPI's `detail` is a plain string when our own ControlError becomes a
 * 422 (e.g. an out-of-range interval), but a list of structured items when
 * pydantic itself rejects a field's type before our validation ever runs
 * (e.g. a string where a float belongs). Flatten either into one line. */
function describeDetail(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) =>
        item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : JSON.stringify(item),
      )
      .join("; ");
  }
  return null;
}

/** Returns the full new state, or throws with the server's reason. */
export async function patchControl(
  patch: Partial<Strategy> & { paused?: boolean },
): Promise<ControlPayload> {
  const emergencyPause = Object.keys(patch).length === 1 && patch.paused === true;
  const headers = emergencyPause ? mutationHeaders() : await preflight("control");
  const response = await fetch("/api/control", {
    method: "PATCH",
    headers: { "content-type": "application/json", ...headers },
    body: JSON.stringify(patch),
  });
  const body = await response.json();
  if (!response.ok)
    throw new ApiError(
      response.status,
      describeDetail(body.detail) ?? `PATCH /api/control -> ${response.status}`,
    );
  return body as ControlPayload;
}

type Capability = "control" | "lifecycle" | "strategies" | "autopilot" | "advisor" | "fleet" | "telegram" | "account_savings";

export function mutationHeaders(): Record<string, string> {
  const headers: Record<string, string> = {
    "X-Tower-Api-Version": "1",
    "X-Tower-Backend-Hash": process.env.NEXT_PUBLIC_BACKEND_HASH ?? "",
  };
  if (process.env.NEXT_PUBLIC_DEV_UI !== "true") headers["X-Tower-Ui-Hash"] = process.env.NEXT_PUBLIC_UI_HASH ?? "";
  return headers;
}

async function preflight(capability: Capability, hostRuntime = false): Promise<Record<string, string>> {
  let status: StatusPayload;
  try {
    status = await (hostRuntime || capability === "fleet" || capability === "telegram" || capability === "account_savings" ? fetchHostStatus() : fetchStatus());
  } catch {
    throw new ApiError(412, "Unable to verify runtime compatibility; the command was not sent.");
  }
  const result = checkRuntimeCompatibility(status?.runtime);
  if (!result.compatible) throw new ApiError(412, `${result.reasons.join(" ")} The command was not sent.`);
  if (!status.runtime!.capabilities.includes(capability)) {
    throw new ApiError(412, `The backend does not provide the ${capability} capability; the command was not sent.`);
  }
  return mutationHeaders();
}

async function send<T>(path: string, method: string, body: unknown, capability: Capability, bypass = false): Promise<T> {
  // Start belongs to this dashboard's runner even when its account is stopped.
  // AccountShell only mounts Control on that registered worker's own origin.
  const headers = bypass ? mutationHeaders() : await preflight(capability, path === "/api/bot/start");
  const response = await fetch(path, {
    method,
    headers: body === undefined ? headers : { "content-type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  // 204 and empty bodies are not expected from any of these routes, but a
  // failed parse must still surface as the status, not as a JSON error.
  const parsed = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(
      response.status,
      (parsed && describeDetail(parsed.detail)) ?? `${method} ${path} -> ${response.status}`,
    );
  }
  return parsed as T;
}

export const fetchStrategies = () => getJson<StrategyList>("/api/strategies");
export const fetchStrategy = (name: string) =>
  getJson<Strategy>(`/api/strategies/${encodeURIComponent(name)}`);
export const saveStrategy = (name: string, body: Strategy) =>
  send<Strategy>(`/api/strategies/${encodeURIComponent(name)}`, "PUT", body, "strategies");
export const activateStrategy = (name: string) =>
  send<StrategyList>(`/api/strategies/${encodeURIComponent(name)}/activate`, "POST", undefined, "strategies");
export const deleteStrategy = (name: string) =>
  send<StrategyList>(`/api/strategies/${encodeURIComponent(name)}`, "DELETE", undefined, "strategies");

/** Queues one action for the scan loop's next pass - a game-speed nudge, say.
 *
 * Not patchControl: a patch is idempotent and a command is not. Retrying a
 * dropped patch leaves the same settings; retrying a dropped command taps
 * twice, so the two must not share a route. */
export const postCommand = (command: string) =>
  send<{ queued: string }>("/api/control/command", "POST", { command }, "control");

/** Starts the bot. A 409 (already running - another tab may have started
 * one) is a normal answer, not swallowed here: it surfaces as an ApiError
 * carrying status 409, which is what lets the control page treat it as a
 * cue to re-read the status rather than as a failure. */
export const startBot = () => send<BotStatus>("/api/bot/start", "POST", undefined, "lifecycle");

/** Ends the bot but keeps the dashboard serving. Distinct from `shutdown()`,
 * which ends the whole process - see that function's own comment. */
export const stopBot = () => send<BotStatus>("/api/bot/stop", "POST", undefined, "lifecycle", true);

/**
 * Ends the process, bot and dashboard together - the control page's "Shut
 * down" button, which confirms with "Shut down the bot AND the dashboard?".
 *
 * Explicitly NOT the "Stop bot" button sitting beside it: that is `stopBot`
 * above, which ends the bot and leaves the dashboard serving. This export
 * has already been pointed at the wrong control once, so the button it
 * belongs to is named here rather than described.
 */
export const shutdown = () => send<{ stopping: boolean }>("/api/shutdown", "POST", undefined, "lifecycle");

export const fetchAccount = () => getJson<AccountSnapshot>("/api/account", { cache: "no-store" });
export const fetchConcepts = () => getJson<ConceptCatalog>("/api/concepts");

/** Arms the read-only Home -> Settings -> Stats -> Home transaction. The scan
 *  loop walks it; this only returns the state the runner armed. A 409 means
 *  the runner refused (already running, paused, wrong screen) and a 503 that
 *  the reader it needs could not load - neither is queued for later. */
export const collectStats = () =>
  send<StatsCollection>("/api/account/collect", "POST", undefined, "lifecycle");

/** Arms one Home -> Missions -> claim -> Home walk. Same "arm now, scan loop
 *  walks it" contract as collectStats above: a 409 means another maintenance
 *  walk holds the menus (or the bot is not on a confirmed main menu), a 503
 *  means the OCR engine could not be built, and this backend advertises the
 *  route under the same `lifecycle` capability collectStats uses - there is
 *  no separate capability tag for claim walks. */
export const claimMissions = () =>
  send<ClaimSnapshot>("/api/missions/claim", "POST", undefined, "lifecycle");

/** Arms one Home -> Milestones -> Claim All -> Home walk. See claimMissions
 *  above for the shared contract. */
export const claimMilestones = () =>
  send<ClaimSnapshot>("/api/milestones/claim", "POST", undefined, "lifecycle");

/** Revision-aware Cards save; legacy fetchStrategy/saveStrategy remain unchanged. */
export async function fetchStrategyRevision(context: import("./cards").CardClientContext, name: string, signal?: AbortSignal) {
  const { cardRequest } = await import("./cards");
  return cardRequest<Strategy>(context, `/api/strategies/${encodeURIComponent(name)}`, {signal});
}
export async function saveStrategyRevision(context: import("./cards").CardClientContext, name: string, body: Strategy, etag: string, signal?: AbortSignal, cardsPreconditions?: import("./cards").CardPreconditions) {
  const { cardWrite } = await import("./cards");
  return cardWrite<Strategy>(context, `/api/strategies/${encodeURIComponent(name)}`, body, signal, "PUT", {"If-Match": etag, ...(cardsPreconditions ? {"X-Cards-Preconditions": JSON.stringify(cardsPreconditions)} : {})});
}
