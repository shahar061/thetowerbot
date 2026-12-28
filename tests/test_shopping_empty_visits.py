"""Workshop visits that keep giving up leave a picture and say so."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import shopping as shopping_mod
from strategy import ShoppingRule
from tests.test_shopping import FakeDevice, a_policy, fake_header, frame, session

BLANK = np.zeros((40, 20, 3), np.uint8)


def give_up(session, reason: str = "nothing readable on the page") -> None:
    session._end_visit(FakeDevice(), a_policy(), BLANK, aborted=True, reason=reason)


def test_three_empty_visits_alert_exactly_once(session) -> None:
    for expected in (0, 0, 1, 1):
        give_up(session)
        assert len(session._bus.of_type("BotError")) == expected
    assert "nothing readable on the page" in session._bus.of_type("BotError")[0].message


@pytest.mark.parametrize("aborted,bought", [(False, 0), (True, 1)])
def test_a_finished_or_buying_visit_restarts_the_count(session, aborted, bought) -> None:
    give_up(session)
    give_up(session)
    session._bought = bought
    session._end_visit(FakeDevice(), a_policy(), BLANK, aborted=aborted)
    session._bought = 0
    give_up(session)
    assert session._bus.of_type("BotError") == []


def test_an_unreadable_visit_keeps_its_frame(session, fake_header, tmp_path: Path) -> None:
    session.evidence_dir = tmp_path
    fake_header["coins"] = None
    policy = a_policy(workshop=(ShoppingRule(name="Damage", category="ATTACK"),))
    session.begin(policy, run_count=1)
    for _ in range(12):
        session.advance(frame("menu_workshop_attack"), FakeDevice(), policy)
        if session._bus.of_type("ShoppingEnded"):
            break
    assert session._bus.of_type("ShoppingEnded")[0].reason == "unreadable balance"
    assert len(list(tmp_path.glob("workshop-unreadable-*.png"))) == 1


def test_other_reasons_keep_no_frame(session, tmp_path: Path) -> None:
    session.evidence_dir = tmp_path
    give_up(session, "tap budget exhausted")
    assert list(tmp_path.iterdir()) == []


def test_saved_frames_are_capped_and_failures_stay_quiet(tmp_path: Path) -> None:
    for _ in range(shopping_mod.UNREADABLE_KEEP + 3):
        shopping_mod.save_unreadable_page(tmp_path, BLANK, "x")
    assert len(list(tmp_path.iterdir())) == shopping_mod.UNREADABLE_KEEP
    blocked = tmp_path / "file"
    blocked.write_text("")
    assert shopping_mod.save_unreadable_page(blocked, BLANK, "x") is None
