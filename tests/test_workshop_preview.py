"""The Workshop planner: levels, prices, the next buys and the road to enhancements."""
from __future__ import annotations

from dataclasses import replace
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import workshop_levels
from fleet import enhancements, workshop_preview
from fleet.build_route import EffectiveRoute, RouteDocument
from fleet.build_route_eval import RouteFacts
from fleet.strategy_blocks import validate_program
from game_export_store import ExportStore
from tests.test_account_planning import _setup
from tests.test_export_facts import attack_levels

LADDERS = workshop_levels.ladders()


def route(*order: str) -> EffectiveRoute:
    blocks = validate_program([{"id": f"buy-{uid}", "type": "buy", "upgrade_id": uid} for uid in order], "workshop")
    base = RouteDocument.compatibility().baseline
    return EffectiveRoute(1, replace(base.workshop, mode="blocks", blocks=blocks), base.battle, base.gems,
                          base.labs, "test", base.rules, base.cards, base.tournament)


def facts(wallet: int, **levels: int) -> RouteFacts:
    now = time.time()
    return RouteFacts("A", "W", "main_menu", now, now, best_tier_1_wave=100, wallet_coins=wallet,
                      lifetime_coins=10**9, confirmed_purchases={}, visit_id="v",
                      prices={uid: LADDERS[uid].next_coins[level] for uid, level in levels.items()},
                      values={uid: LADDERS[uid].values[level] for uid, level in levels.items()})


def test_buys_follow_the_ladder_until_the_coins_run_out() -> None:
    steps = [LADDERS["damage"].next_coins[level] for level in (5, 6, 7)]
    result = workshop_preview.next_buys(route("damage"), facts(sum(steps) + 1, damage=5), {"damage": 5})
    assert [(row["id"], row["count"], row["to_level"]) for row in result["buys"]] == [("damage", 3, 8)]
    assert result["coins"] == sum(steps) and result["left"] == 1
    assert result["stop"]


def test_the_limit_ends_a_long_list_without_a_reason() -> None:
    result = workshop_preview.next_buys(route("damage"), facts(10**9, damage=5), {"damage": 5}, limit=4)
    assert result["buys"][0]["count"] == 4 and result["stop"] is None and result["waiting"] is None


def test_a_reached_maximum_moves_on_to_the_next_upgrade() -> None:
    top = LADDERS["attack_speed"].max_level
    result = workshop_preview.next_buys(route("attack_speed", "damage"), facts(10**12, attack_speed=top - 1, damage=5),
                                        {"attack_speed": top - 1, "damage": 5}, limit=3)
    assert [(row["id"], row["to_level"]) for row in result["buys"]] == [("attack_speed", top), ("damage", 7)]


def test_a_price_read_before_the_level_is_not_shown_as_current() -> None:
    old = replace(facts(10**9, damage=5), prices={"damage": 1}, price_evidence={"damage": {"observed_at": 100.0}})
    row = next(row for row in workshop_preview.rows(old, {"damage": 5}, exported_at=200.0) if row["id"] == "damage")
    assert (row["price"], row["price_source"]) == (LADDERS["damage"].next_coins[5], "at_most")
    fresh = next(row for row in workshop_preview.rows(old, {"damage": 5}, exported_at=50.0) if row["id"] == "damage")
    assert (fresh["price"], fresh["price_source"]) == (1, "read")


def test_coins_kept_for_labs_are_left_alone() -> None:
    price = LADDERS["damage"].next_coins[5]
    held = replace(facts(price * 3, damage=5), lab_coin_jar=price * 3)
    assert workshop_preview.next_buys(route("damage"), held, {"damage": 5})["buys"] == []


def test_a_discounted_price_stays_discounted() -> None:
    listed = LADDERS["health"].next_coins
    level = next(index for index, price in enumerate(listed) if price and price > 1000)
    half = replace(facts(10**9, health=level), prices={"health": listed[level] // 2})
    result = workshop_preview.next_buys(route("health"), half, {"health": level}, limit=2)
    assert result["coins"] == pytest.approx((listed[level] + listed[level + 1]) / 2, rel=.01)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client, _service, choice, *_ = _setup(tmp_path)
    waves = [0] * 22
    waves[1], waves[12] = 4000, 31
    value = {"ExportVersion": 1, "VersionNumber": 1330, "DataVersion": 37, "Coins": 5000, "Gems": 20,
             "ExportedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 5)),
             "HighestWaveThisTier": waves, "ResearchLevel": [0] * 200, "RoundActiveBool": False,
             "UpgradeWorkshopLevel": attack_levels(damage=5, attack_speed=99), "TotalCoinsSpentEnhancements": 0,
             "EnhancementLevel": [0] * 20, "EnhancementDefenseLevel": [0] * 20, "EnhancementUtilityLevel": [2, 1]}
    ExportStore(choice.db_path, "ACCOUNT1").ingest(value, endpoint="device", scope_key="scope", captured_at=time.time())
    return client


def test_the_endpoint_lists_levels_prices_and_the_road_to_enhancements(client: TestClient) -> None:
    body = client.get("/api/account/workshop").json()
    rows = {row["id"]: row for row in body["upgrades"]}
    assert (rows["damage"]["level"], rows["damage"]["price"]) == (5, LADDERS["damage"].next_coins[5])
    assert rows["attack_speed"]["maxed"] is True and rows["attack_speed"]["price"] is None
    assert body["wallet"] == 5000
    ahead = body["enhancements"]
    assert ahead["unlock"] == {"tier": 12, "wave": 60, "best_wave": 31, "lab_level": 0}
    assert ahead["open"] is False and ahead["can_buy"] is False
    assert [ahead["tracks"][name]["levels_bought"] for name in ("attack", "defense", "utility")] == [0, 0, 3]
    assert "ACCOUNT1" not in str(body)


def test_reading_the_workshop_writes_nothing(client: TestClient, tmp_path: Path) -> None:
    def files() -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in tmp_path.rglob("*")
                if path.is_file() and not path.name.endswith(("-shm", "-wal"))}
    before = files()
    assert client.get("/api/account/workshop").status_code == 200
    assert files() == before


def test_enhancement_rules_open_in_the_order_of_their_price() -> None:
    for rows in enhancements.catalog()["tracks"].values():
        assert len(rows) == 6
        assert [row["after_coins"] for row in rows] == sorted(row["after_coins"] for row in rows)


def _draft(order: list[str], **stops: int) -> dict:
    baseline = RouteDocument.compatibility().baseline.to_dict()
    baseline["workshop"].update(mode="blocks", blocks=[
        {"id": f"save.{uid}", "type": "save_for", "hold": True, "goal": [
            {"id": f"row.{uid}", "type": "pool", "upgrade_ids": [uid], "selection": "priority",
             **({"stop_levels": {uid: stops[uid]}} if uid in stops else {})}]} for uid in order])
    return baseline


def test_a_draft_is_forecast_up_to_its_stop_level_and_nothing_is_saved(client: TestClient, tmp_path: Path) -> None:
    def files() -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in tmp_path.rglob("*")
                if path.is_file() and not path.name.endswith(("-shm", "-wal"))}
    before = files()
    answer = client.post("/api/account/workshop/draft", json={"baseline": _draft(["damage", "critical_factor"], damage=8)})
    assert answer.status_code == 200, answer.text
    buys = [(row["id"], row["to_level"]) for row in answer.json()["next"]["buys"]]
    assert buys[0] == ("damage", 8)
    assert files() == before


def test_a_draft_the_bot_cannot_use_is_refused(client: TestClient) -> None:
    draft = _draft(["damage"])
    draft["workshop"]["blocks"][0]["type"] = "nonsense"
    assert client.post("/api/account/workshop/draft", json={"baseline": draft}).status_code == 422
