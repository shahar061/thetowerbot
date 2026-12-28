"""Selected strategy advice is account-bound and never publishes or spends."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import pytest

from fleet.build_route import RouteDocument, StrategyAssignment
from game_export_store import ExportStore
from strategy_service import StrategyService
from tests.test_single_account_state import worker
from web.account_catalog import AccountChoice, registered_worker


def _setup(root: Path) -> tuple[TestClient, StrategyService, AccountChoice, str, str]:
    from web.account_planning import register_account_planning_routes
    path = worker(root, "Air_1", "ACCOUNT1", 8001)
    choice = registered_worker(path.parent)
    assert choice is not None
    service = StrategyService(library_root=root, assignment_root=root,
        resolve_target=lambda _target: None)
    ids = []
    for title, upgrade in (("Health route", "health"), ("Damage route", "damage")):
        baseline = RouteDocument.compatibility().baseline.to_dict()
        baseline["workshop"].update(mode="priorities", priority_ids=[upgrade])
        result = service.save_version(expected_revision=len(ids), name=title,
            source_template="scratch", baseline=baseline)
        ids.append(result["strategies"][-1]["id"])
    assigned = service.library_store.version(ids[0], 1)
    document = RouteDocument.compatibility()
    document.assignments["Air_1"] = StrategyAssignment.from_dict({
        "account_id": "ACCOUNT1", "strategy_id": ids[0], "strategy_version": 1,
        "strategy_name": assigned["name"], "baseline": assigned["baseline"]})
    service.assignment_store.publish(document, 0, "test")
    ExportStore(path, "ACCOUNT1").ingest({"ExportVersion": 1, "VersionNumber": 1253,
        "DataVersion": 31, "ExportedAt": "2026-10-30T12:00:00Z", "Coins": 1000,
        "Gems": 50, "Stones": 100, "UltimateWeaponUnlocked": [False] * 9,
        "UltimateWeaponPlusUnlocked": [False] * 9, "DissonanceActive": False},
        endpoint="device", scope_key="scope", captured_at=1793361600)
    app = FastAPI()
    def selected(_request: Request) -> AccountChoice:
        return registered_worker(path.parent)
    register_account_planning_routes(app, selected=selected, fleet_root=lambda: root,
        strategy_service=service)
    return TestClient(app), service, choice, ids[0], ids[1]


def test_explicit_strategy_uses_selected_priorities_without_changing_assignment(tmp_path: Path) -> None:
    client, service, choice, health, damage = _setup(tmp_path)
    before = service.assignment_store.path.read_bytes()
    response = client.get(f"/api/account/planner?strategy_id={damage}&strategy_version=1")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["account_id"] == choice.account_id
    assert payload["selected_strategy"]["id"] == damage
    assert payload["selected_strategy"]["applied"] is False
    assert payload["selected_strategy"]["source_template"] == "scratch"
    workshop = [row for row in payload["recommendations"] if row["category"] == "workshop"]
    assert any("Damage" in row["title"] for row in workshop)
    assert not any("Health" in row["title"] for row in workshop)
    assert all("price" in row["reason"].lower() for row in workshop)
    assert service.assignment_store.path.read_bytes() == before
    assert client.get("/api/account/planner").json()["selected_strategy"]["id"] == health


def test_workshop_reserve_prevents_an_affordable_wallet_becoming_spendable(tmp_path: Path) -> None:
    client, _, choice, _, damage = _setup(tmp_path)
    now = time.time()
    (choice.db_path.parent / "build-route-facts.json").write_text(json.dumps({
        "account_id": "ACCOUNT1", "worker": "Air_1", "observed_at": now, "now": now,
        "wallet_coins": 100, "prices": {"damage": 20},
        "price_evidence": {"damage": {"source": "observed", "observed_at": now}}}))
    (choice.db_path.parent / "lab-coin-jar.json").write_text(json.dumps({
        "account_id": "ACCOUNT1", "amount": 90}))
    payload = client.get(f"/api/account/planner?strategy_id={damage}&strategy_version=1").json()
    item = next(row for row in payload["recommendations"] if row["category"] == "workshop")
    assert item["status"] == "blocked"
    assert "90 coins" in item["reason"] and "20 coins" in item["reason"]


def test_planner_get_preserves_every_persisted_file(tmp_path: Path) -> None:
    client, _, _, _, damage = _setup(tmp_path)
    def files() -> dict[str, bytes]:
        return {str(path.relative_to(tmp_path)): path.read_bytes()
                for path in tmp_path.rglob("*") if path.is_file()}
    before = files()
    assert client.get(f"/api/account/planner?strategy_id={damage}").status_code == 200
    assert files() == before


def test_account_switch_during_export_read_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _, choice, _, damage = _setup(tmp_path)
    original = ExportStore.projection
    def changed(store: ExportStore, now: float | None = None) -> dict[str, Any]:
        result = original(store, now)
        registration = choice.db_path.parent / "fleet-registration.json"
        raw = json.loads(registration.read_text())
        registration.write_text(json.dumps({**raw, "account_id": "REPLACED"}))
        return result
    monkeypatch.setattr(ExportStore, "projection", changed)
    assert client.get(f"/api/account/planner?strategy_id={damage}").status_code == 409


def test_selected_cards_goal_checks_real_ownership_and_level(tmp_path: Path) -> None:
    client, service, _, health, _ = _setup(tmp_path)
    baseline = service.library_store.version(health, 1)["baseline"]
    baseline["cards"] = {"version": 1, "gem_cap": 200, "goals": [
        {"id": "damage", "kind": "acquire", "targets": [{"card_id": "cards.damage", "min_level": 3}]}],
        "loadouts": []}
    service.save_version(expected_revision=2, name="Cards goal", source_template="scratch",
        strategy_id=health, baseline=baseline)
    payload = client.get(f"/api/account/planner?strategy_id={health}&strategy_version=2").json()
    item = next(row for row in payload["recommendations"] if row["category"] == "cards")
    assert "Damage level 3" in item["title"] and "random" in item["reason"]
    assert "200" in item["reason"] and item["status"] == "review"


def test_lab_next_comes_from_selected_slot_track_and_exported_state(tmp_path: Path) -> None:
    client, service, choice, _, damage = _setup(tmp_path)
    baseline = service.library_store.version(damage, 1)["baseline"]
    baseline["labs"].update(mode="blocks", blocks=[
        {"id": "slot1", "type": "slot_track", "slots": [1], "children": [
            {"id": "speed", "type": "research", "lab_id": "labs.game-speed", "to_level": 7}]},
        {"id": "slot2", "type": "slot_track", "slots": [2], "children": [
            {"id": "health", "type": "research", "lab_id": "labs.health", "to_level": 5}]}])
    service.save_version(expected_revision=2, name="Health labs", source_template="scratch",
        strategy_id=damage, baseline=baseline)
    ExportStore(choice.db_path, "ACCOUNT1").ingest({"ExportVersion": 1, "VersionNumber": 1253,
        "DataVersion": 31, "ExportedAt": "2026-10-30T13:00:00Z", "Coins": 100000,
        "LabsUnlocked": 2, "ResearchLevel": [0] * 150, "LabResearchInt": [-1, -1],
        "LabActiveBool": [False, False], "HighestWaveThisTier": [0, 100]},
        endpoint="device", scope_key="scope", captured_at=1793365200)
    payload = client.get(f"/api/account/planner?strategy_id={damage}&strategy_version=2").json()
    items = [row for row in payload["recommendations"] if row["category"] == "labs"]
    assert any("Slot 2: Health" in row["title"] and "level 1" in row["title"] for row in items)
    assert any("Catalog cost" in row["reason"] for row in items)


def test_active_export_slots_prove_ownership_without_inventing_running_targets(tmp_path: Path) -> None:
    from tests.test_lab_list_eval import Route
    from web.account_planning import _lab_plan
    from fleet.build_route import resolve_route
    _, _, choice, _, _ = _setup(tmp_path)
    active = ["labs.labs-speed", "labs.game-speed", "labs.garlic-thorns", "labs.orb-speed",
              "labs.golden-tower-duration"]
    export = {"wallet": {"coins": 100000}, "exported_at": 1000,
        "labs": {"unlocked_raw": 4,
            "research": [{"id": identity, "level": level} for identity, level in zip(active, [26, 6, 6, 5, 1])],
            "slots": [{"slot": slot, "id": identity, "active": True, "level": 0,
                       "completes_at": 2000} for slot, identity in enumerate(active, 1)]}}
    route = Route()
    effective = replace(resolve_route(RouteDocument.compatibility(), "Air_1", "ACCOUNT1"),
                        labs=route.labs, rules=route.rules)
    plan = _lab_plan(choice, effective, export, 1001)
    assert all(slot.now.owned is True and slot.now.state == "researching" for slot in plan.slots)
    assert [slot.now.research_id for slot in plan.slots] == active
    assert all(slot.now.level is None for slot in plan.slots)
    assert all(step.type != "unlock_lab_slot" or step.state == "done" for step in plan.gems.steps)
    assert all(slot.next is None or slot.next.lab_id not in active for slot in plan.slots)
    assert all(slot.saving_for is None or slot.saving_for.lab_id not in active for slot in plan.slots)
    baseline = RouteDocument.compatibility().baseline.to_dict()
    baseline["rules"]["labs"]["direct_start"] = True
    baseline["labs"].update(mode="blocks", blocks=[
        {"id": "first", "type": "slot_track", "slots": [1], "children": [
            {"id": "first-speed", "type": "research", "lab_id": "labs.game-speed", "to_level": 7}]},
        {"id": "slot", "type": "slot_track", "slots": [2],
        "children": [{"id": "when", "type": "condition", "field": "best_tier_1_wave", "cmp": "gte", "value": 0,
            "then": [{"id": "speed", "type": "research", "lab_id": "labs.game-speed", "to_level": 7}], "else": []}]}])
    raw = RouteDocument.compatibility().to_dict()
    raw["baseline"] = baseline
    conditional = resolve_route(RouteDocument.from_dict(raw), "Air_1", "ACCOUNT1")
    export["tier_records"] = {"items": [{"tier": 1, "best_wave": 1000}]}
    assert _lab_plan(choice, conditional, export, 1001).slots[1].next is None


def test_workshop_blocked_state_and_catalog_price_source_are_preserved(tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from web.account_planning import _workshop_advice
    from fleet.build_route import resolve_route
    from fleet.build_route_eval import RouteFacts
    _, _, choice, _, _ = _setup(tmp_path)
    facts = RouteFacts("ACCOUNT1", "Air_1", observed_at=1000, now=1001, wallet_coins=100)
    monkeypatch.setattr("web.account_planning.load_preview_facts", lambda *_args: SimpleNamespace(
        workshop=SimpleNamespace(facts=facts, source="recorded evidence", reason=None)))
    monkeypatch.setattr("web.account_planning.evaluate_workshop", lambda *_args: SimpleNamespace(
        status="blocked", decision=SimpleNamespace(item="Damage", price=200, state="save_coins",
            reason="Save for the strategy target"), trace=SimpleNamespace(reason="Saving", price_source="catalog estimate")))
    row = _workshop_advice(choice, tmp_path, resolve_route(RouteDocument.compatibility(), "Air_1", "ACCOUNT1"),
        SimpleNamespace(jar=0, slots=[]), [])[0]
    assert row["status"] == "blocked"
    assert "Observed price" not in row["reason"]
    assert "catalog estimate" in row["reason"].lower()


def test_run_targets_skip_reached_thresholds_and_label_all_met() -> None:
    from fleet.build_route import RouteBaseline
    from web.account_planning import _other_advice
    baseline = RouteDocument.compatibility().baseline.to_dict()
    baseline["tier_promotion"] = {"1": 250, "2": 500}
    parsed = RouteBaseline.from_dict(baseline)
    export = {"tier_records": {"mapping_verified": True, "source": "HighestWaveThisTier",
        "items": [{"tier": 1, "best_wave": 3365}, {"tier": 2, "best_wave": 400}]}}
    run = next(row for row in _other_advice(parsed, export, []) if row["category"] == "runs")
    assert "Tier 2" in run["title"] and "500" in run["title"]
    export["tier_records"]["items"][1]["best_wave"] = 600
    run = next(row for row in _other_advice(parsed, export, []) if row["category"] == "runs")
    assert run["status"] == "complete"


@pytest.mark.parametrize("query", ["strategy_id=missing", "strategy_version=1",
    "strategy_id=opening&strategy_version=999", "strategy_id=opening&strategy_version=0"])
def test_invalid_selection_never_falls_back_to_assignment(tmp_path: Path, query: str) -> None:
    client, _, _, _, _ = _setup(tmp_path)
    assert client.get("/api/account/planner?" + query).status_code in (404, 422)


def test_wrong_account_assignment_is_never_used(tmp_path: Path) -> None:
    client, service, _, _, _ = _setup(tmp_path)
    current = service.assignment_store.read()
    current.assignments["Air_1"] = replace(current.assignments["Air_1"], account_id="OLDACCOUNT")
    service.assignment_store.publish(current, current.revision, "test")
    payload = client.get("/api/account/planner").json()
    assert payload["selected_strategy"] is None
    assert payload["reason"] == "select_strategy"


def test_desired_perks_and_real_unavailable_uw_plus_are_advisory(tmp_path: Path) -> None:
    client, service, _, health, _ = _setup(tmp_path)
    baseline = service.library_store.version(health, 1)["baseline"]
    baseline["perks"] = {"priority": [10, 3], "bans": [5]}
    service.save_version(expected_revision=2, name="Health route", source_template="scratch",
        strategy_id=health, baseline=baseline)
    payload = client.get(f"/api/account/planner?strategy_id={health}&strategy_version=2").json()
    assert payload["perk_plan"] == {"configured": True, "priority": [10, 3], "bans": [5]}
    assert len(payload["perks"]) == 34
    assert payload["selected_strategy"]["applied"] is False
    plus = next(row for row in payload["recommendations"] if row["category"] == "ultimate_weapons")
    assert plus["status"] == "blocked"
    assert "UW+" in plus["title"]
    dissonance = next(row for row in payload["recommendations"] if row["category"] == "dissonance")
    assert dissonance["status"] == "review"
    assert "eligibility" in dissonance["reason"]


def test_empty_or_unattributed_selection_does_not_create_state(tmp_path: Path) -> None:
    from web.account_planning import register_account_planning_routes
    app = FastAPI()
    register_account_planning_routes(app, selected=lambda _: None, fleet_root=lambda: tmp_path,
        strategy_service=None)
    payload = TestClient(app).get("/api/account/planner").json()
    assert payload["account_id"] is None and payload["selected_strategy"] is None
    assert list(tmp_path.iterdir()) == []
