"""Read upgrade tiles and the battle HUD from one immutable screenshot."""
from __future__ import annotations

import hashlib
import math
import re
import time
from collections import Counter
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fleet.workshop_prices import PriceQuote

import cv2

import battle_tab
import config
import ocr
import screen_discovery
import tiles
import upgrades
from device import Image

# Balances from 1,000 to 9,999 are shown in full with a thousands comma
# ("1,000"); only a well-formed grouping is accepted, and never with a suffix.
_NUMBER = re.compile(r"(?:x|\$)?\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([KMBTqQ]?)\s*(?:%|/s|/sec|s|sec)?")
_MULTIPLIERS = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12, "q": 1e15, "Q": 1e18}
# The game speed readout, the health recovery rate and the pause banner. The
# `x` and the `/s` are required, not decoration: they are what separates the
# speed multiplier from a stat and the recovery rate from a health total, so
# an unlabelled number in the same band is never mistaken for either.
_SPEED = re.compile(r"x\s*(\d+(?:\.\d+)?)")
_REGEN = re.compile(r"([\d.]+[KMBTqQ]?)\s*/\s*s(?:ec)?")
_PAUSED = re.compile(r"game\s*paused", re.I)


def stat_number(text: str) -> float | None:
    match = _NUMBER.fullmatch(text.strip())
    if not match or "," in match[1] and match[2]:
        return None
    result = float(match[1].replace(",", "")) * _MULTIPLIERS[match[2]]
    return result if math.isfinite(result) else None


def price_number(text: str) -> int | None:
    if any(c in text for c in ("%", "/", "x", "s")):
        return None
    value = stat_number(text)
    return round(value) if value is not None else None


def contains(rect: config.Rect, box: config.Rect) -> bool:
    x, y = box.x + box.w / 2, box.y + box.h / 2
    return rect.x <= x < rect.x + rect.w and rect.y <= y < rect.y + rect.h


@dataclass(frozen=True)
class ObservedUpgrade:
    upgrade_id: str
    name: str
    category: str
    context: str
    value: float | None
    price: int | None
    status: str
    observed_at: float
    rect: config.Rect
    tap: tuple[int, int] | None

    confidence: float = 0.
    raw_name: str = ""
    raw_value: str | None = None
    price_quote: PriceQuote | None = None
    raw_price: str | None = None

    @property
    def concept_id(self) -> str | None:
        entry = upgrades.by_id(self.upgrade_id)
        return entry.concept_id if entry and upgrades.resolve(self.name, self.category) == entry else None

    def payload(self) -> dict:
        return {k: getattr(self, k) for k in (
            "upgrade_id", "concept_id", "name", "category", "context", "value", "price", "status", "observed_at", "raw_price"
        )}


@dataclass(frozen=True)
class Observation:
    category: str | None
    rows: tuple[ObservedUpgrade, ...]
    combat: dict[str, float]
    cash: int | None
    observed_at: float
    heading_y: int | None = None
    context: str | None = None
    frame_digest: str | None = None
    frame_width: int = 0
    frame_height: int = 0
    # None means the frame never identified itself as a battle screen, which
    # is not the same as the game running: absence of the banner is evidence
    # only on a frame whose upgrade panel was read.
    paused: bool | None = None
    # The tab's own message says nothing on it is unlocked yet ("Unlock
    # utility upgrades in the workshop"): an empty panel that is settled,
    # not one still waiting to be read.
    category_locked: bool = False

    def status_for(self, upgrade_id: str) -> str:
        """Absence on this frame means unseen, never locked or unavailable."""
        matches = [row for row in self.rows if row.upgrade_id == upgrade_id]
        if not matches:
            return 'unseen'
        return matches[0].status if len(matches) == 1 else 'unreadable'


def _headings(boxes: tuple[ocr.TextBox, ...]) -> list[tuple[str, ocr.TextBox]]:
    """(category, box) for every upgrade-panel heading among `boxes`."""
    return [(c, b) for c in ("ATTACK", "DEFENSE", "UTILITY") for b in boxes
            if tiles.normalise(b.text).replace("defence", "defense") == c.lower() + "upgrades"]


def panel_visible(screen: Image, boxes: tuple[ocr.TextBox, ...]) -> bool:
    """Whether a battle frame shows its upgrade panel: exactly one trusted
    heading, or a heading bar whose colour names a tab. False means something
    may cover the panel (spec P1 safety net)."""
    return (len(_headings(tuple(b for b in boxes if b.confidence >= .9))) == 1
            or battle_tab.classify_frame(screen) is not None)


def parse_frame(
    screen: Image, boxes: tuple[ocr.TextBox, ...], context: str, *, now: float | None = None,
    digest: str | None = None, tab_colour: str | None = None,
) -> Observation:
    """`digest` is the frame's SHA-256 when the caller already has it
    (ocr.FrameReads.digest); None hashes the frame here, as before.
    `tab_colour` is battle_tab's reading of the heading bar: a second opinion
    next to the heading text (spec P2)."""
    now = time.time() if now is None else now
    raw_boxes = boxes
    frame_digest = digest if digest is not None else hashlib.sha256(screen.tobytes()).hexdigest()
    evidence = dict(context=context, frame_digest=frame_digest,
                    frame_width=screen.shape[1], frame_height=screen.shape[0])
    boxes = tuple(b for b in boxes if b.confidence >= .9)
    headings = _headings(boxes)
    heading_confidence: float | None
    if len(headings) == 1:
        category, heading = headings[0]
        if tab_colour is not None and tab_colour != category:
            # Text and colour disagree: refuse rather than guess.
            return Observation(None, (), {}, None, now, **evidence)
        heading_y, heading_confidence = heading.rect.y, heading.confidence
    else:
        bands = config.BATTLE_BANDS.get((screen.shape[1], screen.shape[0]))
        if tab_colour is None or context != "battle" or bands is None:
            return Observation(None, (), {}, None, now, **evidence)
        # Heading text read at any confidence that names only other tabs is
        # still a disagreement with the colour: refuse rather than guess.
        read = {c for c, _ in _headings(raw_boxes)}
        if read and tab_colour not in read:
            return Observation(None, (), {}, None, now, **evidence)
        # OCR missed the heading (or read two): the bar's colour names the
        # tab, and the heading sits where it was measured for this size.
        category, heading_y, heading_confidence = tab_colour, bands.heading_y, None
    found = tuple(r for r in tiles.find_tiles(screen) if r.y > heading_y)
    rows = []
    for rect in found:
        inside = sorted((b for b in boxes if contains(rect, b.rect)), key=lambda b: (b.rect.y, b.rect.x))
        status_boxes = tuple(b for b in inside if b.rect.x > rect.x + rect.w * .5
                             and b.text.strip().upper() in ("MAX", "MAXED", "LOCKED", "UNAVAILABLE"))
        markers = {b.text.strip().upper() for b in status_boxes}
        # The price button's coin glyph can read as a lone "C"; names never sit there.
        labels = [b.text for b in inside if stat_number(b.text) is None
                  and b not in status_boxes
                  and not any(c.isdigit() for c in b.text)
                  and not (b.rect.x > rect.x + rect.w * .5
                           and b.rect.y >= rect.y + rect.h * config.TILE_PRICE_TOP_FRACTION)]
        raw_name = " ".join(labels)
        if not raw_name:
            continue
        # The Workshop's Enhance view names its rows "Health +". Matching drops
        # the plus, and an enhancement must never be bought as the upgrade.
        enhancement = context == "workshop" and raw_name.rstrip().endswith("+")
        entry = None if enhancement else upgrades.resolve(raw_name, category)
        price_boxes = [b for b in inside if price_number(b.text) is not None
                       and b.rect.y >= rect.y + rect.h * config.TILE_PRICE_TOP_FRACTION]
        price_box = max(price_boxes, key=lambda b: b.rect.y, default=None)
        price = price_number(price_box.text) if price_box else None
        value_boxes = [b for b in inside
                  if b.rect.x > rect.x + rect.w * .5
                  and b.rect.y < rect.y + rect.h * config.TILE_PRICE_TOP_FRACTION
                  and stat_number(b.text) is not None]
        value = stat_number(value_boxes[0].text) if len(value_boxes) == 1 and not (entry and entry.unlock) else None
        status = "available" if price is not None else "unreadable"
        if markers & {"MAX", "MAXED"}:
            status, price = "maxed", None
        elif "LOCKED" in markers:
            status, price = "locked", None
        elif "UNAVAILABLE" in markers:
            status, price = "unavailable", None
        confidence_boxes = [b for b in raw_boxes if contains(rect, b.rect)]
        if context == "battle" and price_box is not None:
            # A trusted price supersedes rejected price readings from this
            # tile. Uncertain names and values must still block promotion.
            confidence_boxes = [b for b in confidence_boxes if not (
                b.confidence < .9 and price_number(b.text) is not None
                and b.rect.y >= rect.y + rect.h * config.TILE_PRICE_TOP_FRACTION)]
        rows.append(ObservedUpgrade(
            entry.id if entry else "discovered:" + tiles.normalise(raw_name) + "+" * enhancement,
            entry.name if entry else raw_name, category, context, value, price, status, now,
            rect, (price_box.rect.x + price_box.rect.w // 2,
                   price_box.rect.y + price_box.rect.h // 2) if entry and price_box and price is not None else None,
            confidence=min([*(() if heading_confidence is None else (heading_confidence,)),
                            *(b.confidence for b in confidence_boxes)]),
            raw_name=raw_name, raw_value=value_boxes[0].text if len(value_boxes) == 1 else None,
            raw_price=price_box.text if price_box else None,
        ))
    counts = Counter(row.upgrade_id for row in rows)
    rows = [replace(row, status="unreadable", tap=None, price=None, confidence=0.)
            if counts[row.upgrade_id] > 1 else row for row in rows]
    combat: dict[str, float] = {}
    cash = None
    paused: bool | None = None
    if context == "battle":
        # The banner names itself, so it needs no geometry of its own; on an
        # identified battle frame its absence is what says the game is running.
        # The speed readout below is the independent second opinion, and the
        # two are kept as separate observations precisely so a disagreement
        # stays visible instead of averaging into one confident answer.
        paused = any(_PAUSED.fullmatch(b.text.strip()) for b in boxes)
        # The speed readout sits just above the upgrade heading, in the same
        # band config.SPEED_READOUT_REGION measures from the IN_RUN anchor -
        # recorded at y 1394..1398 against a heading at y 1659 in in_run_lit,
        # in_run_early, in_run_defense, in_run_utility and
        # in_run_attack_paused. Two candidates mean the band is not the
        # widget; refuse rather than pick one.
        speeds = [m for m in (_SPEED.fullmatch(b.text.strip()) for b in boxes
                              if heading_y - 285 < b.rect.y < heading_y - 235) if m]
        if len(speeds) == 1:
            combat["game_speed"] = float(speeds[0][1])
        # Constrain unlabeled numbers to their HUD, never the upgrade grid.
        hud = [b for b in boxes if heading_y - 260 < b.rect.y < heading_y]
        # Health recovery per second, in the same half of the HUD as the
        # health total it feeds. The regen tiles in the grid below carry the
        # same "/sec" text, which is exactly why this is bounded to the HUD.
        regens = [m for m in (_REGEN.fullmatch(b.text.strip()) for b in hud
                              if b.rect.x < screen.shape[1] / 2) if m]
        if len(regens) == 1:
            recovery = stat_number(regens[0][1])
            if recovery is not None and recovery >= 0:
                combat["health_regen"] = recovery
        waves = [(b, re.fullmatch(r"Wave\s*(\d+)", b.text, re.I)) for b in hud]
        waves = [(b, m) for b, m in waves if m]
        if len(waves) == 1:
            wave_box, wave_match = waves[0]
            combat["wave"] = int(wave_match[1])
            enemies = [b for b in hud if b.rect.x > wave_box.rect.x + wave_box.rect.w
                       and wave_box.rect.y - 65 < b.rect.y < wave_box.rect.y + 65
                       and stat_number(b.text) is not None]
            enemies.sort(key=lambda b: b.rect.y)
            if len(enemies) == 2 and enemies[0].rect.y < wave_box.rect.y:
                combat["enemy_damage"] = stat_number(enemies[0].text)
        health = [re.fullmatch(r"([\d.]+[KMBTqQ]?)\s*/\s*([\d.]+[KMBTqQ]?)", b.text)
                  for b in hud if b.rect.x < screen.shape[1] / 2]
        health = [m for m in health if m]
        if len(health) == 1:
            hp, cap = stat_number(health[0][1]), stat_number(health[0][2])
            if hp is not None and cap is not None and 0 <= hp <= cap and cap > 0:
                combat.update(health=hp, max_health=cap)
        cash_boxes = [b for b in boxes if b.rect.y < screen.shape[0] * .2
                      and b.rect.x < screen.shape[1] * .4 and b.text.strip().startswith("$")]
        if len(cash_boxes) == 1:
            cash = price_number(cash_boxes[0].text)
    below = {tiles.normalise(b.text) for b in boxes if b.rect.y > heading_y}
    category_locked = (not rows and f"unlock{category.lower()}upgrades" in below
                       and "intheworkshop" in below)
    return Observation(category, tuple(rows), combat, cash, now, heading_y,
                       paused=paused, category_locked=category_locked, **evidence)


def _reread_values(screen: Image, observation: Observation) -> tuple[ocr.TextBox, ...]:
    """Value boxes the whole-frame read missed, re-read off padded crops.

    A lone digit - Damage "9" on a fresh account - gets no box at all from
    a whole-frame read, the same detection gap `ocr.CROP_PADDING` documents
    for the gems header, and a row without a value is never bought. Only
    priced rows with no value are re-read, so a frame that read cleanly
    costs nothing extra. Boxes come back in frame coordinates, inside the
    band parse_frame takes a value from.
    """
    found: list[ocr.TextBox] = []
    for row in observation.rows:
        entry = upgrades.by_id(row.upgrade_id)
        if row.value is not None or row.price is None or entry is None or entry.unlock:
            continue
        rect = row.rect
        band = config.Rect(rect.x + rect.w // 2 + 1, rect.y, rect.w - rect.w // 2 - 1,
                           int(rect.h * config.TILE_PRICE_TOP_FRACTION))
        boxes = [b for b in ocr.read_region(screen, band) if stat_number(b.text) is not None]
        if len(boxes) == 1:
            box = boxes[0]
            found.append(replace(box, rect=config.Rect(
                band.x + box.rect.x - ocr.CROP_PADDING, band.y + box.rect.y - ocr.CROP_PADDING,
                box.rect.w, box.rect.h)))
    return tuple(found)


def _reread_prices(screen: Image, observation: Observation, *,
                   battle_bands: bool = False) -> tuple[ocr.TextBox, ...]:
    """Price boxes the whole-frame read dropped, re-read off padded crops.

    A whole-frame read can score a plain price just under the confidence
    floor - Workshop Defense Absolute "586" came back at 0.838 on every
    visit while its own crop reads 1.0 - and a row without a price is never
    bought, so one row stalled a whole strategy for hours. Only rows the
    frame named but could not price are re-read (never maxed, locked or
    unavailable ones), so a frame that read cleanly costs nothing extra.
    Boxes come back in frame coordinates, inside the band parse_frame takes
    a price from.

    Battle bands can also lose a small price while the tile name and value
    remain readable. Only re-read that tile's price crop on the shared band
    path; the full-frame reader keeps its original behavior.
    """
    found: list[ocr.TextBox] = []
    if observation.context == "battle" and not battle_bands:
        return ()
    for row in observation.rows:
        if row.status != "unreadable" or row.price is not None or upgrades.by_id(row.upgrade_id) is None:
            continue
        rect = row.rect
        top = rect.y + int(rect.h * config.TILE_PRICE_TOP_FRACTION) + 1
        band = config.Rect(rect.x, top, rect.w, rect.y + rect.h - top)
        boxes = [b for b in ocr.read_region(screen, band) if price_number(b.text) is not None]
        if observation.context == "battle" and not any(b.confidence >= .9 for b in boxes):
            # Enlarging small cash digits can lower recognition confidence.
            # Retry their actual pixels before leaving the model uncalibrated.
            boxes = [b for b in ocr.read_region(screen, band, upscale=False)
                     if price_number(b.text) is not None]
        if len(boxes) == 1:
            box = boxes[0]
            found.append(replace(box, rect=config.Rect(
                band.x + box.rect.x - ocr.CROP_PADDING, band.y + box.rect.y - ocr.CROP_PADDING,
                box.rect.w, box.rect.h)))
    return tuple(found)


def _shared_boxes(reads: ocr.FrameReads, context: str) -> tuple[ocr.TextBox, ...]:
    """The scan's shared read, with ocr.read()'s empty-on-error rule.

    A battle frame is read from its two bands (spec P2); every other
    context gets the whole frame.
    """
    try:
        return reads.battle() if context == "battle" else reads.full()
    except Exception:  # noqa: BLE001 - a failed read degrades, never stops the scan
        return ()


def observe_frame(screen: Image, context: str, *, locale: str = 'en',
                  reads: ocr.FrameReads | None = None) -> Observation:
    """`reads`, when it holds THIS screen, supplies the scan's shared OCR and
    digest; None (tests, shopping) reads the frame here, as before."""
    if reads is not None and reads.screen is not screen:
        reads = None
    digest = reads.digest if reads is not None else None
    boxes = ocr.read(screen) if reads is None else _shared_boxes(reads, context)
    tab_colour = battle_tab.classify_frame(screen) if context == "battle" else None
    discovery = screen_discovery.discover(screen, boxes, context, locale=locale)
    # The heading colour stands in for a heading OCR missed or doubled
    # (spec P2), and for no other reason discover() refuses a frame. An empty
    # read (or a failed one) is never rescued: discover() calls it an
    # unreadable heading too, but nothing was read to price or tap.
    colour_only = (bool(boxes) and tab_colour is not None
                   and discovery.reason == "ambiguous_or_unreadable_heading")
    # Empty OCR preserves frame evidence while preventing unsupported frames
    # from promoting account facts or exposing price/tap targets.
    if not discovery.readable and not colour_only:
        return parse_frame(screen, (), context, digest=digest)
    observation = parse_frame(screen, boxes, context, digest=digest, tab_colour=tab_colour)
    if reads is not None and reads.battle_targeted:
        return observation
    # Prices first: a value is only re-read for a priced row.
    recovered_prices = _reread_prices(screen, observation, battle_bands=reads is not None)
    if recovered_prices:
        boxes += recovered_prices
        observation = parse_frame(screen, boxes, context, digest=digest, tab_colour=tab_colour)
    recovered_values = _reread_values(screen, observation)
    if recovered_values:
        boxes += recovered_values
        observation = parse_frame(screen, boxes, context, digest=digest, tab_colour=tab_colour)
    return observation


def read_cash(
    screen: Image,
    anchor: tuple[int, int],
    region: config.Region | None = None,
) -> int | None:
    """OCR the anchored wallet with margin so adjacent digits stay one word.

    `region` defaults to WALLET_REGION, which is measured from the IN_RUN
    panel anchor. Callers holding the cash counter's own match pass
    WALLET_FROM_CASH instead, so the read does not depend on the distance
    between the top and bottom of the screen.
    """
    region = config.WALLET_REGION if region is None else region
    x, y = anchor[0] + region.dx, anchor[1] + region.dy
    h, w = screen.shape[:2]
    if x < 0 or y < 0 or x + region.w > w or y + region.h > h:
        return None
    crop = screen[y:y + region.h, x:x + region.w]
    padded = cv2.copyMakeBorder(crop, 20, 20, 20, 20, cv2.BORDER_CONSTANT)
    boxes = ocr.read(padded)
    if len(boxes) != 1 or boxes[0].confidence < .9:
        return None
    return price_number(boxes[0].text)


class WorkshopReader:
    """Read the current target and heading between periodic full reconciliations.

    Catalog evidence chooses what to inspect; it never supplies a missing OCR
    price, semantic value, row identity, or cash authorization.
    """
    def __init__(self, reconcile_every: int = 8) -> None:
        self.reconcile_every = max(1, reconcile_every)
        self.counters: Counter[str] = Counter()
        self._last: Observation | None = None
        self._scope: object = None
        self._layout: tuple[config.Rect, ...] = ()
        self._reads = 0
        self._row_digest: str | None = None

    def invalidate(self, reason: str = 'manual') -> None:
        self._last = None
        self.counters[f'invalidate:{reason}'] += 1

    def read(self, screen: Image, *, target: str | None, quote: object,
             scope: object) -> Observation:
        self._reads += 1
        layout = tiles.find_tiles(screen)
        valid_quote = (quote is not None and getattr(quote, 'for_execution', lambda **_: None)(
            context='workshop', currency='coins') is not None)
        reason = None
        if not valid_quote:
            reason = 'quote_untrusted'
        elif self._last is None:
            reason = 'initial'
        elif scope != self._scope:
            reason = 'scope_changed'
        elif layout != self._layout or (screen.shape[1],screen.shape[0]) != (
                self._last.frame_width,self._last.frame_height):
            reason = 'layout_changed'
        elif (self._reads - 1) % self.reconcile_every == 0:
            reason = 'periodic'
        row = next((r for r in self._last.rows if r.upgrade_id == target), None) if self._last else None
        if reason is None and (row is None or self._last.heading_y is None):
            reason = 'target_missing'
        if reason is None:
            heading_y = self._last.heading_y
            heading = config.Rect(0, max(0,heading_y-30),screen.shape[1],90)
            boxes: list[ocr.TextBox] = []
            for region, label in ((heading,'heading'),(row.rect,'target')):
                self.counters[f'roi:{label}'] += 1
                boxes.extend(replace(b,rect=config.Rect(
                    b.rect.x+region.x-ocr.CROP_PADDING,b.rect.y+region.y-ocr.CROP_PADDING,
                    b.rect.w,b.rect.h)) for b in ocr.read_region(screen,region))
            digest = hashlib.sha256(screen[row.rect.y:row.rect.y+row.rect.h,
                row.rect.x:row.rect.x+row.rect.w].tobytes()).hexdigest()
            self.counters['dirty:target' if digest != self._row_digest else 'clean:target'] += 1
            self._row_digest = digest
            observation = parse_frame(screen,tuple(boxes),'workshop')
            current = next((r for r in observation.rows if r.upgrade_id == target),None)
            if (observation.category == self._last.category and current is not None
                    and current.status == 'available' and current.confidence >= .9
                    and current.price == quote.price and current.rect == row.rect
                    and (current.value is not None or upgrades.by_id(current.upgrade_id).unlock)):
                self._last = observation
                return observation
            reason = 'target_mismatch'
            self.counters['invalidate:derived_price'] += 1
        self.counters[f'full:{reason}'] += 1
        observation = observe_frame(screen,'workshop')
        self._last, self._scope, self._layout = observation, scope, layout
        return observation
