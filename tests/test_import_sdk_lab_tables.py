from __future__ import annotations

from typing import Any

import pytest

from tools.import_sdk_lab_tables import build, seconds


def _row(level: int, cost: float, duration: str = "1:00:00") -> dict[str, Any]:
    return {"level": level, "cost": cost, "duration": duration}


def _tables(rows: list[dict[str, Any]], unlocks: dict[str, Any], highest: int = 2) -> dict[str, Any]:
    return {"catalog": [{"slug": "gold_bot_cooldown", "name": "Gold Bot - Cooldown", "levels": rows}],
            "aliases": {"gold_bot_cooldown": "golden_bot_cooldown"}, "unlocks": unlocks,
            "research": [{"slug": "golden_bot_cooldown", "displayName": "Golden Bot - Cooldown", "levelMax": highest}]}


UNLOCK = {"Gold Bot - Cooldown": {"tier": 5, "wave": 80}}


@pytest.mark.parametrize(("text", "expected"), [
    ("27:46:00", 99960), ("1144:12:17.000", 4119137), ("10d 19h 11m", 933060)])
def test_seconds_reads_every_spelling(text: str, expected: int) -> None:
    assert seconds(text) == expected


def test_a_missing_lab_is_added_under_the_games_name() -> None:
    (lab,) = build(_tables([_row(0, 0, "0:00:00"), _row(1, 5e9), _row(2, 1e20)], UNLOCK), [], "2026-12-28")
    assert lab["name"] == "Golden Bot - Cooldown" and lab["unlock"] == [{"tier": 5, "wave": 80}]
    assert [(row["level"], row["coins"]) for row in lab["levels"]] == [(1, 5 * 10**9), (2, 10**20)]


@pytest.mark.parametrize("rows", [
    [_row(1, 9), _row(2, 8)],                                 # price falls
    [_row(1, 8, "2:00:00"), _row(2, 9, "1:00:00")],           # time falls
    [_row(1, 8)],                                             # a level is missing
])
def test_an_unreliable_table_stays_unpriced(rows: list[dict[str, Any]]) -> None:
    (lab,) = build(_tables(rows, UNLOCK), [], "2026-12-28")
    assert lab["levels"] is None and lab["max_level"] is None


def test_a_known_price_stays_and_an_unknown_unlock_leaves_the_lab_out() -> None:
    tables = _tables([_row(1, 8), _row(2, 9)], UNLOCK)
    (added,) = build(tables, [], "2026-12-28")
    known = {**added, "levels": [{"level": 1, "coins": 1, "seconds": 1}], "source_url": "https://example.org"}
    assert build(tables, [known], "2026-12-28") == [known]
    assert build(_tables([_row(1, 8), _row(2, 9)], {}), [], "2026-12-28") == []
