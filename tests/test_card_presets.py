"""The game's card presets: Home -> Cards -> the preset's button -> Home.

`menu_cards_stocked.png` is a real Cards page with preset 1 lit. Other lit
buttons are drawn from it by swapping the two outline colours.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

import card_presets
import events
import ocr
import tower_bot
from card_presets import CardPresets, read_row
from control import ControlError
from strategy import Shopping, Strategy
from tests.test_tournament_runtime import advance, configured

FIXTURES = Path(__file__).parent / "fixtures"
CARDS_TAB, BATTLE_TAB = (446, 2312), (84, 2312)


def image(name: str) -> np.ndarray:
    return cv2.imread(str(FIXTURES / f"{name}.png"))


def cards(lit: int) -> np.ndarray:
    frame = image("menu_cards_stocked")
    if lit != 1:
        first, other = frame[365:475, 12:223].copy(), frame[365:475, 12 + (lit - 1) * 211:12 + lit * 211].copy()
        frame[365:475, 12:223], frame[365:475, 12 + (lit - 1) * 211:12 + lit * 211] = other, first
    return frame


def drive(bot: Any, monkeypatch: pytest.MonkeyPatch, frames: list[Any]) -> None:
    monkeypatch.setattr(ocr, "read", lambda *args, **kwargs: ())
    for frame in frames:
        bot._screen = image(frame) if isinstance(frame, str) else frame
        bot.run_once()


def taps(bot: Any, prefix: str = "card_preset:") -> list[tuple[int, int]]:
    return [(e.x, e.y) for e in bot.bus.published if isinstance(e, events.Tapped) and e.action.startswith(prefix)]


def battles(bot: Any) -> int:
    return sum(isinstance(e, events.Navigated) and e.target == "BATTLE" for e in bot.bus.published)


@pytest.fixture
def bot(bot_on_main_menu: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    bot = bot_on_main_menu(Shopping(enabled=False))
    bot.controls.apply({"tap_jitter_px": 0, "tap_delay": 0, "auto_navigate": True,
                        "card_presets": {"farm": 1, "push": 2}})
    # The menu capture carries the arrow of the first Cards visit.
    monkeypatch.setattr(bot, "_offer_cards_intro", lambda: False)
    return bot


@pytest.mark.parametrize("lit", [1, 2, 5])
def test_the_lit_preset_is_read(lit: int) -> None:
    row = read_row(cards(lit))
    assert row is not None and row.lit == lit
    xs = [button.point[0] for button in row.buttons]
    assert all(abs(x - (117 + 211 * n)) < 8 for n, x in enumerate(xs))
    assert all(400 < button.point[1] < 440 for button in row.buttons)


@pytest.mark.parametrize("name", ["menu_cards", "menu_cards_compact_empty", "menu_cards_compact_equipped", "menu_main"])
def test_a_page_without_preset_buttons_reads_as_none(name: str) -> None:
    assert read_row(image(name)) is None


def test_the_wanted_preset_is_tapped_and_proven_before_the_battle(bot: Any, monkeypatch) -> None:
    drive(bot, monkeypatch, ["menu_main", "menu_main", cards(2)])
    assert taps(bot) == [CARDS_TAB, read_row(cards(2)).buttons[0].point]
    drive(bot, monkeypatch, [cards(2), cards(1)])
    assert len(taps(bot)) == 2 and bot.preset_walk.lit is None
    drive(bot, monkeypatch, [cards(1)])
    assert taps(bot)[-1] == BATTLE_TAB and battles(bot) == 0
    drive(bot, monkeypatch, ["menu_main"] * 3)
    assert bot.preset_walk.lit == 1 and not bot.preset_walk.active
    assert battles(bot) == 1


def test_the_right_preset_is_never_tapped(bot: Any, monkeypatch) -> None:
    drive(bot, monkeypatch, ["menu_main", "menu_main", cards(1), cards(1), "menu_main"])
    assert taps(bot) == [CARDS_TAB, BATTLE_TAB] and bot.preset_walk.lit == 1


def test_a_page_that_stays_unreadable_never_stops_farming(bot: Any, monkeypatch) -> None:
    for _ in range(card_presets.MAX_FAILURES):
        assert battles(bot) == 0
        drive(bot, monkeypatch, ["menu_main", "menu_main"] + ["menu_cards"] * 8)
    assert bot.preset_walk.reason == "presets_not_readable"
    drive(bot, monkeypatch, ["menu_main"] * 3)
    assert battles(bot)
    # The next battle gets a new chance.
    bot.preset_walk.forget()
    assert not bot.preset_walk.ready(1)


def test_a_push_run_gets_its_own_preset_and_a_suspended_run_none(bot: Any, monkeypatch) -> None:
    bot.push_runs.state.phase = "selecting"
    assert bot._next_run_kind(0) == "push"
    drive(bot, monkeypatch, ["menu_main"])
    assert bot.preset_walk.snapshot()["wanted"] == 2
    bot.preset_walk.cancel("test", "test")
    bot.preset_walk.forget()
    drive(bot, monkeypatch, ["main_menu_resume"])
    assert not bot.preset_walk.active


def test_without_presets_the_cards_are_left_alone(bot: Any, monkeypatch) -> None:
    bot.controls.apply({"card_presets": {}})
    drive(bot, monkeypatch, ["menu_main"] * 3)
    assert taps(bot) == [] and battles(bot)


def test_a_tournament_the_menu_does_not_offer_holds_the_battle_only_briefly(bot: Any, monkeypatch) -> None:
    class Due:
        in_run = owns_navigation = False
        def due(self, now: float) -> bool:
            return True
    monkeypatch.setattr(bot, "_advance_tournament", lambda settings, reads, reading: (False, reading))
    bot.tournament_visit = Due()
    bot.controls.apply({"card_presets": {}})
    drive(bot, monkeypatch, ["menu_main"] * (tower_bot.TOURNAMENT_LOOKS - 1))
    assert battles(bot) == 0
    drive(bot, monkeypatch, ["menu_main"] * 3)
    assert battles(bot) and bot._tournament_status["reason"] == "not_offered"


def test_the_ticket_is_only_used_with_the_tournament_cards(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("tower_bot.time.time", lambda: 1791590400)
    bot, _, device = configured(tmp_path)
    bot.controls.apply({"card_presets": {"farm": 1, "tournament": 2}})
    advance(bot, "menu_tournament_open")
    assert not device.click.called and bot._next_run_kind(1791590400) == "tournament"
    # A Free Ticket opens this page directly: leave it, the ticket is kept.
    advance(bot, "tournament_join_ticket_1")
    assert device.click.call_args.args[1] > 2200 and bot.tournament_visit.store.pending() is None
    advance(bot, "menu_tournament_open")
    bot.preset_walk.lit = 2
    for name in ("menu_tournament_open", "tournament_join_ticket_1"):
        advance(bot, name)
    assert bot.tournament_visit.store.pending().stage == "entry_pending"


def test_tournaments_can_be_switched_off(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("tower_bot.time.time", lambda: 1791590400)
    bot, _, device = configured(tmp_path)
    bot.controls.apply({"enter_tournaments": False})
    advance(bot, "menu_tournament_open")
    assert not device.click.called and bot._next_run_kind(1791590400) == "farm"
    advance(bot, "tournament_join_ticket_1")
    assert bot.tournament_visit.store.pending() is None


def test_no_tournament_starts_after_a_stop(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("tower_bot.time.time", lambda: 1791590400)
    bot, _, device = configured(tmp_path)
    bot.run_clock.ask(stop=True)
    advance(bot, "menu_tournament_open")
    assert not device.click.called and bot._next_run_kind(1791590400) == "farm"
    bot.run_clock.ask(stop=False)
    advance(bot, "menu_tournament_open")
    assert bot._next_run_kind(1791590400) == "tournament"


def test_settings_survive_a_round_trip_and_refuse_nonsense() -> None:
    strategy = Strategy.from_config().merged({"card_presets": {"farm": 1, "tournament": 2}, "enter_tournaments": False})
    again = Strategy.from_dict(strategy.to_dict())
    assert again.card_presets == CardPresets(farm=1, tournament=2) and again.enter_tournaments is False
    assert [again.card_presets.wanted(kind) for kind in card_presets.KINDS] == [1, 1, 1, 2]
    for bad in ({"tournament": 2}, {"farm": 0}, {"farm": 6}, {"farm": True}, {"other": 1}, []):
        with pytest.raises(ControlError):
            strategy.merged({"card_presets": bad})
