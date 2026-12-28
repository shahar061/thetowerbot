"""Recorded farming income stays account scoped, complete and conservative."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

import db
from game_export_store import ExportStore
from web.account_catalog import AccountChoice
from web.account_farming import farming_report, register_account_farming_routes


NOW = datetime(2026, 11, 2, 12, tzinfo=timezone.utc).timestamp()


@pytest.fixture
def target(tmp_path: Path) -> ExportStore:
    path = tmp_path / 'worker.db'
    db.bind_account(path, 'account-a')
    store = ExportStore(path, 'account-a')
    assert store.ingest({'ExportVersion': 1, 'VersionNumber': 1253, 'DataVersion': 31,
        'ExportedAt': datetime.fromtimestamp(NOW, timezone.utc).isoformat(),
        'Coins': 9000, 'Cells': 50, 'Gems': 600, 'Stones': 40,
        'HighestWaveThisTier': [0, 3365]}, endpoint='device:1', scope_key='scope', captured_at=NOW)
    return store


def add(target: ExportStore, report_id: str, **changes: object) -> None:
    with sqlite3.connect(target.path) as conn:
        source_key = conn.execute('SELECT digest FROM export_snapshots ORDER BY id DESC LIMIT 1').fetchone()[0]
    row = {'id': report_id, 'account_id': 'account-a', 'battle_at': NOW - 3600,
           'tier': 1, 'wave': 1000, 'coins': 100, 'cells': 0, 'elapsed_seconds': 3600,
           'source_key': source_key,
           'is_tournament': False, 'raw': {'GemsThisRound': 0, 'RerollShardsEarned': 5}}
    row.update(changes)
    with sqlite3.connect(target.path) as conn:
        conn.execute('INSERT OR REPLACE INTO export_reports VALUES (?,?,?,?)',
            (row['account_id'], report_id, row['battle_at'], json.dumps(row)))


def test_income_uses_recorded_totals_not_wallet_or_overlapping_counters(target: ExportStore) -> None:
    add(target, 'one', raw={'GemsThisRound': 0, 'AdGemsThisRound': 20,
        'RerollShardsEarned': 5, 'CoinsFromGoldenTower': 90, 'StonesEarned': 10})
    add(target, 'two', coins=None, cells=10, raw={})
    result = farming_report(target, days=2, timezone_name='UTC', now=NOW)
    assert result['totals']['coins'] == {'total': 100, 'known_runs': 1, 'total_runs': 2}
    assert result['totals']['gems'] == {'total': 0, 'known_runs': 1, 'total_runs': 2}
    assert result['totals']['cells']['total'] == 10
    assert result['totals']['shards']['total'] == 5
    assert result['totals']['stones']['total'] is None
    assert result['balances']['coins'] == 9000
    assert result['daily'][0]['runs'] == 0
    assert result['daily'][0]['income']['coins']['total'] is None
    assert result['daily'][1]['income']['gems']['total'] == 0
    assert result['coverage']['stone_income_available'] is False


def test_reads_all_reports_beyond_projection_limit_and_deduplicates_id(target: ExportStore) -> None:
    for index in range(502):
        add(target, str(index))
    add(target, '0', coins=150)
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert result['daily'][0]['runs'] == 502
    assert result['totals']['coins']['total'] == 50250
    assert result['tiers'][0]['runs'] == 502


def test_days_use_local_calendar_across_dst_fallback(target: ExportStore) -> None:
    # Both UTC instants are November 1 locally, on either side of the repeated hour.
    for index, stamp in enumerate(['2026-11-01T05:30:00+00:00', '2026-11-01T06:30:00+00:00']):
        add(target, str(index), battle_at=datetime.fromisoformat(stamp).timestamp())
    add(target, 'local-oct31', battle_at=datetime.fromisoformat('2026-11-01T03:30:00+00:00').timestamp())
    result = farming_report(target, days=2, timezone_name='America/New_York', now=NOW)
    assert [day['date'] for day in result['daily']] == ['2026-11-01', '2026-11-02']
    assert result['daily'][0]['runs'] == 2
    assert result['totals']['coins']['total'] == 200
    assert result['tiers'][0]['runs'] == 3


def test_excludes_other_accounts_invalid_completed_times_and_far_future(target: ExportStore) -> None:
    add(target, 'good')
    add(target, 'other', account_id='account-b', coins=99999)
    for index, stamp in enumerate([None, -1, NOW + 31, 'bad']):
        add(target, f'bad{index}', battle_at=stamp)
    add(target, 'active', active=True)
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert result['totals']['coins']['total'] == 100
    assert result['coverage']['valid_reports'] == 1
    assert result['coverage']['excluded_reports'] == 5


def test_tiers_use_all_history_separate_ingame_hs_and_known_hourly_rates(target: ExportStore) -> None:
    add(target, 'old', battle_at=NOW - 86400 * 30, wave=2470, coins=300, cells=10)
    add(target, 'new', wave=1200, coins=100, cells=None, elapsed_seconds=1800,
        raw={'HighestCPM': 42, 'KilledBy': 1001})
    add(target, 'unknown-timer', coins=999999, elapsed_seconds=0)
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    tier = result['tiers'][0]
    assert tier['best_recorded_wave'] == 2470
    assert tier['best_exported_wave'] == 3365
    assert tier['mean_coins_per_hour'] == tier['median_coins_per_hour'] == 250
    assert tier['median_cells_per_hour'] == 10
    assert tier['peak_coins_per_minute'] == 42
    assert any('Unmapped defeat cause' in card['title'] for card in result['insights'])
    assert any('3365' in card['detail'] and '1200' in card['detail'] for card in result['insights'])
    assert all('caused' not in card['detail'].lower() for card in result['insights'])


def perk_observation(picks: list[dict], **changes: object) -> dict:
    return {'association': 'snapshot_transition', 'complete': True,
            'observed_wave': 700, 'picks': picks, **changes}


def test_perk_insights_require_early_complete_same_tier_cohorts(target: ExportStore) -> None:
    early = {'wave': 200, 'perk_id': 1, 'name': 'Damage', 'pool': 'standard'}
    for index in range(3):
        add(target, f'with{index}', wave=1500, coins=200,
            perks=perk_observation([early]))
        add(target, f'without{index}', wave=1000, coins=100,
            perks=perk_observation([{'wave': 800, 'perk_id': 1, 'name': 'Damage', 'pool': 'standard'}]))
    for index, changes in enumerate([
        {'complete': False}, {'observed_wave': 500}, {'association': 'unmatched'}]):
        add(target, f'ineligible{index}', perks=perk_observation([early], **changes))
    add(target, 'short', wave=500, perks=perk_observation([early]))
    add(target, 'tournament', is_tournament=True, perks=perk_observation([early]))
    add(target, 'tier2', tier=2, perks=perk_observation([early]))
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    cards = [card for card in result['insights'] if card['kind'] == 'perk_comparison']
    assert len(cards) == 1
    comparison = cards[0]['comparison']
    assert comparison['with']['runs'] == comparison['without']['runs'] == 3
    assert comparison['with']['median_wave'] == 1500
    assert comparison['without']['median_wave'] == 1000
    assert comparison['with']['median_coins_per_hour'] == 200
    assert 'observational' in cards[0]['detail'].lower()
    assert result['coverage']['eligible_perk_reports'] == 7


def test_sparse_perk_evidence_is_explained_without_comparing_unmatched_best(target: ExportStore) -> None:
    add(target, 'only-matched', perks=perk_observation([{'wave': 200, 'perk_id': 1, 'name': 'Damage', 'pool': 'standard'}]))
    add(target, 'best-no-perks', wave=2470)
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert not any(card['kind'] == 'perk_comparison' for card in result['insights'])
    assert any('1 eligible' in card['detail'] and 'at least 3' in card['detail'] for card in result['insights'])


def test_reads_stored_perk_association_and_never_changes_export_store(target: ExportStore) -> None:
    add(target, 'matched')
    observation = perk_observation([{'wave': 200, 'perk_id': 1, 'name': 'Damage', 'pool': 'standard'}])
    with sqlite3.connect(target.path) as conn:
        conn.execute('INSERT INTO export_report_perks VALUES (?,?,?)',
                     ('account-a', 'matched', json.dumps(observation)))
        conn.execute('INSERT INTO export_report_perks VALUES (?,?,?)',
                     ('other-account', 'matched', json.dumps({**observation, 'complete': False})))
    before = target.path.read_bytes()
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert result['coverage']['eligible_perk_reports'] == 1
    assert target.path.read_bytes() == before


def test_unverified_or_wrong_source_high_scores_remain_unknown(target: ExportStore,
        monkeypatch: pytest.MonkeyPatch) -> None:
    add(target, 'report')
    original = target.projection(now=NOW)
    for record in [{'mapping_verified': False, 'source': 'HighestWaveThisTier'},
                   {'mapping_verified': True, 'source': 'UnverifiedField'}]:
        value = {**original, 'tier_records': {**record, 'items': [{'tier': 1, 'best_wave': 99999}]}}
        monkeypatch.setattr(target, 'projection', lambda now, value=value: value)
        result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
        assert result['tiers'][0]['best_exported_wave'] is None


def test_repeated_verified_defeat_causes_offer_only_general_strategy_review(target: ExportStore) -> None:
    for index in range(3):
        add(target, f'ray{index}', raw={'KilledBy': 9})
    add(target, 'scatter-main', raw={'KilledBy': 7})
    add(target, 'scatter-child', raw={'KilledBy': 8})
    add(target, 'scatter-third', raw={'KilledBy': 7})
    add(target, 'unmapped', raw={'KilledBy': 1001})
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    repeated = [card for card in result['insights'] if card['kind'] == 'defeat_pattern']
    assert {card['title'] for card in repeated} == {'Tier 1: 3 recorded Ray defeats', 'Tier 1: 3 recorded Scatter defeats'}
    assert all(card['href'] == '/planner/' for card in repeated)
    assert all('Health' in card['detail'] and 'Defense' in card['detail'] and 'Damage' in card['detail'] for card in repeated)
    assert all(card['source_url'].endswith('/src/save/killed-by/read.ts') for card in repeated)
    assert any(card['title'] == 'Unmapped defeat cause' and '1 reports' in card['detail'] for card in result['insights'])


def test_sparse_or_unsupported_defeat_mapping_does_not_invent_enemy_advice(target: ExportStore) -> None:
    add(target, 'one', raw={'KilledBy': 9})
    add(target, 'two', raw={'KilledBy': 9})
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert not any(card['kind'] == 'defeat_pattern' for card in result['insights'])
    add(target, 'three', raw={'KilledBy': 9})
    with sqlite3.connect(target.path) as conn:
        row_id, normalized = conn.execute('SELECT id,normalized FROM export_snapshots').fetchone()
        snapshot = json.loads(normalized)
        snapshot['versions'] = {'export': 99, 'game': 9999, 'data': 999}
        conn.execute('UPDATE export_snapshots SET normalized=? WHERE id=?', (json.dumps(snapshot), row_id))
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert not any(card['kind'] == 'defeat_pattern' for card in result['insights'])
    assert any(card['kind'] == 'defeat_coverage' for card in result['insights'])


def test_defeat_mapping_requires_each_reports_own_verified_source(target: ExportStore) -> None:
    for index in range(3):
        add(target, f'no-source{index}', raw={'KilledBy': 9}, source_key='unavailable-digest')
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert not any(card['kind'] == 'defeat_pattern' for card in result['insights'])


def test_perk_cohorts_require_verified_names_pools_and_source_versions(target: ExportStore) -> None:
    valid = {'wave': 200, 'perk_id': 1, 'name': 'Damage', 'pool': 'standard'}
    add(target, 'valid', perks=perk_observation([valid]))
    for index, picks in enumerate([[], [{**valid, 'name': None, 'pool': None}],
            [{**valid, 'name': 'Unknown identity'}], [{**valid, 'pool': 'trade_off'}],
            [{**valid, 'perk_id': 999}], [{**valid, 'name': 'Damage'}, {**valid, 'perk_id': 999}]]):
        add(target, f'unsupported{index}', perks=perk_observation(picks))
    add(target, 'missing-source', source_key='unknown-digest', perks=perk_observation([valid]))
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert result['coverage']['eligible_perk_reports'] == 1
    assert not any(card['kind'] == 'perk_comparison' for card in result['insights'])


def test_known_zero_ingame_record_does_not_borrow_recorded_best_label(target: ExportStore,
        monkeypatch: pytest.MonkeyPatch) -> None:
    add(target, 'old-best', battle_at=NOW - 7200, wave=2470)
    add(target, 'latest', wave=1000)
    projection = target.projection(now=NOW)
    monkeypatch.setattr(target, 'projection', lambda now: {**projection, 'tier_records': {
        'mapping_verified': True, 'source': 'HighestWaveThisTier', 'items': [{'tier': 1, 'best_wave': 0}]}})
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert result['tiers'][0]['best_exported_wave'] == 0
    assert not any(card['kind'] == 'record' and 'in-game high score is 2470' in card['detail'] for card in result['insights'])


def test_insight_digest_prioritizes_coverage_largest_gaps_and_defeats_without_hiding_history(target: ExportStore) -> None:
    for tier in range(1, 14):
        add(target, f'old-{tier}', tier=tier, wave=1000 + tier * 100, battle_at=NOW - 7200)
        add(target, f'new-{tier}', tier=tier, wave=600)
    for tier, cause, size in [(1, 9, 3), (2, 7, 4), (3, 12, 5)]:
        for index in range(size):
            add(target, f'defeat-{tier}-{index}', tier=tier, wave=600, raw={'KilledBy': cause})
    add(target, 'unmapped', tier=1, wave=600, raw={'KilledBy': 1001})
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    cards = result['insights']
    assert len(cards) == 6
    assert sum(card['kind'] == 'coverage' for card in cards) == 1
    assert sum(card['kind'] == 'defeat_coverage' for card in cards) == 1
    assert {card['title'] for card in cards if card['kind'] == 'defeat_pattern'} == {
        'Tier 3: 5 recorded Overcharge defeats', 'Tier 2: 4 recorded Scatter defeats'}
    # Tier 1 has the largest known in-game gap; tier 13 has the largest recorded gap.
    assert [card['title'] for card in cards if card['kind'] == 'record'] == [
        'Tier 1: recent result versus best', 'Tier 13: recent result versus best']
    assert len(result['tiers']) == 13
    assert result['coverage']['valid_reports'] == 39


def test_insight_digest_caps_perk_comparisons_and_reserves_defeat_information(target: ExportStore) -> None:
    identities = [(0, 'Max health'), (1, 'Damage'), (2, 'Health regeneration'), (3, 'All coin bonuses')]
    for index in range(8):
        picks = [{'perk_id': perk_id, 'name': name, 'pool': 'standard',
                  'wave': 200 if index & (1 << (perk_id % 3)) else 800}
                 for perk_id, name in identities]
        add(target, f'cohort-{index}', wave=1000 + index, perks=perk_observation(picks))
    for tier, cause in [(1, 9), (2, 7)]:
        for index in range(3):
            add(target, f'defeat-{tier}-{index}', tier=tier, raw={'KilledBy': cause})
    add(target, 'unmapped', raw={'KilledBy': 1001})
    cards = farming_report(target, days=1, timezone_name='UTC', now=NOW)['insights']
    assert len(cards) <= 6
    assert sum(card['kind'] == 'perk_comparison' for card in cards) == 2
    assert sum(card['kind'] == 'defeat_pattern' for card in cards) == 2
    assert sum(card['kind'] == 'defeat_coverage' for card in cards) == 1


def test_binding_mismatch_and_absent_store_do_not_create_files(tmp_path: Path) -> None:
    target = ExportStore(tmp_path / 'missing.db', 'account-a')
    result = farming_report(target, days=1, timezone_name='UTC', now=NOW)
    assert result['available'] is False
    assert list(tmp_path.iterdir()) == []


def test_endpoint_validates_timezone_days_expected_account_and_binding(target: ExportStore) -> None:
    choice = AccountChoice('worker:test', 'account-a', 'test', target.db_path, 'worker')
    app = FastAPI()
    register_account_farming_routes(app, selected=lambda request: choice)
    client = TestClient(app)
    assert client.get('/api/account/farming?days=0').status_code == 422
    assert client.get('/api/account/farming?days=91').status_code == 422
    assert client.get('/api/account/farming?timezone=Invalid/Zone').status_code == 422
    assert client.get('/api/account/farming', headers={'x-expected-account-id': 'other'}).status_code == 409
    response = client.get('/api/account/farming?days=2&timezone=UTC', headers={'x-expected-account-id': 'account-a'})
    assert response.status_code == 200
    assert response.json()['account_id'] == 'account-a'


def test_endpoint_rechecks_selection_after_read(target: ExportStore, monkeypatch: pytest.MonkeyPatch) -> None:
    choice = AccountChoice('worker:test', 'account-a', 'test', target.db_path, 'worker')
    app = FastAPI()
    calls = 0

    def selected(request: object) -> AccountChoice | None:
        nonlocal calls
        calls += 1
        return choice if calls == 1 else None

    register_account_farming_routes(app, selected=selected)
    assert TestClient(app).get('/api/account/farming').status_code == 409
