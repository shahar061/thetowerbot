"""What the strategy would buy next in the Workshop, for the planner page.

The preview asks the same evaluator as a live visit, pretends the buy went
through (coins, level and price from the game's own ladder), and asks again.
Nothing is written, published or bought. A live visit still reads the row,
price and wallet before every tap, so this is a forecast, not a promise.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

import upgrades
import workshop_levels
from fleet.build_route import EffectiveRoute
from fleet.build_route_eval import RouteFacts, evaluate_workshop
from transactions import abbreviation_slack

MAX_BUYS = 500
_WAITING = {"save_coins", "wait_coins", "save"}


def rows(facts: RouteFacts, levels: Mapping[str, int], exported_at: float = 0) -> list[dict[str, Any]]:
    """Every Workshop upgrade: level, highest level and the next price."""
    ladders = workshop_levels.ladders()
    out = []
    for upgrade in upgrades.CATALOG:
        ladder = ladders.get(upgrade.id)
        if ladder is None:
            continue
        level = levels.get(upgrade.id)
        maxed = upgrade.id in facts.maxed_ids or level == ladder.max_level
        price, evidence = None if maxed else facts.prices.get(upgrade.id), facts.price_evidence.get(upgrade.id, {})
        source = None if price is None else "list" if evidence.get("source") == "game_export" else "read"
        if source == "read" and level is not None and (evidence.get("observed_at") or 0) < exported_at:
            price = None  # Read before the level was. Levels may have been bought since.
        if price is None and not maxed and level is not None and ladder.next_coins[level] is not None:
            # A discount lab makes the real price lower than this one.
            price, source = ladder.next_coins[level], "at_most"
        out.append({"id": upgrade.id, "name": upgrade.name, "category": upgrade.category.lower(),
                    "level": ladder.max_level if maxed else level, "max_level": ladder.max_level,
                    "maxed": maxed, "price": price, "price_source": source})
    return out


def _after(facts: RouteFacts, levels: dict[str, int], uid: str, price: int) -> RouteFacts:
    """The facts as they would be once `uid` was bought one level further."""
    ladder = workshop_levels.ladders()[uid]
    listed = ladder.next_coins[levels[uid]]
    # What was asked compared with the list price: carries a discount along.
    ratio = min(1.0, price / listed) if listed else 1.0
    levels[uid] += 1
    level = levels[uid]
    prices, values, maxed = dict(facts.prices), dict(facts.values), set(facts.maxed_ids)
    evidence = dict(facts.price_evidence)
    prices.pop(uid, None)
    following = None if level >= ladder.max_level else ladder.next_coins[level]
    if level >= ladder.max_level:
        maxed.add(uid)
    elif following is not None:
        following = round(following * ratio)
        prices[uid] = following + (abbreviation_slack(following) if ratio == 1.0 else 0)
    if uid not in values or (ladder.values[-1] >= ladder.values[0] and ladder.values[level] > values[uid]):
        values[uid] = ladder.values[level]
    counts = None
    if facts.confirmed_purchases is not None:
        counts = {**facts.confirmed_purchases, uid: facts.confirmed_purchases.get(uid, 0) + 1}
    assert facts.wallet_coins is not None
    return replace(facts, prices=prices, price_evidence=evidence, values=values,
                   maxed_ids=tuple(sorted(maxed)), wallet_coins=facts.wallet_coins - price,
                   workshop_levels={**facts.workshop_levels, uid: level},
                   purchases={**facts.purchases, uid: facts.purchases.get(uid, 0) + 1},
                   confirmed_purchases=counts, decision_sequence=facts.decision_sequence + 1)


def next_buys(route: EffectiveRoute, facts: RouteFacts, levels: Mapping[str, int],
              limit: int = 300) -> dict[str, Any]:
    """The coming buys, repeated levels folded together, and why they end."""
    known = dict(levels)
    buys: list[dict[str, Any]] = []
    spent, stop, waiting = 0, None, None
    for _ in range(max(1, min(limit, MAX_BUYS))):
        evaluation = evaluate_workshop(route, facts, None)
        decision = evaluation.decision
        if decision is None or decision.upgrade_id is None:
            stop = decision.reason if decision is not None else evaluation.trace.reason
            break
        price, uid = decision.price, decision.upgrade_id
        if decision.state != "buy" or price is None or evaluation.status == "blocked":
            stop = decision.reason
            waiting = {"id": uid, "name": decision.item, "price": price,
                       "saving": decision.state in _WAITING}
            break
        ceiling = evaluation.trace.spend_ceiling
        if facts.wallet_coins is None or price > (facts.wallet_coins if ceiling is None else ceiling):
            stop = "Not enough coins for the next buy"
            waiting = {"id": uid, "name": decision.item, "price": price, "saving": True}
            break
        ladder = workshop_levels.ladders().get(uid)
        if ladder is None or uid not in known or known[uid] >= ladder.max_level:
            stop = "The level of the next buy is unknown"
            waiting = {"id": uid, "name": decision.item, "price": price, "saving": False}
            break
        facts = _after(facts, known, uid, price)
        spent += price
        if buys and buys[-1]["id"] == uid:
            buys[-1].update(count=buys[-1]["count"] + 1, to_level=known[uid],
                            coins=buys[-1]["coins"] + price)
        else:
            buys.append({"id": uid, "name": decision.item, "count": 1, "to_level": known[uid],
                         "coins": price, "reason": decision.reason})
    return {"buys": buys, "coins": spent, "left": facts.wallet_coins, "stop": stop, "waiting": waiting}
