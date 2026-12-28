"""When the next run may start, and what kind of run it is.

The strategy's run plan says which days a push or milestone run is due and at
which hours no new run starts. This keeps what has to survive a restart: which
of those were done, a one-off wish for the next run, and a wish to stop after
the present one. Hours are this computer's own time.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from strategy import RunPlan

logger = logging.getLogger("tower_bot.run_clock")

KINDS = ("push", "milestone")


def last_due(days: tuple[int, ...], hour: int, now: float) -> float | None:
    """The latest moment at or before `now` that a run of these days was due."""
    moment = datetime.fromtimestamp(now)
    for back in range(8):
        at = (moment - timedelta(days=back)).replace(hour=hour, minute=0, second=0, microsecond=0)
        if at.weekday() in days and at <= moment:
            return at.timestamp()
    return None


def next_due(days: tuple[int, ...], hour: int, now: float) -> float | None:
    moment = datetime.fromtimestamp(now)
    for ahead in range(8):
        at = (moment + timedelta(days=ahead)).replace(hour=hour, minute=0, second=0, microsecond=0)
        if at.weekday() in days and at > moment:
            return at.timestamp()
    return None


class RunClock:
    def __init__(self, path: Path | None, account: str) -> None:
        self._path, self._account = path, account
        self._lock = threading.Lock()
        self._wish: str | None = None
        self._stop = False
        # Per kind: the days and hour last seen and since when, and the last one taken.
        self._seen: dict[str, tuple[str, float]] = {}
        self._taken: dict[str, float] = {}
        try:
            raw = json.loads(path.read_text()) if path is not None and path.exists() else {}
            if raw.get("account") == account:
                self._wish = raw["wish"] if raw["wish"] in KINDS else None
                self._stop = raw["stop"] is True
                self._seen = {kind: (str(sign), float(at)) for kind, (sign, at) in raw["seen"].items() if kind in KINDS}
                self._taken = {kind: float(at) for kind, at in raw["taken"].items() if kind in KINDS}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # Nothing is due before a plan was seen, so a fresh start is safe.
            logger.warning("The run plan's memory is unreadable; starting a new one")
            self._wish, self._stop, self._seen, self._taken = None, False, {}, {}

    def _save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".json.tmp")
        with temporary.open("w") as stream:
            json.dump({"account": self._account, "wish": self._wish, "stop": self._stop,
                       "seen": self._seen, "taken": self._taken}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(self._path)

    def ask(self, *, wish: str | None = None, stop: bool | None = None) -> None:
        """What a person wants once: "farm" takes an earlier wish back."""
        if wish not in (None, "farm", *KINDS):
            raise ValueError("the next run must be farm, push or milestone")
        with self._lock:
            if wish is not None:
                self._wish = None if wish == "farm" else wish
            if stop is not None:
                self._stop = stop
            self._save()

    def _pending(self, plan: RunPlan, kind: str, now: float) -> bool:
        days, hour = plan.when(kind)
        if not days:
            if self._seen.pop(kind, None) is not None:
                self._save()
            return False
        sign = f"{','.join(map(str, days))}@{hour}"
        if self._seen.get(kind, ("",))[0] != sign:
            # A plan made on Tuesday does not owe Monday's push.
            self._seen[kind] = (sign, now)
            self._save()
        due = last_due(days, hour, now)
        return due is not None and due > max(self._seen[kind][1], self._taken.get(kind, 0.0))

    def due(self, plan: RunPlan, now: float) -> str | None:
        """The kind of run the plan or a person wants next, or None for farming."""
        with self._lock:
            pending = [kind for kind in KINDS if self._pending(plan, kind, now)]
            return self._wish or (pending[0] if pending else None)

    def take(self, kind: str, now: float) -> None:
        with self._lock:
            self._taken[kind] = now
            if self._wish == kind:
                self._wish = None
            self._save()

    def resting(self, plan: RunPlan, now: float) -> str | None:
        """Why no new run may start now: "stop", "hours" or None."""
        if self._stop:
            return "stop"
        return "hours" if plan.rests_at(datetime.fromtimestamp(now).hour) else None

    def snapshot(self, plan: RunPlan, now: float) -> dict[str, Any]:
        return {"wish": self._wish, "stop": self._stop, "resting": self.resting(plan, now), "due": self.due(plan, now),
                "next": {kind: next_due(*plan.when(kind), now) for kind in KINDS}}
