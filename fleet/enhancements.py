"""How far the account is from Workshop enhancements, and what comes in which order.

The rules come from a community wiki, not from the game, and the bot cannot buy
enhancements yet. The export lists levels per track without saying which entry
is which enhancement, so only their sum is used.
"""
from __future__ import annotations

from functools import cache
import json
from pathlib import Path
import sqlite3
from typing import Any

import db

CATALOG_PATH = Path(__file__).resolve().parents[1] / "catalog" / "enhancements.v1.json"
_LEVELS = {"attack": "EnhancementLevel", "defense": "EnhancementDefenseLevel", "utility": "EnhancementUtilityLevel"}


@cache
def catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text())


def _number(value: Any) -> int | None:
    return int(value) if type(value) in (int, float) and value >= 0 else None


def progress(db_path: Path, account_id: str) -> dict[str, Any]:
    """The catalog with this account's best wave, lab level and levels bought."""
    rules = catalog()
    unlock = rules["unlock"]
    result: dict[str, Any] = {
        "unlock": {"tier": unlock["tier"], "wave": unlock["wave"], "best_wave": None, "lab_level": None},
        "open": None, "coins_spent": None, "first_level_coins": rules["first_level_coins"],
        "source_url": rules["source_url"], "can_buy": False,
        "tracks": {name: {"levels_bought": None, "items": rows} for name, rows in rules["tracks"].items()}}
    path = Path(db_path).parent / "game-export.sqlite3"
    if not path.is_file():
        return result
    try:
        with db.reader(path) as conn:
            row = conn.execute("SELECT raw,normalized FROM export_snapshots WHERE account_id=? "
                               "ORDER BY id DESC LIMIT 1", (account_id,)).fetchone()
        if row is None:
            return result
        raw, normalized = json.loads(row[0]), json.loads(row[1])
        waves = raw.get("HighestWaveThisTier")
        # One entry per tier, with an unused one for tier zero.
        if isinstance(waves, list) and len(waves) > unlock["tier"] and waves[0] == 0:
            result["unlock"]["best_wave"] = _number(waves[unlock["tier"]])
        labs = {lab.get("id"): lab.get("level") for lab in normalized["labs"]["research"]}
        result["unlock"]["lab_level"] = _number(labs.get(unlock["lab"]))
        result["coins_spent"] = _number(raw.get("TotalCoinsSpentEnhancements"))
        for name, field in _LEVELS.items():
            levels = raw.get(field)
            if isinstance(levels, list) and all(_number(level) is not None for level in levels):
                result["tracks"][name]["levels_bought"] = sum(map(int, levels))
        if result["unlock"]["lab_level"] is not None:
            result["open"] = result["unlock"]["lab_level"] > 0
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return result
