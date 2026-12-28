"""The run plan: when a push or milestone run is due, and when none may start."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import config
import events
import screens
import tier_select
from autopilot import AutopilotState
from events import EventBus
from push_runs import PushRuns
from run_clock import RunClock
from sinks.sse import SseSink
from sinks.state import BotState
from strategy import ControlError, RunPlan, Shopping, Strategy
from tests.conftest import _shopping_bot
from web.app import create_app

SUNDAY_19 = datetime(2026, 12, 27, 19, 0).timestamp()
HOUR = 3600
PLAN = RunPlan(push_days=(0, 6), push_hour=20)


def test_an_untouched_profile_is_written_as_before():
    strategy = Strategy.from_config()
    assert "runs" not in strategy.to_dict()
    planned = strategy.merged({"runs": {"farm_tier": 4, "push_days": [6, 0]}})
    assert planned.runs.push_days == (0, 6)
    assert Strategy.from_dict(planned.to_dict()) == planned
    assert planned.merged({"runs": {"farm_tier": None}}).runs.push_days == (0, 6)


@pytest.mark.parametrize("bad", [
    {"farm_tier": 0}, {"farm_tier": True}, {"push_days": [7]}, {"push_days": "0"}, {"push_hour": 24}, {"push_hour": None},
    {"rest_from": 1}, {"rest_from": 1, "rest_until": 1}, {"unknown": 1}, 3,
])
def test_refuses_a_bad_plan(bad):
    with pytest.raises(ControlError):
        Strategy.from_config().merged({"runs": bad})


def test_a_day_is_due_once_and_survives_a_restart(tmp_path):
    path = tmp_path / "plan.json"
    clock = RunClock(path, "a")
    assert clock.due(PLAN, SUNDAY_19) is None
    assert clock.due(PLAN, SUNDAY_19 + 2 * HOUR) == "push"
    assert RunClock(path, "a").due(PLAN, SUNDAY_19 + 9 * HOUR) == "push"  # The long run before it ended late.
    clock.take("push", SUNDAY_19 + 9 * HOUR)
    clock = RunClock(path, "a")
    assert clock.due(PLAN, SUNDAY_19 + 10 * HOUR) is None
    assert clock.due(PLAN, SUNDAY_19 + 25 * HOUR) == "push"


def test_a_new_plan_owes_nothing_from_before(tmp_path):
    clock = RunClock(None, "a")
    assert clock.due(PLAN, SUNDAY_19 + 3 * HOUR) is None
    assert clock.due(replace(PLAN, push_hour=18), SUNDAY_19 + 4 * HOUR) is None


def test_a_wish_comes_first_and_only_once(tmp_path):
    path = tmp_path / "plan.json"
    RunClock(path, "a").ask(wish="milestone")
    clock = RunClock(path, "a")
    assert clock.due(RunPlan(), SUNDAY_19) == "milestone"
    clock.take("milestone", SUNDAY_19)
    assert clock.due(RunPlan(), SUNDAY_19) is None
    clock.ask(wish="push")
    clock.ask(wish="farm")
    assert clock.due(RunPlan(), SUNDAY_19) is None
    assert RunClock(path, "b").due(RunPlan(), SUNDAY_19) is None


def test_unreadable_memory_starts_over(tmp_path):
    path = tmp_path / "plan.json"
    path.write_text('{"account": "a", "wish": 3}')
    assert RunClock(path, "a").due(PLAN, SUNDAY_19 + 2 * HOUR) is None


@pytest.mark.parametrize("hour,rests", [(22, False), (23, True), (3, True), (6, True), (7, False)])
def test_rest_hours_run_over_midnight(hour, rests):
    plan = RunPlan(rest_from=23, rest_until=7)
    now = datetime(2026, 12, 27, hour, 30).timestamp()
    assert RunClock(None, "a").resting(plan, now) == ("hours" if rests else None)


def test_a_run_under_way_is_not_turned_into_a_push():
    push = PushRuns(None, "a")
    push.started(1, "farm")
    assert not push.schedule("push")
    push.ended(abandoned=False)
    assert push.schedule("push") and push.needs_home
    assert not push.schedule("milestone")


# -- through the loop ---------------------------------------------------------


def menu_bot(**plan):
    bot = _shopping_bot("menu_main_events_badge_tier_next", state=screens.ScreenState.MAIN_MENU,
                        policy=Shopping(), auto_navigate=True)
    bot.controls.strategy = replace(bot.controls.snapshot().strategy, runs=RunPlan(**plan))
    return bot


def navigated(bot) -> list[str]:
    return [event.target for event in bot.bus.published if isinstance(event, events.Navigated)]


def test_no_new_run_starts_after_a_stop():
    bot = menu_bot()
    bot.run_once()
    assert navigated(bot) == ["BATTLE"]
    bot = menu_bot()
    bot.run_clock.ask(stop=True)
    bot.run_once()
    assert navigated(bot) == [] and bot.device.taps == []


def test_a_finished_run_goes_home_to_rest(bot_on_game_over):
    bot = bot_on_game_over(Shopping())
    bot.run_clock.ask(stop=True)
    bot.run_once()
    assert navigated(bot) == ["HOME"]


def test_a_wish_becomes_the_next_run(bot_on_game_over):
    bot = bot_on_game_over(Shopping())
    bot.run_clock.ask(wish="push")
    bot.run_once()
    assert navigated(bot) == ["HOME"]
    assert (bot.push_runs.state.kind, bot.push_runs.state.phase) == ("push", "selecting")
    assert bot.run_clock.due(RunPlan(), SUNDAY_19) is None


def panel(monkeypatch, tier, left=True, right=True):
    monkeypatch.setattr(tier_select, "read_panel", lambda *args: tier and tier_select.TierPanel(
        tier, tier_select.NextTier(right, (690, 1320), 1.), tier_select.NextTier(left, (390, 1320), 1.)))
    monkeypatch.setattr("tower_bot.jitter.point", lambda x, y, *args: (x, y))


def test_steps_to_the_farming_tier_before_a_run(monkeypatch):
    bot = menu_bot(farm_tier=2)
    for tier, tapped in ((4, (390, 1320)), (1, (690, 1320))):
        panel(monkeypatch, tier)
        bot._tier_tap_at = float("-inf")
        bot.run_once()
        assert bot.device.taps[-1] == tapped and navigated(bot) == []
    panel(monkeypatch, 2)
    bot._tier_tap_at = float("-inf")
    bot.run_once()
    assert navigated(bot) == ["BATTLE"]


def test_farms_where_it_stands_when_the_tier_is_not_open(monkeypatch):
    bot = menu_bot(farm_tier=9)
    panel(monkeypatch, 4, right=False)
    bot.run_once()
    assert navigated(bot) == ["BATTLE"]


def test_an_unreadable_tier_holds_only_for_a_moment(monkeypatch):
    bot = menu_bot(farm_tier=9)
    panel(monkeypatch, None)
    assert bot._advance_farm_tier(bot.controls.snapshot(), ())
    bot._farm_tier_since -= 16
    assert not bot._advance_farm_tier(bot.controls.snapshot(), ())
    assert bot._farm_tier_wanted(bot.controls.snapshot()) is None


# -- the way in ----------------------------------------------------------------


def test_the_api_passes_a_wish_on():
    asked = []

    class Runner:
        autopilot_state = AutopilotState()

        def status(self):
            return {"running": False, "since": None, "error": None}

        def plan_run(self, *, wish, stop):
            asked.append((wish, stop))
            return {"wish": wish}

    client = TestClient(create_app(state=BotState(), sse=SseSink(), bus=EventBus(), db_path=None,
                                   unknown_dir=config.UNKNOWN_DIR, runner=Runner()))
    assert client.post("/api/runs/next", json={"wish": "push"}).json() == {"wish": "push"}
    assert client.post("/api/runs/next", json={"stop": True}).status_code == 200
    assert client.post("/api/runs/next", json={"wish": "tournament"}).status_code == 422
    assert asked == [("push", None), (None, True)]
