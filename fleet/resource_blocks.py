"""Labs and Gems lane programs: validation, legacy translation and a pure plan.

Kept apart from strategy_blocks.py, which is Workshop/Battle purchase logic.
The limits are shared so both editors behave the same. Only the blocks in
AUTOMATED are executed by a worker; everything else is planned and shown.
"""

from __future__ import annotations

import math
import operator
from dataclasses import dataclass, replace
from typing import Any, Iterator, Mapping, Sequence

import lab_catalog
import card_catalog
from card_models import AcquireGoal, CardPlanContext, CardProgram, CardSnapshot, CardTarget, SlotGoal
from card_plan import EVIDENCE_MAX_AGE, MIN_CONFIDENCE, current_quote, current_snapshot, goal_met, plan_cards
from lab_runtime import LabScope
from fleet.build_route import is_lab_list
# lab_list reaches back into this module only inside its functions, so it
# loads without this one and the header import is not a cycle.
from fleet.lab_list import evaluate_lab_list, validate_lab_list
from fleet.strategy_blocks import COMPARISONS as _PURCHASE_COMPARISONS, MAX_BLOCKS, MAX_DEPTH

GAME_SPEED = lab_catalog.GAME_SPEED
LAB_SLOTS = (1, 2, 3, 4, 5)
COMPARISONS = {**_PURCHASE_COMPARISONS, "eq": operator.eq}
MAX_POOL_SECONDS = 30 * 86400
# A legacy "slot2_research" step named no lab. It becomes a short economy pool.
LEGACY_SLOT2_POOL = ("labs.coins-wave", "labs.cash-bonus", "labs.coins-kill-bonus")

# The only blocks a worker executes, in one place so no screen invents its own:
# (lane, block type, lab id or "", slot).
AUTOMATED: frozenset[tuple[str, str, str, int]] = frozenset({
    ("labs", "research", GAME_SPEED, 1),
})


def automated_list() -> list[dict[str, Any]]:
    return [{"lane": lane, "type": kind, **({"lab_id": lab_id} if lab_id else {}), "slot": slot}
            for lane, kind, lab_id, slot in sorted(AUTOMATED)]


def research_gate_for(facts: "LabFacts | None", lab_id: str, slot: int):
    """The starter gate for this worker and account; legacy Game Speed only without facts."""
    from lab_starter_rollout import starter_gate
    return starter_gate(getattr(facts, "starter", None), slot, lab_id,
                        getattr(facts, "worker", None), getattr(facts, "account_id", None),
                        direct_start=getattr(facts, "direct_start", False),
                        now=getattr(facts, "now", None))


def research_automated(lab_id: str, slot: int, facts: "LabFacts | None" = None) -> bool:
    return research_gate_for(facts, lab_id, slot).enabled


def gem_automated(block: Mapping[str, Any], rollout: Mapping[int, Any] | None = None) -> bool:
    """A slot unlock is automated once its rollout reached canary or fleet."""
    if block.get("type") != "unlock_lab_slot" or lab_catalog.lab_slot_gems(block.get("slot")) is None:
        return False
    state = (rollout or {}).get(block.get("slot"))
    return state is not None and state.stage in ("canary", "fleet")


class _Ids:
    def __init__(self) -> None:
        self.seen: set[str] = set()

    def claim(self, block: Mapping[str, Any]) -> None:
        identity = block.get("id")
        if (not isinstance(identity, str) or not identity or len(identity) > 100
                or any(char.isspace() for char in identity) or identity in self.seen):
            raise ValueError("resource block IDs must be unique nonempty tokens")
        self.seen.add(identity)
        if len(self.seen) > MAX_BLOCKS:
            raise ValueError("too many resource blocks")
        if "label" in block:
            label = block["label"]
            if not isinstance(label, str) or not label.strip() or len(label) > 60:
                raise ValueError("block label must be 1 to 60 characters")


def _int(raw: object, name: str, low: int, high: int) -> int:
    if type(raw) is not int or not low <= raw <= high:
        raise ValueError(f"{name} must be an integer between {low} and {high}")
    return raw


def _lab_id(raw: object) -> str:
    if not isinstance(raw, str) or lab_catalog.lab(raw) is None:
        raise ValueError("unknown lab id")
    return raw


def _max_level(lab_id: str) -> int:
    entry = lab_catalog.lab(lab_id)
    return entry.max_level if entry is not None and entry.max_level is not None else 10_000


def _fields(block: Mapping[str, Any], allowed: set[str]) -> None:
    if set(block) - allowed - {"id", "type", "label"}:
        raise ValueError("unknown resource block field")


def _lab_children(items: object, ids: _Ids, depth: int) -> tuple[dict[str, Any], ...]:
    if depth > MAX_DEPTH or not isinstance(items, (list, tuple)):
        raise ValueError("lab blocks must be a bounded list")
    result: list[dict[str, Any]] = []
    for raw in items:
        if not isinstance(raw, Mapping):
            raise ValueError("lab block must be an object")
        block = dict(raw)
        ids.claim(block)
        kind = block.get("type")
        if kind == "research":
            _fields(block, {"lab_id", "to_level"})
            lab_id = _lab_id(block.get("lab_id"))
            _int(block.get("to_level"), "to_level", 1, _max_level(lab_id))
        elif kind == "lab_pool":
            _fields(block, {"lab_ids", "selection", "max_seconds", "max_price_pct_of_wallet", "caps"})
            lab_ids = block.get("lab_ids")
            if not isinstance(lab_ids, (list, tuple)) or not 1 <= len(lab_ids) <= 20:
                raise ValueError("lab pool needs 1 to 20 labs")
            block["lab_ids"] = [_lab_id(item) for item in lab_ids]
            if len(set(block["lab_ids"])) != len(block["lab_ids"]):
                raise ValueError("duplicate lab in pool")
            if "selection" in block and block["selection"] not in {"ordered", "cheapest"}:
                raise ValueError("unknown lab pool selection")
            if "max_seconds" in block:
                _int(block["max_seconds"], "max_seconds", 60, MAX_POOL_SECONDS)
            if "max_price_pct_of_wallet" in block:
                _int(block["max_price_pct_of_wallet"], "max_price_pct_of_wallet", 1, 100)
            caps = block.get("caps", {})
            if not isinstance(caps, Mapping) or set(caps) - set(block["lab_ids"]):
                raise ValueError("lab pool caps must name pool labs")
            for lab_id, cap in caps.items():
                _int(cap, "lab cap", 1, _max_level(lab_id))
            if "caps" in block:
                block["caps"] = dict(caps)
        elif kind == "condition":
            _fields(block, {"field", "cmp", "value", "lab_id", "then", "else"})
            field = block.get("field")
            if field not in {"best_tier_1_wave", "game_speed_maxed", "lab_level"}:
                raise ValueError("unknown lab condition fact")
            if field == "lab_level":
                _lab_id(block.get("lab_id"))
            elif "lab_id" in block:
                raise ValueError("only lab level conditions name a lab")
            if block.get("cmp") not in COMPARISONS:
                raise ValueError("unknown condition comparison")
            value = block.get("value")
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or not 0 <= value <= 1_000_000_000_000):
                raise ValueError("condition value must be a number between 0 and 1000000000000")
            if field == "game_speed_maxed" and value not in (0, 1):
                raise ValueError("game_speed_maxed compares with 0 or 1")
            block["then"] = list(_lab_children(block.get("then", []), ids, depth + 1))
            block["else"] = list(_lab_children(block.get("else", []), ids, depth + 1))
        elif kind == "wait":
            _fields(block, set())
        else:
            raise ValueError("unknown lab block type")
        result.append(block)
    return tuple(result)


def validate_labs(value: object) -> tuple[dict[str, Any], ...]:
    """Top level is slot tracks; each slot belongs to at most one track. Or, a labs
    lane may instead hold a single lab_list block in place of every slot track."""
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("labs program needs at least one slot track")
    if any(isinstance(raw, Mapping) and raw.get("type") == "lab_list" for raw in value):
        if len(value) != 1:
            raise ValueError("a lab list must be the labs lane's only block")
        return (validate_lab_list(value[0]),)
    ids = _Ids()
    owners: dict[int, str] = {}
    tracks: list[dict[str, Any]] = []
    for raw in value:
        if not isinstance(raw, Mapping) or raw.get("type") != "slot_track":
            raise ValueError("the labs lane holds slot tracks")
        block = dict(raw)
        ids.claim(block)
        _fields(block, {"slots", "children", "paused", "on_blocked", "slot_policies",
                        "allow_unaffordable_game_speed_fallback"})
        if "paused" in block and type(block["paused"]) is not bool:
            raise ValueError("slot track paused must be a boolean")
        if "on_blocked" in block and (not isinstance(block["on_blocked"], str)
                                      or block["on_blocked"] not in {"wait", "skip"}):
            raise ValueError("slot track on_blocked must be wait or skip")
        slots = block.get("slots")
        if (not isinstance(slots, (list, tuple)) or not slots
                or any(type(slot) is not int or slot not in LAB_SLOTS for slot in slots)
                or len(set(slots)) != len(slots)):
            raise ValueError("slot track slots must be distinct lab slots 1 to 5")
        if "allow_unaffordable_game_speed_fallback" in block and (
                type(block["allow_unaffordable_game_speed_fallback"]) is not bool
                or slots != [1] or block.get("on_blocked") != "skip"):
            raise ValueError("Game Speed affordability fallback requires slot 1 with on_blocked skip")
        policies = block.get("slot_policies", {})
        if not isinstance(policies, Mapping) or set(policies) - {str(slot) for slot in slots}:
            raise ValueError("slot policies must name slots in their track")
        for policy in policies.values():
            if not isinstance(policy, Mapping) or set(policy) - {"paused", "on_blocked"}:
                raise ValueError("invalid slot policy")
            if "paused" in policy and type(policy["paused"]) is not bool:
                raise ValueError("slot paused must be a boolean")
            if "on_blocked" in policy and (not isinstance(policy["on_blocked"], str)
                                           or policy["on_blocked"] not in {"wait", "skip"}):
                raise ValueError("slot on_blocked must be wait or skip")
        if "slot_policies" in block:
            block["slot_policies"] = {key: dict(policy) for key, policy in policies.items()}
        for slot in slots:
            if slot in owners:
                raise ValueError(f"lab slot {slot} belongs to two tracks")
            owners[slot] = block["id"]
        block["slots"] = sorted(slots)
        block["children"] = list(_lab_children(block.get("children", []), ids, 1))
        tracks.append(block)
    first = next((track for track in tracks if 1 in track["slots"]), None)
    if (first is None or not first["children"] or first["children"][0].get("type") != "research"
            or first["children"][0].get("lab_id") != GAME_SPEED):
        raise ValueError("the slot 1 track must start with Game Speed research")
    return tuple(tracks)


def validate_gems(value: object) -> tuple[dict[str, Any], ...]:
    """Flat, top-to-bottom. Lab slots unlock in order, starting with slot 2."""
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("gems program needs at least one block")
    ids = _Ids()
    result: list[dict[str, Any]] = []
    last_slot = 1
    for raw in value:
        if not isinstance(raw, Mapping):
            raise ValueError("gem block must be an object")
        block = dict(raw)
        ids.claim(block)
        kind = block.get("type")
        if kind == "unlock_lab_slot":
            _fields(block, {"slot"})
            slot = _int(block.get("slot"), "lab slot", 2, 5)
            if slot <= last_slot:
                raise ValueError("lab slots unlock in order")
            last_slot = slot
        elif kind == "card_slots":
            _fields(block, {"up_to", "when_usable_card"})
            _int(block.get("up_to"), "card slots up_to", 2, card_catalog.max_card_slots())
            if type(block.get("when_usable_card", False)) is not bool:
                raise ValueError("when_usable_card must be boolean")
            block.setdefault("when_usable_card", False)
        elif kind == "card_goal":
            _fields(block, {"goal_id"})
            goal_id = block.get("goal_id")
            if not isinstance(goal_id, str) or not goal_id or any(ch.isspace() for ch in goal_id):
                raise ValueError("card goal block needs a goal id")
        elif kind == "buy_cards":
            _fields(block, {"purpose", "cards"})
            if block.get("purpose") == "card_missions":
                if "cards" in block:
                    raise ValueError("card missions do not name cards")
            elif block.get("purpose") == "until_cards":
                cards = block.get("cards")
                if (not isinstance(cards, (list, tuple)) or not 1 <= len(cards) <= 20
                        or any(not isinstance(card, str) or not card.strip() or len(card) > 60
                               for card in cards)):
                    raise ValueError("until_cards needs 1 to 20 card names")
                block["cards"] = list(cards)
            else:
                raise ValueError("unknown card purpose")
        elif kind == "save_for":
            _fields(block, {"target"})
            if block.get("target") != "modules":
                raise ValueError("gems can only be saved for modules")
        elif kind == "wait":
            _fields(block, set())
        else:
            raise ValueError("unknown gem block type")
        result.append(block)
    if result[0].get("type") != "unlock_lab_slot" or result[0].get("slot") != 2:
        raise ValueError("the gem path must start by unlocking lab slot 2")
    return tuple(result)


def walk_labs(blocks: Sequence[Mapping[str, Any]]) -> Iterator[Mapping[str, Any]]:
    for block in blocks:
        yield block
        for key in ("children", "then", "else"):
            yield from walk_labs(block.get(key, ()))


def check_pool_limits(blocks: Sequence[Mapping[str, Any]], *, max_seconds: int | None,
                      max_price_pct: int | None) -> None:
    """A lab pool may tighten the strategy's pool rule, never loosen it."""
    for block in walk_labs(blocks):
        if block.get("type") != "lab_pool":
            continue
        if max_seconds is not None and block.get("max_seconds", max_seconds) > max_seconds:
            raise ValueError("lab pool max_seconds is looser than the strategy rule")
        if (max_price_pct is not None
                and block.get("max_price_pct_of_wallet", max_price_pct) > max_price_pct):
            raise ValueError("lab pool max_price_pct_of_wallet is looser than the strategy rule")


def legacy_gem_blocks(steps: Sequence[str]) -> tuple[dict[str, Any], ...]:
    """Steps-mode gems as blocks. Lab slots keep their positions, bought in order."""
    slots = iter(sorted(int(step.rsplit("_", 1)[1]) for step in steps
                        if step.startswith("unlock_lab_slot_")))
    blocks: list[dict[str, Any]] = []
    for step in steps:
        identity = f"legacy.gems.{step}"
        if step.startswith("unlock_lab_slot_"):
            blocks.append({"id": identity, "type": "unlock_lab_slot", "slot": next(slots)})
        elif step == "card_slot":
            blocks.append({"id": identity, "type": "card_slots", "up_to": 2, "when_usable_card": False})
        elif step == "cards":
            blocks.append({"id": identity, "type": "buy_cards", "purpose": "card_missions"})
    return validate_gems(blocks)


def legacy_lab_blocks(steps: Sequence[str]) -> tuple[dict[str, Any], ...]:
    tracks: list[dict[str, Any]] = [
        {"id": "legacy.labs.slot1", "type": "slot_track", "slots": [1], "children": [
            {"id": "legacy.labs.game_speed", "type": "research", "lab_id": GAME_SPEED,
             "to_level": _max_level(GAME_SPEED)}]}]
    if "slot2_research" in steps:
        tracks.append({"id": "legacy.labs.slot2", "type": "slot_track", "slots": [2], "children": [
            {"id": "legacy.labs.slot2.pool", "type": "lab_pool",
             "lab_ids": list(LEGACY_SLOT2_POOL), "selection": "cheapest"}]})
    return validate_labs(tracks)


def template_gem_blocks() -> tuple[dict[str, Any], ...]:
    """The community gem path: all five lab slots first, then cards, then modules."""
    return validate_gems([
        {"id": "gems.lab2", "type": "unlock_lab_slot", "slot": 2, "label": "Lab slot 2"},
        {"id": "gems.lab3", "type": "unlock_lab_slot", "slot": 3, "label": "Lab slot 3"},
        {"id": "gems.lab4", "type": "unlock_lab_slot", "slot": 4, "label": "Lab slot 4"},
        {"id": "gems.lab5", "type": "unlock_lab_slot", "slot": 5, "label": "Lab slot 5"},
        {"id": "gems.card_slots", "type": "card_slots", "up_to": 10, "when_usable_card": True,
         "label": "Card slots to 10 when a usable card waits"},
        {"id": "gems.card_missions", "type": "buy_cards", "purpose": "card_missions",
         "label": "Cards for card-buy missions"},
        {"id": "gems.modules", "type": "save_for", "target": "modules", "label": "Save for modules"},
    ])


def template_lab_blocks() -> tuple[dict[str, Any], ...]:
    """The community lab path by slot; open disagreements are in the labels."""
    return validate_labs([
        {"id": "labs.slot1", "type": "slot_track", "slots": [1],
         "label": "Slot 1 · Game Speed, then Attack Speed", "children": [
             {"id": "labs.slot1.game_speed", "type": "research", "lab_id": GAME_SPEED,
              "to_level": 7, "label": "Game Speed to max"},
             {"id": "labs.slot1.attack_speed", "type": "research", "lab_id": "labs.attack-speed",
              "to_level": 50, "label": "Attack Speed to 50 · some pick Coins / Kill"}]},
        {"id": "labs.slot2", "type": "slot_track", "slots": [2],
         "label": "Slot 2 · short labs, then Labs Speed", "children": [
             {"id": "labs.slot2.after_game_speed", "type": "condition", "field": "game_speed_maxed",
              "cmp": "eq", "value": 1, "label": "Once Game Speed is maxed",
              "then": [{"id": "labs.slot2.labs_speed", "type": "research", "lab_id": "labs.labs-speed",
                        "to_level": 30, "label": "Labs Speed to 30 · Discord splits 30 vs 50"}],
              "else": [{"id": "labs.slot2.short", "type": "lab_pool", "selection": "cheapest",
                        "max_seconds": 1800, "label": "Short labs",
                        "lab_ids": ["labs.coins-wave", "labs.cash-bonus", "labs.coins-kill-bonus",
                                    "labs.buy-multiplier"]}]}]},
        {"id": "labs.economy", "type": "slot_track", "slots": [3, 4],
         "label": "Slots 3–4 · economy, skip Starting Cash", "children": [
             {"id": "labs.economy.coins_wave", "type": "research", "lab_id": "labs.coins-wave",
              "to_level": 20, "label": "Coins / Wave to about 20"},
             {"id": "labs.economy.then", "type": "lab_pool", "selection": "ordered",
              "lab_ids": ["labs.cash-bonus", "labs.coins-kill-bonus"],
              "label": "Then Cash Bonus, then Coins / Kill"}]},
        {"id": "labs.flex", "type": "slot_track", "slots": [5], "label": "Slot 5 · flex", "children": [
            {"id": "labs.flex.pool", "type": "lab_pool", "selection": "cheapest",
             "lab_ids": ["labs.buy-multiplier", "labs.workshop-attack-discount",
                         "labs.workshop-defense-discount", "labs.workshop-utility-discount"],
             "label": "Buy Multiplier, Workshop discounts"}]},
    ])


def template_rules() -> dict[str, Any]:
    """Save 10% toward each Game Speed level instead of pausing Workshop for 1M."""
    return {
        "coins": {"lab_share": {"mode": "save_pct", "pct": 10}, "workshop_spend_limit_pct": 100},
        "labs": {"auto_start": True, "idle_fill": "shortest_under_30m",
                 "pool": {"selection": "cheapest", "max_price_pct_of_wallet": 10, "max_seconds": None}},
        "gems": {"auto_unlock_lab_slots": True, "spend_limit_pct": 100, "keep": 0},
    }


def template_lab_list() -> tuple[dict[str, Any], ...]:
    """The early-game ranked list: Game Speed on slot 1, Labs Speed on slot 2, the rest ranked.

    Order from the spec's template table (tier list v29 + the Discord Lab Progression Guide).
    Any lab without a price table in the catalog is left out of the template.
    """
    rows = [
        ("game_speed", "labs.game-speed", 7, "S+", 1, "Game Speed to max"),
        ("unlock_perks", "labs.unlock-perks", 1, "S+", None, "Unlock Perks"),
        ("first_perk", "labs.first-perk-choice", 1, "S+", None, "First Perk Choice"),
        ("perk_options", "labs.perk-option-quantity", 2, "S+", None, "Perk Option Quantity"),
        ("ban_perks", "labs.ban-perks", 1, "S", None, "First perk ban"),
        ("light_speed", "labs.light-speed-shots", 1, "S", None, "Light Speed Shots when affordable"),
        ("coins_wave", "labs.coins-wave", 10, "B", None, "Coins / Wave while under 100 waves"),
        ("labs_speed_50", "labs.labs-speed", 50, "S", 2, "Labs Speed to 50"),
        ("coins_kill", "labs.coins-kill-bonus", 30, "A", None, "Coins / Kill Bonus to 30"),
        ("cash_bonus", "labs.cash-bonus", 20, "A", None, "Cash Bonus to 20"),
        ("attack_speed", "labs.attack-speed", 50, "A", None, "Attack Speed to 50"),
        ("health", "labs.health", 30, "B", None, "Health: fast early levels"),
        ("damage", "labs.damage", 30, "B", None, "Damage: fast early levels"),
        ("standard_perks", "labs.standard-perks-bonus", 10, "S", None, "Standard Perks Bonus"),
        ("trade_off", "labs.improve-trade-off-perks", 5, "S", None, "Improve Trade-Off Perks"),
        ("ws_attack", "labs.workshop-attack-discount", 20, "C", None, "Workshop Attack Discount: cheap levels"),
        ("ws_defense", "labs.workshop-defense-discount", 20, "C", None, "Workshop Defense Discount: cheap levels"),
        ("ws_utility", "labs.workshop-utility-discount", 20, "C", None, "Workshop Utility Discount: cheap levels"),
        ("labs_speed_99", "labs.labs-speed", 99, "A", 2, "Labs Speed to max"),
    ]
    entries = []
    for key, lab_id, level, tier, pin, label in rows:
        entry = lab_catalog.lab(lab_id)
        if entry is None or entry.levels is None:
            continue  # Spec: a lab without a price table is left out of the template.
        item = {"id": f"labs.list.{key}", "lab_id": lab_id, "to_level": min(level, entry.max_level),
                "tier": tier, "label": label}
        if pin is not None:
            item["pin_slot"] = pin
        entries.append(item)
    return validate_labs([{"id": "labs.list", "type": "lab_list", "label": "Early game", "entries": entries}])


def template_lab_list_rules() -> dict[str, Any]:
    """Save 10% of each run toward the waiting Game Speed level, with a cheap idle filler.

    Workshop keeps buying with the coins above the jar; labs may spend the whole wallet.
    """
    return {
        "coins": {"lab_share": {"mode": "save_pct", "pct": 10}, "workshop_spend_limit_pct": 100},
        "labs": {"auto_start": True, "direct_start": True, "idle_fill": "leave_idle",
                 "pool": {"selection": "ordered", "max_price_pct_of_wallet": None, "max_seconds": None},
                 "saving": {"income_margin_pct": 75,
                            "window_hours": {"S+": 72, "S": 24, "A": 12, "B": 4, "C": 0}},
                 "filler": {"enabled": True, "max_price_pct_of_wallet": 10, "min_hours": 1}},
        "gems": {"auto_unlock_lab_slots": True, "spend_limit_pct": 100, "keep": 0},
    }


# ---- Evaluation -----------------------------------------------------------

STALE_SECONDS = 86400
_IDLE_KINDS = {"wait_coins", "inspect", "start", "done"}


@dataclass(frozen=True)
class LabFacts:
    now: float
    wallet_coins: int | None = None
    wallet_gems: int | None = None
    best_tier_1_wave: int | None = None
    slot1: Mapping[str, Any] | None = None
    slot2: Mapping[str, Any] | None = None
    jar: int = 0
    slots: Mapping[int, Mapping[str, Any]] | None = None
    completed_levels: Mapping[str, int] | None = None
    running_research: frozenset[str] = frozenset()
    reserved_research: frozenset[str] = frozenset()
    available_coins: int | None = None
    capabilities: Mapping[int, Mapping[str, bool]] | None = None
    account_id: str | None = None
    scope: LabScope | None = None
    best_waves: Mapping[int, int] | None = None
    coins_per_hour: float | None = None
    # Slots 2-5 from lab-slots.json; None falls back to the legacy `slot2` record.
    slot_ownership: Mapping[int, Mapping[str, Any]] | None = None
    # A complete strip read proves every slot up to here owned.
    owned_floor: int | None = None
    # The fleet's lab-unlock rollout per slot, and this worker's id, for the gem lane.
    rollout: Mapping[int, Any] | None = None
    worker: str | None = None
    # The fleet's lab-starter rollout (lab_starter_rollout.StarterState); None on a solo bot.
    starter: Any = None
    direct_start: bool = False
    card_program: CardProgram | None = None
    card_snapshot: CardSnapshot | None = None
    card_context: CardPlanContext | None = None


@dataclass(frozen=True)
class SlotNow:
    state: str
    level: int | None = None
    completes_at: float | None = None
    overdue_seconds: float | None = None
    read_at: float | None = None
    stale: bool = False
    research_id: str | None = None
    research_name: str | None = None
    owned: bool | None = None
    evidence_status: str = "unknown"
    native_repeat: str = "unknown"


@dataclass(frozen=True)
class SlotNext:
    lab_id: str
    name: str
    level: int | None
    price: int | None
    seconds: int | None


@dataclass(frozen=True)
class SlotPlan:
    slot: int
    now: SlotNow
    next: SlotNext | None
    covered: bool | None
    automated: bool
    why: tuple[str, ...]
    note: str | None = None
    capabilities: Mapping[str, bool] | None = None
    role: str = "target"
    saving_for: SlotNext | None = None
    rehearse: bool = False


@dataclass(frozen=True)
class GemStep:
    block_id: str
    type: str
    label: str
    state: str
    price: int | None
    automated: bool
    slot: int | None = None


@dataclass(frozen=True)
class GemPlan:
    wallet: int | None
    next: GemStep | None
    price: int | None
    have: int | None
    need: int | None
    automated: bool
    why: tuple[str, ...]
    steps: tuple[GemStep, ...]
    eligible_card_goal_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class LabPlan:
    wallet_coins: int | None
    jar: int
    slots: tuple[SlotPlan, ...]
    gems: GemPlan
    strategy_revision: int = 0
    account_id: str | None = None
    scope: LabScope | None = None
    evaluated_at: float | None = None
    saving: Any = None


@dataclass(frozen=True)
class LabAction:
    slot: int
    research: str
    target_level: int
    operation: str
    strategy_revision: int
    reason: str


def _number(value: object) -> float | None:
    return (float(value) if isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0 else None)


def _gs_level(record: Mapping[str, Any] | None) -> int | None:
    level = record.get("game_speed_level") if record else None
    return level if type(level) is int and level >= 1 else None


def _slot1_now(record: Mapping[str, Any] | None, now: float) -> SlotNow:
    if record is None:
        return SlotNow("unknown")
    read_at = _number(record.get("observed_at"))
    stale = read_at is not None and now - read_at > STALE_SECONDS
    kind = record.get("kind")
    if kind == "wait_running":
        completes = _number(record.get("job_completes_at"))
        overdue = now - completes if completes is not None and completes <= now else None
        return SlotNow("researching", _gs_level(record), completes, overdue, read_at, stale,
                       GAME_SPEED, lab_catalog.lab(GAME_SPEED).name, True, "historical")
    if kind in _IDLE_KINDS:
        return SlotNow("idle", _gs_level(record), read_at=read_at, stale=stale,
                       owned=True, evidence_status="historical")
    if kind == "wait_unlock":
        return SlotNow("locked", read_at=read_at, stale=stale,
                       owned=False, evidence_status="historical")
    return SlotNow("unknown", read_at=read_at, stale=stale)


def _ownership_now(record: Mapping[str, Any] | None, now: float) -> SlotNow:
    if record is None:
        return SlotNow("unknown")
    read_at = _number(record.get("observed_at"))
    stale = read_at is not None and now - read_at > STALE_SECONDS
    state = {"locked": "locked", "owned": "owned_unread"}.get(record.get("status"), "unknown")
    return SlotNow(state, read_at=read_at, stale=stale,
                   owned=True if state == "owned_unread" else False if state == "locked" else None,
                   evidence_status="historical" if state != "unknown" else "unknown")


def _observed_now(record: Mapping[str, Any], now: float) -> SlotNow:
    read_at = _number(record.get("observed_at"))
    state = record.get("state")
    if state not in {"idle", "researching", "locked", "owned_unread", "unknown"}:
        state = "unknown"
    target = record.get("target_level")
    level = target if type(target) is int and target >= 1 else None
    finish = _number(record.get("expected_finish")) if state == "researching" else None
    overdue = now - finish if finish is not None and finish <= now else None
    research_id = record.get("research_id") if state == "researching" else None
    catalog = lab_catalog.lab(research_id) if isinstance(research_id, str) else None
    if catalog is None:
        research_id = None
    repeat = record.get("native_repeat")
    native_repeat = (repeat if isinstance(repeat, str) and repeat in {"enabled", "disabled"}
                     and state == "researching" else "unknown")
    return SlotNow(state, level, finish, overdue, read_at,
                   read_at is None or read_at > now or now - read_at > STALE_SECONDS,
                   research_id, catalog.name if catalog else None,
                   True if state in {"researching", "idle", "owned_unread"} else
                   False if state == "locked" else None,
                   "current" if record.get("confirmed") is True and not record.get("preview_only")
                   else "historical" if state != "unknown" else "unknown", native_repeat)


def _known_levels(record: Mapping[str, Any] | None) -> tuple[dict[str, int], dict[str, int]]:
    """Completed and in-progress levels we actually read. Only Game Speed."""
    if record is None:
        return {}, {}
    kind, level = record.get("kind"), _gs_level(record)
    if kind == "done":
        return {GAME_SPEED: _max_level(GAME_SPEED)}, {}
    if level is None:
        return {}, {}
    if kind == "wait_running":
        return {GAME_SPEED: level - 1}, {GAME_SPEED: level}
    if kind in _IDLE_KINDS:
        return {GAME_SPEED: level - 1}, {}
    return {}, {}


def _next_level(lab_id: str, known: Mapping[str, int], running: Mapping[str, int]) -> int | None:
    completed = known.get(lab_id)
    if completed is None:
        return None
    level = completed + 1
    return level + 1 if running.get(lab_id) == level else level


def _option(lab_id: str, level: int | None) -> SlotNext:
    entry = lab_catalog.lab(lab_id)
    assert entry is not None
    row = lab_catalog.level(lab_id, level) if level is not None else None
    return SlotNext(lab_id, entry.name, level, row.coins if row else None, row.seconds if row else None)


def _pool_choice(block: Mapping[str, Any], facts: LabFacts, pool: Any,
                 known: Mapping[str, int], running: Mapping[str, int],
                 why: list[str], unavailable: set[str], on_blocked: str) -> SlotNext | None:
    selection = block.get("selection", pool.selection)
    max_seconds = block.get("max_seconds", pool.max_seconds)
    max_pct = block.get("max_price_pct_of_wallet", pool.max_price_pct_of_wallet)
    caps = block.get("caps", {})
    candidates: list[tuple[int, SlotNext]] = []
    for index, lab_id in enumerate(block["lab_ids"]):
        if lab_id in unavailable:
            continue
        entry = lab_catalog.lab(lab_id)
        assert entry is not None
        requirement = lab_catalog.tier_one_wave(lab_id)
        if (requirement is not None and facts.best_tier_1_wave is not None
                and facts.best_tier_1_wave < requirement):
            continue
        level = _next_level(lab_id, known, running)
        if level is None and facts.direct_start:
            # The picker still verifies this exact level and price before a purchase.
            level = 1
        cap = caps.get(lab_id, entry.max_level)
        if level is not None and cap is not None and level > cap:
            continue
        option = _option(lab_id, level)
        if max_seconds is not None and option.seconds is not None and option.seconds > max_seconds:
            continue
        budget = facts.available_coins if facts.available_coins is not None else facts.wallet_coins
        if (max_pct is not None and option.price is not None and budget is not None
                and option.price * 100 > budget * max_pct):
            continue
        if on_blocked == "skip" and (level is None or option.price is None or budget is None
                or option.price > budget
                or requirement is not None and facts.best_tier_1_wave is None
                or max_seconds is not None and option.seconds is None
                or max_pct is not None and option.price * 100 > budget * max_pct):
            continue
        candidates.append((index, option))
    if not candidates:
        why.append(f"{block['id']}: no lab in the pool fits the limits")
        return None
    if selection == "cheapest":
        chosen = min(candidates, key=lambda item: (item[1].price is None, item[1].price or 0, item[0]))
    elif selection == "shortest":
        chosen = min(candidates, key=lambda item: (item[1].seconds is None, item[1].seconds or 0, item[0]))
    else:
        chosen = candidates[0]
    why.append(f"{block['id']}: {selection} pick {chosen[1].name}")
    return chosen[1]


def _fact(block: Mapping[str, Any], facts: LabFacts, known: Mapping[str, int]) -> float | None:
    field = block["field"]
    if field == "best_tier_1_wave":
        return facts.best_tier_1_wave
    if field == "game_speed_maxed":
        completed = known.get(GAME_SPEED)
        if completed is not None:
            return int(completed >= _max_level(GAME_SPEED))
        record = facts.slot1
        if record is None:
            return None
        if record.get("kind") == "done":
            return 1
        return 0 if _gs_level(record) is not None else None
    return known.get(block["lab_id"])


def _choose(children: Sequence[Mapping[str, Any]], facts: LabFacts, rules: Any,
            known: Mapping[str, int], running: Mapping[str, int],
            why: list[str], unavailable: set[str], on_blocked: str,
            protected_lab: str | None = None,
            allow_unaffordable_protected: bool = False) -> tuple[str, SlotNext | None, str | None]:
    """First unmet child wins: ("pick", next, block type) | ("wait"|"unknown"|"done", None, None)."""
    for block in children:
        kind = block["type"]
        if kind == "wait":
            why.append(f"{block['id']}: leave the slot idle")
            return "wait", None, None
        if kind == "research":
            lab_id = block["lab_id"]
            entry = lab_catalog.lab(lab_id)
            assert entry is not None
            level = _next_level(lab_id, known, running)
            if level is None and facts.direct_start:
                # A direct start can probe Lv.1 just like a pool choice; the
                # picker must still confirm this exact level before any tap.
                level = 1
            if level is not None and level > block["to_level"]:
                why.append(f"{block['id']}: {entry.name} reached {block['to_level']}")
                continue
            option = _option(lab_id, level)
            requirement = lab_catalog.tier_one_wave(lab_id)
            budget = facts.available_coins if facts.available_coins is not None else facts.wallet_coins
            reason = ("already running or reserved" if lab_id in unavailable else
                      "prerequisite unread" if requirement is not None and facts.best_tier_1_wave is None else
                      "prerequisite unmet" if requirement is not None and facts.best_tier_1_wave < requirement else
                      "level unread" if level is None else
                      "price unknown" if option.price is None else
                      "coins unread" if budget is None else
                      "insufficient coins" if option.price > budget else None)
            if reason is not None:
                why.append(f"{block['id']}: {reason}")
                if (on_blocked == "skip" and (lab_id != protected_lab
                        or allow_unaffordable_protected and reason == "insufficient coins")):
                    continue
                if reason in {"already running or reserved", "prerequisite unmet"}:
                    return "wait", None, None
            why.append(f"{block['id']}: research {entry.name} to {block['to_level']}"
                       + ("" if level is not None else " (level unread)"))
            return "pick", option, "research"
        if kind == "lab_pool":
            chosen = _pool_choice(block, facts, rules.labs.pool, known, running, why, unavailable,
                                  on_blocked)
            if chosen is not None:
                return "pick", chosen, "lab_pool"
            if on_blocked == "wait" and any(item in unavailable for item in block["lab_ids"]):
                return "wait", None, None
            continue
        if kind == "condition":
            value = _fact(block, facts, known)
            if value is None:
                why.append(f"{block['id']}: {block['field']} unread")
                if on_blocked == "skip":
                    continue
                return "unknown", None, None
            branch = "then" if COMPARISONS[block["cmp"]](value, block["value"]) else "else"
            why.append(f"{block['id']}: {block['field']} → {branch}")
            outcome = _choose(block[branch], facts, rules, known, running, why, unavailable,
                              on_blocked, protected_lab, allow_unaffordable_protected)
            if outcome[0] != "done":
                return outcome
    return "done", None, None


def _gem_label(block: Mapping[str, Any]) -> str:
    kind = block["type"]
    if kind == "unlock_lab_slot":
        return f"Unlock lab slot {block['slot']}"
    if kind == "card_slots":
        return f"Card slots up to {block['up_to']}"
    if kind == "buy_cards":
        return ("Cards for card-buy missions" if block["purpose"] == "card_missions"
                else f"Cards until {', '.join(block['cards'])}")
    if kind == "card_goal":
        return f"Card goal: {block['goal_id']}"
    if kind == "save_for":
        return "Save for modules"
    return "Wait"


def _ownership(facts: LabFacts) -> dict[int, Mapping[str, Any]]:
    """Per-slot ownership (slots 2-5). Without it, the legacy slot-2 record."""
    if facts.slot_ownership is not None:
        return {slot: record for slot, record in facts.slot_ownership.items()
                if slot in (2, 3, 4, 5) and isinstance(record, Mapping)}
    return {2: facts.slot2} if isinstance(facts.slot2, Mapping) else {}


def _card_goal(block: Mapping[str, Any], program: CardProgram | None) -> AcquireGoal | SlotGoal | None:
    if block['type'] == 'card_goal':
        return next((goal for goal in program.goals if goal.id == block['goal_id']), None) if program else None
    if block['type'] == 'card_slots':
        return SlotGoal(id=block['id'], kind='slots', capacity=block['up_to'],
                        when_usable_card=block.get('when_usable_card', False))
    if block['type'] == 'buy_cards' and block.get('purpose') == 'until_cards':
        ids = [card_catalog.resolve_legacy_name(name) for name in block['cards']]
        if ids and all(ids) and len(set(ids)) == len(ids):
            return AcquireGoal(id=block['id'], kind='acquire',
                               targets=tuple(CardTarget(card_id=card_id) for card_id in ids))
    return None


def _gem_met(block: Mapping[str, Any], ownership: Mapping[int, Mapping[str, Any]],
             owned_floor: int | None = None, *, card_program: CardProgram | None = None,
             card_snapshot: CardSnapshot | None = None) -> bool | None:
    """True or False when read. None when we cannot know, which is never a guess.

    Slots unlock in order: an owned higher slot proves this one owned, and a
    locked lower slot proves this one locked.
    """
    if block['type'] in {'card_goal', 'card_slots', 'buy_cards'}:
        goal = _card_goal(block, card_program)
        return goal_met(goal, card_snapshot) if goal is not None and card_snapshot is not None else None
    if block["type"] != "unlock_lab_slot":
        return False
    slot = block["slot"]
    if type(owned_floor) is int and slot <= owned_floor:
        return True
    status = {number: record.get("status") for number, record in ownership.items()}
    if status.get(slot) == "owned" or any(status.get(n) == "owned" for n in range(slot + 1, 6)):
        return True
    if status.get(slot) == "locked" or any(status.get(n) == "locked" for n in range(2, slot)):
        return False
    return None


def gem_lane_blocks(gems: Any) -> tuple[dict[str, Any], ...]:
    """The gem lane as blocks, whether the route stores blocks or legacy steps."""
    return gems.blocks if gems.mode == "blocks" else legacy_gem_blocks(gems.steps)


def next_unlock_slot(blocks: Sequence[Mapping[str, Any]], ownership: Mapping[int, Mapping[str, Any]],
                     owned_floor: int | None = None, *, card_program: CardProgram | None = None,
                     card_snapshot: CardSnapshot | None = None,
                     card_context: CardPlanContext | None = None) -> int | None:
    """The slot the gem lane unlocks next, or None when its next step is not a slot unlock."""
    # Active lab spending cannot rely on a historical snapshot without live authority.
    card_snapshot = current_snapshot(card_context) if card_context is not None else None
    if card_context is not None:
        card_program = card_context.program
    for block in blocks:
        if _gem_met(block, ownership, owned_floor, card_program=card_program,
                    card_snapshot=card_snapshot) is True:
            continue
        return block["slot"] if block["type"] == "unlock_lab_slot" else None
    return None


def _gem_price(block: Mapping[str, Any]) -> int | None:
    if block["type"] == "unlock_lab_slot":
        return lab_catalog.lab_slot_gems(block["slot"])
    if block["type"] == "buy_cards":
        return lab_catalog.CATALOG.card_gems
    return None


def _unlock_line(block: Mapping[str, Any], facts: LabFacts) -> str:
    from lab_unlock_rollout import SlotRollout, rollout_status
    slot = block["slot"]
    if lab_catalog.lab_slot_gems(slot) is None:
        return f"Slot {slot} price unknown"
    return rollout_status((facts.rollout or {}).get(slot) or SlotRollout(), slot, facts.worker)


def _gem_plan(blocks: Sequence[Mapping[str, Any]], facts: LabFacts, rules: Any) -> GemPlan:
    steps: list[GemStep] = []
    why: list[str] = []
    current: GemStep | None = None
    ownership = _ownership(facts)
    card_context = facts.card_context
    program = card_context.program if card_context is not None else facts.card_program
    snapshot = card_context.snapshot if card_context is not None else facts.card_snapshot
    if card_context is not None:
        snapshot = current_snapshot(card_context.model_copy(update={'now': facts.now}))
    elif snapshot is not None and (not 0 <= facts.now - snapshot.observed_at <= EVIDENCE_MAX_AGE
            or snapshot.confidence is None or snapshot.confidence < MIN_CONFIDENCE):
        snapshot = None
    elif snapshot is not None:
        snapshot = snapshot.model_copy(update={'observed_at': facts.now})
    eligible: tuple[str, ...] = ()
    for block in blocks:
        met = _gem_met(block, ownership, facts.owned_floor,
                       card_program=program, card_snapshot=snapshot)
        automated = gem_automated(block, facts.rollout) and rules.gems.auto_unlock_lab_slots
        if block["type"] == "unlock_lab_slot" and not gem_automated(block, facts.rollout):
            why.append(f"{block['id']}: {_unlock_line(block, facts)}")
        if block["type"] == "buy_cards":
            why.append(f"{block['id']}: unavailable; independent card reward/inventory evidence is not calibrated")
        if current is None and met is True:
            state = "done"
            why.append(f"{block['id']}: done")
        elif current is None:
            state = "current"
            why.append(f"{block['id']}: {'ownership unread' if met is None else 'next'}")
            if gem_automated(block, facts.rollout) and not rules.gems.auto_unlock_lab_slots:
                why.append("Auto-unlock off")
        else:
            state = "next"
        price = _gem_price(block)
        if block['type'] == 'card_goal' and state == 'current':
            eligible = (block['goal_id'],)
            if card_context is not None:
                scoped = card_context.model_copy(update={'eligible_goal_ids': eligible, 'now': facts.now,
                                                         'command': None})
                decision = plan_cards(scoped)
                why.append(f"{block['id']}: {decision.reason}")
                automated = decision.kind in {'buy', 'slot'} and decision.goal_id == block['goal_id']
                observed_quote = current_quote(scoped, decision.kind, decision.quantity) if automated else None
                price = observed_quote.price if observed_quote is not None else None
            else:
                why.append(f"{block['id']}: live card context unavailable")
        step = GemStep(block["id"], block["type"], block.get("label") or _gem_label(block),
                       state, price, automated,
                       block["slot"] if block["type"] == "unlock_lab_slot" else None)
        if state == "current":
            current = step
        steps.append(step)
    price = current.price if current else None
    need = price + rules.gems.keep if price is not None else None
    return GemPlan(facts.wallet_gems, current, price, facts.wallet_gems, need,
                   current.automated if current else False, tuple(why), tuple(steps), eligible)


@dataclass(frozen=True)
class SlotContext:
    known: dict[str, int]
    running: dict[str, int]
    unavailable: set[str]
    nows: dict[int, SlotNow]


def _slot_context(facts: LabFacts) -> SlotContext:
    """Known and running levels, busy labs and per-slot Now - shared by every lane shape."""
    known, running = _known_levels(facts.slot1)
    # The newest reading wins: a stale account revision never lowers the slot-1 record's level.
    for key, level in (facts.completed_levels or {}).items():
        if lab_catalog.lab(key) is not None and type(level) is int and level >= 0:
            known[key] = max(known.get(key, level), level)
    unavailable = set(facts.running_research) | set(facts.reserved_research)
    for record in (facts.slots or {}).values():
        if record.get("state") != "researching":
            continue
        lab_id = record.get("research_id")
        if isinstance(lab_id, str) and lab_catalog.lab(lab_id) is not None:
            unavailable.add(lab_id)
            target = record.get("target_level")
            if type(target) is int and target >= 1:
                running[lab_id] = target
                known[lab_id] = max(known.get(lab_id, 0), target - 1)
    if facts.slot1 and facts.slot1.get("kind") == "wait_running":
        unavailable.add(GAME_SPEED)
    ownership = _ownership(facts)
    nows = {1: _slot1_now(facts.slot1, facts.now),
            **{slot: _ownership_now(ownership.get(slot), facts.now) for slot in (2, 3, 4, 5)}}
    for slot, record in (facts.slots or {}).items():
        if slot in LAB_SLOTS and isinstance(record, Mapping):
            nows[slot] = _observed_now(record, facts.now)
    return SlotContext(known, running, unavailable, nows)


def _capabilities(slot: int, automated: bool, now: SlotNow, facts: LabFacts,
                  planned: bool, rehearse: bool = False) -> dict[str, bool]:
    observed = (facts.slots or {}).get(slot)
    ready = (now.state == "idle" and not now.stale and now.evidence_status == "current"
             and observed is not None and observed.get("confirmed") is True
             and observed.get("preview_only") is not True)
    capabilities = {"observe": True, "plan": planned, "execute": automated and ready,
                    "rehearse": rehearse and not automated and ready}
    if facts.capabilities and slot in facts.capabilities:
        capabilities = {key: capabilities[key] and facts.capabilities[slot].get(key, False)
                        for key in capabilities}
    return capabilities


def evaluate_lab_plan(route: Any, facts: LabFacts) -> LabPlan:
    """Pure: per-slot Now/Next and the next gem step. No reads, writes or clocks."""
    rules = route.rules
    facts = replace(facts, direct_start=rules.labs.direct_start)
    lab_blocks = (route.labs.blocks if route.labs.mode == "blocks"
                  else legacy_lab_blocks(route.labs.steps))
    gem_blocks = gem_lane_blocks(route.gems)
    ctx = _slot_context(facts)
    if is_lab_list(route.labs):
        return evaluate_lab_list(route, facts, ctx=ctx, gems=_gem_plan(gem_blocks, facts, rules))
    known, running, unavailable, nows = ctx.known, ctx.running, ctx.unavailable, ctx.nows
    plans: list[SlotPlan] = []
    remaining_coins = facts.available_coins if facts.available_coins is not None else facts.wallet_coins
    for slot in LAB_SLOTS:
        track = next((item for item in lab_blocks if slot in item["slots"]), None)
        why: list[str] = []
        note: str | None = None
        if track is None:
            outcome, chosen, kind = "none", None, None
            why.append("No track plans this slot")
        else:
            why.append(f"{track['id']}: slots {', '.join(map(str, track['slots']))}")
            policy = track.get("slot_policies", {}).get(str(slot), {})
            if policy.get("paused", track.get("paused", False)):
                outcome, chosen, kind = "wait", None, None
                why.append("Slot paused by strategy")
            else:
                competing = (unavailable.copy()
                            | (facts.starter.blocked_labs(facts.now) if facts.starter else frozenset()))
                if nows[slot].state == "researching":
                    current = (facts.slots or {}).get(slot, {}).get("research_id")
                    if current is None and slot == 1 and facts.slot1:
                        current = GAME_SPEED if facts.slot1.get("kind") == "wait_running" else None
                    competing.discard(current)
                slot_facts = replace(facts, available_coins=remaining_coins)
                outcome, chosen, kind = _choose(track["children"], slot_facts, rules, known, running,
                                               why, competing, policy.get("on_blocked", track.get("on_blocked", "wait")),
                                               GAME_SPEED if slot == 1 else None,
                                               slot == 1 and track.get("allow_unaffordable_game_speed_fallback", False))
            if outcome == "done":
                why.append("Track complete")
        gate = research_gate_for(facts, chosen.lab_id, slot) if chosen is not None else None
        automated = gate is not None and kind in {"research", "lab_pool"} and gate.enabled
        rehearse = gate is not None and kind in {"research", "lab_pool"} and gate.mode == "rehearse"
        if gate is not None and not gate.enabled:
            why.append(gate.reason)
        if (automated or rehearse) and not rules.labs.auto_start:
            automated, rehearse, note = False, False, "Auto-start off"
        if chosen is None and outcome in {"wait", "done"} and rules.labs.idle_fill == "shortest_under_30m":
            note = "Idle fill: shortest lab under 30m (planned)"
        covered = (remaining_coins >= chosen.price
                   if chosen is not None and chosen.price is not None and remaining_coins is not None
                   else None)
        plans.append(SlotPlan(slot, nows[slot], chosen, covered, automated, tuple(why), note,
                              _capabilities(slot, automated, nows[slot], facts, track is not None, rehearse),
                              rehearse=rehearse))
        if chosen is not None and nows[slot].state == "idle":
            unavailable.add(chosen.lab_id)
            if remaining_coins is not None and chosen.price is not None and covered:
                remaining_coins -= chosen.price
    return LabPlan(facts.wallet_coins, facts.jar, tuple(plans), _gem_plan(gem_blocks, facts, rules),
                   getattr(route, "revision", 0), facts.account_id, facts.scope, facts.now)


def choose_lab_action(plan: LabPlan, runtime: Any, *, available_coins: int | None) -> LabAction | None:
    """Choose one safe start. The caller still prepares and verifies its transaction."""
    scope = getattr(runtime, "scope", None)
    if (not isinstance(scope, LabScope) or not scope.bound
            or plan.account_id is None or plan.account_id != scope.account_id
            or not isinstance(plan.scope, LabScope) or not plan.scope.bound or plan.scope != scope
            or _number(plan.evaluated_at) is None
            or type(available_coins) is not int or available_coins < 0):
        return None
    observed = {record.slot: record for record in getattr(runtime, "slots", ())}
    busy = {record.research_id for record in observed.values()
            if getattr(record, "state", None) == "researching" and record.research_id}
    for slot in plan.slots:
        next_research = slot.next
        record = observed.get(slot.slot)
        caps = slot.capabilities or {}
        start = slot.automated and caps.get("execute") is True
        rehearse = not start and slot.rehearse and caps.get("rehearse") is True
        if (next_research is None or next_research.price is None or next_research.level is None
                or not (start or rehearse) or slot.covered is not True
                or slot.now.state != "idle" or slot.now.stale or next_research.lab_id in busy
                or record is None or record.state != "idle" or not record.confirmed
                or record.scope != scope or record.transaction_id is not None
                or _number(slot.now.read_at) is None
                or slot.now.read_at > plan.evaluated_at
                or record.observed_at != slot.now.read_at
                or available_coins < next_research.price):
            continue
        return LabAction(slot.slot, next_research.lab_id, next_research.level,
                         "start" if start else "rehearse", plan.strategy_revision,
                         "Confirmed idle slot and affordable research")
    return None
