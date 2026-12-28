"""A restart proves the live account before the worker resumes bot taps."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest

from fleet.account_creation import AccountFrame
from fleet.restart_account import verify_restart_account
from supervisor import RecoveryBlocked, RecoveryState


def frame(screen: str, *, account_id: str | None = None,
          controls: dict[str, tuple[int, int]] | None = None) -> AccountFrame:
    return AccountFrame(screen, account_id, "29.0", f"digest-{screen}", 100.,
                        f"capture://{screen}", controls or {}, None,
                        "ACCOUNT" if screen == "account" else None,
                        "ID:" if screen == "account" else None)


class Device:
    def __init__(self) -> None:
        self.taps: list[tuple[int, int]] = []

    def click(self, x: int, y: int) -> None:
        self.taps.append((x, y))


class Supervisor:
    def __init__(self, expected: str) -> None:
        self.expected = expected
        self.verified: str | None = None

    def verify_account(self, account_id: str, *, observed_at: float) -> None:
        assert observed_at == 100.
        if account_id != self.expected:
            raise RecoveryBlocked("wrong account")
        self.verified = account_id

    def observe(self, *, frame_digest: str, observed_at: float,
                screen: str, account_id: str) -> RecoveryState:
        assert (frame_digest, observed_at, screen, account_id) == (
            "digest-account", 100., "account", self.expected)
        return RecoveryState.READY


def observer(rows: list[AccountFrame]) -> Any:
    frames: Iterator[AccountFrame] = iter(rows)
    return lambda _device: next(frames)


def test_verified_restart_walk_returns_to_home() -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    evidence = verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame("home", controls={"settings": (1, 2)}),
            frame("home", controls={"settings": (1, 2)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home"),
        ]))
    assert evidence.account_id == "ACCOUNT-A"
    assert evidence.observed_at == 100.
    assert evidence.evidence_ref == "capture://account"
    assert supervisor.verified == "ACCOUNT-A"
    assert device.taps == [(1, 2), (3, 4), (940, 585), (910, 490)]


@pytest.mark.parametrize('screen', ['settings', 'account'])
def test_slow_observation_is_replaced_before_any_identity_navigation_tap(screen: str) -> None:
    device = Device()
    supervisor = Supervisor('ACCOUNT-A')
    stale = replace(frame(screen, account_id='STALE-ACCOUNT',
                          controls={'account': (999, 999)} if screen == 'settings'
                          else {'close': (999, 999)}), observed_at=95.)
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account='ACCOUNT-A', clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            *([stale] if screen == 'settings' else []),
            frame('settings', controls={'account': (3, 4)}),
            *([stale] if screen == 'account' else []),
            frame('account', account_id='ACCOUNT-A', controls={'close': (940, 585)}),
            frame('settings', controls={'close': (910, 490)}), frame('home'),
        ]))
    assert supervisor.verified == 'ACCOUNT-A'
    assert device.taps == [(3, 4), (940, 585), (910, 490)]


def test_persistently_stale_navigation_is_bounded_and_never_tapped() -> None:
    device = Device()
    calls = []
    def observe(_device: Device) -> AccountFrame:
        calls.append(True)
        return replace(frame('settings', controls={'account': (999, 999)}), observed_at=95.)
    with pytest.raises(RecoveryBlocked, match='account navigation evidence unavailable'):
        verify_restart_account(device=device, supervisor=Supervisor('ACCOUNT-A'),
            expected_account='ACCOUNT-A', clock=lambda: 101., sleep=lambda _: None, observe=observe)
    assert len(calls) == 3
    assert device.taps == []


def test_restart_from_inbox_returns_then_verifies_account() -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame("inbox", controls={"return_to_game": (540, 2301)}),
            frame("home", controls={"settings": (1, 2)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home"),
        ]))
    assert supervisor.verified == "ACCOUNT-A"
    assert device.taps == [(540, 2301), (1, 2), (3, 4), (940, 585), (910, 490)]


@pytest.mark.parametrize("page", ["missions", "milestones"])
def test_restart_from_a_menu_page_returns_then_verifies_account(page: str) -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame(page, controls={"return_to_game": (540, 2296)}),
            frame("home", controls={"settings": (1, 2)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home"),
        ]))
    assert supervisor.verified == "ACCOUNT-A"
    assert device.taps == [(540, 2296), (1, 2), (3, 4), (940, 585), (910, 490)]


def test_restart_from_event_information_closes_it_and_returns() -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame("event_information", controls={"close": (910, 492)}),
            frame("events", controls={"return_to_game": (540, 2301)}),
            frame("home", controls={"settings": (1, 2)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home"),
        ]))
    assert supervisor.verified == "ACCOUNT-A"
    assert device.taps == [(910, 492), (540, 2301), (1, 2), (3, 4), (940, 585), (910, 490)]


def test_wrong_account_stops_before_closing_popup() -> None:
    device = Device()
    with pytest.raises(RecoveryBlocked, match="wrong account"):
        verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
            expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
            observe=observer([frame("account", account_id="ACCOUNT-B")]))
    assert device.taps == []


def test_missing_close_target_never_guesses_a_fixed_coordinate() -> None:
    device = Device()
    with pytest.raises(RecoveryBlocked, match="account close control unavailable"):
        verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
            expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
            observe=observer([frame("account", account_id="ACCOUNT-A")]))
    assert device.taps == []


def test_restart_from_workshop_tutorial_claim() -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame("workshop_tutorial_claim", controls={"claim": (5, 6)}),
            frame("workshop", controls={"battle_tab": (7, 8)}),
            frame("home", controls={"settings": (1, 2)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home"),
        ]))
    assert device.taps == [(5, 6), (7, 8), (1, 2), (3, 4),
                           (940, 585), (910, 490)]


def test_restart_from_finished_run_uses_observed_home() -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame("game_over", controls={"home_from_game_over": (780, 1659)}),
            frame("home", controls={"settings": (1, 2)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home"),
        ]))
    assert supervisor.verified == "ACCOUNT-A"
    assert device.taps[0] == (780, 1659)


def test_restart_waits_for_battle_without_tapping_it() -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame("battle"), frame("battle"),
            frame("game_over", controls={"home_from_game_over": (780, 1659)}),
            frame("home", controls={"settings": (1, 2)}),
            frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home"),
        ]))
    assert supervisor.verified == "ACCOUNT-A"
    assert device.taps == [(780, 1659), (1, 2), (3, 4), (940, 585), (910, 490)]


def test_ambiguous_home_control_never_taps() -> None:
    device = Device()
    with pytest.raises(RecoveryBlocked, match="navigation evidence"):
        verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
            expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
            observe=observer([frame("home", controls={"settings": (1, 2),
                                                   "battle": (3, 4)})]))
    assert device.taps == []


class SteppingClock:
    """Advance time only when the walk sleeps, like a real wait would."""

    def __init__(self) -> None:
        self.now = 101.

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def account_rows() -> list[AccountFrame]:
    return [frame("settings", controls={"account": (3, 4)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"close": (910, 490)}), frame("home")]


class LateSupervisor(Supervisor):
    """Accept account evidence observed at any time, as after a long wait."""

    def verify_account(self, account_id: str, *, observed_at: float) -> None:
        super().verify_account(account_id, observed_at=100.)

    def observe(self, *, frame_digest: str, observed_at: float,
                screen: str, account_id: str) -> RecoveryState:
        return super().observe(frame_digest=frame_digest, observed_at=100.,
                               screen=screen, account_id=account_id)


class Progress:
    def __init__(self, clock: SteppingClock) -> None:
        self.clock = clock
        self.rearmed: list[float] = []

    def extend_startup(self, seconds: float) -> None:
        assert seconds == 60
        self.rearmed.append(self.clock())


def test_a_long_battle_keeps_startup_alive_until_it_ends() -> None:
    # Restarted mid-battle at wave 29-30, emulators 82 and 83 outlasted both
    # the 180 s battle wait and the 60 s startup deadline, and were killed.
    device = Device()
    clock = SteppingClock()
    supervisor = LateSupervisor("ACCOUNT-A")
    supervisor.progress = Progress(clock)  # type: ignore[attr-defined]
    rows = observer([
        *[frame("battle")] * 600,
        frame("game_over", controls={"home_from_game_over": (7, 8)}),
        frame("home", controls={"settings": (1, 2)}),
        *account_rows(),
    ])
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=clock, sleep=clock.sleep,
        observe=lambda device: replace(rows(device), observed_at=clock()))
    assert supervisor.verified == "ACCOUNT-A"
    assert len(supervisor.progress.rearmed) >= 600  # type: ignore[attr-defined]


def test_each_fresh_navigation_frame_keeps_startup_alive() -> None:
    # The walk from battle to the Account popup took ~7.5 s per observation on
    # emulator 82, so ten menu steps outlasted the fixed 60 s startup deadline
    # and the monitor killed the worker one screen short of the account ID.
    device = Device()
    clock = SteppingClock()
    supervisor = LateSupervisor("ACCOUNT-A")
    supervisor.progress = Progress(clock)  # type: ignore[attr-defined]
    rows = observer([frame("home", controls={"settings": (1, 2)}), *account_rows()])
    verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=clock, sleep=clock.sleep,
        observe=lambda device: replace(rows(device), observed_at=clock()))
    assert supervisor.verified == "ACCOUNT-A"
    assert len(supervisor.progress.rearmed) >= 2  # type: ignore[attr-defined]


def test_link_account_prompt_over_home_is_closed_mid_transition() -> None:
    device = Device()
    clock = SteppingClock()
    verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
        expected_account="ACCOUNT-A", clock=clock, sleep=clock.sleep,
        observe=observer([
            frame("game_over", controls={"home_from_game_over": (7, 8)}),
            frame("link_account_prompt", controls={"close": (881, 770)}),
            frame("home", controls={"settings": (1, 2)}),
            *account_rows(),
        ]))
    assert device.taps == [(7, 8), (881, 770), (1, 2), (3, 4), (940, 585), (910, 490)]


def test_a_free_ticket_over_home_is_claimed_before_settings() -> None:
    device = Device()
    clock = SteppingClock()
    verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
        expected_account="ACCOUNT-A", clock=clock, sleep=clock.sleep,
        observe=observer([
            frame("free_ticket_offer", controls={"claim": (540, 1475)}),
            frame("free_ticket_reward", controls={"claim": (539, 1891)}),
            frame("home", controls={"settings": (1, 2)}),
            *account_rows(),
        ]))
    assert device.taps == [(540, 1475), (539, 1891), (1, 2), (3, 4), (940, 585), (910, 490)]


def test_ignored_settings_tap_is_retried_from_a_fresh_frame() -> None:
    device = Device()
    clock = SteppingClock()
    home = frame("home", controls={"settings": (1, 2)})
    verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
        expected_account="ACCOUNT-A", clock=clock, sleep=clock.sleep,
        observe=observer([home, home, home, home, home, home, *account_rows()]))
    assert device.taps == [(1, 2), (1, 2), (3, 4), (940, 585), (910, 490)]


def test_settings_tap_that_never_takes_effect_stops_after_bounded_retaps() -> None:
    device = Device()
    clock = SteppingClock()
    home = frame("home", controls={"settings": (1, 2)})
    with pytest.raises(RecoveryBlocked, match="tap had no effect"):
        verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
            expected_account="ACCOUNT-A", clock=clock, sleep=clock.sleep,
            observe=lambda _device: replace(home, observed_at=clock()))
    assert device.taps == [(1, 2)] * 3


def test_restart_verifies_account_and_returns_to_same_battle() -> None:
    device = Device()
    supervisor = Supervisor("ACCOUNT-A")
    evidence = verify_restart_account(device=device, supervisor=supervisor,
        expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
        observe=observer([
            frame("battle", controls={"hamburger": (1000, 70)}),
            frame("battle_menu", controls={"settings": (1000, 270), "close": (1000, 70)}),
            frame("settings", controls={"account": (350, 840), "close": (910, 490)}),
            frame("account", account_id="ACCOUNT-A", controls={"close": (940, 585)}),
            frame("settings", controls={"account": (350, 840), "close": (910, 490)}),
            frame("battle_menu", controls={"settings": (1000, 270), "close": (1000, 70)}),
            frame("battle", controls={"hamburger": (1000, 70)}),
        ]))
    assert evidence.account_id == "ACCOUNT-A"
    assert supervisor.verified == "ACCOUNT-A"
    assert device.taps == [(1000, 70), (1000, 270), (350, 840), (940, 585), (910, 490), (1000, 70)]


def test_restart_battle_still_rejects_wrong_account() -> None:
    device = Device()
    with pytest.raises(RecoveryBlocked, match="wrong account"):
        verify_restart_account(device=device, supervisor=Supervisor("ACCOUNT-A"),
            expected_account="ACCOUNT-A", clock=lambda: 101., sleep=lambda _: None,
            observe=observer([
                frame("battle", controls={"hamburger": (1000, 70)}),
                frame("battle_menu", controls={"settings": (1000, 270), "close": (1000, 70)}),
                frame("settings", controls={"account": (350, 840)}),
                frame("account", account_id="ACCOUNT-B", controls={"close": (940, 585)}),
            ]))
    assert device.taps == [(1000, 70), (1000, 270), (350, 840)]
