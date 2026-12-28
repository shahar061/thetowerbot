"""The game's own export corrects older Workshop screen readings."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import time

import pytest

import db
import game_export
import workshop_levels
from fleet.build_route_runtime import BuildRouteRuntime
from fleet.export_facts import read_export_workshop, with_export_lab_levels
from fleet.reroll_progress import RerollProgress
from game_export_store import ExportStore
from tests.test_reroll_progress import complete_starter, worker

ACCOUNT = "ACCOUNT-A"


def attack_levels(**levels: int) -> list[int]:
    rows = game_export._WORKSHOP["attack"]
    result = [0] * (max(rows) + 1)
    for index, row in rows.items():
        result[index] = levels.get((row["id"] or "").removeprefix("stats."), 0)
    return result


def ingest(root: Path, at: float, *, levels: list[int], coins: float = 5000,
           discount: int = 0, account: str = ACCOUNT) -> None:
    labs = [0] * (max(game_export._LABS) + 1)
    labs[next(i for i, row in game_export._LABS.items()
              if row["id"] == "labs.workshop-attack-discount")] = discount
    # A game version newer than the verified mapping, as on a real device.
    value = {"ExportVersion": 1, "VersionNumber": 1330, "DataVersion": 37,
             "ExportedAt": datetime.fromtimestamp(at, timezone.utc).isoformat(),
             "Coins": coins, "Gems": 20, "RoundActiveBool": False,
             "ResearchLevel": labs, "UpgradeWorkshopLevel": levels}
    ExportStore(root / "tower_bot.db", account).ingest(
        value, endpoint="device:1", scope_key="generation-1", captured_at=at + 1)


@pytest.fixture
def progress(tmp_path: Path) -> RerollProgress:
    value = worker(tmp_path)
    complete_starter(value)
    value.route_runtime = BuildRouteRuntime(tmp_path, value.root.name, ACCOUNT)
    return value


def buy(progress: RerollProgress, at: float, verdict: str = "bought") -> None:
    with db.connect(progress.root / "tower_bot.db") as conn:
        conn.execute("INSERT INTO ledger(ts,kind,item,category,currency,delta,dry_run,detail) "
                     "VALUES(?,'WORKSHOP_BUY','Damage','ATTACK','coins',-30,0,?)",
                     (at, json.dumps({"verdict": verdict})))


def test_a_newer_export_sets_price_level_and_wallet(progress: RerollProgress) -> None:
    progress.observe_prices({"damage": 30}, 100)
    at = time.time() + 1
    ladder = workshop_levels.ladders()["damage"]
    ingest(progress.root, at, levels=attack_levels(damage=5))
    time.sleep(max(0, at - time.time()) + .01)
    facts = progress.route_facts()
    assert facts.prices["damage"] == ladder.next_coins[5]
    assert facts.price_evidence["damage"] == {
        "source": "game_export", "observed_at": pytest.approx(at, abs=.001)}
    assert facts.values["damage"] == ladder.values[5]
    assert (facts.wallet_coins, facts.observed_at) == (5000, pytest.approx(at, abs=.001))


def test_a_newer_screen_reading_wins(progress: RerollProgress) -> None:
    ingest(progress.root, time.time() - 60, levels=attack_levels(damage=5, attack_speed=99))
    progress.observe_prices({"damage": 31}, 100)
    facts = progress.route_facts()
    assert facts.prices["damage"] == 31
    assert facts.price_evidence["damage"]["source"] == "observed"
    assert facts.wallet_coins == 100
    assert "attack_speed" in facts.maxed_ids and "attack_speed" not in facts.prices


def test_buys_after_the_export_move_the_level_and_hold_the_wallet(progress: RerollProgress) -> None:
    at = time.time() - 60
    ingest(progress.root, at, levels=attack_levels(damage=5))
    buy(progress, at + 10)
    facts = progress.route_facts()
    assert facts.prices["damage"] == workshop_levels.ladders()["damage"].next_coins[6]
    assert facts.wallet_coins != 5000


def test_an_uncertain_buy_leaves_the_row_to_the_screen(progress: RerollProgress) -> None:
    at = time.time() - 60
    ingest(progress.root, at, levels=attack_levels(damage=5))
    buy(progress, at + 10, "unproven")
    facts = progress.route_facts()
    assert facts.price_evidence.get("damage", {}).get("source") != "game_export"
    assert facts.wallet_coins != 5000


def test_a_discount_lab_withholds_catalog_prices_but_not_levels(progress: RerollProgress) -> None:
    ingest(progress.root, time.time() - 60, levels=attack_levels(damage=5), discount=3)
    facts = progress.route_facts()
    assert facts.price_evidence.get("damage", {}).get("source") != "game_export"
    assert facts.values["damage"] == workshop_levels.ladders()["damage"].values[5]


def test_an_old_export_does_not_set_the_wallet(progress: RerollProgress) -> None:
    ingest(progress.root, time.time() - 3600, levels=attack_levels(damage=5))
    facts = progress.route_facts()
    assert facts.wallet_coins != 5000
    assert facts.price_evidence["damage"]["source"] == "game_export"


def test_an_impossible_level_rejects_every_level(tmp_path: Path) -> None:
    progress = worker(tmp_path)
    ingest(progress.root, time.time() - 60, levels=attack_levels(damage=5, attack_speed=100))
    result = read_export_workshop(progress.root / "tower_bot.db", ACCOUNT, now=time.time())
    assert result is not None and result.levels == {}


def test_another_account_or_a_missing_file_gives_nothing(tmp_path: Path) -> None:
    progress = worker(tmp_path)
    path = progress.root / "tower_bot.db"
    assert read_export_workshop(path, ACCOUNT, now=time.time()) is None
    ingest(progress.root, time.time() - 60, levels=attack_levels(damage=5))
    assert read_export_workshop(path, "ACCOUNT-B", now=time.time()) is None


def test_exported_lab_levels_replace_older_screen_readings(progress: RerollProgress) -> None:
    ingest(progress.root, time.time() - 60, levels=attack_levels(), discount=7)
    path = progress.root / "tower_bot.db"
    seen = {"labs.workshop-attack-discount": 3, "labs.health": 4}
    levels = with_export_lab_levels(seen, path, ACCOUNT, now=time.time())
    assert levels["labs.workshop-attack-discount"] == 7
    # A level the bot saw start after the export stays.
    assert levels["labs.health"] == 4
    assert with_export_lab_levels(seen, path, "ANOTHER", now=time.time()) == seen


def test_an_impossible_lab_level_rejects_them_all(progress: RerollProgress) -> None:
    ingest(progress.root, time.time() - 60, levels=attack_levels(), discount=100)
    assert with_export_lab_levels(None, progress.root / "tower_bot.db", ACCOUNT, now=time.time()) is None
