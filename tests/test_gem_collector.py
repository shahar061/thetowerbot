"""The gem collector settings: what a profile may say, and the loop obeying it."""

from __future__ import annotations

from dataclasses import replace

import pytest

from strategy import ControlError, GemCollector, Strategy
from strategy_compat import capture_legacy
from tests.test_gem_claim_loop import battle_bot, paint_gem


def test_an_untouched_profile_is_written_as_before():
    strategy = Strategy.from_config()
    assert "gems" not in strategy.to_dict()
    assert Strategy.from_dict(strategy.to_dict()).gems == GemCollector()


def test_a_changed_collector_survives_saving():
    strategy = Strategy.from_config().merged(
        {"gems": {"ads": False, "floating_rest_minutes": 15, "floating_miss_limit": 5}})
    assert Strategy.from_dict(strategy.to_dict()) == strategy
    assert capture_legacy(strategy, "test")["strategy"]["gems"]["ads"] is False


def test_a_patch_changes_only_the_fields_it_names():
    strategy = Strategy.from_config().merged({"claims": {"enabled": True}, "gems": {"ads": False}})
    strategy = strategy.merged({"claims": {"missions_every_hours": 4}, "gems": {"floating": False}})
    assert strategy.claims.enabled and strategy.claims.missions_every_hours == 4
    assert strategy.gems == GemCollector(ads=False, floating=False)


@pytest.mark.parametrize("bad", [
    {"ads": "yes"}, {"floating_rest_minutes": 61}, {"floating_miss_limit": -1},
    {"floating_miss_rest_minutes": 0}, {"floating_rest_minutes": True}, {"unknown": 1}, 5,
])
def test_refuses_a_bad_collector(bad):
    with pytest.raises(ControlError):
        Strategy.from_config().merged({"gems": bad})


def set_gems(bot, **gems):
    bot.controls.strategy = replace(bot.controls.snapshot().strategy, gems=GemCollector(**gems))


def test_floating_gems_can_be_switched_off():
    bot = battle_bot()
    paint_gem(bot._screen)
    set_gems(bot, floating=False)
    bot.run_once()
    assert bot.device.taps == []


def ads_started(bot) -> list[int]:
    started: list[int] = []
    bot.in_game_ad.observe = lambda *args: started.append(1) or False
    bot.run_once()
    return started


def test_gem_ads_can_be_switched_off():
    assert ads_started(battle_bot())
    bot = battle_bot()
    set_gems(bot, ads=False)
    assert not ads_started(bot)


@pytest.mark.parametrize("purpose,wanted", [("farm", True), (None, True), ("push", False), ("milestone", False)])
def test_gem_ads_only_in_farming_runs(purpose, wanted):
    bot = battle_bot()
    bot.push_runs.state.purpose = purpose
    assert bot._ads_wanted(GemCollector(ads_farming_only=True)) is wanted
    assert bot._ads_wanted(GemCollector()) is True
