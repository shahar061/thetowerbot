import type { CardProgram, CardAssignmentState } from "./cards";
import type { StrategyAssignment, StrategyBlock } from "./strategyStudio";
import type { GemBlock, LabBlock, LabShareMode, RouteRules } from "./labs";

export type BlockStep = {
  block_id: string;
  label: string | null;
  kind: string;
  outcome: "done" | "skipped" | "matched" | "not_reached";
  note: string;
  depth: number;
};

export type CandidateRow = {
  upgrade_id: string;
  name: string;
  category: string;
  price: number | null;
  weight: number | null;
  odds: number | null;
  score: number | null;
  chosen: boolean;
};

export type RouteTrace = {
  matched_rule_id: string;
  reason: string;
  evidence_age_seconds: number | null;
  price_source: string;
  variant: string | null;
  rejected: string[];
  spend_ceiling: number | null;
  branch_id: string | null;
  phase_id: string | null;
  phase_state: "active" | "waiting" | "complete" | "blocked" | null;
  next_phase_id: string | null;
  transition_reason: string | null;
  eligible_odds: Record<string, number>;
  draw_gate: number | null;
  steps?: BlockStep[];
  candidates?: CandidateRow[];
  selection?: "weighted" | "value" | "priority" | "cheapest" | "unlock" | null;
  draw_seed?: string | null;
  draw_roll?: number | null;
};

export type RouteDecision = {
  account_id: string;
  stage: string;
  state: string;
  upgrade_id: string | null;
  item: string | null;
  category: string | null;
  price: number | null;
  wallet_coins: number | null;
  battle_cash?: number | null;
  reason: string;
};

export type ResourceStep = { action: string; status: "supported" | "planned" | "blocked" | "unknown"; reason: string };
export type ResourceEvaluation = { account_id: string; revision: number;
  observed_at: number; gem_step: ResourceStep; lab_step: ResourceStep };

export type RouteEvaluation = {
  account_id: string;
  revision: number | null;
  status: "observed" | "projected" | "blocked" | "unknown";
  decision: RouteDecision | null;
  trace: RouteTrace;
  evidence_at: number | null;
};

export type WorkshopPlanBudget = {
  wallet: number | null;
  jar: number;
  jar_kind: "lab_jar" | "jit_hold";
  lab_share_mode: string;
  spend_limit_pct: number;
  ceiling: number | null;
};

export type WorkshopPlanRecord = {
  id?: string;
  selected_at?: number;
  account_id: string;
  revision: number;
  written_at: number;
  strategy: { id: string | null; name: string; mode: string };
  budget: WorkshopPlanBudget;
  evaluation: RouteEvaluation;
  override: "workshop_paused" | "tutorial" | null;
  upgrade_names: Record<string, string>;
};

export type WorkshopSelection = {
  id: string;
  selected_at: number;
  purchased_at: number | null;
  upgrade_id: string | null;
  name: string;
  score: number | null;
  weight: number | null;
  odds: number | null;
  selection: string | null;
  outcome: string;
  price: number | null;
  reason: string | null;
  plan: WorkshopPlanRecord | null;
};

export type WorkshopPlanResponse = {
  plan: WorkshopPlanRecord | null;
  history?: WorkshopSelection[];
  age_seconds?: number | null;
  current_revision?: number | null;
  stale?: boolean;
};

export type BuildRouteDocument = {
  schema: 1;
  revision: number;
  authored_at: number | null;
  baseline: {
    tournament?: import("./types").TournamentConfig;
    tier_promotion?: Record<string, number>;
    workshop: {
      id: string;
      mode: "legacy_planner" | "priorities" | "blocks";
      blocks?: StrategyBlock[];
      priority_ids: string[];
      banned_upgrade_ids: string[];
      coin_spend_limit_pct: number;
      draw_chance_pct: number;
      weights: Record<string, number>;
    };
    battle: { mode: "legacy_policy" | "phases" | "blocks"; blocks?: StrategyBlock[]; branches: {
      id: string; min_best_tier_1_wave: number | null; phases: {
        id: string; start_wave: number; end_wave: number | null; priority_ids: string[];
        cash_spend_limit_pct: number; draw_chance_pct: number; weights: Record<string, number>;
        emergency_survival: boolean;
      }[];
    }[] };
    gems: { lab_slot2_reserve: number; spend_limit_pct: number; steps: string[]; mode?: "steps" | "blocks"; blocks?: GemBlock[] };
    labs: { slot1_research: string; steps: string[]; mode?: "steps" | "blocks"; blocks?: LabBlock[] };
    rules?: RouteRules;
    cards?: CardProgram | null;
    perks?: { priority: number[]; bans: number[] } | null;
  };
  overrides: Record<string, { account_id: string; patches: Record<string, Record<string, unknown>>;
    lab_share?: { mode: LabShareMode; pct: number } }>;
  dependencies: Record<string, string[]>;
  assignments?: Record<string, StrategyAssignment>;
  card_assignments?: Record<string, Omit<CardAssignmentState, "status" | "applied_revision">>;
};

export type BuildRouteRevisions = { revisions: BuildRouteDocument[] };

export type BuildRouteRebindPreview = { worker: string; old_account_id: string;
  new_account_id: string; patched_rules: string[];
  old_effective: BuildRouteDocument["baseline"] & { override_state: string };
  new_effective: BuildRouteDocument["baseline"] & { override_state: string } };

export type BuildRoutePreview = {
  saved_revision: number;
  proposed_revision: number;
  members: { worker: string; account_id: string;
    current: RouteEvaluation; proposed: RouteEvaluation;
    current_battle?: RouteEvaluation; proposed_battle?: RouteEvaluation;
    current_resources?: { gem_step: ResourceStep; lab_step: ResourceStep };
    proposed_resources?: { gem_step: ResourceStep; lab_step: ResourceStep };
    evidence?: Record<"workshop" | "battle" | "resources", {
      source: string; observed_at: number | null; reason: string | null;
      status: "verified" | "stale" | "unknown";
    }> }[];
};
