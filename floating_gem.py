"""Spot the free gem that orbits the tower during a battle.

Colour, not a template. Every other detector in this codebase matches a
template against a fixed spot, and neither half of that works here: the
sprite MOVES along the ring, and it rotates and pulses as it goes, which is
exactly the case `cv2.matchTemplate` handles worst. What does not change is
its colour - hue 151, measured off the HUD gem counter, which is the same
artwork at a smaller size.

That leaves one number doing all the discriminating, so it is worth saying
what it is separated FROM. The red enemy diamonds are the same shape, the
same size and nearly the same brightness; they sit at hue 177. The two
other things on screen wearing hue 151 are the HUD counter and the ad-gem
button, and both are excluded geometrically - see FLOATING_GEM_SEARCH.

Pure: a frame and an anchor in, a sighting or None out. No device, no bus,
no state. What to do about a sighting belongs to the caller.
"""

from __future__ import annotations

import logging
from typing import NamedTuple

import cv2
import numpy as np

import config
import digits
from device import Image

logger = logging.getLogger("tower_bot.floating_gem")


class Sighting(NamedTuple):
    """Where the gem is, in absolute frame coordinates.

    Absolute, not relative to the search window: `point` is handed straight
    to a tap and `box` straight to the frame overlay, and neither caller
    knows the crop happened.
    """

    point: tuple[int, int]
    box: tuple[int, int, int, int]
    area: int
    # It has the gem's outline, not only its colour. False is a guess.
    clear: bool = False


def _has_outline(blob: np.ndarray) -> bool:
    """Is this blob a hollow, roughly square frame of the gem's size?"""
    height, width = blob.shape
    low, high = config.FLOATING_GEM_SIDE
    if not (low <= min(width, height) and max(width, height) <= high
            and max(width, height) <= min(width, height) * config.FLOATING_GEM_MAX_ASPECT):
        return False
    hull = cv2.contourArea(cv2.convexHull(cv2.findNonZero(blob.astype(np.uint8))))
    middle = blob[height // 2 - 6:height // 2 + 7, width // 2 - 6:width // 2 + 7]
    return (hull >= config.FLOATING_GEM_MIN_HULL * width * height
            and float(middle.mean()) <= config.FLOATING_GEM_MAX_CENTRE)


def find(screen: Image, anchor: tuple[int, int]) -> Sighting | None:
    """The floating gem in this frame, or nothing.

    `anchor` is the cash counter's top-left - the same anchor the wallet
    read uses, already computed once per scan by the loop.
    """
    window = digits.crop(screen, config.FLOATING_GEM_SEARCH, anchor)
    if window is None:
        return None

    hsv = cv2.cvtColor(window, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(
        hsv,
        np.array(config.FLOATING_GEM_HSV_LOW, dtype=np.uint8),
        np.array(config.FLOATING_GEM_HSV_HIGH, dtype=np.uint8),
    )
    count, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, 8)

    # The largest blob that is big enough to be the sprite rather than one
    # of the particles it trails, and dim enough not to be a boss, which
    # shares the hue but outshines the gem - see FLOATING_GEM_MAX_VALUE.
    # Largest rather than first: label order is raster order, so "first"
    # would prefer whichever particle happens to sit highest on the screen.
    #
    # A blob with the gem's outline beats any larger blob without it: battle
    # effects share the hue and grow far larger than the gem.
    best = -1
    best_area = 0
    best_clear = False
    for index in range(1, count):
        area = int(stats[index, cv2.CC_STAT_AREA])
        if area < config.FLOATING_GEM_MIN_AREA or (best_clear and area <= best_area):
            continue
        if np.median(hsv[..., 2][labels == index]) > config.FLOATING_GEM_MAX_VALUE:
            continue
        left, top, width, height = (int(v) for v in stats[index, :4])
        clear = _has_outline(labels[top:top + height, left:left + width] == index)
        if (clear, area) > (best_clear, best_area):
            best, best_area, best_clear = index, area, clear
    if best < 0:
        return None

    origin_x = anchor[0] + config.FLOATING_GEM_SEARCH.dx
    origin_y = anchor[1] + config.FLOATING_GEM_SEARCH.dy
    centre_x, centre_y = centroids[best]
    box = (
        origin_x + int(stats[best, cv2.CC_STAT_LEFT]),
        origin_y + int(stats[best, cv2.CC_STAT_TOP]),
        int(stats[best, cv2.CC_STAT_WIDTH]),
        int(stats[best, cv2.CC_STAT_HEIGHT]),
    )
    sighting = Sighting(
        point=(origin_x + int(round(centre_x)), origin_y + int(round(centre_y))),
        box=box,
        area=best_area,
        clear=best_clear,
    )
    logger.debug("floating gem at %s, area %d", sighting.point, sighting.area)
    return sighting
