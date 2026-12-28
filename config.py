"""Runtime configuration for the Tower bot.

Keep every tunable value here so the bot logic stays free of magic numbers.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

# --- ADB connection -------------------------------------------------------
ADB_HOST: str = "127.0.0.1"
ADB_PORT: int = 5037  # adb *server* port (not the device port)

# The emulator's ADB endpoint. Android Studio AVDs listen on <console_port + 1>,
# so the first running emulator (emulator-5554) is reachable at 127.0.0.1:5555.
DEVICE_HOST: str = "127.0.0.1"
DEVICE_PORT: int = 5555

# --- Loop timing ----------------------------------------------------------
SCAN_INTERVAL_SECONDS: float = 2.0
# One survival-focused push after this many completed farming runs. 0 disables.
PUSH_EVERY_FARM_RUNS: int = 10
# Minimum delay between two clicks on the *same* template, so a slow UI
# animation does not cause a burst of taps on a button that is already pressed.
CLICK_COOLDOWN_SECONDS: float = 1.0
# The scan interval while a battle purchase waits for its confirming frame.
# That frame is also where the next purchase is decided, so waiting the full
# interval here doubled the time between purchases for no information.
BATTLE_FOLLOWUP_SECONDS: float = 0.25

# --- Fast battle buying -----------------------------------------------------
# Kill switch for burst taps, quotes valid across waves, the in-memory battle
# purchase tally, tab-sticky choice, directional row seek and the faster
# buying scan. False restores the one-level-per-decision path everywhere.
BATTLE_BURST_ENABLED: bool = True
# Pause between the taps of one burst, inside its single `adb shell` command.
# 0 sends them back to back; set it from tools/probe_tap_burst.py if the game
# drops taps, and record the measurement beside the value.
# Measured 2026-10-05 on Tiramisu64_82 (Attack Speed): 10 taps took 0.10s and
# the game registered all 10 levels, so no gap is needed.
BATTLE_BURST_TAP_GAP_SECONDS: float = 0.0
# Most levels one burst may buy.
BATTLE_BURST_MAX: int = 10
# Rich mode: battle cash at least this many times the cheapest pool candidate.
# The bot then stays on the open tab and bursts limited by cash alone.
BATTLE_RICH_MULTIPLE: int = 10
# Battle scan interval while buying: the last step tapped or confirmed a
# purchase, or headed for a buyable target. Saving, observing, idle and
# blocked steps keep the strategy interval.
BATTLE_SCAN_INTERVAL_SECONDS: float = 0.6

# --- Jitter ---------------------------------------------------------------
# Every tap is an `input tap` over ADB: no travel path, no dwell, and a
# pixel derived by fixed offset from a template match. Left alone, the bot
# taps the identical pixel every time and scans on a metronome. These three
# put variance back. Zero means off for all of them - see jitter.py.
#
# Radius, in pixels, around the computed tap point. 8 on a 1080-wide
# capture is ~0.7% of screen width; a real fingertip contact patch is
# 8-10mm, which is 60-80px at this pixel density, so this is far tighter
# than genuine human variance. The bound that matters is the other side:
# the price strip is only PRICE_REGION.h tall, and strategy.MAX_TAP_JITTER_PX
# derives its ceiling from that.
TAP_JITTER_PX: float = 8.0
# Fraction applied to the scan interval (±, symmetric) and to the two
# cooldowns (+ only - they are functional minimums, see jitter.stretch).
TIMING_JITTER: float = 0.15
# Mean pause between finding a match and sending its tap. Without it the
# tap goes out in the same breath as the scan that decided it.
TAP_DELAY_SECONDS: float = 0.12

# --- Vision ---------------------------------------------------------------
TEMPLATE_DIR: Path = Path(__file__).parent / "templates"
DEFAULT_THRESHOLD: float = 0.8

# cv2.TM_CCOEFF_NORMED normalises out mean and variance, so it is blind to
# brightness: a semi-transparent popup dimming the whole page still scores
# ~1.0 against a template cropped before the popup appeared. Guard against
# THAT by also requiring the matched region to be about as bright as the
# template. The value is a ratio of mean grey level; 0.0 disables the check.
#
# This guards overlays, not prices. It is verified only for a dimming
# overlay covering the whole screen (modal fade: 1.00 lit, 0.28 dimmed - see
# vision.brightness_ratio's docstring and test_vision.py). It does NOT detect
# a per-button "cannot afford" style: measured on menu_cards.png (x1
# affordable at 40 gems, x10 not) over the button's OWN matched template -
# CARD_BUTTONS, label and border only, not the price strip - the unaffordable
# button is DESATURATED (border saturation 45.5 vs 57.0 affordable) rather
# than dimmed - its mean grey level is actually HIGHER (59.7 vs 51.7
# affordable), the wrong direction for this ratio to catch. See
# test_the_unaffordable_card_button_is_desaturated_not_dimmed in
# tests/test_shopping_templates.py for a second measurement of the same
# finding over CARD_PRICE_REGION instead - different absolute numbers,
# because it is a different region, but the same direction. The 0.75
# default stays as-is: it still does its real job (rejecting a dimmed
# overlay on shopping rows), and digit-reading (Task 5b) is required for
# card and workshop affordability regardless.
DEFAULT_BRIGHTNESS_RATIO: float = 0.75


class Region(NamedTuple):
    """A rectangle expressed relative to a matched anchor's top-left.

    Never absolute. The death modal shifts ~46px vertically depending on
    whether the "New Highest Wave!" line is present, so a hardcoded y would
    read the wrong row half the time. dx/dy may be negative: the anchor is
    not always above-left of the number it locates.
    """

    dx: int
    dy: int
    w: int
    h: int


class Action(NamedTuple):
    """One template the bot looks for, in priority order."""

    name: str
    template: str  # file name inside TEMPLATE_DIR
    threshold: float = DEFAULT_THRESHOLD
    # Minimum matched-region brightness, as a fraction of the template's own.
    # Keeps the bot from tapping upgrades it cannot afford. 0.0 disables.
    brightness_ratio: float = DEFAULT_BRIGHTNESS_RATIO


# Evaluated top to bottom on every scan. Add rows as you capture more buttons.
# Templates crop the *label* only (not the value/price boxes), because those
# numbers change on every purchase and would break the match.
ACTIONS: tuple[Action, ...] = (
    Action(name="Attack Speed", template="upgrade_attack_speed.png", threshold=0.9),
    Action(name="Critical Chance", template="upgrade_critical_chance.png", threshold=0.9),
    Action(name="Damage", template="upgrade_damage.png", threshold=0.9),
    Action(name="Critical Factor", template="upgrade_critical_factor.png", threshold=0.9),
)


# --- Screen recognition -----------------------------------------------------
# Anchors are small crops unique to one screen. Measured separation on the
# golden fixtures: 1.000 on the correct screen, <=0.462 on every wrong one,
# so 0.8 has a wide margin in both directions.
ANCHOR_THRESHOLD: float = 0.8

# Screen and page anchors are matched coarse-then-fine (spec P4): greyscale
# at half size over the whole frame, then full-resolution BGR in a window of
# the template's size plus this margin (full-resolution px) around the coarse
# hit. The fine score and location are what callers get.
ANCHOR_FINE_MARGIN: int = 8

# A transition is only declared after this many consecutive identical
# readings. Capture lands inside the death modal's fade animation (the same
# region measures 0.74 mid-fade and 0.28 fully dimmed), and without debounce
# those frames produce phantom transitions that corrupt run boundaries.
SCREEN_CONFIRMATIONS: int = 2

SCREEN_ANCHORS: dict[str, str] = {
    "MAIN_MENU": "screens/main_menu.png",
    "IN_RUN": "screens/in_run.png",
    "GAME_OVER": "screens/game_over.png",
}

# --- The run HUD's cash counter -------------------------------------------
# IN_RUN is detected by this, not by the upgrade panel's header bar. The
# header bar is per-tab - screens/in_run.png is the ATTACK crop, and the
# DEFENSE and UTILITY bars score 0.46 and 0.33 against it - so anchoring the
# screen state to it made two thirds of a run read as UNKNOWN.
#
# The cash counter is the opposite: identical on every tab, because it
# belongs to the top HUD rather than to the panel. Cash exists only inside a
# run, so its presence IS the run. Measured across every committed fixture:
# 1.000 on all in-run and game-over frames, at most 0.613 on any menu.
#
# GAME_OVER frames score 1.000 too - the death modal leaves the HUD visible
# behind it - so GAME_OVER keeps precedence in screens.classify.
RUN_CASH_ANCHOR: str = "screens/run_cash.png"

# Searched in this absolute box rather than full-frame: the counter is always
# top-left, and a full-frame match would find the "$" in an upgrade's price.
# Tall enough for both cutout geometries - see RUN_CASH_REFERENCE_Y.
RUN_CASH_SEARCH: Region = Region(dx=0, dy=0, w=400, h=400)

# The wallet box, measured from the cash counter's own match rather than from
# the IN_RUN panel anchor. That indirection is the point: the panel is pinned
# to the BOTTOM of the screen and the wallet to the TOP, and emulators
# reserve different amounts of the top for a display cutout, so the gap
# between them is not a constant. Measured: an Android Studio AVD
# (Pixel-class, cutout) puts the counter at y=171 and BlueStacks (no cutout)
# at y=35 - same resolution, same templates at 1.000, 136px apart. Anchoring
# the wallet to the counter cancels that difference out on any emulator
# instead of encoding one of them.
WALLET_FROM_CASH: Region = Region(dx=-7, dy=-9, w=230, h=72)

# The gem counter, two HUD rows below the cash one and anchored to the same
# match for the same reason. Present only once the account HOLDS gems - the
# row is absent from in_run_lit.png and in_run_wallet.png, which is why a
# read from here has to survive finding nothing.
#
# Starts AFTER the gem icon, unlike WALLET_FROM_CASH which starts before the
# "$". That asymmetry is not a slip: "$" is a glyph in the wallet atlas and
# the diamond is not, and one unrecognised glyph fails the whole read by
# design - so a region framed like the cash row's reads None, never 60.
GEMS_FROM_CASH: Region = Region(dx=60, dy=149, w=170, h=72)

# --- The floating gem ------------------------------------------------------
# The free gem that orbits the tower mid-battle. Tapping it pays two gems;
# it spawns roughly once per 400-500 waves and at most once per 15 minutes.
#
# The battle field, measured from the cash counter so it moves with the HUD
# on an emulator with a display cutout (see WALLET_FROM_CASH). Bounded rather
# than full-frame because the two things on screen that share the gem's exact
# colour are BOTH outside it: the HUD gem counter above (dy=+149) and the
# ad-gem button below (dy=+1175). A full-frame search would find one of them
# on every single scan.
# Reach the bottom of the orbit on a 2400px screen without a display cutout.
# At cash y=35 the gem can be centered near y=1040; h=720 clipped it at
# y=1015 and made the detector tap its upper edge. The ad-gem button begins
# below dy=1175, outside this window's dy=1060 lower edge.
FLOATING_GEM_SEARCH: Region = Region(dx=200, dy=260, w=680, h=800)

# Measured off the HUD gem icon in in_run_early.png, which is the same
# artwork at a smaller size: hue 151 with a 2nd-98th percentile spread of
# 149-152, saturation ~198, value ~144. The window is widened to 145-158 for
# the glow's edges. The red enemy diamonds - same shape, same size, nearly
# the same brightness - sit at hue 177, so colour is the only thing that
# separates them and this window is where that separation lives.
FLOATING_GEM_HSV_LOW: tuple[int, int, int] = (145, 110, 90)
FLOATING_GEM_HSV_HIGH: tuple[int, int, int] = (158, 255, 255)

# The sprite trails small magenta particles of the same hue. PROVISIONAL:
# derived from the HUD icon's 387 glow pixels at 52x48 and the sprite being
# visibly larger in a battle frame. A harvested capture should confirm it.
FLOATING_GEM_MIN_AREA: int = 250

# Bosses are magenta squares inside the same hue window, and size cannot
# rule them out: an enemy crowd can hide most of one, leaving a blob no
# bigger than the gem. Brightness does. Measured at 1080 wide, the gem's
# pixels have a median value of 125-128 (the HUD icon: ~144), every boss
# blob 161-226. Without this the largest blob won, which was the boss, so
# the claim tapped the boss and ended unconfirmed.
FLOATING_GEM_MAX_VALUE: int = 150

# The gem's outline: a hollow, roughly square frame, 78x78 px in the one real
# capture (in_run_defense_1920.png). Late battles are full of pink swirls in
# the same hue and brightness, often larger than the gem; on ten such frames
# none of them had this outline.
FLOATING_GEM_SIDE: tuple[int, int] = (45, 130)
FLOATING_GEM_MAX_ASPECT: float = 1.35
FLOATING_GEM_MIN_HULL: float = 0.45
FLOATING_GEM_MAX_CENTRE: float = 0.3

# The most the counter may rise across a claim: the gem pays 2, and an ad's 6
# may land beside it. A larger jump is a misread digit; 93 of 385 claims in a
# month were booked that way, one as 424,268 gems.
FLOATING_GEM_MAX_RISE: int = 20

# How many scans a tap gets to show up in the gem counter before the claim
# is written off as unconfirmed. Three, at a ~2s interval, is about six
# seconds - generous for a counter that updates on the next frame, and the
# generosity is deliberate: giving up early publishes ClaimUncertain for a
# gem that was in fact collected.
FLOATING_GEM_CONFIRM_SCANS: int = 3

# Taps per sighting. More than one because the gem ORBITS: the tap lands
# where the sprite was a moment ago, so a miss is ordinary. Bounded because
# a false positive would otherwise be tapped forever.
FLOATING_GEM_MAX_TAPS: int = 3

# How long to leave the field alone after a claim that never confirmed.
# Without it the budget above buys nothing: the machine goes back to idle,
# sees the same unmoving blob on the very next scan, and starts over -
# tapping a false positive forever, three taps at a time.
#
# Only after a FAILURE. A confirmed claim resets immediately, because the
# counter rising is proof the thing was real and the next spawn deserves
# the same treatment.
FLOATING_GEM_COOLDOWN_SECONDS: float = 30.0

# How many consecutive scans a menu page may hold every action while
# nothing is walking, before the loop stops treating it as a transaction's
# frame and lets navigation try to recover.
#
# Ten rather than two or three: a claim walk arms on the main menu and takes
# several scans to reach its ladder, and the gap between "the page reader
# sees the page" and "the walk is armed" is a legitimate hold that must
# never be raced. At a ~2s interval this is roughly twenty seconds of
# genuinely stuck before anything changes course.
HELD_PAGE_SCAN_LIMIT: int = 10
# The scan count is a proxy for time, and between games scans run 3x faster
# (MENU_FAST_SCAN_SECONDS), so the release also needs this much wall time since
# the hold began. At a ~2s interval the count binds, as before.
HELD_PAGE_MIN_SECONDS: float = 20.0

# Consecutive recovery-blocked scans an armed walk (collect stats, missions
# visit or claim, milestones claim) may sit through before it is ended. A
# blocked scan never reaches the walk, so the walk's own wait budget cannot
# end it; this does. Thirty is ~a minute at the ~2s interval - far past the
# few blocked scans a tap's frame transition legitimately costs.
RECOVERY_BLOCKED_WALK_LIMIT: int = 30
# As with HELD_PAGE_MIN_SECONDS: the walk is ended only once the scan count is
# passed AND this much wall time has elapsed since the blocked streak began, so
# fast between-games scans do not cut the minute short.
RECOVERY_BLOCKED_WALK_MIN_SECONDS: float = 60.0

# The no-progress watchdog (stall_watchdog.py). Five inputs in a row that each
# changed nothing, or five minutes blocked on an UNKNOWN frame, is a worker
# stuck behind something no reader knows - an unseen popup - rather than a
# slow transition. It then tries one safe-listed button, and pauses if that
# does not get it moving.
STALL_NO_EFFECT_LIMIT: int = 5
STALL_BLOCKED_SECONDS: float = 300.0

# --- Unknown-screen snapshots ---------------------------------------------
UNKNOWN_DIR: Path = Path(__file__).parent / "unknown"
UNKNOWN_MIN_INTERVAL: float = 30.0
UNKNOWN_KEEP: int = 50

# How far two 64-bit difference hashes may sit apart and still be called the
# same screen. The rate limit alone does not stop a bot parked on one
# unmodelled screen from spending all fifty slots on it, so frames are also
# compared against what is already kept.
#
# Measured over every committed fixture (820 pairs, median 26 bits apart):
# the same screen redrawn stays within 8 - a fade scores 3, the death modal
# shifted 46px by its "New Highest Wave!" line scores 7, a scrolled missions
# list scores 8. The nearest pair that is genuinely two different screens is
# the main menu against the milestones page, at 11. There is no empty gap
# between the two bands, so this is a chosen tradeoff and not a natural
# boundary: 8 keeps a 3-bit margin under the first wrong answer, and errs
# towards saving a duplicate rather than dropping a screen nobody has seen.
UNKNOWN_HASH_DISTANCE: int = 8

# --- Resolution guard ------------------------------------------------------
# Templates are not scale-invariant. A different emulator resolution
# invalidates every one of them.
EXPECTED_RESOLUTION: tuple[int, int] = (1080, 2400)

# --- Between-games timing -------------------------------------------------
# From a run ending (GAME_OVER) until the next run starts, nothing animates for
# long and every tap is one step of a menu walk, so the loop runs faster than
# the menu pace. Battle timing is untouched: this applies only when the last
# scan was not in a run (see TowerBot._last_scan_between_games).
MENU_FAST_PROFILE: bool = True  # kill switch: False restores the menu interval
MENU_FAST_SCAN_SECONDS: float = 0.6
# The next scan while a screen change awaits its confirming reading.
MENU_CONFIRM_GAP_SECONDS: float = 0.3
# Navigator cooldown between taps while between games.
MENU_FAST_NAV_COOLDOWN_SECONDS: float = 1.0
# Seconds of between-games idleness after which the watchdog acts.
MENU_IDLE_WATCHDOG_SECONDS: float = 20.0

# --- Auto-navigation ------------------------------------------------------
# Buttons are located by template match, never by fixed coordinates: the
# death modal shifts ~46px vertically depending on whether the
# "New Highest Wave!" line is present.
NAVIGATION_COOLDOWN_SECONDS: float = 3.0
#
# A tuple of candidates per screen, tried in order, because one screen can
# draw one slot two ways. MAIN_MENU is the case that forced it: a run
# abandoned mid-battle - a kill, a crash, a pause never returned from -
# leaves the menu offering RESUME BATTLE in the same 514x164 box BATTLE
# normally occupies. Measured on tests/fixtures/main_menu_resume.png,
# buttons/battle.png scores 0.535 against those glyphs, so the single-entry
# version declined silently and parked the bot on a recognised MAIN_MENU
# with nothing on the feed but `screen is MAIN_MENU`.
#
# The two crops are separate targets rather than one loose template on
# purpose: RESUME continues the run the bot lost, BATTLE starts a fresh one,
# and the feed and ledger are entitled to know which happened. The 2x2 says
# they stay apart - each template scores 1.000 on its own fixture and ~0.53
# on the other, either side of Navigator's 0.8 threshold.
NAV_BUTTONS: dict[str, tuple[tuple[str, str], ...]] = {
    "GAME_OVER": (("RETRY", "buttons/retry.png"),),
    "MAIN_MENU": (
        ("BATTLE", "buttons/battle.png"),
        ("RESUME_BATTLE", "buttons/resume_battle.png"),
    ),
}

# Tapped instead of NAV_BUTTONS["GAME_OVER"] when a Workshop visit is due.
# RETRY starts the next run from the death screen, so a bot left to it loops
# IN_RUN -> GAME_OVER -> IN_RUN and never touches MAIN_MENU - the one screen
# ShoppingSession.begin() is offered, and so the one way into the Workshop.
# HOME sits beside RETRY on the same screen and lands there directly.
GAME_OVER_HOME: tuple[str, str] = ("HOME", "buttons/home.png")

# The way off a menu page, keyed by PAGE_ANCHORS name rather than by
# ScreenState. NAV_BUTTONS cannot carry these: ScreenState models the run
# lifecycle only, so every menu page reads UNKNOWN to it (see pages.py), and
# UNKNOWN is the one key that must NOT tap - a screen nobody modelled has no
# known exit to aim at. The page name is the evidence that this frame does.
#
# Both land on the bottom tab bar's Battle tab, which is the same control
# shopping.py's RETURN step taps to end a visit.
#
# The MILESTONES exit is used only after the passive guard proves that no
# transaction owns a stranded ladder. The normal claim walk taps it itself.
MENU_NAV_BUTTONS: dict[str, tuple[str, str]] = {
    "WORKSHOP": ("BATTLE_TAB", "nav/tab_battle.png"),
    "CARDS": ("BATTLE_TAB", "nav/tab_battle.png"),
    "LABS": ("BATTLE_TAB", "nav/tab_battle.png"),
    "MILESTONES": ("MILESTONES_RETURN", "nav/missions_return.png"),
}

# --- Digit reading --------------------------------------------------------
# Numbers are light glyphs on a dark panel. Binarise, split by column gaps,
# match each glyph against a per-size-class atlas.
ATLAS_DIR: Path = TEMPLATE_DIR / "atlas"

# Grey level above which a pixel counts as glyph rather than background.
DIGIT_BINARY_THRESHOLD: int = 140

# Per-size-class overrides, and empty is the correct state today rather than
# an oversight. Every class still read through the atlas - the in-run, modal
# and menu-price numbers - is light glyphs on a dark panel, which is exactly
# what the 140 default is for, and it segments all of them correctly on every
# committed fixture.
#
# The one class that ever needed an override was `header`, the menu's coin
# and gem bar: white text on a light purple ground, where at 140 the bar
# survived binarisation and bridged adjacent glyphs ("1.77K" segmenting as
# 1 . 77 K). Those balances are read by OCR now, so the class is gone and its
# 200 with it. The hook stays for the next class that renders inverted.
DIGIT_BINARY_THRESHOLDS: dict[str, int] = {}

# A glyph must match an atlas entry at least this well to be accepted.
GLYPH_MATCH_THRESHOLD: float = 0.7
# Narrowest run of lit columns still treated as a glyph. The decimal point is
# the narrowest real glyph, so raising this silently turns 1.5K into 15K.
GLYPH_MIN_WIDTH: int = 2

# Every region is relative to a matched anchor - see config.Region.
# Measured on a 1080x2400 capture; re-measure if the resolution ever changes.

# The in-run HUD, from the IN_RUN anchor at (12, 1646). Wide enough for the
# wallet to grow into "$ 12.34K" without clipping.
WALLET_REGION: Region = Region(dx=13, dy=-1484, w=230, h=72)

# The price box under an upgrade, from that upgrade's own matched LABEL - not
# from a screen anchor, because each of the four buttons has its own box. The
# same offset lands correctly on all four; verified against every one.
# Inset from the box border so a brighter theme cannot smear the projection.
PRICE_REGION: Region = Region(dx=252, dy=98, w=208, h=38)


def buy_point(anchor: tuple[int, int]) -> tuple[int, int]:
    """Where to tap to BUY the upgrade whose label matched at `anchor`.

    NOT the label's own centre. The label is itself a button - it opens an
    info panel that covers the screen - so a tap there buys nothing and
    blinds the next scan behind the overlay. The buy button is the square to
    the label's right.

    The point is derived from PRICE_REGION rather than measured separately:
    that offset already locates the price strip inside the buy square, from
    this same anchor, for all four upgrades. One calibration to keep correct
    instead of two that can drift apart.
    """
    return (
        anchor[0] + PRICE_REGION.dx + PRICE_REGION.w // 2,
        anchor[1] + PRICE_REGION.dy + PRICE_REGION.h // 2,
    )


# Death modal, from the GAME_OVER anchor at (330, 663). These crop the whole
# CENTRED line, not just its number: "Wave 1" grows to "Wave 137" and the
# digits shift left as it does, so a crop tight to the number would slide off
# it. Reading them therefore needs the label glyphs in the atlas too.
# "Wave N" sits directly under the title in both layouts, so it holds a fixed
# offset from the anchor. It crops the whole centred line, caption included.
MODAL_WAVE_REGION: Region = Region(dx=6, dy=111, w=408, h=54)

# Tier and coins do NOT hold a fixed offset. When the run beats its record the
# modal grows a green "New Highest Wave!" line between Wave and Tier, and
# everything below it moves - while the modal's top edge moves the other way,
# because a taller modal re-centres. Measured: the anchor rises 49px and these
# two lines fall 49px, so a fixed offset reads the wrong row on every record run.
#
# So they are located by their own caption, the same way navigate.py finds
# buttons. Verified against both layouts.
MODAL_TIER_CAPTION: str = "modal/tier_caption.png"
MODAL_COINS_CAPTION: str = "modal/coins_caption.png"

# From the "Tier" caption's top-left. The number trails the word at a constant
# gap, so this stays right however wide the number gets.
MODAL_TIER_REGION: Region = Region(dx=110, dy=-4, w=150, h=60)

# From the "coins earned" caption's top-left. The value is CENTRED under the
# caption, so this spans the full column rather than hugging the digits.
MODAL_COINS_REGION: Region = Region(dx=-30, dy=52, w=250, h=68)

# The MILESTONES button's red count badge, from the button template's
# top-left (config.NAV_TARGETS['MILESTONES'], cut tight on the label, so the
# badge sits past the template's right edge). A ~46px disc centred at
# (+340, -10) on tests/fixtures/menu_main_bluestacks_1920.png, which shows a
# badged "2".
# The box is that disc with ~17px of slack on each side, and nothing else red
# on the main menu - the MISSIONS, settings and mail badges - comes near it.
MILESTONES_BADGE_REGION: Region = Region(dx=299, dy=-51, w=80, h=80)
# Strongly red pixels the box must hold to call a badge present: about a third
# of the disc, which leaves the white count and anti-aliased rim out of it.
MILESTONES_BADGE_MIN_PIXELS: int = 550

# The green "new" arrow the game floats above a bottom tab that was unlocked
# and never opened, from the tab template's top-left. It bobs: measured
# between dy=-130..-24 (menu_main.png) and dy=-116..-10 (menu_workshop.png),
# always within the tab's 108px column. The box spans both with slack, and
# stays inside the column so neighbouring tabs' arrows and the Cards page's
# own green glow stay out of it.
NAV_ARROW_REGION: Region = Region(dx=-10, dy=-145, w=128, h=150)
# Green pixels the box must hold to call the arrow present. Every recorded
# arrow gives 2,400-2,970; every frame without one gives 0-120.
NAV_ARROW_MIN_PIXELS: int = 1000

# --- Menu navigation ------------------------------------------------------
# Everything here is located by template match and tapped at the match centre,
# never by fixed coordinates - the same rule the death modal forced on us.
NAV_TARGETS: dict[str, str] = {
    "MISSIONS": "nav/missions.png",          # top-right of the main menu
    "WORKSHOP": "nav/tab_workshop.png",      # bottom tab bar
    "CARDS": "nav/tab_cards.png",            # bottom tab bar
    "LABS": "nav/tab_labs.png",              # unlocked bottom tab bar
    "BATTLE_TAB": "nav/tab_battle.png",      # bottom tab bar - back to the menu
    "MISSIONS_RETURN": "nav/missions_return.png",  # missions has no tab; this exits
    "MILESTONES": "nav/milestones.png",      # main menu, cut TIGHT on the label - see
                                              # its own comment in the templates dir
    # Milestones has no tab either, and shares the exact same "Tap To Return
    # To Game" bar missions does - measured at 1.0000 on both ladder captures,
    # same file as MISSIONS_RETURN above, not a coincidence: it is the same
    # control drawn on a different page.
    "MILESTONES_RETURN": "nav/missions_return.png",
}

# First-visit popups sit between a tab and its page. Cards showed a two-step
# chain: an intro dialog with "Claim", then a full-screen "40 GEMS" reward with
# CLAIM and SKIP. Try these in order until none match, then read the page.
NAV_DISMISS: tuple[str, ...] = (
    "nav/claim.png",
    "nav/claim_reward.png",
    "nav/skip.png",
)

# --- Persistence ----------------------------------------------------------
DB_PATH: Path = Path(__file__).parent / "tower_bot.db"

# One JSON file per named strategy, plus a `.active` pointer. Committed, not
# gitignored: a strategy is a decision worth reviewing in a diff, and a fresh
# clone should start from the same defaults everyone else has.
STRATEGY_DIR: Path = Path(__file__).parent / "strategies"

# Events older than this are deleted at startup. ScanCompleted is never
# stored - it fires every 2s, roughly 43,000 near-identical rows a day - so
# what remains is state changes only, and 30 days of those stays small.
EVENT_RETENTION_DAYS: int = 30

# Which menu page is on screen. Deliberately SEPARATE from SCREEN_ANCHORS:
# ScreenState models the run lifecycle only, and classify() does
# ScreenState(winner), which would raise on a name the enum does not have.
PAGE_ANCHORS: dict[str, str] = {
    "MAIN_MENU": "screens/main_menu.png",
    "WORKSHOP": "screens/workshop.png",
    "CARDS": "screens/cards.png",
    "LABS": "screens/labs.png",
    "MISSIONS": "screens/missions.png",
}

# The coin and gem counters in the menu header bar. Identical pixels on every
# menu page, but each page's ANCHOR sits somewhere different, so the offset
# is per page rather than one shared pair. Measured on the committed
# fixtures: MAIN_MENU anchors at (336, 360), WORKSHOP at (32, 244), CARDS at
# (32, 248), against a header at absolute (85, 152) and (430, 152).
#
# The coin counter grows from "78" through "1.77K" to "888.88K" without
# moving its left edge, so the room has to be on the right, and a clipped
# glyph fails the whole read. "888.88K" takes ~235px: the coin regions are
# 260 wide, ending before the gem icon (~290px on, read as "8" on WORKSHOP).
HEADER_REGIONS: dict[str, tuple[Region, Region]] = {
    "MAIN_MENU": (
        Region(dx=-251, dy=-208, w=260, h=68),
        Region(dx=94, dy=-208, w=190, h=68),
    ),
    "WORKSHOP": (
        Region(dx=53, dy=-92, w=260, h=68),
        Region(dx=398, dy=-92, w=190, h=68),
    ),
    "CARDS": (
        Region(dx=53, dy=-96, w=260, h=68),
        Region(dx=398, dy=-96, w=190, h=68),
    ),
}

# Where to tap to close an upgrade's info panel.
#
# Tapping a row's LABEL opens a panel describing it ("Damage / Damage each
# Projectile deals to enemies / Current Level 1 / Max Level 6000") over the
# tile grid, dimming the page behind it. The page still classifies as
# WORKSHOP, but find_tiles goes to zero and the bot is blind until it
# closes. It closes on a tap anywhere outside itself.
#
# Measured on the page TITLE row, not in the empty space below the grid.
# Both dismiss it, but the space below the grid is only empty until enough
# rows unlock to fill it, and a dismiss tap that lands on a price box would
# buy something nobody asked for. The title sits above the first tile on
# every tab, whatever is unlocked. Verified live: tiles 0 -> 7, coins
# unchanged.
PANEL_DISMISS_POINT: tuple[int, int] = (180, 265)

# --- Menu shopping ---------------------------------------------------------
# The workshop's category tabs. Cut UNSELECTED: a selected tab is brighter,
# and a template cropped lit matches only its own selected state.
WORKSHOP_TABS: dict[str, str] = {
    "ATTACK": "workshop/tab_attack.png",
    "DEFENSE": "workshop/tab_defense.png",
    "UTILITY": "workshop/tab_utility.png",
}

# Shipped buy order. Taken from the community consensus (see the dashboard's
# Guide page) and cut down to rows this account can actually SEE: everything
# the guides name first - Cash/Wave, Coins/Wave, Def Abs, Def%, Thorns,
# Coins/Kill - is behind one of the three unlock tiles, which is why they
# lead. Together they cost 165 coins. Defence (Health, Health Regen) comes
# before attack for the same reason the guides give it: tier 1 is a "turtle
# build" - make the tower unhittable before making it hit harder.
#
# The crit rows ship disabled. They are here so there is a row to switch on,
# which is the same reason `enabled` exists at all - the community is
# unanimous that crit costs more and scales slower than everything above it
# this early.
#
# (name, category, enabled) triples only - a row is found by matching its
# name against what tiles.read_rows sees on the page, not by a template or a
# measured layout (spec §7's AMENDMENT), so there is nothing else to repeat
# here.
SHOPPING_ROWS: tuple[tuple[str, str, bool], ...] = (
    ("Unlock Cash Bonuses", "UTILITY", True),
    ("Unlock Defense Upgrades", "DEFENSE", True),
    ("Unlock Range Upgrades", "ATTACK", True),
    ("Health", "DEFENSE", True),
    ("Health Regen", "DEFENSE", True),
    ("Damage", "ATTACK", True),
    ("Attack Speed", "ATTACK", True),
    ("Critical Chance", "ATTACK", False),
    ("Critical Factor", "ATTACK", False),
)

# Buy buttons on the Cards page. Cropped to the "x1"/"x10" quantity label and
# border only - not the price or gem icon, which live in CARD_PRICE_REGION.
# A buy button carries no row name to read, unlike a workshop row, so it
# stays template-matched rather than addressed by name.
CARD_BUTTONS: dict[str, str] = {
    "x1": "cards/buy_x1.png",
    "x10": "cards/buy_x10.png",
}

# From the matched buy button's own top-left (see CARD_BUTTONS). The
# currency icon is INSIDE this region deliberately: the number is
# right-aligned against the icon and grows leftward, so trimming the icon off
# the right would clip a longer price from the left. The reader is taught to
# ignore the icon instead - see the `menu` size class.
CARD_PRICE_REGION: Region = Region(dx=110, dy=29, w=210, h=55)

# --- Live feed ------------------------------------------------------------
# How much history the SSE ring holds. A reconnecting browser replays from
# here using Last-Event-ID, so this is also how long a laptop can sleep
# before the feed has a hole in it.
SSE_RING_SIZE: int = 500
# How often the stream endpoint looks for new events. The scan interval is 2s,
# so a quarter of a second is already imperceptible.
SSE_POLL_SECONDS: float = 0.25
# An idle stream sends a comment this often so proxies and browsers do not
# decide the connection died.
SSE_HEARTBEAT_SECONDS: float = 15.0
# How often the MJPEG stream checks whether a new frame has been published.
# Same reasoning as SSE_POLL_SECONDS: a quarter second against a 2s scan
# interval is imperceptible, and frame_stream only actually sends when the
# frame number has moved, so a faster poll here would not deliver frames any
# sooner anyway.
FRAME_POLL_SECONDS: float = 0.25
# The main dashboard asks each worker's dashboard whether it is running its
# account. A busy worker answers in ~60-170ms, so the timeout is well above
# that; a stopped worker refuses the connection at once, so a longer timeout
# only costs time when a worker is alive but slow.
ACCOUNT_PROBE_TIMEOUT_SECONDS: float = 1.0
# How long a worker that verified its account stays "running" while its
# probes time out. Silence is not a "no": dropping it on one slow answer
# blanked the live view until the next poll. An explicit "no", a different
# account, or a refused connection still drops it immediately.
ACCOUNT_PROBE_GRACE_SECONDS: float = 45.0

# --- Live video stream ------------------------------------------------------
# An on-demand scrcpy H.264 stream per worker, for viewing only: the bot still
# decides from its own screencap. The measured cost is in
# docs/superpowers/specs/2026-09-28-emulator-live-stream-design.md. False makes
# /api/stream refuse with 4503, and every view falls back to MJPEG.
STREAM_ENABLED: bool = True
# 1280 on the long side at 15 fps cost about +7% guest CPU and +15% of one
# host core per watched emulator in the spike. Full size at 30 fps cost 4x that.
STREAM_MAX_SIZE: int = 1280
STREAM_MAX_FPS: int = 15
# Keyframe spacing while the screen moves. In theory it bounds how much a
# viewer joining mid-stream has to replay before it sees the current picture -
# in practice, BlueStacks Air ignores this and sends keyframes about every
# 10 s regardless, so STREAM_GOP_FRAMES below is what actually bounds it.
STREAM_I_FRAME_INTERVAL_S: int = 2
# How long the stream outlives its last viewer, so a card scrolled away and
# back (or a tab flipped) does not restart the encoder.
STREAM_LINGER_SECONDS: float = 10.0
# How many live frames a viewer may queue (4 s at 15 fps) before it skips to
# the next keyframe. A late joiner's replay of the GOP cache is exempt.
STREAM_SUBSCRIBER_FRAMES: int = 60
# The GOP cache for late joiners: latest keyframe and every frame since, up to
# this many. 12 s at 15 fps - covers scrcpy's ~10 s default keyframe spacing
# (BlueStacks Air ignores the 2 s STREAM_I_FRAME_INTERVAL_S request).
STREAM_GOP_FRAMES: int = 180
# How often an open stream re-checks that the selected account still runs here.
STREAM_ACCOUNT_RECHECK_SECONDS: float = 1.0

# --- Telegram status digests ----------------------------------------------
# How often the one-way status digest goes out. An hour is the default
# because this answers "is it still running?", not "what is it doing right
# now" - the dashboard already answers the second one, better, for anyone
# who can reach it. See telegram_report.py.
TELEGRAM_SUMMARY_SECONDS: float = 3600.0
# Short on purpose. A digest that cannot be sent is dropped and retried at
# the next interval, so there is nothing to gain by holding a socket open:
# the next attempt is already scheduled, and a long timeout only delays the
# log line that says the network is down.
TELEGRAM_TIMEOUT_SECONDS: float = 10.0
# SECURITY: the bot token and chat id are read from the environment
# (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID), never from here. This file is
# committed; a token in it would be a token in the git history forever.

# --- Web dashboard --------------------------------------------------------
# SECURITY: loopback only, and there is no auth. The dashboard serves
# screenshots of a live session and the full event history of this machine.
# Binding 0.0.0.0 puts both on the local network in the clear - do not change
# this without putting real authentication in front of it first.
# Since the control plane landed this server is no longer read-only: anything
# that can reach it can start and stop the bot, change what it buys, end the
# process, and create or delete strategy files under strategies/. That last
# one is a write path onto the disk, not just a knob on a running loop.
# Loopback is doing real work here, not just avoiding an open port.
WEB_HOST: str = "127.0.0.1"
WEB_PORT: int = 8765

# --- Upgrade tiles --------------------------------------------------------
# An absolute rectangle on the frame. Not Region, which is anchor-relative
# (dx, dy): a Rect says where something IS, a Region says where to look
# relative to something already found. Both ocr.py and tiles.py need this,
# which is why it lives here rather than in either of them.
class Rect(NamedTuple):
    x: int
    y: int
    w: int
    h: int


# -- in-battle menu (battle_menu.py) ------------------------------------------
BATTLE_MENU_TEMPLATES: dict[str, str] = {
    "hamburger": "battle_menu/hamburger.png",
    "settings": "battle_menu/settings.png",
    "close": "battle_menu/close.png",
    "exit_battle": "battle_menu/exit_battle.png",
    "cart": "battle_menu/cart.png",
    "missions": "battle_menu/missions.png",
    "cards": "battle_menu/cards.png",
    "labs": "battle_menu/labs.png",
    "event": "battle_menu/event.png",
    "ad_end_close_circle": "battle_menu/ad_end_close_circle.png",
    "ad_end_close_meta_skip": "battle_menu/ad_end_close_meta_skip.png",
    "ad_end_close_meta_landing": "battle_menu/ad_end_close_meta_landing.png",
    "ad_end_close_reward_granted": "battle_menu/ad_end_close_reward_granted.png",
}
BATTLE_MENU_AD_CLOSE_VARIANTS = (
    "ad_end_close_circle", "ad_end_close_meta_skip", "ad_end_close_meta_landing",
    "ad_end_close_reward_granted",
)
# The badge sits on the icon frame's top-left corner, outside the inner crop,
# and overlaps the crop itself by only a few pixels. Offsets are from the
# located template's top-left; measured in Task 2 on open_badged.png /
# collapsed_badged.png (all coordinates are (x, y) offsets from that corner,
# or absolute pixel bounding boxes as noted):
#   hamburger red dot: abs x 963-987, y 16-41    -> offset x -27..-3, y -24..-1
#   cart red "1":       abs x 859-883, y 15-40    -> offset x -25..-1, y -25..0
#   event blue "1":     abs x 961-993, y 446-479  -> offset x -33..-1, y -24..+9
#   settings' red dot (must NOT fall in missions' patch): abs x 963-995,
#     y 226-258, while missions' own box starts at x 884 - clear by 79px.
# BATTLE_MENU_BADGE_PATCH covers the union of the three badge boxes above
# with margin: x -38..+6, y -30..+14.
BATTLE_MENU_BADGE_PATCH = Rect(x=-38, y=-30, w=44, h=44)
# Measured red_pixels()/blue_pixels() counts on open_badged.png / collapsed_badged.png
# with the patch above:
#   hamburger (badged, red): 521   cart (badged, red): 476   event (badged, blue): 828
#   missions/cards/labs (clear): 0   settings dot leaking into missions patch: 0
# 120 keeps a wide margin below every badged count and well above the clear ones.
BATTLE_MENU_BADGE_MIN_PIXELS = 120
# Lavender count badge (the Event star's "1"); OpenCV hue 0-180.
BATTLE_MENU_BLUE_HUE = (112, 140)
BATTLE_MENU_BLUE_MIN_SAT = 70
BATTLE_MENU_BLUE_MIN_VAL = 150
BATTLE_MENU_COOLDOWNS: dict[str, float] = {
    "event": 1800.0, "cart": 1800.0, "missions": 600.0, "cards": 600.0, "labs": 600.0,
}
BATTLE_MENU_MAX_BACKOFF = 7200.0
BATTLE_MENU_MIN_SESSION_GAP = 180.0
BATTLE_MENU_RECHECK_SECONDS = 600.0
BATTLE_MENU_STEP_FRAMES = 6
BATTLE_MENU_WATCH_ADS = True
IN_GAME_AD_WATCH_ADS = True
BATTLE_MENU_AD_TIMEOUT = 180.0
BATTLE_MENU_AD_CONFIRM_TIMEOUT = 15.0
BATTLE_MENU_AD_CLOSE_MIN_SECONDS = 30.0

# The Store's free-gem ▶ button's own red dot, patch relative to the button
# centre (which itself sits ~138px below the "FREE" caption's centre).
# Measured on store_free_tiles.png: the dot's red_pixels() count in this
# patch is 1179 (button derived from the +138 offset) / 1398 (measured
# button centre) - both far above the 120 menu-icon threshold, so it is
# reused rather than a new one.
BATTLE_MENU_FREE_DOT_PATCH = Rect(x=40, y=-70, w=70, h=60)


# A tile is a bright bordered rectangle: a half-width upgrade tile, or a
# full-width unlock tile. Both the workshop and the in-run panel use them.
#
# Measured with tools/tile_preview.py --all against all four committed
# fixtures (menu_workshop_attack/defense/utility.png, in_run_lit.png). Real
# tiles are a tight, consistent pair of sizes: half-width upgrade tiles are
# 503x196, the full-width unlock tile is 1020x196 - so every real tile seen
# is exactly 196 tall, regardless of page or width.
#
# Everything RETR_EXTERNAL returns alongside them is either much smaller
# (glyphs, icons: w<=108, h<=94) or falls in a gap around that 196:
#   - menu bottom nav bar: ~267-807 wide, 99-106 tall
#   - in_run_lit.png's HUD panels above the upgrade area (the fixture
#     called out as likely trouble, since its background is a live battle
#     rather than a flat menu): 519 wide, 158-160 tall - close enough in
#     WIDTH to a real tile that width alone can't reject it, but still short
#     of the 196 a real tile measures
#   - in_run_lit.png's full-width top HUD bar: 1080 wide (the screen width),
#     100 tall
# So height alone separates them without needing a crop region: the widest
# gap below a real tile's 196 is above the HUD panels' 160, and TILE_MIN_H
# sits at the middle of that gap (178), the same convention used elsewhere
# in this file (see DIGIT_BINARY_THRESHOLDS) for picking the middle of a
# measured plateau rather than its edge. TILE_MAX_H (230) leaves comfortable
# headroom above 196 without reaching any measured false candidate.
#
# TILE_MIN_W (450) and TILE_MAX_W (1050) sit just outside the measured real
# widths (503 and 1020): nothing false was measured between 503 and 1020, and
# the nearest false width above 1020 is the in_run_lit.png top HUD bar at
# 1080, so 1050 sits in that gap. Width is the weaker filter here - height is
# what actually rejects the HUD panels - but it still rejects the smaller
# glyph/icon contours and stays wide, as the bounds should: they exist to
# reject the value and price panels nested inside a tile (and now, measured,
# a couple of same-size-range HUD elements), not to pin a layout a game
# update may nudge.
#
# TILE_BINARY_THRESHOLD (100) was swept from 40 to 180 across all four
# fixtures: the detected tile count did not move at any point in that range,
# so 100 sits well inside a stable plateau rather than on an edge - a tile's
# border is bright and its surroundings are dark enough that where exactly
# the cut falls barely matters.
TILE_BINARY_THRESHOLD: int = 100
TILE_MIN_W: int = 450
TILE_MAX_W: int = 1050
TILE_MIN_H: int = 178
TILE_MAX_H: int = 230

# Where the price sits within a tile, as a fraction of tile height. A tile
# holds a stat value panel above a price panel, and both parse as numbers -
# so position is what separates "3" (Damage's level) from "30" (its price).
#
# This bounds a box TOP: tiles.py compares box.rect.y, so tops are the only
# edge that enters the predicate and the only edge worth measuring. (An
# earlier revision of this comment justified its number against stat-value
# BOTTOMS, which the code never looks at.)
#
# Measured with tools/tile_preview.py plus the recorded OCR boxes (see
# tests/fixtures/ocr/*.json) against all four committed fixtures; every real
# tile is 196px tall. The two layouts put the price at very different
# heights - a half-width upgrade tile has a separate value box well above
# its price (row tiles: price top 0.638-0.709), while a full-width unlock
# tile centres its price directly under the label with no value box at all
# (unlock tiles: price top 0.536-0.551) - so the number that bounds this
# fraction from above is the unlock tiles' low end, not the row tiles'.
#
# The feasible interval is therefore (highest NUMERIC stat-value top,
# lowest price top]:
#   - highest numeric stat-value top: 0.286, the "5" on
#     menu_workshop_defense.png. ("0.00/sec", "1.00%" and "x1.20" sit at
#     0.255-0.27 but never enter this comparison at all, since parse_number
#     already refuses them; the highest that does parse besides the "5" is
#     "3" at 0.281 and "1.00" at 0.26-0.27.)
#   - lowest price top: 0.536, Unlock Cash Bonuses on
#     menu_workshop_utility.png.
# 0.41 is the middle of that (0.286, 0.536] gap, the same
# pick-the-middle-of-the-plateau convention TILE_MIN_H and
# DIGIT_BINARY_THRESHOLDS use, and leaves ~24px of margin on each side of a
# 196px tile. The two previous guesses were both measured against the wrong
# edge: 0.55 fell ABOVE the unlock price top and would have rejected the
# unlock tiles' own price outright, and 0.51 left only ~5px before doing the
# same.
TILE_PRICE_TOP_FRACTION: float = 0.41

# --- OCR -------------------------------------------------------------------
# Boxes below this are dropped inside ocr.py and never reach a consumer.
# Measured on the committed fixtures: real content read at 0.968-1.000 and
# the one observed phantom - an 'A' on empty screen - at 0.555. This sits in
# the middle of that gap, the same pick-the-middle-of-the-plateau convention
# DIGIT_BINARY_THRESHOLD uses. Calibrated on four images; revisit against
# live data.
OCR_CONFIDENCE_FLOOR: float = 0.85

# ONNX threads per OCR engine. The default (-1, every core) has each worker
# process fight the others and the emulators for all 12 cores. Measured on
# the Workshop fixture with 4 workers reading at once: all cores 0.7-0.9s
# median with 1.7s spikes, 4 threads ~0.65s, 2 threads a steady 0.45s. A
# lone worker pays for it (0.19s -> 0.38s), but the fleet never runs alone.
OCR_THREADS: int = 2
# An OCR call slower than this (lock wait included) is logged, so a late
# tap can be traced to what ate the frame's freshness window.
OCR_SLOW_SECONDS: float = 1.0
# Exact-bytes result caches in ocr.py. Frames: a tick's readers share one
# frame, so a few entries suffice. Crops: a screen holds ~30 text boxes, so
# this covers the recurring text of every page the bot cycles through.
OCR_FRAME_CACHE: int = 4
OCR_CROP_CACHE: int = 4096
# RapidOCR's detector enlarges any input whose short side is under 736 px
# (limit_type "min"). Full frames are never enlarged, but every crop is:
# measured on in_run_defense, a 410x150 title crop 160 ms -> 20 ms and a
# 1080x270 strip 351 ms -> 112 ms without it. Off means readers that pass
# ocr.read(upscale=False) skip the enlargement; readers that do not opt out
# keep it, because a lone "0" in the gems header and the wallet crop are only
# detected enlarged. True restores upscaling for every read.
OCR_DET_UPSCALE: bool = False

# Crop reads (read_region, the wallet crop, the account title, the battle
# bands) keep their own LRU so they cannot evict the full frame a scan's
# other readers still need. An image at least this many pixels is a frame.
OCR_REGION_CACHE: int = 32
OCR_FRAME_MIN_PIXELS: int = 1_000_000


# --- Battle perception from two bands (spec P2) ------------------------------
class BattleBands(NamedTuple):
    """Where battle text lives on one frame size, in absolute pixels.

    Not anchor-relative like SPEED_READOUT_REGION: the IN_RUN panel anchor
    only matches the ATTACK tab, and the panel is pinned to the bottom of the
    frame. Measured from tests/fixtures/ocr/in_run_*.json: on 1080x2400 cash
    at y 169, "Game Paused" at 359, speed 1394, HUD 1480-1560, heading 1659,
    tiles 1790-2300; on 1080x1920 (in_run_defense_1920) cash 35, speed 917,
    HUD 1004-1072, heading 1183, tiles 1309-1782.
    """

    top: Rect      # cash, gems and coins rows, and the pause banner
    panel: Rect    # speed readout down to the bottom of the upgrade grid
    heading: Rect  # the tab heading bar, whose colour names the tab
    heading_y: int  # the heading text's y, used when OCR misses the heading


BATTLE_BANDS: dict[tuple[int, int], BattleBands] = {
    (1080, 2400): BattleBands(top=Rect(0, 0, 1080, 440), panel=Rect(0, 1320, 1080, 1080),
                              heading=Rect(0, 1640, 1080, 80), heading_y=1659),
    (1080, 1920): BattleBands(top=Rect(0, 0, 1080, 440), panel=Rect(0, 840, 1080, 1080),
                              heading=Rect(0, 1164, 1080, 80), heading_y=1183),
}
# Each band is resized by this before reading: about the 2000/2400 the
# engine gives a full 2400-tall frame. Measured on every in_run fixture: 0.83
# parses as the full frame does (one extra price read on
# in_run_wallet_no_cutout); 0.8333 loses health on three frames. A lower
# scale is allowed only if tests/test_battle_parity.py passes at it.
# Bands are read without detector upscaling (limit_type "max", limit_side_len
# 736 by default), so the 1080-wide bands, 896 px after this scale, are
# shrunk again to 736 for detection: the detector effectively sees ~0.68 of
# native. Recognition crops come from the 0.83 image. Parity was measured
# with both in place.
BATTLE_OCR_SCALE: float = 0.83
# OpenCV hue (0-180) of each tab's heading bar: the median hue of pixels with
# S and V above BATTLE_TAB_MIN_SV. Measured: ATTACK 97, DEFENSE 175, UTILITY
# 25 on every in_run fixture at both sizes. The nearest menu fixture sits 18
# away (menu_cards 115). DEFENSE wraps around red, so distance is circular.
BATTLE_TAB_HUES: dict[str, int] = {"ATTACK": 97, "DEFENSE": 175, "UTILITY": 25}
BATTLE_TAB_HUE_TOLERANCE: int = 8
BATTLE_TAB_MIN_SV: int = 80
# The bar fills ~90% of its band on every battle fixture; menus that happen
# to share a hue fill under 10%.
BATTLE_TAB_MIN_FRACTION: float = 0.5
# Backstop for a popup that leaves the panel readable (spec Risks): the
# supervisor preflight reads the full frame at least this often in battle.
BATTLE_FULL_READ_EVERY: float = 10.0


# --- Menu OCR reuse (spec P3) ------------------------------------------------
# A menu frame reuses the last full read when every cell of its greyscale
# 1/8 thumbnail (one cell = the mean of an 8x8 block) is within this of the
# stored one. Measured: distinct menu fixtures differ by at least 80, a
# one-digit change by 31+, capture noise by ~3.
OCR_REUSE_DIFF: int = 12
# A stored read is never reused past this age, so a change too small to
# cross the threshold is still picked up.
OCR_REUSE_MAX_AGE: float = 10.0


# --- In-battle game speed -------------------------------------------------
# The widget sits at the bottom right of the play area: [-] x1.0 [+]. All
# three parts are anchor-relative, like every other in-run region - the
# IN_RUN anchor's top-left is (12, 1646) on tests/fixtures/in_run_lit.png,
# which is where these offsets were measured.
#
# The readout is matched inside SPEED_READOUT_REGION rather than full-frame,
# and that is not an optimisation: "x1.00" (coins multiplier) and "x1.20"
# (critical factor) are both drawn elsewhere on the same screen, so a
# full-frame match for "x1.0" would happily find the wrong one.
SPEED_MINUS_REGION: Region = Region(dx=664, dy=-265, w=65, h=66)
SPEED_PLUS_REGION: Region = Region(dx=864, dy=-265, w=65, h=66)
# Deliberately wider than the "x1.0" glyph block it currently holds, so a
# longer label ("x10.0") still fits without re-measuring.
SPEED_READOUT_REGION: Region = Region(dx=733, dy=-255, w=126, h=50)

# Every speed the arrows step through, in ascending order, each with a
# readout template at templates/speed/<label>.png. Harvested off a live run
# by tools/harvest_speed_glyphs.py, which is also how this list grows: a
# value here without a template is a crash the first time the bot reads the
# widget, so never add one by hand.
#
# x2.5 was harvested from a live account whose Game Speed Lv.2 had finished.
# Later levels need their own measured readout templates before being added.
SPEED_VALUES: tuple[float, ...] = (0.0, 1.0, 1.5, 2.0, 2.5)

# The subset a strategy may aim for. x0.0 is deliberately excluded, and the
# asymmetry with SPEED_VALUES above is the whole point.
#
# The bottom step of the widget does not slow the game, it STOPS it. That has
# to be readable - a bot that read None at x0.0 could never climb out, since
# decide() refuses to act on a widget it cannot read - but it must not be
# holdable: a strategy pinned to x0.0 is a soft hang. No cash accrues, no
# upgrade becomes affordable, the run never ends, max_runs is never reached,
# and the dashboard reports "running" the entire time.
TARGET_SPEEDS: tuple[float, ...] = tuple(v for v in SPEED_VALUES if v > 0.0)

# Blind + taps the bot makes on its first safe battle scan after starting.
# The game can come back below the researched speed, and the readout only
# recognises up to x2.5, so policy alone cannot climb past it. Taps beyond
# the account's ceiling do nothing, so this is sized for the whole widget:
# x0.0 -> x1.0 -> x1.5 ... -> x5.0 (a maxed Game Speed lab) is nine steps.
SPEED_MAX_TAPS: int = 9
# Unmeasured; a short gap so each step registers before the next tap.
SPEED_MAX_TAP_GAP_SECONDS: float = 0.1

# A readout must match its template at least this well to be believed. Higher
# than DEFAULT_THRESHOLD: the labels differ by a single glyph, so a loose
# threshold reads x1.0 as x4.0 rather than failing honestly.
SPEED_MATCH_THRESHOLD: float = 0.9


def speed_template(value: float) -> str:
    """Template path for one speed value. One place builds this name."""
    return f"speed/x{value:.1f}.png"
