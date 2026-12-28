"""Synthetic exports exercise observed fields without private account data."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from game_export import parse_export


def sample(**changes: object) -> dict:
    return {"ExportVersion": 1, "VersionNumber": 1253, "DataVersion": 31,
            "ExportedAt": "2026-10-30T09:00:00.000Z", **changes}


def test_ultimate_weapons_use_ownership_and_zero_level_base_stats() -> None:
    result = parse_export(sample(UltimateWeaponsSystemUnlocked=True,
        UltimateWeaponUnlocked=[False] * 5 + [True, False, True, False],
        UltimateWeaponOn=[True] * 9, UltimateWeaponLevel=[0] * 27,
        UltimateWeaponPlusUnlocked=[False] * 9, UltimateWeaponPlusOn=[True] * 9,
        UltimateWeaponPlusLevel=[0] * 9))["ultimate_weapons"]
    assert result["owned_count"] == 2
    assert len(result["items"]) == 9
    assert result["items"][0]["owned"] is False
    assert result["items"][0]["enabled"] is True
    gt = result["items"][5]
    assert gt["name"] == "Golden Tower" and gt["owned"] is True
    assert [(s["index"], s["name"], s["level"], s["base_value"]) for s in gt["stats"]] == [
        (15, "Multiplier", 0, "x5.0"), (16, "Duration", 0, "15s"), (17, "Cooldown", 0, "300s")]
    assert gt["plus"]["unlocked"] is False and gt["plus"]["enabled"] is True
    assert [s["base_value"] for s in result["items"][7]["stats"]] == ["30m", "15s", "200s"]


def test_ultimate_weapon_partial_and_unsupported_observations_stay_unknown() -> None:
    result = parse_export(sample(UltimateWeaponUnlocked=[True, 1], UltimateWeaponLevel=[0] * 15 + [2, True, -1]))
    uw = result["ultimate_weapons"]
    assert uw["owned_count"] is None and uw["items"][1]["owned"] is None
    assert uw["items"][5]["stats"][0]["level"] is None  # malformed stride cannot be trusted
    assert uw["items"][8]["owned"] is None and result["warnings"]
    future = parse_export(sample(DataVersion=999, UltimateWeaponUnlocked=[True] * 9,
                                UltimateWeaponLevel=[0] * 27))["ultimate_weapons"]
    assert future["mapping_verified"] is False
    assert future["items"][0]["name"] is None
    assert future["items"][0]["stats"][0]["base_value"] is None
    assert parse_export(sample())["ultimate_weapons"]["owned_count"] is None


def test_ultimate_weapon_levels_validate_each_position_without_coercion() -> None:
    levels = [0] * 27
    levels[15:18] = [2, True, -1]
    levels[21] = 1.5
    uw = parse_export(sample(UltimateWeaponLevel=levels))["ultimate_weapons"]
    assert [s["level"] for s in uw["items"][5]["stats"]] == [2, None, None]
    assert uw["items"][7]["stats"][0]["level"] is None


def test_perk_preferences_use_research_authority_and_preserve_unknown_ids() -> None:
    research = [0] * 88
    research[82], research[85], research[87] = 0, 1, 1
    result = parse_export(sample(ResearchLevel=research, AutoPickOrder=[3, 0, 999],
        BannedPerksIndex=[5, -1, -1, -1, -1, -1, -1, -1],
        FirstPerkIndex=-1, FirstTradeOffPerkIndex=40, AutoPickPerk=False))
    assert result["perk_preferences"] == {"order": [3, 0, 999], "bans": [5],
        "first_perk": None, "first_tradeoff_perk": 40, "auto_pick": False,
        "ban_slots": 1, "first_choice_unlocked": True, "auto_pick_unlocked": False}
    assert any("999" in warning for warning in result["warnings"])
    assert parse_export(sample())["perk_preferences"]["ban_slots"] is None
    invalid = parse_export(sample(AutoPickOrder=[0, 0], BannedPerksIndex=[5, True]))
    assert invalid["perk_preferences"]["order"] is None
    assert invalid["perk_preferences"]["bans"] is None


def test_dissonance_and_tier_records_preserve_observations_without_mode_guesses() -> None:
    result = parse_export(sample(DissonantPreset=5, DissonanceActive=False, DissonanceSelected=3,
        DissonanceDamageBoost=[0, 1074] + [0] * 23, HighestWaveThisTier=[0, 3365, 1207],
        HighestWavePerTierThisCycle=[0, 900, 20]))
    assert result["dissonance"]["preset"] == 5
    assert result["dissonance"]["active"] is False
    assert result["dissonance"]["selected"] == 3
    assert result["dissonance"]["boosts"]["damage"][1] == 1074
    assert result["dissonance"]["boosts"]["health"] is None
    assert result["tier_records"] == {"mapping_verified": True,
        "source": "HighestWaveThisTier", "items": [{"tier": 1, "best_wave": 3365}, {"tier": 2, "best_wave": 1207}],
        "highest_wave_raw": [0, 3365, 1207], "cycle_highest_wave_raw": [0, 900, 20]}
    for changes in ({"DataVersion": 999}, {"HighestWaveThisTier": [100, 500]},
                    {"HighestWaveThisTier": [0, True]}):
        tiers = parse_export(sample(**{"HighestWaveThisTier": [0, 3365], **changes}))
        assert tiers["tier_records"]["mapping_verified"] is False
        assert tiers["tier_records"]["items"] == []


def test_accepts_text_bytes_and_dict_without_mutating_source() -> None:
    raw = sample(Coins=12.75, Gems=0)
    expected = parse_export(raw)
    assert parse_export(json.dumps(raw)) == expected
    assert parse_export(json.dumps(raw).encode()) == expected
    assert expected["wallet"]["coins"] == 12.75
    assert expected["wallet"]["gems"] == 0
    assert expected["wallet"]["cells"] is None
    assert expected["exported_at"] == datetime(2026, 10, 30, 9, tzinfo=timezone.utc).timestamp()
    assert expected["versions"] == {"export": 1, "game": 1253, "data": 31}
    assert "wallet" not in raw


def test_research_uses_native_indexes_and_explicit_registry_ids() -> None:
    raw = sample(ResearchLevel=[3] + [0] * 29 + [4],
                 ResearchPercentComplete=[0.5],
                 ResearchCompleteDate=["2026-10-30T10:00:00Z"],
                 LabsUnlocked=4, LabResearchInt=[30, 0], LabActiveBool=[True, False],
                 LabLevel=[0, 0], LabSpeedUpSpeed=[2], LabSpeedUpRemainingSeconds=[60])
    labs = parse_export(raw)["labs"]
    assert labs["unlocked_raw"] == 4
    assert labs["research"][0] == {"index": 0, "id": "labs.damage", "name": "Damage",
                                    "level": 3, "percent_complete": 0.5,
                                    "completes_at": None}
    assert labs["research"][30]["id"] == "labs.game-speed"
    assert labs["slots"][0]["id"] == "labs.game-speed"
    assert labs["slots"][0]["slot"] == 1
    assert labs["slots"][0]["speed_up"] == 2
    assert labs["slots"][1]["active"] is False
    assert labs["slots"][1]["completes_at"] == labs["research"][0]["completes_at"]


def test_card_holes_flags_and_unknown_indexes_are_not_shifted() -> None:
    result = parse_export(sample(CardLevel=[1] * 41, CardCount=[0] * 41,
                                 CardUnlocked=[False] * 41, CardActive=[False] * 10 + [True],
                                 CardMasteryUnlocked=[False] * 41, SlotsUnlocked=9))
    cards = result["cards"]
    assert len(cards["items"]) == 41
    assert cards["items"][8]["name"] is None
    assert cards["items"][8]["id"] is None
    assert cards["items"][10]["id"] == "cards.critical-chance"
    assert cards["items"][10]["unlocked"] is False
    assert cards["items"][10]["active"] is True
    assert cards["items"][40]["index"] == 40
    assert cards["items"][40]["name"] is None
    assert cards["slots"] == 9
    assert any("unknown index" in warning for warning in result["warnings"])


def test_workshop_categories_preserve_padding_and_fractional_values() -> None:
    upgrades = parse_export(sample(UpgradeWorkshopLevel=[12.5] + [0] * 19,
                                    UpgradeWorkshopDefenseLevel=[7],
                                    UpgradeWorkshopUtilityLevel=[0, 0, 11]))["workshop"]["upgrades"]
    assert upgrades[0] == {"category": "attack", "index": 0, "id": "stats.damage", "name": "Damage", "level": 12.5}
    assert upgrades[17]["id"] is None
    assert upgrades[20]["id"] == "stats.health"
    assert upgrades[-1]["id"] == "stats.coins_per_kill_bonus"


def test_current_run_exposes_average_rate_without_spendable_cash_or_speed() -> None:
    run = parse_export(sample(RoundActiveBool=True, CurrentTier=2, CurrentWave=40,
                               RealTimeThisRound=100, GameplayTimeThisRound=420,
                               CoinsEarnedThisRound=2.25, CellsEarnedThisRound=0,
                               CashEarnedThisRound=5000))["current_run"]
    assert run == {"active": True, "tier": 2, "wave": 40, "elapsed_seconds": 100,
                   "game_elapsed_seconds": 420, "coins": 2.25, "cells": 0,
                   "effective_rate_average": 4.2, "perks": None}
    assert parse_export(sample(RealTimeThisRound=0, GameplayTimeThisRound=10))["current_run"]["effective_rate_average"] is None


def test_current_run_perks_preserve_zero_unknown_ids_order_and_source() -> None:
    raw = sample(PerksPicked=[{"Wave": 0, "Perk": 0}, {"Wave": 200, "Perk": 27},
                              {"Wave": 200, "Perk": 9999}],
                 PerksPickedCount=3, PerkLevel=[0, 2, None, 4])
    original = json.loads(json.dumps(raw))
    result = parse_export(raw)
    assert result["current_run"]["perks"] == {
        "picks": [{"wave": 0, "perk_id": 0, "name": "Max health", "pool": "standard"},
                  {"wave": 200, "perk_id": 27, "name": "Black Hole duration", "pool": "ultimate_weapon"},
                  {"wave": 200, "perk_id": 9999, "name": None, "pool": None}],
        "reported_count": 3, "levels": [0, 2, None, 4], "complete": True,
    }
    assert raw == original
    assert result["warnings"] == []


@pytest.mark.parametrize("picks", [None, {}, "bad", 0, False])
def test_invalid_perk_pick_arrays_remain_unknown(picks: object) -> None:
    result = parse_export(sample(PerksPicked=picks, PerksPickedCount=0, PerkLevel=[]))
    assert result["current_run"]["perks"] is None
    assert any("PerksPicked" in warning for warning in result["warnings"])
    assert parse_export(sample())["current_run"]["perks"] is None


@pytest.mark.parametrize("bad", [None, {}, {"Wave": 1}, {"Wave": -1, "Perk": 2},
                                 {"Wave": True, "Perk": 2}, {"Wave": 1.0, "Perk": 2},
                                 {"Wave": 1, "Perk": -1}, {"Wave": 1, "Perk": False},
                                 {"Wave": 1, "Perk": "2"}, {"Wave": 1, "Perk": 2.0}])
def test_malformed_pick_rows_keep_other_picks_and_cannot_claim_completeness(bad: object) -> None:
    result = parse_export(sample(PerksPicked=[bad, {"Wave": 200, "Perk": 27}],
                                 PerksPickedCount=1))
    assert result["current_run"]["perks"] == {
        "picks": [{"wave": 200, "perk_id": 27, "name": "Black Hole duration",
                   "pool": "ultimate_weapon"}], "reported_count": 1,
        "levels": None, "complete": False,
    }
    assert any("PerksPicked" in warning for warning in result["warnings"])


def test_explicit_empty_perk_list_is_complete_only_with_zero_reported_count() -> None:
    assert parse_export(sample(PerksPicked=[], PerksPickedCount=0))["current_run"]["perks"] == {
        "picks": [], "reported_count": 0, "levels": None, "complete": True,
    }
    assert parse_export(sample(PerksPicked=[]))["current_run"]["perks"] == {
        "picks": [], "reported_count": None, "levels": None, "complete": False,
    }


@pytest.mark.parametrize("count", [-1, 1.0, True, "1", []])
def test_invalid_perk_counts_are_unknown_and_incomplete(count: object) -> None:
    result = parse_export(sample(PerksPicked=[{"Wave": 200, "Perk": 27}],
                                 PerksPickedCount=count))
    assert result["current_run"]["perks"]["reported_count"] is None
    assert result["current_run"]["perks"]["complete"] is False
    assert any("PerksPickedCount" in warning for warning in result["warnings"])


def test_perk_count_mismatch_warns_and_preserves_reported_count() -> None:
    result = parse_export(sample(PerksPicked=[{"Wave": 200, "Perk": 27}],
                                 PerksPickedCount=9))
    perks = result["current_run"]["perks"]
    assert perks["reported_count"] == 9
    assert perks["complete"] is False
    assert any("PerksPickedCount" in warning and "mismatch" in warning
               for warning in result["warnings"])


def test_perk_levels_preserve_positions_without_guessing_invalid_values() -> None:
    result = parse_export(sample(PerksPicked=[], PerksPickedCount=0,
                                 PerkLevel=[0, -1, True, 2.0, "3", None, 4]))
    assert result["current_run"]["perks"]["levels"] == [0, None, None, None, None, None, 4]
    assert any("PerkLevel" in warning for warning in result["warnings"])
    result = parse_export(sample(PerksPicked=[], PerkLevel="invalid"))
    assert result["current_run"]["perks"]["levels"] is None
    assert any("PerkLevel" in warning for warning in result["warnings"])


@pytest.mark.parametrize("version_field", ["ExportVersion", "VersionNumber", "DataVersion"])
def test_unverified_export_versions_keep_observed_perk_ids_without_names(version_field: str) -> None:
    result = parse_export(sample(**{version_field: 99}, PerksPicked=[{"Wave": 200, "Perk": 27}],
                                 PerksPickedCount=1))
    assert result["current_run"]["perks"]["picks"] == [
        {"wave": 200, "perk_id": 27, "name": None, "pool": None}]
    assert result["current_run"]["perks"]["complete"] is True
    assert any("version" in warning for warning in result["warnings"])


def test_perk_labels_use_explicit_catalog_ids_without_fixed_effect_magnitudes() -> None:
    result = parse_export(sample(PerksPicked=[{"Wave": 200, "Perk": 47},
                                             {"Wave": 400, "Perk": 4}],
                                 PerksPickedCount=2))
    assert result["current_run"]["perks"]["picks"] == [
        {"wave": 200, "perk_id": 47, "name": "More health regeneration, lower max health", "pool": "trade_off"},
        {"wave": 400, "perk_id": 4, "name": "Bounce shot", "pool": "standard"},
    ]
    mappings = json.loads((Path(__file__).resolve().parents[1]
                           / "catalog/game-export-mappings.v1.json").read_text())
    assert {row["index"] for row in mappings["perks"]} == {
        *range(15), *range(20, 29), *range(40, 50)}
    assert len(mappings["perks"]) == 34
    assert all(not any(char.isdigit() for char in row["name"]) for row in mappings["perks"])


def test_reports_and_completed_labs_preserve_originals_and_exact_event_times() -> None:
    report = {"BattleDate": "2026-10-30T08:00:00Z", "Tier": 4, "Wave": 100,
              "RealTime": 100, "GameTime": 400, "CoinsEarned": 1.125,
              "CellsEarned": 0.25, "KilledBy": 456, "NewField": {"value": 9}}
    completed = {"dateCompleted": "2026-10-30T07:00:00Z", "labNumber": 30, "level": 3}
    result = parse_export(sample(BattleHistory=[report], CompletedLabs=[completed]))
    battle = result["battle_history"][0]
    assert battle["raw"] == report
    assert battle["raw"] is not report
    assert battle["battle_at"] == datetime(2026, 10, 30, 8, tzinfo=timezone.utc).timestamp()
    assert battle["coins"] == 1.125
    assert battle["killed_by"] == 456
    lab = result["completed_labs"][0]
    assert lab["id"] == "labs.game-speed"
    assert lab["raw"] == completed
    assert lab["completed_at"] == datetime(2026, 10, 30, 7, tzinfo=timezone.utc).timestamp()


@pytest.mark.parametrize("value", [[], "bad json", b"\xff", {}, {"ExportedAt": "nope"},
                                  {"ExportedAt": "2026-10-30T09:00:00"},
                                  {"ExportedAt": "0001-01-01T00:00:00Z"},
                                  sample(Coins=float("nan"))])
def test_malformed_exports_fail_explicitly(value: object) -> None:
    with pytest.raises(ValueError):
        parse_export(value)


def test_partial_shapes_and_new_versions_warn_without_inventing_observations() -> None:
    result = parse_export(sample(ExportVersion=2, DataVersion=99,
                                 ResearchLevel="bad", CardUnlocked=[True],
                                 ResearchCompleteDate=["0001-01-01T00:00:00.000Z"]))
    assert result["labs"]["research"][0]["level"] is None
    assert result["labs"]["research"][0]["completes_at"] is None
    assert result["cards"]["items"][0]["level"] is None
    assert result["cards"]["items"][0]["unlocked"] is True
    assert result["current_run"]["active"] is None
    assert any("version" in warning for warning in result["warnings"])
    assert any("ResearchLevel" in warning for warning in result["warnings"])


def test_mapping_ids_are_explicit_and_present_in_registry() -> None:
    root = Path(__file__).resolve().parents[1]
    mappings = json.loads((root / "catalog/game-export-mappings.v1.json").read_text())
    concepts = json.loads((root / "catalog/concepts.v1.json").read_text())["concepts"]
    ids = {concept["concept_id"] for concept in concepts}
    assert mappings["source"]["commit"] == "f2afe6dddc41115b243889f9872ba87e478609e5"
    for rows in [mappings["labs"], mappings["cards"], *mappings["workshop"].values()]:
        for row in rows:
            assert row["id"] is None or row["id"] in ids
    assert mappings["cards"][8]["name"] is None
    assert (root / "third_party/game-export-sdk/LICENSE").is_file()
    assert (root / "third_party/game-export-sdk/NOTICE").is_file()


def test_extreme_numbers_cannot_create_nonfinite_normalized_values() -> None:
    with pytest.raises(ValueError):
        parse_export(sample(ExportedAt=10 ** 1000))
    result = parse_export(sample(RealTimeThisRound=1e-300, GameplayTimeThisRound=1e300))
    assert result["current_run"]["effective_rate_average"] is None
    assert any("effective rate" in warning for warning in result["warnings"])
    json.dumps(result, allow_nan=False)


def test_only_active_queue_research_dates_are_projected_completions() -> None:
    result = parse_export(sample(
        ResearchLevel=[3, 4, 5],
        ResearchCompleteDate=["2026-10-29T09:00:00Z", "2026-10-30T10:00:00Z",
                              "2026-10-29T10:00:00Z"],
        LabResearchInt=[1, 2], LabActiveBool=[True, False],
    ))
    research = result["labs"]["research"]
    slots = result["labs"]["slots"]
    assert research[0]["completes_at"] is None
    assert research[1]["completes_at"] == datetime(2026, 10, 30, 10, tzinfo=timezone.utc).timestamp()
    assert research[2]["completes_at"] is None
    assert slots[0]["completes_at"] == research[1]["completes_at"]
    assert slots[1]["completes_at"] is None
