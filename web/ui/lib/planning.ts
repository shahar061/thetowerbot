import type { ExportContext } from './gameExport';
import type { BuildRouteDocument } from './buildRoute';
import type { StrategyDefinition } from './strategyStudio';
export type PlanningSelection = { id: string; version: number };
export type PlanningRecommendation = { id: string; category: 'workshop'|'labs'|'cards'|'runs'|'ultimate_weapons'|'dissonance'|'perks'; priority: number; status: 'ready'|'review'|'blocked'|'complete'; title: string; reason: string; evidence: string[]; href: string };
export type AccountPlanning = { account_id: string; reason?: string;
 selected_strategy: { id: string; name: string; version: number; applied: boolean; baseline: BuildRouteDocument['baseline']; source_template: StrategyDefinition['source_template']; kind?: string } | null;
 strategies: {id: string; name: string; latest_version: number; versions: number[]}[];
 library_revision: number; recommendations: PlanningRecommendation[];
 perk_plan: {configured: boolean; priority: number[]; bans: number[]};
 perks: {index: number; name: string; pool: string}[] };
export async function fetchPlanning(context: ExportContext, selection?: PlanningSelection|null, signal?: AbortSignal): Promise<AccountPlanning> {
 if (!context.scope || !context.accountId) throw new Error('Select an account to view planning.');
 const query=selection ? `?${new URLSearchParams({strategy_id:selection.id,strategy_version:String(selection.version)})}` : '';
 const response=await fetch(`/api/account/planner${query}`,{cache:'no-store',signal,headers:{accept:'application/json','x-account-scope':context.scope,'x-expected-account-id':context.accountId}});
 const data=await response.json();
 if(!response.ok) throw new Error(typeof data.detail==='string'?data.detail:`Planning unavailable (${response.status})`);
 if(data.account_id!==context.accountId) throw new Error('Planning account changed; refresh selection.');
 return data as AccountPlanning;
}
