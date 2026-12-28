import type { BuildRouteDocument } from "./buildRoute";

export type SpendingLane = "workshop" | "battle" | "gems" | "labs" | "cards";
export type ProgramLane = "workshop" | "battle";
export type LevelCap = { base: number; per_level_of?: string; step?: number };
type BlockBase = { id: string; label?: string };
export type WaveRelative = { pct: number; floor: number; cap: number };
export type StrategyBlock =
  | (BlockBase & { type: "native"; policy: "opening" | "turtle"; phase: "starter" | "economy" | "objectives" | "fallback" | "battle" })
  | (BlockBase & { type: "buy"; upgrade_id: string })
  | (BlockBase & { type: "unlock"; upgrade_ids: string[]; max_price?: number; hold?: boolean })
  | (BlockBase & { type: "pool"; upgrade_ids: string[]; selection: "priority" | "weighted" | "cheapest" | "value"; weights?: Record<string, number>;
      discount_pct?: number; reference_upgrade_id?: string; max_purchases?: number; count_scope?: "account" | "run";
      decay_pct?: number; weight_floor?: number; targets?: Record<string, number>; level_caps?: Record<string, LevelCap>;
      stop_levels?: Record<string, number>; price_cap?: number; wallet_share_pct?: number; hold_until_capped?: boolean; price_source?: "observed" | "model";
      batch_size?: number; max_price_premium_pct?: number })
  | (BlockBase & { type: "condition"; field: "best_tier_1_wave" | "wave" | "wallet" | "upgrade_value" | "def_abs_coverage" | "battle_health_pct";
      op: "gte" | "lte" | "gt" | "lt"; value?: number; relative?: WaveRelative; upgrade_id?: string; then: StrategyBlock[]; else: StrategyBlock[] })
  | (BlockBase & { type: "fallback"; blocks: StrategyBlock[] })
  | (BlockBase & { type: "budget"; metric: "utility_spent"; target: number; ceiling: number; blocks: StrategyBlock[] })
  | (BlockBase & { type: "save_for"; goal: StrategyBlock[]; hold?: boolean })
  | (BlockBase & { type: "while_saving"; upgrade_id?: string; blocks: StrategyBlock[] })
  | (BlockBase & { type: "wait" });

export type StrategyDefinition = {
  id: string; name: string; version: number; source_template: "opening" | "turtle" | "labs_gems" | "scratch"; builtin: boolean;
  baseline: BuildRouteDocument["baseline"];
  kind?: "native" | "legacy";
  legacy_snapshot?: { schema_version: number; profile: string; source_revision: string; strategy: Record<string, unknown> };
};
export type StrategyLibrary = { revision: number; templates: StrategyDefinition[]; strategies: StrategyDefinition[] };
export type StrategyAssignment = { account_id: string; strategy_id: string; strategy_version: number; strategy_name: string;
  baseline: BuildRouteDocument["baseline"]; kind?: "native" | "legacy";
  legacy_snapshot?: StrategyDefinition["legacy_snapshot"] };
// Strategy ledger: derived server-side from route revisions and saved versions.
export type StrategyLedgerPin = { strategy_id: string; strategy_version: number; strategy_name: string };
export type StrategyLedgerEntry =
  | { kind: "assigned" | "reassigned" | "unassigned"; at: number; route_revision: number; actor: string;
      worker: string; account_id: string; before: StrategyLedgerPin | null; after: StrategyLedgerPin | null }
  | { kind: "saved"; at: number; strategy_id: string; strategy_name: string; strategy_version: number;
      source_template: string };
export type StrategyLedger = { entries: StrategyLedgerEntry[] };
export type SaveStrategyInput ={ name: string; source_template: StrategyDefinition["source_template"]; baseline: BuildRouteDocument["baseline"]; strategy_id?: string };
export type StrategyWorker = { name: string; account_id?: string | null; hidden?: boolean };
