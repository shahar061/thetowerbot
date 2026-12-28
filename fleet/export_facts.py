"""Workshop planning facts from the game's own export.

Screen readings of the Workshop only refresh when a visit succeeds, so a visit
that keeps failing left the planner on prices weeks old. The export carries the
exact permanent levels, and the catalog ladder turns a level into its next
price.

Planning evidence only. Nothing here authorizes a purchase: the buyer still
reads the live row, price and wallet before every tap.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
from typing import Any, Mapping

import db
import lab_catalog
import upgrades
import workshop_levels
from fleet.build_route_eval import RouteFacts
from game_export_store import STALE_AFTER_SECONDS
from transactions import abbreviation_slack

SOURCE = "game_export"
# A paid discount lab makes the live price lower than the catalog's.
_DISCOUNT_LABS = {"ATTACK": "labs.workshop-attack-discount",
                  "DEFENSE": "labs.workshop-defense-discount",
                  "UTILITY": "labs.workshop-utility-discount"}


@dataclass(frozen=True)
class ExportWorkshop:
    exported_at: float
    coins: int | None
    levels: Mapping[str, int]
    # Categories whose catalog prices are known to apply without a discount.
    list_price_categories: frozenset[str]
    lab_levels: Mapping[str, int]


def _levels(rows: Any) -> dict[str, int]:
    """Exact levels, or nothing when any of them cannot be this catalog's.

    The index mapping is verified for one game version, and the game updates
    often. A reordered or widened array would put a level past the maximum of
    the upgrade it is attributed to, so one impossible level rejects them all.
    """
    ladders = workshop_levels.ladders()
    levels: dict[str, int] = {}
    for row in rows if isinstance(rows, list) else ():
        concept = row.get("id")
        uid = concept.removeprefix("stats.") if isinstance(concept, str) else ""
        ladder = ladders.get(uid)
        level = row.get("level")
        if ladder is None or level is None or upgrades.by_id(uid) is None:
            continue
        if (type(level) not in (int, float) or level != int(level)
                or not 0 <= level <= ladder.max_level):
            return {}
        levels[uid] = int(level)
    return levels


def _lab_levels(exported: Mapping[Any, Any]) -> dict[str, int]:
    """Exact levels of the labs with a price table; one impossible level rejects them all."""
    levels = {lab.id: exported[lab.id] for lab in lab_catalog.CATALOG.labs
              if lab.max_level is not None and type(exported.get(lab.id)) is int}
    if any(not 0 <= level <= lab_catalog.lab(lab_id).max_level for lab_id, level in levels.items()):
        return {}
    return levels


@lru_cache(maxsize=8)
def _snapshot(path: Path, snapshot_id: int, exported_at: float) -> ExportWorkshop | None:
    """One stored export. Rows never change, and parsing them is not free."""
    with db.reader(path) as conn:
        row = conn.execute("SELECT normalized FROM export_snapshots WHERE id=?",
                           (snapshot_id,)).fetchone()
    if row is None:
        return None
    export = json.loads(row[0])
    if export["versions"]["export"] != 1:
        return None
    coins = export["wallet"]["coins"]
    labs = {lab.get("id"): lab.get("level") for lab in export["labs"]["research"]}
    return ExportWorkshop(
        exported_at, int(coins) if type(coins) in (int, float) and coins >= 0 else None,
        _levels(export["workshop"]["upgrades"]),
        frozenset(category for category, lab in _DISCOUNT_LABS.items() if labs.get(lab) == 0),
        _lab_levels(labs))


def read_export_workshop(db_path: Path, account_id: str, *, now: float) -> ExportWorkshop | None:
    """The newest stored export of this account, or None when unusable."""
    path = Path(db_path).parent / "game-export.sqlite3"
    if not path.is_file():
        return None
    try:
        if db.bound_account(db_path) != account_id:
            return None
        with db.reader(path) as conn:
            row = conn.execute("SELECT id,exported_at FROM export_snapshots "
                               "WHERE account_id=? ORDER BY id DESC LIMIT 1", (account_id,)).fetchone()
        if row is None or not 0 < float(row[1]) <= now:
            return None
        return _snapshot(path, row[0], float(row[1]))
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def with_export_lab_levels(completed: Mapping[str, int] | None, db_path: Path, account_id: str, *,
                           now: float) -> dict[str, int] | None:
    """Lab levels raised to the ones the game exported.

    Levels never fall, so the higher of the two is the newer. A start still reads the
    level and the price off the picker before it spends anything.
    """
    levels = dict(completed or {})
    export = read_export_workshop(db_path, account_id, now=now)
    for lab_id, level in (export.lab_levels if export is not None else {}).items():
        levels[lab_id] = max(level, levels.get(lab_id, 0))
    return levels or None


def _bought_since(db_path: Path, since: float) -> tuple[dict[str, int], frozenset[str]]:
    """Confirmed buys after the export, and the rows whose buys are uncertain."""
    with db.reader(db_path) as conn:
        rows = conn.execute(
            "SELECT item,category,kind,detail FROM ledger WHERE dry_run=0 AND ts>? AND "
            "(kind='WORKSHOP_BUY' OR (kind='BUY_SKIPPED' AND reason='unconfirmed'))",
            (since,)).fetchall()
    bought: dict[str, int] = {}
    uncertain: set[str] = set()
    for item, category, kind, detail in rows:
        upgrade = upgrades.resolve(item, category)
        if upgrade is None:
            continue
        try:
            verdict = json.loads(detail or "{}").get("verdict")
        except (ValueError, AttributeError):
            verdict = None
        if kind == "WORKSHOP_BUY" and verdict in {"bought", "free"}:
            bought[upgrade.id] = bought.get(upgrade.id, 0) + 1
        else:
            uncertain.add(upgrade.id)
    return bought, frozenset(uncertain)


def apply_export(facts: RouteFacts, export: ExportWorkshop | None, db_path: Path,
                 *, maxed_at: Mapping[str, float]) -> RouteFacts:
    """Replace older screen evidence with the export; newer readings always win.

    `maxed_at` is when each row in `facts.maxed_ids` was read as MAX.
    """
    if export is None:
        return facts
    bought, uncertain = _bought_since(db_path, export.exported_at)
    ladders = workshop_levels.ladders()
    prices, evidence = dict(facts.prices), dict(facts.price_evidence)
    values, maxed = dict(facts.values), set(facts.maxed_ids)
    levels: dict[str, int] = {}
    for uid, exported_level in export.levels.items():
        if uid in uncertain:
            continue
        ladder = ladders[uid]
        level = levels[uid] = min(exported_level + bought.get(uid, 0), ladder.max_level)
        if level > 0:
            # The ladder is the value before lab and card bonuses, so it can
            # only raise an older reading. Falling stats keep what was read.
            base = ladder.values[level]
            if uid not in values or (ladder.values[-1] >= ladder.values[0] and base > values[uid]):
                values[uid] = base
        read_at = evidence.get(uid, {}).get("observed_at")
        if ((uid in prices and type(read_at) in (int, float) and read_at >= export.exported_at)
                or (uid in maxed and maxed_at.get(uid, 0) >= export.exported_at)):
            continue
        if level >= ladder.max_level:
            maxed.add(uid)
            prices.pop(uid, None)
            evidence.pop(uid, None)
            continue
        maxed.discard(uid)
        price = ladder.next_coins[level]
        upgrade = upgrades.by_id(uid)
        if price is None or upgrade is None or upgrade.category not in export.list_price_categories:
            continue
        # The game draws prices abbreviated; cover the most it can round up by.
        prices[uid] = price + abbreviation_slack(price)
        evidence[uid] = {"source": SOURCE, "observed_at": export.exported_at}
    wallet, observed_at = facts.wallet_coins, facts.observed_at
    if (export.coins is not None and not bought and not uncertain
            and facts.now is not None and facts.now - export.exported_at <= STALE_AFTER_SECONDS
            and (wallet is None or observed_at is None or export.exported_at > observed_at)):
        wallet, observed_at = export.coins, export.exported_at
    return replace(facts, prices=prices, price_evidence=evidence, values=values,
                   maxed_ids=tuple(sorted(maxed)), workshop_levels=levels,
                   wallet_coins=wallet, observed_at=observed_at)


def current_levels(export: ExportWorkshop, db_path: Path) -> dict[str, int]:
    """The exported levels plus the confirmed buys since, for display and forecasts."""
    bought, _ = _bought_since(db_path, export.exported_at)
    ladders = workshop_levels.ladders()
    return {uid: min(level + bought.get(uid, 0), ladders[uid].max_level) for uid, level in export.levels.items()}
