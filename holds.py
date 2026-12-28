"""Which areas a person keeps the bot out of: the Workshop, labs or cards.

"skip" leaves an area alone once, until the next battle starts. "hold" keeps it
closed until a person opens it again. "ask" keeps it closed until a person says
yes, and a yes is good for one break between battles. The game loses nothing in
the meantime: coins and gems stay where they are, and battles go on.

Beside the strategy, not in it, so all of this survives a switch and a restart.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger("tower_bot.holds")

AREAS = ("workshop", "labs", "cards")
MODES = ("free", "hold", "ask")


class Holds:
    def __init__(self, path: Path | None, account: str) -> None:
        self._path, self._account = path, account
        self._lock = threading.Lock()
        self._modes: dict[str, str] = {}
        self._skips: set[str] = set()
        self._yes: set[str] = set()
        # A break between battles was seen since the last battle started. A
        # restart in the middle of a battle looks like a new one without it.
        self._break = False
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text())
            if raw["account"] == account:
                self._modes = {area: mode for area, mode in raw["modes"].items() if area in AREAS and mode in MODES[1:]}
                self._skips, self._yes = set(raw["skips"]) & set(AREAS), set(raw["yes"]) & set(AREAS)
                self._break = raw["break"] is True
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # Nobody knows what was held, and a purchase can't be taken back.
            logger.warning("The holds are unreadable; every area is held until a person opens it")
            self._modes = dict.fromkeys(AREAS, "hold")

    def _save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".json.tmp")
        with temporary.open("w") as stream:
            json.dump({"account": self._account, "modes": self._modes, "skips": sorted(self._skips),
                       "yes": sorted(self._yes), "break": self._break}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(self._path)

    def set(self, area: str, *, mode: str | None = None, skip: bool | None = None, yes: bool | None = None) -> None:
        """What a person wants for one area. None leaves that part as it is."""
        if area not in AREAS or mode not in (None, *MODES):
            raise ValueError("the area must be workshop, labs or cards, and its mode free, hold or ask")
        with self._lock:
            if mode is not None:
                self._modes.pop(area, None)
                self._yes.discard(area)
                if mode != "free":
                    self._modes[area] = mode
            for wanted, marks in ((skip, self._skips), (yes, self._yes)):
                if wanted is not None:
                    (marks.add if wanted else marks.discard)(area)
            self._save()

    def held(self, area: str) -> str | None:
        """Why the bot stays out of this area now: "skip", "hold", "ask" or None."""
        if area in self._skips:
            return "skip"
        mode = self._modes.get(area)
        return None if mode == "ask" and area in self._yes else mode

    @property
    def once(self) -> bool:
        """Whether the next battle ends something: a skip or a yes."""
        return bool(self._skips or self._yes)

    def between_battles(self) -> None:
        with self._lock:
            if self.once and not self._break:
                self._break = True
                self._save()

    def battle_started(self) -> None:
        with self._lock:
            if self._break:
                self._skips.clear()
                self._yes.clear()
                self._break = False
                self._save()

    def snapshot(self) -> dict[str, dict[str, Any]]:
        return {area: {"mode": self._modes.get(area, "free"), "skip": area in self._skips,
                       "yes": area in self._yes, "held": self.held(area)} for area in AREAS}
