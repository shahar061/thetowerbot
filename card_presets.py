"""Switch between the game's own card presets on the way to a battle.

The Cards page has a row of five preset buttons. Tapping one equips that whole
set at once and costs nothing, so a run kind (farm, push, milestone,
tournament) only needs a preset number.

The walk: Home -> Cards -> the preset's button -> Home. A button is tapped only
when another one is lit, and the switch counts only after the wanted button was
seen lit on two frames. Nothing else on the page is ever tapped, so the walk
cannot buy a card. The game may have been used by hand in between, so what was
seen is forgotten whenever a battle starts.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, auto
import logging
import threading
import time
from typing import TYPE_CHECKING, Any

import cv2
import numpy as np

import config
import pages
from account_collection import (
    CollectionAction, ControlTaps, MATCH_THRESHOLD, STEP_FRAME_BUDGET, at_home,
)
from account_screens import ControlTarget
from device import Image

if TYPE_CHECKING:
    from strategy import Strategy

logger = logging.getLogger("tower_bot.card_presets")

COUNT = 5
KINDS = ("farm", "push", "milestone", "tournament")
SETTLE_FRAMES = 2
# After this many failed walks the next battle starts with the cards as they are.
MAX_FAILURES = 2


@dataclass(frozen=True)
class CardPresets:
    """Which preset, 1 to 5, each kind of run uses. All None means hands off."""

    farm: int | None = None
    push: int | None = None
    milestone: int | None = None
    tournament: int | None = None

    def __post_init__(self) -> None:
        for kind in KINDS:
            value = getattr(self, kind)
            if value is not None and (type(value) is not int or not 1 <= value <= COUNT):
                raise ValueError(f"{kind} must be null or a preset from 1 to {COUNT}")
        if self.used and self.farm is None:
            raise ValueError("farm needs a preset too, or the bot could not switch back")

    @property
    def used(self) -> bool:
        return any(getattr(self, kind) is not None for kind in KINDS)

    def wanted(self, kind: str) -> int | None:
        """The preset for this run. A kind without its own uses the farm one."""
        own = getattr(self, kind)
        return self.farm if own is None else own

    def to_dict(self) -> dict[str, int | None]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CardPresets:
        if not isinstance(raw, Mapping):
            raise ValueError("card presets must be an object")
        for key in raw:
            if key not in KINDS:
                raise ValueError(f"unknown run kind {key!r}")
        return cls(**raw)


@dataclass(frozen=True)
class PresetRow:
    lit: int
    buttons: tuple[ControlTarget, ...]


def read_row(screen: Image) -> PresetRow | None:
    """The preset buttons and the lit one, or None unless all of it is clear.

    Measured on 1080x2400: five equal buttons side by side under the shop
    buttons, outlined green when lit and cyan otherwise.
    """
    if screen.shape != (2400, 1080, 3):
        return None
    top, left, width = 330, 12, 1056
    hue, saturation, value = cv2.split(cv2.cvtColor(screen[top:600, left:left + width], cv2.COLOR_BGR2HSV))
    bright = (saturation > 90) & (value > 140)
    green, cyan = bright & (hue >= 40) & (hue <= 75), bright & (hue >= 85) & (hue <= 108)
    # Only the outlines of a full row of buttons cross nearly the whole screen.
    edges = np.flatnonzero((green | cyan).mean(axis=1) > .85)
    if not edges.size or not 80 <= edges[-1] - edges[0] <= 110:
        return None
    first, last = int(edges[0]), int(edges[-1])
    lit, buttons = [], []
    for number in range(COUNT):
        x, end = number * width // COUNT, (number + 1) * width // COUNT
        greens, cyans = (int(mask[first:last + 1, x:end].sum()) for mask in (green, cyan))
        if max(greens, cyans) < 800 or min(greens, cyans) > max(greens, cyans) // 4:
            return None
        if greens > cyans:
            lit.append(number + 1)
        rect = (left + x + 20, top + first + 15, end - x - 40, last - first - 30)
        buttons.append(ControlTarget("preset", (rect[0] + rect[2] // 2, rect[1] + rect[3] // 2),
                                     "located", 1., rect))
    return PresetRow(lit[0], tuple(buttons)) if len(lit) == 1 else None


class Step(Enum):
    IDLE = auto()
    OPEN_CARDS = auto()
    CHOOSE = auto()
    CONFIRM_HOME = auto()


class PresetWalk(ControlTaps):
    """At most one preset switch, driven one frame at a time."""

    def __init__(self, *, threshold: float = MATCH_THRESHOLD, frame_budget: int = STEP_FRAME_BUDGET) -> None:
        self._lock = threading.RLock()
        self._threshold, self._budget = threshold, frame_budget
        self._tuning: Strategy | None = None
        self._step = Step.IDLE
        self._waited = self._settled = 0
        self._tapped = False
        self._wanted: int | None = None
        self.lit: int | None = None
        self.failures = 0
        self.reason: str | None = None

    @property
    def active(self) -> bool:
        return self._step is not Step.IDLE

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"active": self.active, "lit": self.lit, "wanted": self._wanted,
                    "failures": self.failures, "reason": self.reason}

    def ready(self, wanted: int | None) -> bool:
        """Whether the next battle may start: right cards, or no way to get them."""
        return not self.active and (wanted is None or self.lit == wanted or self.failures >= MAX_FAILURES)

    def forget(self) -> None:
        """A battle started: the next one looks again."""
        with self._lock:
            self.lit, self.failures = None, 0

    def request(self, wanted: int) -> bool:
        with self._lock:
            if self.active or self.ready(wanted):
                return False
            self._wanted, self._tapped, self._settled = wanted, False, 0
            self._enter(Step.OPEN_CARDS)
            return True

    def cancel(self, reason: str, detail: str, now: float | None = None) -> None:
        with self._lock:
            if self.active:
                self._finish("failed", reason, detail, time.time() if now is None else now)

    def advance(self, *, screen: Image, device: Any, templates: Any, readings: Any, state: str,
                now: float | None = None, tuning: Strategy | None = None) -> CollectionAction | None:
        """One frame of the walk. Returns the tap it made, if any."""
        with self._lock:
            self._tuning = tuning
            moment = time.time() if now is None else now
            if self._step is Step.IDLE:
                return None
            if self._step is Step.OPEN_CARDS:
                if not at_home(state, readings.current_evidence()):
                    return self._wait("home_not_confirmed", "The main menu was not confirmed.", moment)
                return self._tap(screen, device, templates, config.NAV_TARGETS["CARDS"],
                                 "cards_tab", Step.CHOOSE, moment)
            page = pages.classify_page(screen, templates).page
            if self._step is Step.CONFIRM_HOME:
                if page != "MAIN_MENU" or not at_home(state, readings.current_evidence()):
                    return self._wait("home_not_restored", "The main menu did not come back.", moment)
                return self._finish("completed", "switched", f"Card preset {self.lit} is on.", moment)
            row = read_row(screen) if page == "CARDS" else None
            if row is None:
                self._settled = 0
                return self._wait("presets_not_readable", "The preset buttons were not readable.", moment)
            if row.lit != self._wanted:
                self._settled = 0
                if self._tapped:
                    return self._wait("preset_not_taken", "The game did not switch the preset.", moment)
                self._tapped = True
                return self._tap_target(row.buttons[self._wanted - 1], device, "preset", Step.CHOOSE, moment)
            self._settled += 1
            if self._settled < SETTLE_FRAMES:
                return None
            self.lit = row.lit
            return self._tap(screen, device, templates, config.NAV_TARGETS["BATTLE_TAB"],
                             "battle_tab", Step.CONFIRM_HOME, moment)

    def _enter(self, step: Step) -> None:
        self._step, self._waited = step, 0

    def _wait(self, reason: str, detail: str, moment: float) -> None:
        self._waited += 1
        if self._waited > self._budget:
            self._finish("failed", reason, detail, moment)

    def _finish(self, status: str, reason: str, detail: str, moment: float) -> None:
        # Seen lit twice is proof enough, even if the way home then failed.
        self.failures = 0 if self.lit == self._wanted else self.failures + 1
        self.reason = None if self.lit == self._wanted else reason
        self._step, self._waited = Step.IDLE, 0
        logger.info("Card preset %s: %s (%s)", self._wanted, status, detail)
