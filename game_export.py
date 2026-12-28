"""Normalize official game exports for reporting only.

No value from this module authorizes a game action. Indexed names come from a
pinned community mapping; unknown indexes and empty positions stay intact.
Chronology, account authority and freshness are enforced by the reporting store.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
import math
from pathlib import Path
from typing import Any


MAPPING_PATH = Path(__file__).resolve().parent / "catalog/game-export-mappings.v1.json"
_MAPPINGS = json.loads(MAPPING_PATH.read_text())
_LABS = {row["index"]: row for row in _MAPPINGS["labs"]}
_CARDS = {row["index"]: row for row in _MAPPINGS["cards"]}
_PERKS = {row["index"]: row for row in _MAPPINGS["perks"]}
_ULTIMATE_WEAPONS = {row["index"]: row for row in _MAPPINGS["ultimate_weapons"]}
_WORKSHOP = {category: {row["index"]: row for row in rows}
             for category, rows in _MAPPINGS["workshop"].items()}


def _validate_json(value: Any) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if isinstance(value, list):
        for item in value:
            _validate_json(item)
        return
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        for item in value.values():
            _validate_json(item)
        return
    raise ValueError("export must contain only finite JSON values")


def _timestamp(value: Any) -> float | None:
    """An absent/minimum game date is unknown; timezone-free dates are invalid."""
    if value is None or value == "" or (isinstance(value, str) and value.startswith("0001-01-01T")):
        return None
    if type(value) in (int, float):
        try:
            if math.isfinite(value) and value > 0:
                return float(value)
        except OverflowError as exc:
            raise ValueError("invalid game timestamp") from exc
        raise ValueError("invalid game timestamp")
    if not isinstance(value, str):
        raise ValueError("expected a timezone-aware timestamp")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("timestamp requires a timezone")
        result = stamp.timestamp()
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError("invalid game timestamp") from exc
    if not math.isfinite(result) or result <= 0:
        raise ValueError("invalid game timestamp")
    return result


class _Reader:
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.warnings: list[str] = []

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    def array(self, field: str) -> list[Any]:
        value = self.data.get(field)
        if value is None:
            return []
        if not isinstance(value, list):
            self.warn(f"{field}: expected an array; observations unavailable")
            return []
        return value

    def number(self, value: Any, field: str) -> int | float | None:
        if value is None:
            return None
        if type(value) in (int, float):
            return value
        self.warn(f"{field}: expected a number; observation unavailable")
        return None

    def flag(self, value: Any, field: str) -> bool | None:
        if value is None or type(value) is bool:
            return value
        self.warn(f"{field}: expected a boolean; observation unavailable")
        return None

    def date(self, value: Any, field: str) -> float | None:
        try:
            return _timestamp(value)
        except ValueError:
            self.warn(f"{field}: invalid timestamp; observation unavailable")
            return None

    def identity(self, index: Any, mapping: dict[int, dict], field: str) -> dict:
        row = mapping.get(index) if type(index) is int and index >= 0 else None
        if row is None:
            self.warn(f"{field}: unknown index {index!r}; identity unavailable")
        return {"index": index, "id": row["id"] if row else None,
                "name": row["name"] if row else None}


def _at(rows: list[Any], index: int) -> Any:
    return rows[index] if index < len(rows) else None


def _mapping_verified(reader: _Reader) -> bool:
    return all(type(reader.data.get(field)) is int
               and reader.data[field] in _MAPPINGS["verified_versions"][name]
               for name, field in (("export", "ExportVersion"), ("game", "VersionNumber"),
                                   ("data", "DataVersion")))


def _nonnegative_integer(reader: _Reader, value: Any, field: str) -> int | None:
    if value is None:
        return None
    if type(value) is int and value >= 0:
        return value
    reader.warn(f"{field}: expected a nonnegative integer; observation unavailable")
    return None


def _ultimate_weapons(reader: _Reader) -> dict:
    verified = _mapping_verified(reader)
    fields = {key: reader.array(key) for key in ("UltimateWeaponUnlocked", "UltimateWeaponOn",
        "UltimateWeaponPlusUnlocked", "UltimateWeaponPlusOn", "UltimateWeaponPlusLevel")}
    levels = reader.array("UltimateWeaponLevel")
    if "UltimateWeaponLevel" in reader.data and len(levels) != 27:
        reader.warn("UltimateWeaponLevel: expected 27 positional stat levels; levels unavailable")
    for key, values in fields.items():
        if key in reader.data and len(values) != 9:
            reader.warn(f"{key}: expected 9 positional weapon slots; ownership may be incomplete")
    items = []
    for index in range(max(9, *(len(value) for value in fields.values()))):
        mapping = _ULTIMATE_WEAPONS.get(index) if verified else None
        if index >= 9:
            reader.warn(f"UltimateWeaponUnlocked: unknown index {index}; identity unavailable")
        stats = []
        for ordinal in range(3):
            native = index * 3 + ordinal
            level = _nonnegative_integer(reader, _at(levels, native), f"UltimateWeaponLevel[{native}]") if len(levels) == 27 else None
            stat = mapping["stats"][ordinal] if mapping else None
            base = next((row["value"] for row in stat["levels"] if row["level"] == level), None) if stat else None
            if level is not None and stat and base is None:
                reader.warn(f"UltimateWeaponLevel[{native}]: unknown level {level}; base value unavailable")
            stats.append({"index": native, "name": stat["name"] if stat else None,
                          "level": level, "base_value": base})
        items.append({"index": index, "id": mapping["id"] if mapping else None,
            "name": mapping["name"] if mapping else None,
            "owned": reader.flag(_at(fields["UltimateWeaponUnlocked"], index), f"UltimateWeaponUnlocked[{index}]"),
            "enabled": reader.flag(_at(fields["UltimateWeaponOn"], index), f"UltimateWeaponOn[{index}]"),
            "stats": stats, "plus": {
                "name": mapping["plus_name"] if mapping else None,
                "unlocked": reader.flag(_at(fields["UltimateWeaponPlusUnlocked"], index), f"UltimateWeaponPlusUnlocked[{index}]"),
                "enabled": reader.flag(_at(fields["UltimateWeaponPlusOn"], index), f"UltimateWeaponPlusOn[{index}]"),
                "level": _nonnegative_integer(reader, _at(fields["UltimateWeaponPlusLevel"], index), f"UltimateWeaponPlusLevel[{index}]")}})
    ownership_complete = len(fields["UltimateWeaponUnlocked"]) == 9 and all(item["owned"] is not None for item in items)
    return {"system_unlocked": reader.flag(reader.data.get("UltimateWeaponsSystemUnlocked"), "UltimateWeaponsSystemUnlocked"),
        "mapping_verified": verified, "owned_count": sum(item["owned"] is True for item in items) if ownership_complete else None,
        "items": items, "unlocked_index_raw": reader.data.get("UltimateWeaponUnlockedIndex"),
        "selected_levels_raw": reader.data.get("UltimateWeaponSelectedLevel")}


def _perk_preferences(reader: _Reader) -> dict:
    def perk_id(value: Any, field: str) -> int | None:
        if value == -1 and type(value) is int:
            return None
        result = _nonnegative_integer(reader, value, field)
        if result is not None and result not in _PERKS:
            reader.warn(f"{field}: unknown perk index {result}; identity unavailable")
        return result

    def indexes(field: str, empty_slots: bool = False) -> list[int] | None:
        raw = reader.data.get(field)
        if raw is None:
            return None
        if not isinstance(raw, list) or any(type(value) is not int or value < (-1 if empty_slots else 0) for value in raw):
            reader.warn(f"{field}: expected positional integer indexes; preferences unavailable")
            return None
        values = [value for value in raw if value >= 0]
        if len(values) != len(set(values)):
            reader.warn(f"{field}: duplicate indexes; preferences unavailable")
            return None
        for value in values:
            perk_id(value, field)
        return values

    research = reader.array("ResearchLevel")

    def research_level(index: int) -> int | None:
        return _nonnegative_integer(reader, _at(research, index), f"ResearchLevel[{index}]") if _mapping_verified(reader) else None

    bans, first, auto = research_level(87), research_level(85), research_level(82)
    return {"order": indexes("AutoPickOrder"), "bans": indexes("BannedPerksIndex", True),
        "first_perk": perk_id(reader.data.get("FirstPerkIndex"), "FirstPerkIndex"),
        "first_tradeoff_perk": perk_id(reader.data.get("FirstTradeOffPerkIndex"), "FirstTradeOffPerkIndex"),
        "auto_pick": reader.flag(reader.data.get("AutoPickPerk"), "AutoPickPerk"),
        "ban_slots": bans, "first_choice_unlocked": first > 0 if first is not None else None,
        "auto_pick_unlocked": auto > 0 if auto is not None else None}


def _observed_number_array(reader: _Reader, field: str, *, integer: bool = False) -> list | None:
    if field not in reader.data:
        return None
    raw = reader.data[field]
    if not isinstance(raw, list):
        reader.warn(f"{field}: expected an array; observations unavailable")
        return None
    return [(_nonnegative_integer(reader, value, f"{field}[{index}]") if integer
             else reader.number(value, f"{field}[{index}]")) for index, value in enumerate(raw)]


def _dissonance(reader: _Reader) -> dict:
    return {"preset": _nonnegative_integer(reader, reader.data.get("DissonantPreset"), "DissonantPreset"),
        "active": reader.flag(reader.data.get("DissonanceActive"), "DissonanceActive"),
        "selected": _nonnegative_integer(reader, reader.data.get("DissonanceSelected"), "DissonanceSelected"),
        "boosts": {name: _observed_number_array(reader, field) for name, field in (
            ("damage", "DissonanceDamageBoost"), ("health", "DissonanceHealthBoost"),
            ("coin", "DissonanceCoinBoost"), ("ultimate_damage", "DissonanceUltDamageBoost"))}}


def _tier_records(reader: _Reader) -> dict:
    # Official export 1/game 1253/data 31 inserts tier zero. Independently
    # cross-checked against ten recorded non-tournament tiers: eight exact
    # maxima and all ten <= this field at the reported tier index. The SDK
    # private-save reader's zero-based convention does not apply here.
    waves = _observed_number_array(reader, "HighestWaveThisTier", integer=True)
    verified = bool(_mapping_verified(reader) and waves and len(waves) > 1
                    and waves[0] == 0 and all(value is not None for value in waves))
    if waves is not None and not verified:
        reader.warn("HighestWaveThisTier: unverified exporter tier layout; named tier records unavailable")
    return {"mapping_verified": verified, "source": "HighestWaveThisTier",
        "items": [{"tier": tier, "best_wave": wave} for tier, wave in enumerate(waves or []) if tier > 0] if verified else [],
        "highest_wave_raw": waves,
        "cycle_highest_wave_raw": _observed_number_array(reader, "HighestWavePerTierThisCycle", integer=True)}


def _labs(reader: _Reader) -> dict:
    queue = {name: reader.array(name) for name in
             ("LabResearchInt", "LabActiveBool", "LabLevel", "LabSpeedUpSpeed", "LabSpeedUpRemainingSeconds")}
    active_indexes = {native_index for slot, native_index in enumerate(queue["LabResearchInt"])
                      if type(native_index) is int and native_index >= 0
                      and _at(queue["LabActiveBool"], slot) is True}
    fields = {name: reader.array(name) for name in
              ("ResearchLevel", "ResearchPercentComplete", "ResearchCompleteDate")}
    research = []
    for index in range(max(map(len, fields.values()))):
        item = reader.identity(index, _LABS, "ResearchLevel")
        item.update(level=reader.number(_at(fields["ResearchLevel"], index), "ResearchLevel"),
                    percent_complete=reader.number(_at(fields["ResearchPercentComplete"], index), "ResearchPercentComplete"),
                    # Inactive research retains old game timestamps. Only the
                    # active queue establishes that this date projects a finish.
                    completes_at=reader.date(_at(fields["ResearchCompleteDate"], index), "ResearchCompleteDate")
                    if index in active_indexes else None)
        research.append(item)
    slots = []
    for index in range(max(map(len, queue.values()))):
        native_index = _at(queue["LabResearchInt"], index)
        item = reader.identity(native_index, _LABS, "LabResearchInt")
        completion = research[native_index]["completes_at"] if (
            _at(queue["LabActiveBool"], index) is True and type(native_index) is int
            and 0 <= native_index < len(research)) else None
        item.update(slot=index + 1,
                    active=reader.flag(_at(queue["LabActiveBool"], index), "LabActiveBool"),
                    level=reader.number(_at(queue["LabLevel"], index), "LabLevel"),
                    speed_up=reader.number(_at(queue["LabSpeedUpSpeed"], index), "LabSpeedUpSpeed"),
                    speed_up_remaining_seconds=reader.number(_at(queue["LabSpeedUpRemainingSeconds"], index), "LabSpeedUpRemainingSeconds"),
                    completes_at=completion)
        slots.append(item)
    return {"research": research, "slots": slots, "unlocked_raw": reader.data.get("LabsUnlocked")}


def _cards(reader: _Reader) -> dict:
    fields = {name: reader.array(name) for name in
              ("CardLevel", "CardCount", "CardUnlocked", "CardActive", "CardMasteryUnlocked")}
    items = []
    for index in range(max(map(len, fields.values()))):
        item = reader.identity(index, _CARDS, "CardLevel")
        for field, name in (("CardLevel", "level"), ("CardCount", "count")):
            item[name] = reader.number(_at(fields[field], index), field)
        for field, name in (("CardUnlocked", "unlocked"), ("CardActive", "active"), ("CardMasteryUnlocked", "mastery_unlocked")):
            item[name] = reader.flag(_at(fields[field], index), field)
        items.append(item)
    return {"items": items, "slots": reader.number(reader.data.get("SlotsUnlocked"), "SlotsUnlocked")}


def _workshop(reader: _Reader) -> dict:
    upgrades = []
    for category, field in (("attack", "UpgradeWorkshopLevel"),
                            ("defense", "UpgradeWorkshopDefenseLevel"),
                            ("utility", "UpgradeWorkshopUtilityLevel")):
        for index, value in enumerate(reader.array(field)):
            item = reader.identity(index, _WORKSHOP[category], field)
            item.update(category=category, level=reader.number(value, field))
            upgrades.append(item)
    return {"upgrades": upgrades}


def _perks(reader: _Reader) -> dict | None:
    if "PerksPicked" not in reader.data:
        return None
    raw_picks = reader.data["PerksPicked"]
    if not isinstance(raw_picks, list):
        reader.warn("PerksPicked: expected an array; observations unavailable")
        return None
    picks = []
    mapped_version = all(type(reader.data.get(field)) is int
                         and reader.data[field] in _MAPPINGS["verified_versions"][name]
                         for name, field in (("export", "ExportVersion"),
                                             ("game", "VersionNumber"), ("data", "DataVersion")))
    for index, row in enumerate(raw_picks):
        if (not isinstance(row, dict)
                or any(type(row.get(field)) is not int or row[field] < 0
                       for field in ("Wave", "Perk"))):
            reader.warn(f"PerksPicked[{index}]: expected nonnegative integer Wave and Perk; row omitted")
            continue
        label = _PERKS.get(row["Perk"]) if mapped_version else None
        picks.append({"wave": row["Wave"], "perk_id": row["Perk"],
                      "name": label["name"] if label else None,
                      "pool": label["pool"] if label else None})
    count = reader.data.get("PerksPickedCount")
    if count is not None and (type(count) is not int or count < 0):
        reader.warn("PerksPickedCount: expected a nonnegative integer; observation unavailable")
        count = None
    if count is not None and count != len(picks):
        reader.warn("PerksPickedCount: mismatch with validated PerksPicked count; picks may be incomplete")
    raw_levels = reader.data.get("PerkLevel")
    levels = None
    if isinstance(raw_levels, list):
        levels = []
        for index, value in enumerate(raw_levels):
            if value is not None and (type(value) is not int or value < 0):
                reader.warn(f"PerkLevel[{index}]: expected a nonnegative integer; observation unavailable")
                value = None
            levels.append(value)
    elif raw_levels is not None:
        reader.warn("PerkLevel: expected an array; observations unavailable")
    return {"picks": picks, "reported_count": count, "levels": levels,
            "complete": count is not None and count == len(picks) == len(raw_picks)}


def _current_run(reader: _Reader) -> dict:
    fields = {"tier": "CurrentTier", "wave": "CurrentWave", "elapsed_seconds": "RealTimeThisRound",
              "game_elapsed_seconds": "GameplayTimeThisRound", "coins": "CoinsEarnedThisRound",
              "cells": "CellsEarnedThisRound"}
    run = {name: reader.number(reader.data.get(field), field) for name, field in fields.items()}
    run["active"] = reader.flag(reader.data.get("RoundActiveBool"), "RoundActiveBool")
    real, game = run["elapsed_seconds"], run["game_elapsed_seconds"]
    average = None
    if real is not None and real > 0 and game is not None and game >= 0:
        try:
            rate = game / real
            if math.isfinite(rate):
                average = rate
            else:
                reader.warn("Current run effective rate is outside the supported numeric range")
        except OverflowError:
            reader.warn("Current run effective rate is outside the supported numeric range")
    run["effective_rate_average"] = average
    run["perks"] = _perks(reader)
    return run


def _reports(reader: _Reader) -> list[dict]:
    reports = []
    for raw in reader.array("BattleHistory"):
        if not isinstance(raw, dict):
            reader.warn("BattleHistory: expected report objects; malformed row omitted")
            continue
        fields = {"tier": "Tier", "wave": "Wave", "elapsed_seconds": "RealTime",
                  "game_elapsed_seconds": "GameTime", "coins": "CoinsEarned",
                  "cells": "CellsEarned", "killed_by": "KilledBy"}
        item = {name: reader.number(raw.get(field), f"BattleHistory.{field}") for name, field in fields.items()}
        item.update(battle_at=reader.date(raw.get("BattleDate"), "BattleHistory.BattleDate"),
                    is_tournament=reader.flag(raw.get("IsTournament"), "BattleHistory.IsTournament"), raw=raw)
        reports.append(item)
    return reports


def _completed_labs(reader: _Reader) -> list[dict]:
    completed = []
    for raw in reader.array("CompletedLabs"):
        if not isinstance(raw, dict):
            reader.warn("CompletedLabs: expected completion objects; malformed row omitted")
            continue
        item = reader.identity(raw.get("labNumber"), _LABS, "CompletedLabs.labNumber")
        item.update(level=reader.number(raw.get("level"), "CompletedLabs.level"),
                    completed_at=reader.date(raw.get("dateCompleted"), "CompletedLabs.dateCompleted"), raw=raw)
        completed.append(item)
    return completed


def parse_export(raw: bytes | str | dict) -> dict:
    """Return independent JSON-compatible reporting data, retaining raw reports.

    A usable exporter timestamp is mandatory. Invalid optional shapes warn and
    remain unknown; missing observations are never replaced by zeros or OCR.
    """
    try:
        data = json.loads(raw) if isinstance(raw, (str, bytes)) else deepcopy(raw)
        if not isinstance(data, dict):
            raise ValueError("export root must be an object")
        _validate_json(data)
        exported_at = _timestamp(data.get("ExportedAt"))
        if exported_at is None:
            raise ValueError("ExportedAt is required")
    except (TypeError, UnicodeError, RecursionError) as exc:
        raise ValueError("invalid game export JSON") from exc
    reader = _Reader(data)
    versions = {name: data.get(field) for name, field in
                (("export", "ExportVersion"), ("game", "VersionNumber"), ("data", "DataVersion"))}
    for name, value in versions.items():
        if value not in _MAPPINGS["verified_versions"][name]:
            reader.warn(f"Unverified {name} version {value!r}; indexed mappings may differ")
    result = {"versions": versions, "exported_at": exported_at,
              "wallet": {name: reader.number(data.get(name.title()), name.title())
                         for name in ("coins", "gems", "stones", "medals", "cells", "keys", "tokens", "bits")},
              "labs": _labs(reader), "workshop": _workshop(reader), "cards": _cards(reader),
              "ultimate_weapons": _ultimate_weapons(reader), "perk_preferences": _perk_preferences(reader),
              "dissonance": _dissonance(reader), "tier_records": _tier_records(reader),
              "current_run": _current_run(reader), "battle_history": _reports(reader),
              "completed_labs": _completed_labs(reader), "warnings": reader.warnings}
    return result
