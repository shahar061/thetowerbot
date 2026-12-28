from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import cv2
import pytest

import config
import events
import screens
import vision
import tower_bot
from affordability import BrightnessAffordability, DigitAffordability
from tower_bot import TowerBot

FIXTURES = Path(__file__).parent / "fixtures"
TEMPLATES = Path(__file__).parent.parent / "templates"


class Recorder:
    def __init__(self) -> None:
        self.seen: list[events.Event] = []

    def offer(self, event: events.Event) -> bool:
        self.seen.append(event)
        return True

    def of(self, kind: type) -> list[events.Event]:
        return [e for e in self.seen if isinstance(e, kind)]


def frame(name: str):
    return cv2.imread(str(FIXTURES / f"{name}.png"), cv2.IMREAD_COLOR)


def make_bot(fixture: str) -> tuple[TowerBot, Recorder, MagicMock]:
    dev = MagicMock()
    bus = events.EventBus()
    rec = Recorder()
    bus.subscribe(rec)
    bot = TowerBot(
        device=dev, templates=vision.TemplateCache(TEMPLATES), bus=bus
    )
    bot._screen = frame(fixture)  # inject the frame; no emulator needed
    return bot, rec, dev


def test_every_scan_publishes_scan_completed(monkeypatch: pytest.MonkeyPatch) -> None:
    bot, rec, _ = make_bot("in_run_lit")
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)

    bot.run_once()

    assert len(rec.of(events.ScanCompleted)) == 1


def test_confirmed_transition_publishes_screen_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot, rec, _ = make_bot("in_run_lit")
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)

    bot.run_once()
    assert rec.of(events.ScreenChanged) == []  # one reading is not enough

    bot.run_once()
    changed = rec.of(events.ScreenChanged)
    assert len(changed) == 1
    assert changed[0].curr == "IN_RUN"
    assert bot.screen_state is screens.ScreenState.IN_RUN


def test_log_sink_is_closed_even_when_the_scan_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """main() must close the sink on the way out even if run_once blows up.

    Otherwise an exception mid-scan (e.g. a capture failure) would skip
    log_sink.close() entirely, dropping whatever the sink had buffered.
    """
    monkeypatch.setattr(tower_bot, "connect_device", lambda host, port: MagicMock())
    monkeypatch.setattr(
        tower_bot.TowerBot,
        "run_once",
        lambda self: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    closed: list[bool] = []
    original_close = tower_bot.LogSink.close

    def spy_close(self, *args: object, **kwargs: object) -> None:
        closed.append(True)
        original_close(self, *args, **kwargs)

    monkeypatch.setattr(tower_bot.LogSink, "close", spy_close)

    with pytest.raises(RuntimeError, match="boom"):
        tower_bot.main(["--once", "--port", "65531", "--db", str(tmp_path / "runs.sqlite")])

    assert closed == [True]


# -- FIX 2: snapshot only a CONFIRMED unknown -------------------------------
def unknown_frame():
    """A frame no anchor matches, at the real capture resolution."""
    import numpy as np

    rng = np.random.default_rng(0)
    return rng.integers(0, 256, frame("main_menu").shape, dtype=np.uint8)


def test_the_first_scan_never_snapshots_a_recognisable_screen(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """The tracker boots at UNKNOWN as a placeholder, so scan 1 of every
    launch used to snapshot whatever was on screen and publish a false
    UnknownScreen. Against a 50-file cap, 50 launches evict every genuine
    snapshot - the trail exists to show what actually confused the bot.
    """
    from snapshots import SnapshotWriter

    bot, rec, _ = make_bot("game_over")
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    bot.snapshots = SnapshotWriter(tmp_path)

    bot.run_once()  # nothing confirmed yet

    assert list(tmp_path.glob("*.png")) == []
    assert rec.of(events.UnknownScreen) == []

    bot.run_once()  # confirms GAME_OVER

    assert list(tmp_path.glob("*.png")) == []
    assert rec.of(events.UnknownScreen) == []


def test_a_confirmed_unknown_screen_is_still_snapshotted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """The positive control for the test above: gating on `confirmed` must
    not cost us the diagnostic the spec asks for."""
    from snapshots import SnapshotWriter

    bot, rec, _ = make_bot("main_menu")
    bot._screen = unknown_frame()
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    bot.snapshots = SnapshotWriter(tmp_path)

    bot.run_once()
    assert list(tmp_path.glob("*.png")) == []  # one reading is not enough

    bot.run_once()

    assert len(list(tmp_path.glob("*.png"))) == 1
    assert len(rec.of(events.UnknownScreen)) == 1
    assert bot.screen_state is screens.ScreenState.UNKNOWN
    assert bot.tracker.confirmed is True


# -- FIX 3: failures reach the event stream, not just the log ---------------
def test_an_unexpected_scan_failure_publishes_a_bot_error() -> None:
    """BotError was declared and rendered by both sinks but never published,
    so the log sink's ERROR branch was dead and the TUI could never show a
    failure - under --tui a device error was simply invisible."""
    bot, rec, _ = make_bot("in_run_lit")

    def boom(*_args: object, **_kwargs: object) -> bool:
        bot.stop()
        raise RuntimeError("screencap exploded")

    bot.run_once = boom  # type: ignore[method-assign]
    bot.run_forever(interval=0.0)

    errors = rec.of(events.BotError)
    assert len(errors) == 1
    assert "screencap exploded" in errors[0].message
    assert "RuntimeError" in errors[0].traceback


def test_a_device_failure_publishes_a_bot_error() -> None:
    from device import EmulatorError

    bot, rec, _ = make_bot("in_run_lit")

    def boom(*_args: object, **_kwargs: object) -> bool:
        bot.stop()
        raise EmulatorError("device offline")

    bot.run_once = boom  # type: ignore[method-assign]
    bot.run_forever(interval=0.0)

    errors = rec.of(events.BotError)
    assert len(errors) == 1
    assert "device offline" in errors[0].message
    assert "EmulatorError" in errors[0].traceback


# -- FIX 8: the sink's whole lifetime is inside try/finally -----------------
def test_the_sink_is_closed_when_startup_fails_after_it_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """start() and subscribe() used to run BEFORE the try, with TowerBot
    construction and two signal.signal calls in between. Anything raising in
    that window left the consumer thread running and, under --tui, left
    rich's Live holding the terminal."""
    monkeypatch.setattr(tower_bot, "connect_device", lambda host, port: MagicMock())

    def _explode(**_kwargs: object) -> None:
        raise RuntimeError("template dir missing")

    monkeypatch.setattr(tower_bot, "TowerBot", _explode)

    started: list[bool] = []
    closed: list[bool] = []
    monkeypatch.setattr(tower_bot.LogSink, "start", lambda self: started.append(True))
    monkeypatch.setattr(
        tower_bot.LogSink, "close", lambda self, *a, **k: closed.append(True)
    )

    with pytest.raises(RuntimeError, match="template dir missing"):
        tower_bot.main(["--once", "--port", "65532", "--db", str(tmp_path / "runs.sqlite")])

    assert started == [True]
    assert closed == [True]


# --- Reading the numbers ----------------------------------------------------


class ScriptedReader:
    """Returns a fixed number per region, and records what was asked for.

    Stands in for digits.NumberReader so these tests exercise the bot's
    wiring, not the segmenter - that is test_digits.py's job.
    """

    def __init__(self, **by_region: int | None) -> None:
        self._by_region = by_region
        self.calls: list[tuple[str, tuple[int, int]]] = []
        self.caption_calls: list[tuple[str, config.Region]] = []

    def read_at_caption(
        self,
        screen,
        caption: str,
        region: config.Region,
        size_class: str,
    ) -> int | None:
        self.caption_calls.append((caption, region))
        return self.read(screen, region, (0, 0), size_class)

    def read(
        self,
        screen,
        region: config.Region,
        anchor: tuple[int, int],
        size_class: str,
    ) -> int | None:
        self.calls.append((size_class, anchor))
        for name, configured in (
            # WALLET_FROM_CASH, not WALLET_REGION: the bot anchors the
            # wallet to the run HUD's cash counter so the read survives both
            # a missing display cutout and the non-ATTACK upgrade tabs.
            ("wallet", config.WALLET_FROM_CASH),
            ("price", config.PRICE_REGION),
            ("wave", config.MODAL_WAVE_REGION),
            ("coins", config.MODAL_COINS_REGION),
            ("tier", config.MODAL_TIER_REGION),
        ):
            if region == configured:
                return self._by_region.get(name)
        return None


def make_digit_bot(
    fixture: str, **numbers: int | None
) -> tuple[TowerBot, Recorder, MagicMock]:
    """make_bot, but reading numbers instead of guessing at brightness."""
    dev = MagicMock()
    bus = events.EventBus()
    rec = Recorder()
    bus.subscribe(rec)
    reader = ScriptedReader(**numbers)
    bot = TowerBot(
        device=dev,
        templates=vision.TemplateCache(TEMPLATES),
        bus=bus,
        reader=reader,
        affordability_check=DigitAffordability(reader, BrightnessAffordability()),
    )
    bot._screen = frame(fixture)
    return bot, rec, dev


def settle(bot: TowerBot, monkeypatch: pytest.MonkeyPatch, scans: int = 2) -> None:
    """Run enough scans for the tracker to confirm the injected screen."""
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    for _ in range(scans):
        bot.run_once()


def test_scan_reports_the_wallet_when_in_run(monkeypatch: pytest.MonkeyPatch) -> None:
    bot, rec, _ = make_digit_bot("in_run_lit", wallet=1250)
    settle(bot, monkeypatch)
    assert rec.of(events.ScanCompleted)[-1].wallet == 1250


def test_scan_reports_no_wallet_outside_a_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wallet region is measured from the IN_RUN anchor. Off that screen
    there is no origin to measure from, and a stale number is worse than none."""
    bot, rec, _ = make_digit_bot("main_menu", wallet=1250)
    settle(bot, monkeypatch)
    assert rec.of(events.ScanCompleted)[-1].wallet is None


def test_tapped_carries_the_price_and_wallet(monkeypatch: pytest.MonkeyPatch) -> None:
    bot, rec, _ = make_digit_bot("in_run_lit", wallet=1250, price=300)
    settle(bot, monkeypatch)
    tapped = rec.of(events.Tapped)
    assert tapped, "no upgrade was tapped on a lit in-run frame"
    assert tapped[-1].price == 300
    assert tapped[-1].wallet == 1250


def test_unaffordable_upgrade_is_skipped_with_that_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot, rec, dev = make_digit_bot("in_run_lit", wallet=100, price=300)
    settle(bot, monkeypatch)

    reasons = {e.reason for e in rec.of(events.Skipped)}
    assert "unaffordable" in reasons
    assert rec.of(events.Tapped) == []
    dev.shell.assert_not_called()


def test_dimmed_reports_dimmed_not_unaffordable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The two reasons are distinct and must stay distinguishable: 'dimmed'
    means we could not tell, 'unaffordable' means we read the numbers.

    With no price available the check falls through to brightness, and the
    game_over fixture is dimmed behind the modal.
    """
    bot, rec, _ = make_digit_bot("in_run_lit", wallet=1250, price=None)
    bot.tracker.state = screens.ScreenState.IN_RUN
    bot.tracker._confirmed = True
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    bot._screen = frame("game_over")  # upgrade labels present but dimmed
    bot.run_once()

    reasons = {e.reason for e in rec.of(events.Skipped)}
    assert "dimmed" in reasons
    assert "unaffordable" not in reasons


def test_wallet_is_not_read_from_a_frame_that_is_not_a_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The anchor and the region must come from the SAME frame.

    The tracker's state is debounced, so mid-fade it still says IN_RUN while
    the frame is already the death modal. Reading then would measure the
    wallet region from the GAME_OVER anchor - a different origin entirely -
    and hand the affordability gate a number cropped from the wrong place.
    """
    bot, rec, _ = make_digit_bot("in_run_lit", wallet=1250)
    reader = bot.reader
    bot.tracker.state = screens.ScreenState.IN_RUN
    bot.tracker._confirmed = True
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    bot._screen = frame("game_over")

    bot.run_once()

    assert [c for c in reader.calls if c[0] == "wallet"] == []
    assert rec.of(events.ScanCompleted)[-1].wallet is None


# --- The death modal's numbers ----------------------------------------------


def die(
    bot: TowerBot, monkeypatch: pytest.MonkeyPatch, ending_fixture: str
) -> None:
    """Confirm IN_RUN, then confirm `ending_fixture`, closing the run."""
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    bot._screen = frame("in_run_lit")
    for _ in range(2):
        bot.run_once()
    bot._screen = frame(ending_fixture)
    for _ in range(2):
        bot.run_once()


def test_run_ended_carries_the_modal_stats(monkeypatch: pytest.MonkeyPatch) -> None:
    """The frame that CONFIRMED game over is the one we read. By then the
    modal has survived two consecutive readings, so the fade is finished."""
    bot, rec, _ = make_digit_bot("in_run_lit", wave=137, coins=8400, tier=4)
    die(bot, monkeypatch, "game_over")

    ended = rec.of(events.RunEnded)
    assert ended, "the run never closed"
    assert (ended[-1].wave, ended[-1].coins, ended[-1].tier) == (137, 8400, 4)


def test_completed_income_is_reserved_before_publishing_run_end(monkeypatch: pytest.MonkeyPatch) -> None:
    bot, recorder, _ = make_digit_bot("in_run_lit", wave=137, coins=8400, tier=4)
    reserve = MagicMock()
    monkeypatch.setattr(bot, "_reserve_run_income", reserve, raising=False)
    original_offer = recorder.offer

    def observe(event: events.Event) -> bool:
        if isinstance(event, events.RunEnded):
            reserve.assert_called_once()
            credited = reserve.call_args.args[0]
            assert (credited.run_id, credited.coins) == (event.run_id, event.coins)
        return original_offer(event)

    monkeypatch.setattr(recorder, "offer", observe)
    die(bot, monkeypatch, "game_over")
    assert reserve.call_args.args[0].coins == 8400


@pytest.mark.parametrize("coins,abandoned,credited", [(8400, False, True), (0, False, True),
    (None, False, False), (-1, False, False), (True, False, False), (8400, True, False)])
def test_income_reserve_only_credits_known_completed_payouts(coins: int | None,
        abandoned: bool, credited: bool) -> None:
    from types import SimpleNamespace
    bot, _, _ = make_bot("in_run_lit")
    credit = MagicMock()
    bot.reroll_progress = SimpleNamespace(note_run_income=credit)
    bot._reserve_run_income(events.RunEnded(run_id=1, duration=10, coins=coins, abandoned=abandoned))
    if credited:
        credit.assert_called_once_with(1, coins)
    else:
        credit.assert_not_called()


def test_reserve_write_failure_keeps_reporting_and_holds_actions_until_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    bot, recorder, _ = make_digit_bot("in_run_lit", wave=137, coins=8400, tier=4)
    credit = MagicMock(side_effect=OSError("disk full"))
    monkeypatch.setattr(bot, "_reserve_run_income", lambda event: bot._try_run_income(credit, event))
    die(bot, monkeypatch, "game_over")
    assert recorder.of(events.RunEnded)[-1].coins == 8400
    assert bot._pending_run_income is not None

    def scan_resumed() -> None:
        raise RuntimeError("scan resumed")

    monkeypatch.setattr(bot, "refresh_screen", scan_resumed)
    assert bot.run_once() is False
    assert bot._pending_run_income is not None
    credit.side_effect = None
    with pytest.raises(RuntimeError, match="scan resumed"):
        bot.run_once()
    assert bot._pending_run_income is None


def test_unreadable_modal_leaves_the_fields_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot, rec, _ = make_digit_bot("in_run_lit")  # reader returns None for all
    monkeypatch.setattr(bot, "_read_modal_extras", lambda: (None, None, None))
    die(bot, monkeypatch, "game_over")

    ended = rec.of(events.RunEnded)[-1]
    assert (ended.wave, ended.coins, ended.tier) == (None, None, None)
    assert ended.run_id == 1  # the run still ends


def test_abandoned_run_reads_no_stats(monkeypatch: pytest.MonkeyPatch) -> None:
    """IN_RUN -> MAIN_MENU has no modal to read. Do not invent numbers."""
    bot, rec, _ = make_digit_bot("in_run_lit", wave=137, coins=8400, tier=4)
    die(bot, monkeypatch, "main_menu")

    ended = rec.of(events.RunEnded)[-1]
    assert ended.abandoned is True
    assert (ended.wave, ended.coins, ended.tier) == (None, None, None)


def test_tier_and_coins_are_located_by_their_caption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not by a fixed offset from the game_over anchor.

    A record run grows a "New Highest Wave!" line that pushes both down 49px
    while the modal's top edge rises as it re-centres, so only the wave line
    holds a constant offset.
    """
    bot, _, _ = make_digit_bot("in_run_lit", wave=137, coins=8400, tier=4)
    die(bot, monkeypatch, "game_over")

    captions = {c[0] for c in bot.reader.caption_calls}
    assert captions == {config.MODAL_TIER_CAPTION, config.MODAL_COINS_CAPTION}


def test_a_real_death_modal_is_read_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No scripted reader: locate the anchors, crop, segment, match, parse.

    The record-run fixture on purpose - it is the layout where tier and coins
    have moved, so a fixed offset would report the wrong rows here.
    """
    dev = MagicMock()
    bus = events.EventBus()
    rec = Recorder()
    bus.subscribe(rec)
    bot = TowerBot(device=dev, templates=vision.TemplateCache(TEMPLATES), bus=bus)

    die(bot, monkeypatch, "game_over_newhigh")

    ended = rec.of(events.RunEnded)
    assert ended, "the run never closed"
    assert (ended[-1].wave, ended[-1].tier, ended[-1].coins) == (6, 1, 21)


# -- A named menu page is not an unknown screen -----------------------------
@pytest.mark.parametrize(
    "fixture, page", [("menu_workshop_utility", "WORKSHOP"), ("menu_cards", "CARDS")]
)
def test_a_recognised_menu_page_is_never_snapshotted_as_unknown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fixture: str, page: str,
) -> None:
    """`not visiting` was the only thing keeping menu pages out of unknown/,
    and it keys off a LIVE shopping visit. Parked on the workshop outside one
    - which is where an idle bot with auto_navigate off sits - every scan
    filed a picture of a page pages.classify_page names at 1.000. Fifty
    slots, one page: the genuinely unmodelled screens the directory exists
    to hold were all evicted.
    """
    from snapshots import SnapshotWriter

    bot, rec, _ = make_bot(fixture)
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    bot.snapshots = SnapshotWriter(tmp_path)

    bot.run_once()
    bot.run_once()  # confirms UNKNOWN; the second scan is the one that files

    assert bot.screen_state is screens.ScreenState.UNKNOWN  # still unmodelled
    assert list(tmp_path.glob("*.png")) == []
    assert rec.of(events.UnknownScreen) == []


def test_the_screen_gate_names_the_menu_page_it_is_holding_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """"screen is UNKNOWN" is true and useless: three readers can name this
    frame. The skip that reports the hold says which page it is."""
    from snapshots import SnapshotWriter

    bot, rec, _ = make_bot("menu_workshop_utility")
    monkeypatch.setattr(bot, "refresh_screen", lambda: bot._screen)
    bot.snapshots = SnapshotWriter(tmp_path)

    bot.run_once()
    bot.run_once()

    gated = [s for s in rec.of(events.Skipped) if s.reason == "screen_gated"]
    assert gated, "the screen gate should still publish one skip per scan"
    assert "WORKSHOP" in gated[-1].detail
