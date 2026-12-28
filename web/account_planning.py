"""Account-scoped selected-strategy advice. Reads never publish or execute plans."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import time
from typing import Any, Callable, Iterable, Mapping

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict

import db
import lab_catalog
import upgrades
from concepts import REGISTRY
from fleet import enhancements, workshop_preview
from fleet.build_route import EffectiveRoute, RouteBaseline, resolve_route
from fleet.build_route_eval import RouteFacts, evaluate_workshop
from fleet.build_route_preview_facts import load_preview_facts
from fleet.build_route_store import RouteUnavailable
from fleet.coin_share import LabCoinJar, jit_hold, workshop_ceiling, workshop_hold
from fleet.export_facts import apply_export, current_levels, read_export_workshop
from fleet.lab_facts import persisted_lab_facts
from fleet.resource_blocks import evaluate_lab_plan, legacy_lab_blocks
from game_export import _PERKS
from game_export_store import ExportStore
from strategy_service import StrategyService
from web.account_catalog import AccountChoice


def _recommendation(identity: str, category: str, title: str, reason: str, *,
                    status: str = "review", evidence: Iterable[str] = (),
                    href: str | None = None) -> dict[str, Any]:
    return {"id": identity, "category": category, "priority": 0, "status": status,
        "title": title, "reason": reason, "evidence": list(evidence),
        "href": href or {"ultimate_weapons": "/ultimate-weapons/", "dissonance": "/runs/",
                        "perks": "/perks/"}.get(category, f"/{category}/")}


def _blocks(items: Iterable[Mapping[str, Any]]) -> Iterable[Mapping[str, Any]]:
    for block in items:
        yield block
        for key in ("blocks", "then", "else", "goal", "children", "entries"):
            yield from _blocks(block.get(key, ()))


def _library_options(library: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"id": row["id"], "name": row["name"], "latest_version": row["version"],
             "versions": list(range(1, row["version"] + 1))}
            for row in [*library["templates"], *library["strategies"]]]


def _lab_hold(choice: AccountChoice, effective: EffectiveRoute, lab_plan: Any,
              wallet: int | None) -> tuple[int, bool]:
    """Coins the Workshop leaves for labs, and whether labs pause it altogether."""
    jar, paused = lab_plan.jar, False
    if effective.rules.coins.lab_share.mode == "just_in_time":
        jar, paused, _ = jit_hold(lab_plan.saving, wallet)
    elif effective.rules.coins.lab_share.mode == "total_pct":
        jar = LabCoinJar(choice.db_path.parent, choice.account_id or "", read_only=True).held_of_total(effective, wallet)
    elif effective.rules.coins.lab_share.mode == "labs_first":
        pending = [slot.next.price for slot in lab_plan.slots
                   if slot.next is not None and slot.next.price is not None
                   and slot.now.state == "idle"]
        paused = bool(pending and (wallet is None or min(pending) > wallet))
    return workshop_hold(effective, jar), paused


def _workshop_advice(choice: AccountChoice, root: Path, effective: EffectiveRoute,
                     lab_plan: Any, evidence: list[str]) -> list[dict[str, Any]]:
    snapshot = load_preview_facts(root, choice.db_path.parent, choice.instance or "",
                                  choice.account_id or "", choice.db_path).workshop
    facts = snapshot.facts
    fallback_status = "review"
    budget = ""
    if facts is not None:
        jar, paused = _lab_hold(choice, effective, lab_plan, facts.wallet_coins)
        facts = replace(facts, lab_coin_jar=jar)
        evaluation = evaluate_workshop(effective, facts, None)
        decision = evaluation.decision
        budget = (f"Lab reserve: {jar:,} coins; Workshop limit: "
                  f"{effective.rules.coins.workshop_spend_limit_pct}%. "
                  + (f"Available ceiling: {workshop_ceiling(effective, facts.wallet_coins, jar):,} coins."
                     if facts.wallet_coins is not None else "Wallet unknown."))
        if decision is not None and decision.item:
            price = (f"Price ({evaluation.trace.price_source}): {decision.price:,} coins."
                     if decision.price is not None else "Current price unknown.")
            reason = f"{decision.reason} {price} {budget}"
            if paused:
                reason = "Labs take priority before Workshop spending. " + reason
            status = "blocked" if paused or evaluation.status == "blocked" or decision.state in {
                "save", "wait_coins", "save_coins", "needs_operator"} else "review"
            return [_recommendation("workshop.next", "workshop", decision.item, reason,
                status=status, evidence=[*evidence, snapshot.source, evaluation.trace.reason,
                                         "Advisory preview; live purchase checks still required."])]
        missing = evaluation.trace.reason
        fallback_status = "blocked" if paused or evaluation.status == "blocked" else "review"
    else:
        missing = snapshot.reason or "Workshop evidence unavailable"
    ids = list(effective.workshop.priority_ids)
    for block in _blocks(effective.workshop.blocks):
        ids.extend([block["upgrade_id"]] if "upgrade_id" in block else block.get("upgrade_ids", ()))
    ids = list(dict.fromkeys(uid for uid in ids if uid not in effective.workshop.banned_upgrade_ids))
    # These are declared candidates, not a simulated pass through unknown conditions.
    if ids:
        return [_recommendation(f"workshop.candidate.{uid}", "workshop", upgrades.by_id(uid).name,
            f"Selected strategy candidate. {missing}. "
            + (f"Recorded price: {facts.prices[uid]:,} coins. "
               if facts is not None and type(facts.prices.get(uid)) is int else "Current price unknown. ")
            + budget + " Active block conditions and affordability need verification; lab reserves and spending limits apply.",
            status=fallback_status, evidence=evidence)
            for uid in ids[:4] if upgrades.by_id(uid) is not None]
    return [_recommendation("workshop.inspect", "workshop", "Inspect the selected Workshop policy",
        f"{missing}. A current price and level reading is needed to resolve the selected strategy's next purchase.",
        evidence=evidence)]


def _without_unread_running_labs(blocks: Iterable[Mapping[str, Any]],
                               unread: set[str]) -> tuple[dict[str, Any], ...]:
    """Exclude unknown current targets from this advisory copy before costing/JIT."""
    result = []
    for raw in blocks:
        block = dict(raw)
        if block.get("lab_id") in unread and block.get("type") in {None, "research"}:
            if block.get("type") == "research":
                result.append({"id": block["id"], "type": "wait"})
            continue
        if block.get("type") == "lab_pool":
            block["lab_ids"] = [identity for identity in block["lab_ids"] if identity not in unread]
            if not block["lab_ids"]:
                result.append({"id": block["id"], "type": "wait"})
                continue
        for key in ("children", "entries", "then", "else"):
            if key in block:
                block[key] = list(_without_unread_running_labs(block[key], unread))
        result.append(block)
    return tuple(result)


def _lab_plan(choice: AccountChoice, effective: EffectiveRoute, export: dict[str, Any], now: float) -> Any:
    wallet = export.get("wallet") or {}
    coins = wallet.get("coins")
    gems = wallet.get("gems")
    facts = persisted_lab_facts(choice.db_path.parent, choice.account_id or "", now=now,
        coins=int(coins) if type(coins) in (int, float) else None,
        gems=int(gems) if type(gems) in (int, float) else None, db_path=choice.db_path)
    labs = export.get("labs") or {}
    known = dict(facts.completed_levels or {})
    active = {row["id"] for row in labs.get("slots", []) if row.get("active") is True and row.get("id")}
    for row in labs.get("research", []):
        # ResearchLevel's meaning for a queued lab is not established by LabLevel.
        if row.get("id") and row["id"] not in active and type(row.get("level")) in (int, float):
            known[row["id"]] = max(known.get(row["id"], 0), int(row["level"]))
    slots = dict(facts.slots or {})
    stamp = export.get("exported_at")
    owned = labs.get("unlocked_raw")
    owned_floor = max((row["slot"] for row in labs.get("slots", [])
                       if row.get("active") is True and type(row.get("slot")) is int), default=0)
    if type(owned) is int:
        owned_floor = max(owned_floor, owned)
    owned_floor = max(owned_floor, facts.owned_floor or 0)
    for row in labs.get("slots", []):
        slot = row["slot"]
        if type(stamp) not in (int, float) or (slots.get(slot, {}).get("observed_at") or 0) > stamp:
            continue
        if slot <= owned_floor and row.get("active") in (True, False):
            slots[slot] = {"state": "researching" if row["active"] else "idle",
                "research_id": row.get("id"), "target_level": None,
                "expected_finish": row.get("completes_at"), "observed_at": stamp,
                "confirmed": False, "preview_only": True}
    waves = dict(facts.best_waves or {})
    for row in (export.get("tier_records") or {}).get("items", []):
        waves[row["tier"]] = max(waves.get(row["tier"], 0), row["best_wave"])
    facts = replace(facts, completed_levels=known, slots=slots, best_waves=waves, owned_floor=owned_floor or None,
                    best_tier_1_wave=waves.get(1), worker=choice.instance)
    unread = {row["research_id"] for row in slots.values() if row.get("state") == "researching"
              and row.get("research_id") and not (type(row.get("target_level")) is int and row["target_level"] >= 1)}
    if unread:
        blocks = (effective.labs.blocks if effective.labs.mode == "blocks"
                  else legacy_lab_blocks(effective.labs.steps))
        effective = replace(effective, labs=replace(effective.labs, mode="blocks",
            blocks=_without_unread_running_labs(blocks, unread)))
    plan = evaluate_lab_plan(effective, facts)
    observed_slots = []
    for slot in plan.slots:
        record = slots.get(slot.slot, {})
        identity = record.get("research_id") if record.get("state") == "researching" else None
        # A reporting identity survives even when the executable lab catalog lacks it.
        current = replace(slot.now, research_id=identity) if identity else slot.now
        why = (*slot.why, "Current research target level is unverified; its next level is excluded from advice and savings.") \
            if identity in unread else slot.why
        observed_slots.append(replace(slot, now=current, why=why))
    return replace(plan, slots=tuple(observed_slots))


def _labs_advice(plan: Any, effective: EffectiveRoute, evidence: list[str]) -> list[dict[str, Any]]:
    result = []
    for slot in plan.slots:
        if slot.next is None:
            continue
        target = slot.next
        cost = f"Catalog cost: {target.price:,} coins." if target.price is not None else "Next level price unknown."
        status = "blocked" if slot.covered is False or slot.now.state == "locked" else "review"
        result.append(_recommendation(f"labs.slot.{slot.slot}", "labs",
            f"Slot {slot.slot}: {target.name}" + (f" → level {target.level}" if target.level is not None else ""),
            " ".join([*slot.why, cost, "Persisted/exported research is advisory; verify the live slot before starting."]),
            status=status, evidence=evidence))
    if result:
        return result
    declared = list(_blocks(effective.labs.blocks))
    ids = list(dict.fromkeys(block["lab_id"] for block in declared if "lab_id" in block))
    if effective.labs.mode == "steps" and effective.labs.slot1_research == "game_speed":
        ids.insert(0, "labs.game-speed")
    return [_recommendation("labs.inspect", "labs", "Review next research",
        ("Selected priorities: " + ", ".join(lab_catalog.lab(uid).name for uid in ids[:5]
                                              if lab_catalog.lab(uid) is not None) + ". " if ids else "")
        + "No next research could be verified from the selected strategy and known slot, level, unlock and price evidence.",
        evidence=[*evidence, *(why for slot in plan.slots for why in slot.why)][:12])]


def _cards_advice(baseline: RouteBaseline, export: dict[str, Any], evidence: list[str]) -> list[dict[str, Any]]:
    program = baseline.cards
    cards = export.get("cards") or {}
    items = {row.get("id"): row for row in cards.get("items", []) if row.get("id")}
    if program is None or not program.goals:
        return [_recommendation("cards.configure", "cards", "Choose a Cards goal",
            "The selected strategy has no Cards acquisition or slot goal. Add a goal to define what comes next.",
            evidence=evidence, href="/strategy/")]
    for goal in program.goals:
        if goal.kind == "slots":
            capacity = cards.get("slots")
            if type(capacity) in (int, float) and capacity >= goal.capacity:
                continue
            title = f"Reach {goal.capacity} card slots"
            detail = f"Observed slots: {capacity if capacity is not None else 'unknown'}."
        else:
            missing = []
            for target in goal.targets:
                row = items.get(target.card_id) or {}
                met = row.get("unlocked") is True and (target.min_level is None or
                    (type(row.get("level")) in (int, float) and row["level"] >= target.min_level))
                if not met:
                    concept = REGISTRY.by_id(target.card_id)
                    missing.append((concept.name if concept else target.card_id)
                                   + (f" level {target.min_level}" if target.min_level else ""))
            if not missing:
                continue
            title = "Work toward " + ", ".join(missing)
            detail = "Card packs are random; the next purchase cannot guarantee a named card."
        return [_recommendation(f"cards.goal.{goal.id}", "cards", title,
            f"First unmet goal in the selected strategy. {detail} Program gem cap: {program.gem_cap}; "
            f"keep {baseline.rules.gems.keep} gems. Current pack/slot price and remaining budget need a live quote; "
            "the selected gem lane may prioritize lab slots first.", evidence=evidence)]
    return [_recommendation("cards.complete", "cards", "Recorded Cards goals reached",
        "Exported collection meets the selected goals. Live inventory is still required before applying a loadout.",
        status="complete", evidence=evidence)]


def _other_advice(baseline: RouteBaseline, export: dict[str, Any], evidence: list[str]) -> list[dict[str, Any]]:
    uw = export.get("ultimate_weapons") or {}
    owned = [row for row in uw.get("items", []) if row.get("owned") is True]
    unlocked = [row for row in owned if (row.get("plus") or {}).get("unlocked") is True]
    plus_known = bool(uw.get("items")) and all((row.get("plus") or {}).get("unlocked") is not None
                                              for row in uw["items"])
    uw_reason = (f"Owned weapons: {', '.join(row.get('name') or 'Unknown weapon' for row in owned)}. "
                 if owned else "No permanently owned weapon is established by the export. ")
    uw_reason += ("No UW+ unlock is observed. " if plus_known and not unlocked else "")
    uw_reason += ("The selected strategy has no UW/UW+ upgrade goal; current offers, stone prices and verified "
                  "unlock requirements are missing, so no next stone purchase is ranked.")
    result = [_recommendation("ultimate_weapons.review", "ultimate_weapons", "Review UW+ progression",
        uw_reason, status="blocked" if plus_known and not unlocked else "review", evidence=evidence)]
    dissonance = export.get("dissonance") or {}
    state = ("A Dissonance attempt is active. " if dissonance.get("active") is True else
             "No Dissonance attempt is active in this observation. " if dissonance.get("active") is False else
             "Dissonance activity is unknown. ")
    result.append(_recommendation("dissonance.review", "dissonance", "Review the next Dissonance attempt",
        state + "The selected strategy has no Dissonance objective. Verified eligibility, mode restrictions, "
        "target thresholds and reward rules are needed before recommending a run; boost arrays alone do not establish them.",
        evidence=evidence))
    if baseline.tier_promotion.waves:
        records = export.get("tier_records") or {}
        bests = {row["tier"]: row["best_wave"] for row in records.get("items", [])} if (
            records.get("mapping_verified") is True and records.get("source") == "HighestWaveThisTier") else {}
        pending = [(tier, wave) for tier, wave in baseline.tier_promotion.waves
                   if bests.get(tier) is None or bests[tier] < wave]
        if pending:
            tier, wave = pending[0]
            unknown = bests.get(tier) is None
            result.append(_recommendation("runs.progress", "runs",
                f"Tier {tier}: {'verify configured target' if unknown else 'work toward'} wave {wave}",
                ("Current best is unknown; this is a configured policy target, not a verified deficit. " if unknown else
                 f"Observed best is wave {bests[tier]}; earlier configured thresholds are reached. ")
                + "Review run setup before changing tiers; this is not a measured farming optimum.", evidence=evidence))
        else:
            result.append(_recommendation("runs.progress", "runs", "Configured tier thresholds reached",
                "Recorded in-game bests meet every promotion threshold in the selected strategy. "
                "No unmet tier target is configured.", status="complete", evidence=evidence))
    else:
        result.append(_recommendation("runs.configure", "runs", "Follow the current run setup",
            "The selected strategy declares no tier-promotion threshold. Choose a run objective in Strategy Studio; "
            "there is no evidence-backed reason here to change farming tier.", evidence=evidence, href="/strategy/"))
    return result


def planner_snapshot(choice: AccountChoice | None, root: Path | None, service: StrategyService | None,
                     strategy_id: str | None, strategy_version: int | None) -> dict[str, Any]:
    """Read one selected baseline and account; no route resolution can substitute another plan."""
    catalog = [{key: row[key] for key in ("index", "name", "pool")} for row in _PERKS.values()]
    result: dict[str, Any] = {"account_id": choice.account_id if choice else None,
        "selected_strategy": None, "strategies": [], "library_revision": 0,
        "recommendations": [], "perk_plan": {"configured": False, "priority": [], "bans": []},
        "perks": catalog}
    if strategy_version is not None and strategy_id is None:
        raise HTTPException(422, "strategy_version_requires_strategy_id")
    if choice is None or choice.kind != "worker" or not choice.account_id:
        return {**result, "reason": "select_registered_account"}
    if db.bound_account(choice.db_path) != choice.account_id:
        raise HTTPException(409, "selected_account_changed")
    if service is None or root is None:
        return {**result, "reason": "strategy_library_unavailable"}
    library = service.library()
    result.update(strategies=_library_options(library), library_revision=library["revision"])
    route = service.assignment_store.read()
    assigned = route.assignments.get(choice.instance or "")
    if assigned is not None and assigned.account_id != choice.account_id:
        assigned = None
    if strategy_id is None:
        if assigned is None:
            return {**result, "reason": "select_strategy"}
        selected = {"id": assigned.strategy_id, "name": assigned.strategy_name,
                    "version": assigned.strategy_version, "baseline": assigned.baseline.to_dict(),
                    "kind": assigned.kind, "source_template": "scratch"}
        try:
            selected["source_template"] = service.library_store.version(
                assigned.strategy_id, assigned.strategy_version)["source_template"]
        except (ValueError, RouteUnavailable):
            pass  # The assigned immutable snapshot remains usable without its old library entry.
    else:
        latest = next((row for row in result["strategies"] if row["id"] == strategy_id), None)
        if latest is None:
            raise HTTPException(404, "strategy_not_found")
        try:
            selected = service.library_store.version(strategy_id, strategy_version or latest["latest_version"])
        except ValueError as exc:
            raise HTTPException(404, "strategy_version_not_found") from exc
    baseline = RouteBaseline.from_dict(selected["baseline"])
    result["selected_strategy"] = {key: selected[key] for key in
                                  ("id", "name", "version", "baseline", "source_template")}
    result["selected_strategy"]["kind"] = selected.get("kind", "native")
    result["selected_strategy"]["applied"] = bool(assigned and
        (assigned.strategy_id, assigned.strategy_version) == (selected["id"], selected["version"]))
    if baseline.perks is not None:
        result["perk_plan"] = {"configured": True, **baseline.perks.to_dict()}
    if selected.get("kind") == "legacy":
        result["recommendations"] = [_recommendation("strategy.legacy", "workshop", "Review the imported profile",
            "This saved version preserves legacy profile rules; its compatibility baseline is not the profile's "
            "executable policy. Convert it to a native strategy before using cross-resource planning.", href="/strategy/")]
        return result
    effective = EffectiveRoute(route.revision, baseline.workshop, baseline.battle, baseline.gems,
        baseline.labs, "selected_preview", baseline.rules, baseline.cards, baseline.tournament)
    override = route.overrides.get(choice.instance or "")
    if override and override.account_id == choice.account_id and override.lab_share is not None:
        effective = replace(effective, rules=replace(effective.rules,
            coins=replace(effective.rules.coins, lab_share=override.lab_share)))
    export = ExportStore(choice.db_path, choice.account_id).projection()
    evidence = [f"Selected strategy: {selected['name']} v{selected['version']}.",
        f"Official export: {export.get('exported_at') or 'unavailable'}; "
        f"{'stale' if export.get('stale') else 'recorded, advisory only'}."]
    plan = _lab_plan(choice, effective, export, time.time())
    recommendations = [*_workshop_advice(choice, root, effective, plan, evidence),
        *_labs_advice(plan, effective, evidence), *_cards_advice(baseline, export, evidence),
        *_other_advice(baseline, export, evidence)]
    recommendations.append(_recommendation("perks.configure", "perks", "Review desired perk preferences",
        "Saved priority and bans belong to this strategy version. Saving them does not change game preferences or "
        "automatic perk picking." if baseline.perks else
        "This strategy has no desired perk priority or bans. Configure preferences separately from observed in-game settings.",
        evidence=evidence))
    result["recommendations"] = [{**row, "priority": position}
                                 for position, row in enumerate(recommendations, 1)]
    return result


def workshop_snapshot(choice: AccountChoice | None, root: Path | None, service: StrategyService | None,
                      limit: int, draft: RouteBaseline | None = None) -> dict[str, Any]:
    """Every Workshop level and price, and what the running strategy would buy next.

    With a `draft`, what that strategy would buy instead. It is neither saved nor assigned.
    """
    now = time.time()
    result: dict[str, Any] = {"observed_at": None, "wallet": None, "kept": None, "paused": False,
                              "upgrades": [], "next": None, "reason": None, "enhancements": None}
    if choice is None or choice.kind != "worker" or not choice.account_id:
        return {**result, "reason": "select_registered_account"}
    if db.bound_account(choice.db_path) != choice.account_id:
        raise HTTPException(409, "selected_account_changed")
    result["enhancements"] = enhancements.progress(choice.db_path, choice.account_id)
    if service is None or root is None:
        return {**result, "reason": "strategy_library_unavailable"}
    facts = load_preview_facts(root, choice.db_path.parent, choice.instance or "", choice.account_id,
                               choice.db_path).workshop.facts
    if facts is None:
        # The game's own file can still tell levels, prices and coins.
        facts = RouteFacts(choice.account_id, choice.instance or "", "main_menu", None, now)
    exported = read_export_workshop(choice.db_path, choice.account_id, now=now)
    if exported is not None:
        facts = apply_export(facts, exported, choice.db_path, maxed_at={})
    levels = current_levels(exported, choice.db_path) if exported is not None else {}
    listing = workshop_preview.rows(facts, levels, exported.exported_at if exported is not None else 0)
    result.update(observed_at=facts.observed_at, wallet=facts.wallet_coins, upgrades=listing)
    if facts.observed_at is None:
        return {**result, "reason": "workshop_not_read"}
    route = service.assignment_store.read()
    assigned = route.assignments.get(choice.instance or "")
    if draft is not None:
        effective = EffectiveRoute(route.revision, draft.workshop, draft.battle, draft.gems, draft.labs,
                                   "draft", draft.rules, draft.cards, draft.tournament)
    elif assigned is None or assigned.account_id != choice.account_id or assigned.kind != "native":
        return {**result, "reason": "no_library_strategy"}
    else:
        effective = resolve_route(route, choice.instance or "", choice.account_id)
    export = ExportStore(choice.db_path, choice.account_id).projection()
    kept, paused = _lab_hold(choice, effective, _lab_plan(choice, effective, export, now), facts.wallet_coins)
    # The forecast is about the readings, however old: `observed_at` says when.
    facts = replace(facts, now=facts.observed_at, lab_coin_jar=kept, prices={
        **facts.prices, **{row["id"]: row["price"] for row in listing if row["price"] is not None}})
    result.update(kept=kept, paused=paused,
                  next=workshop_preview.next_buys(effective, facts, levels, limit))
    return result


class WorkshopDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    baseline: dict[str, Any]


def register_account_planning_routes(app: FastAPI, *,
        selected: Callable[[Request], AccountChoice | None],
        fleet_root: Callable[[], Path | None], strategy_service: StrategyService | None) -> None:
    @app.get("/api/account/planner")
    async def planner(request: Request, strategy_id: str | None = Query(default=None, min_length=1, max_length=128),
                      strategy_version: int | None = Query(default=None, ge=1)) -> dict[str, Any]:
        choice = await run_in_threadpool(selected, request)
        try:
            result = await run_in_threadpool(planner_snapshot, choice, fleet_root(), strategy_service,
                                            strategy_id, strategy_version)
        except RouteUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if await run_in_threadpool(selected, request) != choice:
            raise HTTPException(409, "selected_account_changed")
        return result

    async def forecast(request: Request, limit: int, draft: RouteBaseline | None = None) -> dict[str, Any]:
        choice = await run_in_threadpool(selected, request)
        try:
            result = await run_in_threadpool(workshop_snapshot, choice, fleet_root(), strategy_service, limit, draft)
        except RouteUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if await run_in_threadpool(selected, request) != choice:
            raise HTTPException(409, "selected_account_changed")
        return result

    @app.get("/api/account/workshop")
    async def workshop(request: Request, limit: int = Query(default=300, ge=1, le=workshop_preview.MAX_BUYS)) -> dict[str, Any]:
        return await forecast(request, limit)

    @app.post("/api/account/workshop/draft")
    async def workshop_draft(request: Request, body: WorkshopDraft,
                             limit: int = Query(default=300, ge=1, le=workshop_preview.MAX_BUYS)) -> dict[str, Any]:
        """What a strategy that is not saved would buy next. Changes nothing."""
        try:
            draft = RouteBaseline.from_dict(body.baseline)
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(422, str(exc)) from None
        return await forecast(request, limit, draft)
