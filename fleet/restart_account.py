"""Reverify one registered Tower account before a reroll worker resumes taps."""

from __future__ import annotations

import math
import time
from typing import Any, Callable

from fleet.account_creation import AccountFrame
from fleet.identity import IdentityEvidence
from supervisor import DeviceSupervisor, RecoveryBlocked, RecoveryState


_CONTROLS = {
    "battle": "hamburger",
    "battle_menu": "settings",
    "inbox": "return_to_game",
    "missions": "return_to_game",
    "milestones": "return_to_game",
    "event_information": "close",
    "events": "return_to_game",
    "home": "settings",
    "settings": "account",
    "game_over": "home_from_game_over",
    "google_play_profile": "dismiss_google_play_profile",
    "workshop_tutorial_claim": "claim",
    "workshop": "battle_tab",
    "link_account_prompt": "close",
    "free_ticket_offer": "claim",
    "free_ticket_reward": "claim",
}
_NEXT_SCREEN = {
    "battle": "battle_menu",
    "battle_menu": "settings",
    "inbox": "home",
    "missions": "home",
    "milestones": "home",
    "event_information": "events",
    "events": "home",
    "home": "settings",
    "settings": "account",
    "game_over": "home",
    "google_play_profile": "home",
    "workshop_tutorial_claim": "workshop",
    "workshop": "home",
    "link_account_prompt": "home",
    "free_ticket_offer": "free_ticket_reward",
    "free_ticket_reward": "home",
}
# Prompts the game may raise over any screen, including mid-transition.
_INTERRUPTIONS = {"link_account_prompt", "free_ticket_offer"}
# A tap the game ignored (e.g. one that landed while a prompt was opening)
# leaves the screen unchanged; re-tap from a fresh frame after this long.
_RETAP_AFTER_SECONDS = 2.
_MAX_RETAPS = 2
_MAX_STALE_OBSERVATIONS = 3
# If the battle menu cannot be measured, wait for the run to finish rather
# than guessing coordinates. Stay inside the monitor's 15 min startup limit.
_BATTLE_WAIT_SECONDS = 12 * 60
_STARTUP_DEADLINE_SECONDS = 60


def verify_restart_account(
    *, device: Any, observe: Callable[[Any], AccountFrame],
    supervisor: DeviceSupervisor, expected_account: str,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> IdentityEvidence:
    """Use only observed controls to reach Account and prove the live ID.

    The worker is still blocked for normal bot actions. This bounded identity
    walk is the only permitted input until the supervisor accepts a fresh
    account observation from its current connection.
    """
    if not expected_account:
        raise RecoveryBlocked("registered account identity unavailable")
    account: AccountFrame | None = None
    awaiting: tuple[str, str] | None = None
    tapped_at = 0.
    retaps = 0
    battle_deadline = clock() + _BATTLE_WAIT_SECONDS
    progress = getattr(supervisor, "progress", None)
    navigation_steps = 0
    stale_observations = 0
    return_to_battle = False
    while navigation_steps < 20:
        frame = observe(device)
        if frame.conflict_dialog:
            raise RecoveryBlocked("session conflict during account verification")
        if frame.screen == "battle" and awaiting is None and not frame.controls:
            if clock() >= battle_deadline:
                raise RecoveryBlocked("battle did not finish during account verification")
            # Each fresh battle frame proves a deliberate wait, not a hang.
            if progress is not None:
                progress.extend_startup(_STARTUP_DEADLINE_SECONDS)
            sleep(1.)
            continue
        navigation_steps += 1
        # Cold OCR can consume the frame's entire freshness window. Capture
        # again rather than tapping old coordinates or failing on that first read.
        if ((frame.screen in _CONTROLS or frame.screen == "account")
                and math.isfinite(frame.observed_at) and clock() - frame.observed_at > 5):
            stale_observations += 1
            if stale_observations >= _MAX_STALE_OBSERVATIONS:
                raise RecoveryBlocked("account navigation evidence unavailable")
            continue
        stale_observations = 0
        # A fresh frame is progress, not a hang: one walk step can take ~7.5 s,
        # so ten of them outlast a single fixed startup deadline. The 20-step
        # cap still bounds the walk, and a hung capture trips its own deadline.
        if progress is not None:
            progress.extend_startup(_STARTUP_DEADLINE_SECONDS)
        if awaiting is not None:
            previous, destination = awaiting
            stuck = frame.screen == previous and clock() - tapped_at >= _RETAP_AFTER_SECONDS
            if frame.screen in _INTERRUPTIONS and frame.screen != previous:
                awaiting = None
            elif stuck and retaps < _MAX_RETAPS:
                retaps += 1
                awaiting = None
            elif stuck:
                raise RecoveryBlocked("account navigation tap had no effect")
            elif frame.screen in {previous, "unknown"}:
                sleep(.5)
                continue
            elif frame.screen != destination:
                raise RecoveryBlocked("account navigation transition unavailable")
            else:
                retaps = 0
                awaiting = None
        if frame.screen == "account":
            account = frame
            break
        if frame.screen in {"battle", "battle_menu"}:
            return_to_battle = True
        control = _CONTROLS.get(frame.screen)
        if control is not None:
            if (set(frame.controls) not in ({control}, {control, "close"}) or not frame.digest
                    or not frame.evidence_ref or not math.isfinite(frame.observed_at)
                    or frame.observed_at > clock() or clock() - frame.observed_at > 5):
                raise RecoveryBlocked("account navigation evidence unavailable")
            device.click(*frame.controls[control])
            tapped_at = clock()
            awaiting = (frame.screen, _NEXT_SCREEN[frame.screen])
        elif frame.screen != "unknown":
            raise RecoveryBlocked("account navigation screen unavailable")
        sleep(.5)
    if (account is None or account.popup_title != "ACCOUNT" or account.id_label != "ID:"
            or not account.account_id or not account.digest or not account.evidence_ref
            or not math.isfinite(account.observed_at) or account.observed_at > clock()
            or clock() - account.observed_at > 5):
        raise RecoveryBlocked("fresh account popup evidence unavailable")
    supervisor.verify_account(account.account_id, observed_at=account.observed_at)
    if (account.account_id != expected_account
            or supervisor.observe(frame_digest=account.digest,
                                  observed_at=account.observed_at, screen="account",
                                  account_id=account.account_id) is not RecoveryState.READY):
        raise RecoveryBlocked("account recovery evidence blocked")

    # Resolve each close control from the observed frame. The nested dialogs
    # move with the emulator height, so the 2400-height points are not safe.
    if set(account.controls) not in ({"close"}, {"new_account", "close"}):
        raise RecoveryBlocked("account close control unavailable")
    device.click(*account.controls["close"])
    for _ in range(6):
        frame = observe(device)
        if frame.conflict_dialog:
            raise RecoveryBlocked("session conflict after account verification")
        if frame.screen == "settings":
            break
        if frame.screen not in {"account", "unknown"}:
            raise RecoveryBlocked("account dialog close was not verified")
        sleep(.5)
    else:
        raise RecoveryBlocked("account dialog close timed out")
    if set(frame.controls) not in ({"close"}, {"account", "close"}):
        raise RecoveryBlocked("settings close control unavailable")
    device.click(*frame.controls["close"])
    for _ in range(6):
        frame = observe(device)
        if frame.conflict_dialog:
            raise RecoveryBlocked("session conflict after account verification")
        if frame.screen == "home" and not return_to_battle:
            return IdentityEvidence(account.account_id, account.observed_at, account.evidence_ref)
        if frame.screen == "battle_menu" and return_to_battle:
            if (set(frame.controls) != {"settings", "close"} or not frame.digest
                    or not frame.evidence_ref or not math.isfinite(frame.observed_at)
                    or frame.observed_at > clock() or clock() - frame.observed_at > 5):
                raise RecoveryBlocked("battle menu close control unavailable")
            device.click(*frame.controls["close"])
            for _ in range(6):
                resumed = observe(device)
                if resumed.conflict_dialog:
                    raise RecoveryBlocked("session conflict after account verification")
                if resumed.screen == "battle":
                    return IdentityEvidence(account.account_id, account.observed_at, account.evidence_ref)
                if resumed.screen not in {"battle_menu", "unknown"}:
                    raise RecoveryBlocked("return to battle was not verified")
                sleep(.5)
            raise RecoveryBlocked("return to battle timed out")
        if frame.screen not in {"settings", "unknown"}:
            raise RecoveryBlocked("settings dialog close was not verified")
        sleep(.5)
    raise RecoveryBlocked("settings dialog close timed out")
