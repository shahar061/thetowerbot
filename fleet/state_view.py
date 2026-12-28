"""The Fleet State page: one live column per emulator account.

Every `build_*` function takes plain values - a revision's JSON, ledger rows
SQL has already bounded or summed, a worker's /api/status dict - and returns
a JSON-safe dict, so each one is tested on literals without a live worker. A
value nobody observed is None, never 0 and never a guess.
"""

from __future__ import annotations

import http.client
import json
import logging
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from urllib.request import urlopen

import cards
import lab_catalog
import upgrades
import workshop_levels
import workshop_unlocks
from account_state import completed_lab_level
from concepts import REGISTRY
from currencies import currency_overview
from fleet.build_route import EffectiveRoute, RouteDocument, resolve_route
from fleet.build_route_eval import RouteFacts, evaluate_workshop
from fleet.coin_share import LabCoinJar, kept_coins, share_of_total, workshop_ceiling, workshop_limit_pct
from fleet.reroll_lifetime import read_lifetime
from fleet.state_records import ForeignDatabase, read_records
from fleet.workshop_replay import WorkshopEvidence
from runtime_records import RuntimeRecords, RuntimeRecordsError

logger = logging.getLogger(__name__)

CATEGORIES = ("attack", "defense", "utility")
RECENT_LIMIT = 30
STATUS_TIMEOUT = .2
MAX_WORKERS = 8


def iso(ts: float | None) -> str | None:
    """Epoch seconds as an ISO-8601 UTC string, or None."""
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def _category(value: object) -> str | None:
    lowered = value.lower() if isinstance(value, str) else ""
    return lowered if lowered in CATEGORIES else None


def _resolve(item: object, category: object) -> upgrades.Upgrade | None:
    """A ledger row's upgrade: its item is an id or the name the game showed."""
    if not isinstance(item, str) or not item:
        return None
    return upgrades.by_id(item) or upgrades.resolve(item, category if isinstance(category, str) else None)


def category_totals(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Sum of known levels per Workshop tab; unseen and unmatched rows add nothing."""
    totals = dict.fromkeys(CATEGORIES, 0)
    for row in rows:
        category = _category(row.get("category"))
        level = row.get("level_min")
        if category is None or row.get("status") in ("unseen", "unmatched") or level is None:
            continue
        totals[category] += int(level)
    return totals


def invested_coins(upgrade_id: str, level: int | None) -> int | None:
    """Coins the ladder charges to reach `level`: the sum of its first `level` rungs."""
    ladder = workshop_levels.ladders().get(upgrade_id)
    if ladder is None or level is None or level < 0:
        return None
    rungs = ladder.next_coins[:min(level, ladder.max_level)]
    if any(rung is None for rung in rungs):
        return None
    return sum(rungs)  # type: ignore[arg-type]


def bot_spent(rows: Iterable[tuple[Any, Any, Any]]) -> dict[str, int]:
    """Coins the bot provably spent per upgrade, from (item, category, coins) sums."""
    spent: dict[str, int] = {}
    for item, category, coins in rows:
        upgrade = _resolve(item, category)
        if upgrade is None or coins is None:
            continue
        spent[upgrade.id] = spent.get(upgrade.id, 0) + int(coins)
    return spent


def owned_unlocks(revision: Mapping[str, Any] | None, rows_by_id: Mapping[str, Mapping[str, Any]],
                  bought: set[str]) -> set[str]:
    """Unlock tiles this account owns.

    Owned when the revision records it, when the bot bought it, or when any
    row it grants has been read - a granted row is only drawn once unlocked.
    """
    explicit = {"unlock_" + fact["concept_id"].removeprefix("unlocks.")
                for fact in (revision or {}).get("unlocks") or ()
                if isinstance(fact, Mapping) and isinstance(fact.get("concept_id"), str)
                and fact["concept_id"].startswith("unlocks.")
                and fact.get("status") == "verified" and fact.get("value") is True}
    return workshop_unlocks.owned_groups(
        visible_ids=(uid for uid, row in rows_by_id.items()
                     if row.get("status") in ("exact", "ambiguous", "maxed", "unmatched")),
        purchased_ids=bought, explicit_unlocks=explicit)


def next_unlock(category: str, owned: set[str]) -> dict[str, Any] | None:
    """The first unowned unlock tile of a tab, in the game's order; None when all are owned."""
    group = workshop_unlocks.next_group(category, owned)
    return ({"id": group.id, "name": group.name, "cost": group.cost,
             "upgrade_ids": list(group.upgrade_ids)} if group else None)


def workshop_recent(rows: Iterable[Mapping[str, Any]], limit: int = RECENT_LIMIT) -> list[dict[str, Any]]:
    """Newest-first Workshop buys. The ledger does not record the level bought."""
    recent: list[dict[str, Any]] = []
    for row in rows:
        if len(recent) >= limit:
            break
        upgrade = _resolve(row.get("item"), row.get("category"))
        recent.append({
            "ts": iso(row.get("ts")),
            "id": upgrade.id if upgrade else None,
            "name": upgrade.name if upgrade else str(row.get("item") or "?"),
            "category": _category(upgrade.category if upgrade else row.get("category")),
            "level": None,
            "price": row.get("price"),
        })
    return recent


def build_workshop(revision: Mapping[str, Any] | None,
                   spent_rows: Iterable[tuple[Any, Any, Any]],
                   recent_rows: Iterable[Mapping[str, Any]],
                   evidence: WorkshopEvidence | None = None) -> dict[str, Any]:
    """The Workshop section: per-tab totals, skills, next unlock and recent buys."""
    spent_rows = list(spent_rows)
    rows = workshop_levels.workshop_state((revision or {}).get("workshop_stats"))
    rows_by_id = {row["id"]: row for row in rows}
    spent = bot_spent(spent_rows)
    bought = {upgrade.id for item, category, _ in spent_rows
              if (upgrade := _resolve(item, category)) is not None}
    owned = owned_unlocks(revision, rows_by_id, bought)
    level_sources: dict[str, str | None] = {}
    for row in rows:
        uid = row["id"]
        level_sources[uid] = "observed" if row["level_min"] is not None else None
        if evidence is None:
            continue
        if evidence.actions.stale(uid, row["observed_at"]):
            row.update(status="unknown", level_min=None, level_max=None, next_coins=None)
            level_sources[uid] = None
        elif row["level_min"] is not None and (count := evidence.actions.level_purchases.get(uid, 0)):
            lower, upper = row["level_min"] + count, min(row["level_max"] + count, row["max_level"])
            if lower > upper:
                row.update(status="unknown", level_min=None, level_max=None, next_coins=None)
                level_sources[uid] = None
            else:
                row.update(level_min=lower, level_max=upper,
                           status="maxed" if lower == row["max_level"] else
                               "exact" if lower == upper else "ambiguous",
                           next_coins=workshop_levels.ladders()[uid].next_coins[lower])
                level_sources[uid] = "confirmed_actions"
    categories: dict[str, Any] = {}
    for category in CATEGORIES:
        upcoming = next_unlock(category, owned)
        skills = []
        for row in rows:
            if row["category"].lower() != category:
                continue
            uid = row["id"]
            gate = workshop_unlocks.gate_for(uid)
            locked = gate is not None and gate.id not in owned
            quote = evidence.quotes.get(uid) if evidence else None
            cost = quote.price if quote else row["next_coins"]
            cost_source = quote.source if quote else "stat_ladder" if cost is not None else None
            # A missing replayed quote may be invalidated or use a changed
            # modifier. An older OCR stat must not resurrect its base price.
            if locked or (evidence and uid in evidence.quote_ids and quote is None):
                cost, cost_source = None, None
            skills.append({
                "id": uid, "name": row["name"], "level": row["level_min"],
                "level_min": row["level_min"], "level_max": row["level_max"],
                "max_level": row["max_level"], "level_source": level_sources[uid],
                "invested": invested_coins(uid, row["level_min"]),
                "bot_spent": spent.get(uid, 0),
                "next_cost": cost, "next_cost_source": cost_source, "status": row["status"],
                "locked": locked, "unlock_id": gate.id if gate else None,
                "next_unlock": bool(locked and upcoming and uid in upcoming["upgrade_ids"]),
            })
        categories[category] = {"unlocked": sum(not skill["locked"] for skill in skills),
                                "total": len(skills), "skills": skills,
                                "next_unlock": upcoming}
    return {"totals": category_totals(rows), "categories": categories,
            "recent": workshop_recent(recent_rows)}


def _whole(value: object) -> int | None:
    return value if type(value) is int else None


def _number(value: object) -> float | int | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def build_bot(status: Mapping[str, Any] | None) -> dict[str, Any]:
    """Screen, current activity ("Now") and whether a battle is live."""
    if status is None:
        return {"screen": None, "now": None, "live": False}
    screen = status.get("screen") if isinstance(status.get("screen"), str) else None
    activity = status.get("activity")
    now = activity.get("label") if isinstance(activity, Mapping) else None
    return {"screen": screen, "now": now if isinstance(now, str) else None,
            "live": screen == "IN_RUN"}


def build_decision(raw: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The autopilot's latest decision. It carries no price, so `cost` stays None."""
    if not isinstance(raw, Mapping) or not isinstance(raw.get("phase"), str):
        return None
    upgrade_id = raw.get("upgrade_id") if isinstance(raw.get("upgrade_id"), str) else None
    upgrade = upgrades.by_id(upgrade_id) if upgrade_id else None
    return {"phase": raw["phase"], "reason": str(raw.get("reason") or ""),
            "upgrade_id": upgrade_id,
            "category": _category(upgrade.category) if upgrade else None,
            "name": upgrade.name if upgrade else None, "cost": None}


def build_battle(status: Mapping[str, Any] | None, tier: int | None,
                 best_waves: Mapping[int, int]) -> dict[str, Any] | None:
    """The live battle HUD, or None when the worker is not in a run."""
    if status is None or status.get("screen") != "IN_RUN":
        return None
    run = status.get("run") if isinstance(status.get("run"), Mapping) else {}
    return {"tier": tier, "wave": _whole(status.get("wave")),
            "cash": _number(status.get("wallet")), "elapsed_s": _number(run.get("elapsed")),
            "best_wave": best_waves.get(tier) if tier is not None else None}


def build_best_wave(best_waves: Mapping[int, int]) -> dict[str, Any] | None:
    """The highest wave any finished run reached, with its tier; a tie goes to the higher tier."""
    if not best_waves:
        return None
    tier, wave = max(best_waves.items(), key=lambda pair: (pair[1], pair[0]))
    return {"wave": wave, "tier": tier}


def build_strategy(assignment: object, account_id: str) -> dict[str, Any] | None:
    """The Strategy Studio strategy assigned to this worker, if it still names this account."""
    if assignment is None or getattr(assignment, "account_id", None) != account_id:
        return None
    return {"id": assignment.strategy_id, "name": assignment.strategy_name,
            "version": assignment.strategy_version}


COINS_UNREAD = "Coins unread at the menu; the next menu read will plan the Workshop"


def build_projected_buy(route: EffectiveRoute | None, facts: Mapping[str, Any] | None,
                        account_id: str, worker: str, jar: int) -> dict[str, Any] | None:
    """The current route's next Workshop purchase over the worker's last published facts.

    Read-only, for a plan an older route made: the facts are evaluated as of
    their own reading, with `jar` held back, exactly as the worker would on its
    next visit with the same prices and wallet. None when the facts belong to
    someone else or the evaluation cannot name a verdict; the caller then keeps
    its placeholder.
    """
    if (route is None or not isinstance(facts, Mapping) or facts.get("account_id") != account_id
            or facts.get("worker") != worker):
        return None
    observed_at = _number(facts.get("observed_at"))
    row = {"state": "coins_unread", "upgrade_id": None, "name": None, "category": None,
           "price": None, "price_source": None, "wallet": None, "reason": COINS_UNREAD,
           "goal": None, "observed_at": iso(observed_at), "projected": True}
    wallet = facts.get("wallet_coins")
    if type(wallet) is not int or wallet < 0:
        # Both Workshop evaluators stop before naming anything without a wallet.
        return row
    try:
        parsed = RouteFacts(**{k: v for k, v in facts.items() if k in RouteFacts.__dataclass_fields__})
        parsed = replace(parsed, now=parsed.observed_at, lab_coin_jar=min(share_of_total(route, max(0, jar), wallet), wallet))
        evaluation = evaluate_workshop(route, parsed, None)
        decision = evaluation.decision
        if decision is None:
            if evaluation.status == "unknown":
                return None
            return {**row, "state": "waiting", "wallet": wallet, "reason": evaluation.trace.reason}
        upgrade_id = decision.upgrade_id if isinstance(decision.upgrade_id, str) else None
        upgrade = upgrades.by_id(upgrade_id) if upgrade_id else None
        evidence = parsed.price_evidence.get(upgrade_id) if upgrade_id else None
        return {**row, "state": decision.state, "upgrade_id": upgrade_id,
                "name": _text(decision.item) or (upgrade.name if upgrade else None),
                "category": _category(decision.category)
                or (_category(upgrade.category) if upgrade else None),
                "price": _number(decision.price),
                "price_source": _text(evidence.get("source")) if isinstance(evidence, Mapping) else None,
                "wallet": wallet, "reason": decision.reason, "goal": _text(decision.goal)}
    except Exception as exc:  # noqa: BLE001 - a projection only ever improves on the placeholder
        logger.warning("Workshop projection failed for %s: %s", worker, exc)
        return None


def build_next_buy(plan: Mapping[str, Any] | None, account_id: str,
                   route: RouteDocument | None = None,
                   project: Callable[[], dict[str, Any] | None] | None = None) -> dict[str, Any] | None:
    """The Workshop planner's next purchase from the worker's reroll-plan.json.

    `price` is None until someone has read it; `state` is the planner's verdict
    (buy, save_coins, observe_price, observe_balance, needs_operator). A plan an
    older route made is replaced by `project()` - the current route over the
    worker's last Workshop facts - or, failing that, a replanning placeholder.
    """
    if (not isinstance(plan, Mapping) or plan.get("account_id") != account_id
            or not isinstance(plan.get("state"), str)):
        return None
    revision = getattr(route, "revision", 0)
    authored_at = getattr(route, "authored_at", None)
    observed_at = _number(plan.get("observed_at"))
    plan_revision = plan.get("route_revision")
    if (type(revision) is int and revision > 0
            and ((type(plan_revision) is int and plan_revision != revision)
                 or (type(plan_revision) is not int and type(authored_at) in (int, float)
                     and (observed_at is None or observed_at < authored_at)))):
        projected = project() if project is not None else None
        if projected is not None:
            return projected
        return {"state": "replanning", "upgrade_id": None, "name": "Awaiting Workshop plan",
                "category": None, "price": None, "price_source": None, "wallet": None,
                "reason": "Strategy changed; the next Workshop visit will refresh this plan",
                "goal": None, "observed_at": iso(observed_at)}
    upgrade_id = plan.get("upgrade_id") if isinstance(plan.get("upgrade_id"), str) else None
    upgrade = upgrades.by_id(upgrade_id) if upgrade_id else None
    item = _text(plan.get("item"))
    return {"state": plan["state"], "upgrade_id": upgrade_id,
            "name": item or (upgrade.name if upgrade else None),
            "category": _category(plan.get("category"))
            or (_category(upgrade.category) if upgrade else None),
            "price": _number(plan.get("price")), "price_source": _text(plan.get("price_source")),
            "wallet": _number(plan.get("wallet_coins")), "reason": _text(plan.get("reason")) or "",
            "goal": _text(plan.get("goal")), "observed_at": iso(_number(plan.get("observed_at")))}


def jar_holds(route: EffectiveRoute | None) -> bool:
    """Whether the lab coin jar holds coins back from Workshop under this route."""
    rules = route.rules if route is not None else None
    return rules is not None and (rules.coins.lab_share.mode in ("reserve_pct", "total_pct")
        or rules.coins.lab_share.mode == "save_pct" and rules.labs.auto_start)


def build_coin_split(route: EffectiveRoute | None, wallet: object, jar: int,
                     target: Mapping[str, Any] | None) -> dict[str, Any]:
    """How the coin wallet splits between the lab jar and the Workshop's budget.

    A general reserve or a share of all coins holds regardless of automatic lab starts. The target jar
    holds under save_pct with labs auto-started. Both are clamped to a known
    wallet. The budget is `coin_share.workshop_ceiling`, None while the wallet
    or the route is unknown.
    """
    number = _number(wallet)
    coins = int(number) if number is not None and number >= 0 else None
    rules = route.rules if route is not None else None
    saving = jar_holds(route)
    held = share_of_total(route, max(0, jar), coins) if saving else 0
    keep = kept_coins(route)
    held = max(held, keep)
    if coins is not None:
        held = min(held, coins)
    jar_target = None
    if (saving and rules.coins.lab_share.mode == "save_pct"
            and isinstance(target, Mapping) and isinstance(target.get("lab_id"), str)):
        lab_id, level = target["lab_id"], target.get("level")
        step = lab_catalog.level(lab_id, level) if type(level) is int else None
        jar_target = {"lab_id": lab_id, "name": _lab_name(lab_id),
                      "level": level if type(level) is int else None,
                      "price": step.coins if step is not None else None}
    return {"wallet": coins, "jar": held, "jar_target": jar_target, "keep": keep,
            "share_mode": rules.coins.lab_share.mode if rules is not None else None,
            "share_pct": rules.coins.lab_share.pct if rules is not None else None,
            "workshop_limit_pct": workshop_limit_pct(route) if route is not None else None,
            "workshop_budget": workshop_ceiling(route, coins, held)
            if route is not None and coins is not None else None}


def build_balances(overview: Mapping[str, Any] | None,
                   ledger: Mapping[str, Any] | None) -> dict[str, Any]:
    """Coins and gems from the live scope when fresh, else the ledger's last reading.

    Stones have no reader yet, so they are always None.
    """
    overview, ledger = overview or {}, ledger or {}
    coins = overview.get("coins_lower")
    gems = overview.get("gems")
    return {"coins": coins if coins is not None else ledger.get("coins"),
            "gems": gems if gems is not None else ledger.get("gems"),
            "stones": None}


def build_totals(lifetime: Mapping[str, Any] | None, gems_claimed: int) -> dict[str, Any]:
    """Lifetime coins and stones from the game's Stats screen, gems the bot claimed.

    The Stats screen has no gems row, so gems are what this worker's own claims
    added - a floor on the account's lifetime gems, labelled as such.
    """
    lifetime = lifetime or {}

    def count(key: str) -> int | None:
        value = lifetime.get(key)
        return value if type(value) is int and value >= 0 else None

    return {"coins": count("lifetime_coins"),
            "coins_incomplete": lifetime.get("coins_incomplete") is True,
            "stones": count("lifetime_stones"),
            "gems_claimed": gems_claimed,
            "observed_at": iso(_number(lifetime.get("observed_at")))}


def build_runs(rows: Iterable[Mapping[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    """The newest finished runs, newest first."""
    runs = []
    for row in list(rows)[:limit]:
        started, ended = _number(row.get("started_at")), _number(row.get("ended_at"))
        runs.append({"tier": row.get("tier"), "wave": row.get("wave"), "coins": row.get("coins"),
                     "duration_s": round(ended - started, 1)
                     if started is not None and ended is not None else None,
                     "ended_at": iso(ended), "abandoned": bool(row.get("abandoned"))})
    return runs


def build_run_upgrades(rows: Iterable[Mapping[str, Any]], scope: str | None) -> dict[str, Any] | None:
    """In-run upgrade levels bought in the current run, or the last one.

    None only when there is no run to describe. A run that bought nothing is
    a real answer: total 0 and no items.
    """
    if scope is None:
        return None
    by_category = dict.fromkeys(CATEGORIES, 0)
    items = []
    for row in rows:
        upgrade_id, levels = row.get("upgrade_id"), row.get("levels")
        if not isinstance(upgrade_id, str) or not upgrade_id or type(levels) is not int or levels <= 0:
            continue
        upgrade = upgrades.by_id(upgrade_id)
        category = _category(upgrade.category) if upgrade else None
        if category is not None:
            by_category[category] += levels
        items.append({"id": upgrade_id, "name": upgrade.name if upgrade else upgrade_id,
                      "category": category, "levels": levels})
    items.sort(key=lambda item: (-item["levels"], item["name"]))
    return {"scope": scope, "total": sum(item["levels"] for item in items),
            "by_category": by_category, "items": items}


def build_cards(revision: Mapping[str, Any] | None, gems_invested: int | None,
                recent_rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Card slots, per-card level and copies, gems spent and recent card buys."""
    facts = {fact.get("concept_id"): fact.get("value")
             for fact in (revision or {}).get("cards") or ()}
    capacity = _whole(facts.get(cards.SLOT_CAPACITY_KEY))
    items: dict[str, dict[str, Any]] = {}
    # Inventory scans can establish ownership before card levels are readable.
    # Keep those cards visible with unknown numbers instead of hiding the scan.
    for key, value in facts.items():
        if key in cards.CARD_IDS and value == "owned":
            concept = REGISTRY.by_id(key)
            items[key] = {"name": concept.name if concept else key,
                          "level": None, "copies": None}
    for key, value in facts.items():
        if not isinstance(key, str) or not key.startswith("cards.") or key.count(".") != 2:
            continue
        concept_id, _, field = key.rpartition(".")
        if field not in ("level", "copies"):
            continue
        concept = REGISTRY.by_id(concept_id)
        entry = items.setdefault(concept_id, {"name": concept.name if concept else concept_id,
                                              "level": None, "copies": None})
        entry[field] = _whole(value)
    return {"slots": {"equipped": _whole(facts.get(cards.SLOT_EQUIPPED_KEY)), "capacity": capacity,
                      "next_slot_gems": lab_catalog.card_slot_gems(capacity + 1)
                      if capacity is not None else None},
            "items": sorted(items.values(), key=lambda item: item["name"]),
            "gems_invested": gems_invested,
            "recent": [{"ts": iso(row.get("ts")), "name": str(row.get("item") or "Card"),
                        "gems": row.get("price")} for row in list(recent_rows)[:RECENT_LIMIT]]}


def _lab_name(concept_id: str) -> str:
    concept = REGISTRY.by_id(concept_id)
    if concept is not None:
        return concept.name
    entry = lab_catalog.lab(concept_id)
    return entry.name if entry is not None else concept_id


def build_labs(revision: Mapping[str, Any] | None, recent_rows: Iterable[Mapping[str, Any]],
               now: float) -> dict[str, Any]:
    """Lab slots, running jobs, known levels with the next price, and the next lab."""
    revision = revision or {}
    known: dict[str, int | None] = {}
    levels = []
    for fact in revision.get("lab_levels") or ():
        concept_id = fact.get("concept_id")
        if not isinstance(concept_id, str):
            continue
        level = completed_lab_level(fact.get("status"), fact.get("value"))
        known[concept_id] = level
        step = lab_catalog.level(concept_id, level + 1) if level is not None else None
        levels.append({"id": concept_id, "name": _lab_name(concept_id), "level": level,
                       "next_cost": step.coins if step is not None else None})
    running = []
    for fact in revision.get("lab_jobs") or ():
        concept_id, completes = fact.get("concept_id"), _number(fact.get("value"))
        # A job past its completion time has finished; the revision just has
        # not been re-read since. Listing it would show a timer below zero.
        if not isinstance(concept_id, str) or completes is None or completes <= now:
            continue
        level = known.get(concept_id)
        running.append({"id": concept_id, "name": _lab_name(concept_id),
                        "to_level": level + 1 if level is not None else None,
                        "completes_at": iso(completes)})
    busy = {job["id"] for job in running}
    priced = [row for row in levels if row["id"] not in busy and row["next_cost"] is not None]
    upcoming: dict[str, Any] | None = None
    if priced:
        cheapest = min(priced, key=lambda row: row["next_cost"])
        upcoming = {"id": cheapest["id"], "name": cheapest["name"], "cost": cheapest["next_cost"]}
    else:
        entry = next((lab for lab in lab_catalog.CATALOG.labs if lab.id not in busy), None)
        if entry is not None:
            step = lab_catalog.level(entry.id, (known.get(entry.id) or 0) + 1)
            upcoming = {"id": entry.id, "name": entry.name,
                        "cost": step.coins if step is not None else None}
    return {"slots": _whole(revision.get("lab_slots_owned")), "running": running,
            "levels": levels, "next": upcoming,
            "recent": [{"ts": iso(row.get("ts")),
                        "name": _lab_name(item) if isinstance(item := row.get("item"), str)
                        and item.startswith("labs.") else str(item or "Lab"),
                        "price": row.get("price")} for row in list(recent_rows)[:RECENT_LIMIT]]}


def read_status(web_port: int | None, fetch: Callable[..., Any]) -> dict[str, Any] | None:
    """The worker's /api/status, or None when it is not answering."""
    if not web_port:
        return None
    try:
        with fetch(f"http://127.0.0.1:{web_port}/api/status", timeout=STATUS_TIMEOUT) as response:
            payload = json.load(response)
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return payload if isinstance(payload, dict) else None


def _section(name: str, builder: Callable[..., Any], *args: Any) -> Any:
    """One section of one account. A builder that raises blanks only itself."""
    try:
        return builder(*args)
    except Exception:  # noqa: BLE001 - one broken section must not hide the rest
        logger.exception("Fleet state section %s failed", name)
        return None


def _live_run_id(status: Mapping[str, Any] | None) -> int | None:
    run = status.get("run") if status is not None and status.get("screen") == "IN_RUN" else None
    run_id = run.get("id") if isinstance(run, Mapping) else None
    return run_id if type(run_id) is int and run_id > 0 else None


def _currency(worker_root: Path, db_path: Path, account_id: str, lease_id: object,
              now: float) -> dict[str, Any] | None:
    """The live-scope balance overview, when this worker's scope can be named."""
    try:
        records = RuntimeRecords(worker_root / "runtime-records.json").read()
    except RuntimeRecordsError:
        return None
    start = records.get("start") if isinstance(records, dict) else None
    if (not isinstance(start, dict) or not isinstance(start.get("generation"), str)
            or not isinstance(lease_id, str) or not lease_id):
        return None
    return currency_overview(db_path, account_id=account_id, lease_id=lease_id,
                             generation=start["generation"], now=now)


def _route(root: Path) -> RouteDocument | None:
    from fleet.build_route_store import BuildRouteStore, RouteUnavailable

    try:
        return BuildRouteStore(root).read()
    except (RouteUnavailable, OSError, ValueError):
        return None


def _plan(worker_root: Path) -> Mapping[str, Any] | None:
    try:
        plan = json.loads((worker_root / "reroll-plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return plan if isinstance(plan, Mapping) else None


def _workshop_facts(worker_root: Path) -> Mapping[str, Any] | None:
    """The RouteFacts the worker last evaluated its Workshop over (build-route-facts.json)."""
    try:
        facts = json.loads((worker_root / "build-route-facts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return facts if isinstance(facts, Mapping) else None


def _effective(route: RouteDocument | None, worker: str, account_id: str) -> EffectiveRoute | None:
    if route is None:
        return None
    try:
        return resolve_route(route, worker, account_id)
    except ValueError:
        return None


def _blank(member: Mapping[str, Any]) -> dict[str, Any]:
    name = str(member["name"])
    return {"id": name, "name": name, "serial": member.get("endpoint") or None,
            "online": False, "stale_seconds": None, "scan": None, "error": None,
            "strategy": None, "next_buy": None, "coin_split": None, "best_wave": None,
            "bot": build_bot(None), "battle": None, "balances": None, "totals": None,
            "decision": None,
            "workshop": None, "cards": None, "labs": None, "run_upgrades": None, "runs": None}


def build_account(root: Path, member: Mapping[str, Any], fetch: Callable[..., Any],
                  now: float, *, status_snapshot: Callable[[], Mapping[str, Any] | None] | None = None) -> dict[str, Any]:
    """One account column: status first, then the worker's own database."""
    from web.account_catalog import registered_worker

    account = _blank(member)
    worker_root = Path(root) / "workers" / account["id"]
    registration = registered_worker(worker_root)
    if registration is None or registration.account_id is None:
        return {**account, "error": "Worker is not registered to an account"}
    status = status_snapshot() if status_snapshot is not None else read_status(registration.web_port, fetch)
    if status is not None:
        scans = status.get("scans")
        account.update(online=True, stale_seconds=0,
                       scan=scans if type(scans) is int else None,
                       bot=_section("bot", build_bot, status) or build_bot(None),
                       decision=_section("decision", build_decision, status.get("decision")))
    # Neither lives in the worker DB, so a DB error below still shows them.
    route = _route(Path(root))
    assignment = route.assignments.get(account["id"]) if route is not None else None
    effective = _effective(route, account["id"], registration.account_id)
    jar, jar_target = LabCoinJar(worker_root, registration.account_id, read_only=True).saved()
    if effective is not None and effective.rules is not None and effective.rules.coins.lab_share.mode == "total_pct":
        jar = LabCoinJar(worker_root, registration.account_id, read_only=True).held_of_total(effective)
    held = jar if jar_holds(effective) else 0
    account.update(
        strategy=_section("strategy", build_strategy, assignment,
                          registration.account_id),
        next_buy=_section("next_buy", build_next_buy, _plan(worker_root),
                          registration.account_id, route,
                          lambda: build_projected_buy(effective, _workshop_facts(worker_root),
                                                      registration.account_id, account["id"], held)))
    try:
        records = read_records(registration.db_path, registration.account_id, _live_run_id(status), now=now)
    except ForeignDatabase:
        return {**account, "error": "Worker database belongs to another account"}
    except FileNotFoundError:
        return {**account, "error": "Worker database is missing"}
    except (OSError, sqlite3.Error) as exc:
        return {**account, "error": f"Worker database unavailable ({exc})"}
    except Exception:  # noqa: BLE001 - one worker's unreadable database must not blank the account
        logger.exception("Worker database unreadable for %s", account["id"])
        return {**account, "error": "Worker database unreadable"}
    if status is None and records.last_seen is not None:
        account["stale_seconds"] = max(0, round(now - records.last_seen))
    tier = records.runs[0]["tier"] if records.runs else None
    overview = _section("currency", _currency, worker_root, registration.db_path,
                        registration.account_id, member.get("lease_id"), now)
    account.update(
        battle=_section("battle", build_battle, status, tier, records.best_waves),
        best_wave=_section("best_wave", build_best_wave, records.best_waves),
        balances=_section("balances", build_balances, overview, records.balances),
        totals=_section("totals", build_totals,
                        read_lifetime(worker_root, registration.account_id),
                        records.gems_claimed),
        workshop=_section("workshop", build_workshop, records.revision,
                          records.workshop_spent, records.workshop_recent, records.workshop_evidence),
        cards=_section("cards", build_cards, records.revision, records.card_gems,
                       records.card_recent),
        labs=_section("labs", build_labs, records.revision, records.lab_recent, now),
        run_upgrades=_section("run_upgrades", build_run_upgrades, records.run_upgrades,
                              records.run_upgrades_scope),
        runs=_section("runs", build_runs, records.runs))
    account["coin_split"] = _section("coin_split", build_coin_split, effective,
                                     (account["balances"] or {}).get("coins"), jar, jar_target)
    return account


def _guarded(root: Path, member: Mapping[str, Any], fetch: Callable[..., Any],
             now: float) -> dict[str, Any]:
    try:
        return build_account(root, member, fetch, now)
    except Exception:  # noqa: BLE001 - one worker's failure must not hide its peers
        logger.exception("Fleet state unavailable for %s", member.get("name"))
        return {**_blank(member), "error": "Account state unavailable"}


def fleet_state(root: Path, members: Sequence[Mapping[str, Any]], *,
                fetch: Callable[..., Any] | None = None, now: float | None = None) -> dict[str, Any]:
    """Every member's column, fetched concurrently so one slow worker delays no other."""
    moment = time.time() if now is None else now
    reader = fetch if fetch is not None else urlopen
    members = list(members)
    accounts: list[dict[str, Any]] = []
    if members:
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(members))) as pool:
            accounts = list(pool.map(lambda member: _guarded(Path(root), member, reader, moment),
                                     members))
    return {"generated_at": iso(moment), "accounts": accounts}
