"""Skip once, hold and ask first: the areas a person keeps the bot out of."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import config
import events
from autopilot import AutopilotState
from events import EventBus
from holds import Holds
from lab_plan import LabVisitOptions
from sinks.sse import SseSink
from sinks.state import BotState
from strategy import CardPolicy
from tests.test_card_runtime import cards_runtime  # noqa: F401
from tests.test_lab_towerbot import action, bot as lab_bot, decision
from tests.test_shopping_loop import a_policy, navigated
from web.app import create_app


def test_a_skip_ends_with_the_next_battle(tmp_path):
    path = tmp_path / "holds.json"
    holds = Holds(path, "a")
    holds.set("workshop", skip=True)
    # The bot is restarted in the middle of a battle: that is no new battle.
    holds = Holds(path, "a")
    holds.battle_started()
    assert holds.held("workshop") == "skip" and holds.held("labs") is None
    holds.between_battles()
    holds = Holds(path, "a")
    assert holds.held("workshop") == "skip"
    holds.battle_started()
    assert holds.held("workshop") is None and Holds(path, "a").held("workshop") is None


def test_a_hold_stays_until_it_is_opened(tmp_path):
    holds = Holds(tmp_path / "holds.json", "a")
    holds.set("cards", mode="hold")
    holds.set("cards", yes=True)  # An answer, but nobody asked.
    holds.between_battles()
    holds.battle_started()
    assert holds.held("cards") == "hold"
    holds.set("cards", mode="free")
    assert holds.held("cards") is None


def test_a_yes_is_good_for_one_break():
    holds = Holds(None, "a")
    holds.set("labs", mode="ask")
    assert holds.held("labs") == "ask"
    holds.set("labs", yes=True)
    assert holds.held("labs") is None
    holds.between_battles()
    holds.battle_started()
    assert holds.held("labs") == "ask"
    holds.set("labs", yes=True)
    holds.set("labs", skip=True)
    assert holds.held("labs") == "skip"


def test_another_account_starts_free_and_damage_holds_everything(tmp_path):
    path = tmp_path / "holds.json"
    Holds(path, "a").set("labs", mode="hold")
    assert Holds(path, "b").held("labs") is None
    path.write_text("{")
    damaged = Holds(path, "a")
    assert {damaged.held(area) for area in ("workshop", "labs", "cards")} == {"hold"}
    with pytest.raises(ValueError):
        damaged.set("gems", mode="hold")
    with pytest.raises(ValueError):
        damaged.set("labs", mode="maybe")


# -- through the loop ---------------------------------------------------------


@pytest.mark.parametrize("want", [{"skip": True}, {"mode": "hold"}, {"mode": "ask"}])
def test_a_held_workshop_is_passed_by(bot_on_main_menu, want):
    bot = bot_on_main_menu(a_policy())
    bot.runs.completed = 1
    bot.holds.set("workshop", **want)
    bot.run_once()
    assert not bot.shopping.active and navigated(bot.bus) == ["BATTLE"]


def test_no_trip_home_for_a_held_workshop(bot_on_game_over):
    bot = bot_on_game_over(a_policy())
    bot.runs.completed = 1
    bot.run_once()
    assert navigated(bot.bus) == ["HOME"]
    bot = bot_on_game_over(a_policy())
    bot.runs.completed = 1
    bot.holds.set("workshop", mode="hold")
    bot.run_once()
    assert navigated(bot.bus) == ["RETRY"]


def test_a_yes_opens_the_workshop(bot_on_main_menu):
    bot = bot_on_main_menu(a_policy())
    bot.runs.completed = 1
    bot.holds.set("workshop", mode="ask")
    bot.holds.set("workshop", yes=True)
    bot.run_once()
    assert bot.shopping.active


def test_a_hold_closes_a_visit_before_its_next_buy(bot_on_main_menu):
    bot = bot_on_main_menu(a_policy(armed=True))
    bot.shopping.begin(a_policy(armed=True), run_count=1)
    bot.holds.set("workshop", mode="hold")
    for _ in range(3):
        bot.run_once()
    assert not [event for event in bot.bus.published if isinstance(event, events.PurchasePlanned)]
    assert bot._without_held(a_policy()).workshop == ()


def test_cards_and_workshop_are_held_apart(bot_on_main_menu):
    bot = bot_on_main_menu(a_policy())
    policy = a_policy(cards=CardPolicy(enabled=True))
    bot.holds.set("cards", mode="hold")
    kept = bot._without_held(policy)
    assert kept.enabled and kept.workshop and not kept.cards.enabled
    bot.holds.set("cards", mode="free")
    bot.holds.set("workshop", mode="hold")
    kept = bot._without_held(policy)
    assert kept.enabled and not kept.workshop and kept.cards.enabled


def test_held_labs_start_and_unlock_nothing():
    bot = lab_bot(action())
    assert bot._request_planned_lab_visit(1000., due=False)
    bot.lab_visit.request(action(), options=LabVisitOptions())
    assert bot._authorize_lab("lab_start", decision(), 1000.)
    # Held in the middle of the visit: the tap that spends is refused.
    bot.holds.set("labs", mode="hold")
    assert not bot._authorize_lab("lab_start", decision(), 1000.)
    bot.lab_visit.cancel("test")
    assert not bot._request_planned_lab_visit(1000., due=True)
    assert not bot._lab_start_due(1000.)


def test_held_cards_still_do_what_a_person_asks(cards_runtime):  # noqa: F811
    h = cards_runtime
    h.bot.holds.set("cards", mode="hold")
    h.tick()
    assert h.bot.card_runtime.reason == "held" and not h.bot.card_runtime.needs_home()
    h.runner.request_cards(h.buy_command)
    h.tick()
    h.tick()
    assert h.inputs == [(11, 12)]


# -- the way in ----------------------------------------------------------------


def test_the_api_passes_a_hold_on():
    asked = []

    class Runner:
        autopilot_state = AutopilotState()

        def status(self):
            return {"running": False, "since": None, "error": None}

        def hold_area(self, area, **wants):
            asked.append((area, wants))
            return {}

    client = TestClient(create_app(state=BotState(), sse=SseSink(), bus=EventBus(), db_path=None,
                                   unknown_dir=config.UNKNOWN_DIR, runner=Runner()))
    assert client.post("/api/holds", json={"area": "labs", "skip": True}).status_code == 200
    assert client.post("/api/holds", json={"area": "tower", "skip": True}).status_code == 422
    assert client.post("/api/holds", json={"area": "labs", "mode": "later"}).status_code == 422
    assert asked == [("labs", {"mode": None, "skip": True, "yes": None})]
