"""Read-only account farming analytics from completed official game reports."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
import json
import math
import sqlite3
import statistics
import time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Query, Request

import db
from game_export import MAPPING_PATH
from game_export_store import ExportStore
from web.account_catalog import AccountChoice


DEFEAT_MAPPING_SOURCE = ('https://github.com/TmRxJD/TheTowerSDK/blob/'
    'f2afe6dddc41115b243889f9872ba87e478609e5/src/save/killed-by/read.ts')
# Pinned SDK save enum: the two Scatter entries must retain separate indices.
DEFEAT_NAMES = ('Basic', 'Fast', 'Tank', 'Boss', 'Ranged', 'Protector', 'Vampire',
                'Scatter', 'Scatter', 'Ray', 'Saboteur', 'Commander', 'Overcharge')
PERK_IDENTITIES = {item['index']: (item['name'], item['pool'])
                   for item in json.loads(MAPPING_PATH.read_text())['perks']}


def _number(value: object) -> float | int | None:
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def _fields(run: dict[str, Any]) -> dict[str, Any]:
    fields = run.get('report', run.get('raw'))
    return fields if isinstance(fields, dict) else {}


def _value(run: dict[str, Any], normalized: str, native: str) -> float | int | None:
    value = run.get(normalized)
    return _number(_fields(run).get(native) if value is None else value)


def _income(runs: list[dict[str, Any]]) -> dict[str, Any]:
    result = {}
    for resource, native in [('coins', 'CoinsEarned'), ('cells', 'CellsEarned'),
                             ('gems', 'GemsThisRound'), ('shards', 'RerollShardsEarned'),
                             ('stones', '')]:
        # No verified native earned-stones report field exists in the pinned schema.
        values = [_value(run, resource, native) for run in runs] if native else []
        known = [value for value in values if value is not None]
        result[resource] = {'total': sum(known) if known else None,
                            'known_runs': len(known), 'total_runs': len(runs)}
    return result


def _rate(run: dict[str, Any], resource: str) -> float | None:
    amount = _value(run, resource, 'CoinsEarned' if resource == 'coins' else 'CellsEarned')
    seconds = _value(run, 'elapsed_seconds', 'RealTime')
    if amount is None or seconds is None or seconds <= 0:
        return None
    value = amount / seconds * 3600
    return value if math.isfinite(value) else None


def _median(values: list[float | int]) -> float | int | None:
    return statistics.median(values) if values else None


def _eligible_perks(run: dict[str, Any]) -> bool:
    perks = run.get('perks')
    if (not _supported_versions(run.get('_source_versions'))
            or run.get('is_tournament') is not False or not isinstance(perks, dict)
            or perks.get('association') != 'snapshot_transition' or perks.get('complete') is not True
            or (_number(perks.get('observed_wave')) or 0) < 600
            or (_value(run, 'wave', 'Wave') or 0) < 600
            or (_value(run, 'tier', 'Tier') or 0) < 1
            or not isinstance(perks.get('picks'), list) or not perks['picks']):
        return False
    return all(isinstance(pick, dict) and _number(pick.get('wave')) is not None
               and type(pick.get('perk_id')) is int and pick['perk_id'] >= 0
               and PERK_IDENTITIES.get(pick['perk_id']) == (pick.get('name'), pick.get('pool'))
               for pick in perks['picks'])


def _cohort(runs: list[dict[str, Any]]) -> dict[str, Any]:
    rates = [rate for run in runs if (rate := _rate(run, 'coins')) is not None]
    return {'runs': len(runs), 'median_wave': _median([_value(run, 'wave', 'Wave') for run in runs]),
            'median_coins_per_hour': _median(rates), 'rate_known_runs': len(rates)}


def _defeat_value(run: dict[str, Any]) -> object:
    value = run.get('killed_by')
    return _fields(run).get('KilledBy') if value is None else value


def _supported_versions(versions: object) -> bool:
    return isinstance(versions, dict) and all(type(versions.get(key)) is int and versions[key] == expected
        for key, expected in (('export', 1), ('game', 1253), ('data', 31)))


def _defeat_name(run: dict[str, Any]) -> str | None:
    if not _supported_versions(run.get('_source_versions')):
        return None
    value = _defeat_value(run)
    if type(value) is not int:
        return None
    if value in (-1, 99, 255):
        return 'Apathy'
    return DEFEAT_NAMES[value] if 0 <= value < len(DEFEAT_NAMES) else None


def _insights(runs: list[dict[str, Any]], tiers: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    cards: list[dict[str, Any]] = []
    record_gaps: dict[str, float] = {}
    eligible = [run for run in runs if _eligible_perks(run)]
    by_tier: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for run in eligible:
        by_tier[int(_value(run, 'tier', 'Tier'))].append(run)
    comparisons = 0
    for tier, samples in sorted(by_tier.items()):
        candidates = {pick['perk_id']: pick.get('name') or f"Perk {pick['perk_id']}"
                      for run in samples for pick in run['perks']['picks'] if pick['wave'] <= 600}
        for perk_id, name in sorted(candidates.items()):
            with_perk, without = [], []
            for run in samples:
                early = any(pick['perk_id'] == perk_id and pick['wave'] <= 600 for pick in run['perks']['picks'])
                (with_perk if early else without).append(run)
            if min(len(with_perk), len(without)) < 3:
                continue
            comparison = {'tier': tier, 'perk_id': perk_id, 'early_wave': 600,
                          'with': _cohort(with_perk), 'without': _cohort(without)}
            cards.append({'kind': 'perk_comparison', 'title': f'Tier {tier}: early {name}',
                'detail': f'Observational comparison: {len(with_perk)} runs with this perk by wave 600 '
                          f'and {len(without)} without it by wave 600. Other build and run differences '
                          'are uncontrolled; this does not establish a perk effect.',
                'comparison': comparison})
            comparisons += 1
    if not comparisons:
        tier_counts = ', '.join(f'Tier {tier}: {len(samples)} eligible' for tier, samples in sorted(by_tier.items()))
        cards.append({'kind': 'coverage', 'title': 'More matched perk observations needed',
            'detail': f'{len(eligible)} eligible matched reports' + (f' ({tier_counts})' if tier_counts else '')
                + '. Comparisons require at least 3 runs with and 3 without an early perk within the same tier, '
                  'complete matched observations with verified perk identities through wave 600 '
                  'and final waves of at least 600. Empty or unsupported pick lists are excluded. '
                  'Reports without matched perk coverage, including recorded bests, cannot establish perk absence.'})
    for tier in tiers:
        samples = [run for run in runs if _value(run, 'tier', 'Tier') == tier['tier']
                   and run.get('is_tournament') is False and _value(run, 'wave', 'Wave') is not None]
        if not samples:
            continue
        latest = max(samples, key=lambda run: run['battle_at'])
        wave = _value(latest, 'wave', 'Wave')
        reference = tier['best_exported_wave'] if tier['best_exported_wave'] is not None else tier['best_recorded_wave']
        label = 'in-game high score' if tier['best_exported_wave'] is not None else 'recorded best'
        if reference is not None and reference > wave:
            title = f"Tier {tier['tier']}: recent result versus best"
            record_gaps[title] = reference - wave
            cards.append({'kind': 'record', 'title': title,
                'detail': f'The most recent recorded standard run ended at wave {wave:g}; '
                          f'the {label} is {reference:g} ({reference - wave:g} waves higher). '
                          'This is a factual gap, not evidence of a specific build or perk effect.'})
    repeated: dict[tuple[int, str], int] = defaultdict(int)
    unknown_causes = []
    for run in runs:
        cause = _defeat_name(run)
        tier = _value(run, 'tier', 'Tier')
        if cause is None and _defeat_value(run) is not None:
            unknown_causes.append(run)
        elif cause and cause != 'Apathy' and tier is not None and tier >= 1 and int(tier) == tier:
            if run.get('is_tournament') is False:
                repeated[(int(tier), cause)] += 1
    for (tier, cause), count in sorted(repeated.items(), key=lambda item: -item[1]):
        if count < 3:
            continue
        cards.append({'kind': 'defeat_pattern', 'title': f'Tier {tier}: {count} recorded {cause} defeats',
            'detail': f'{count} standard reports at this tier end with {cause}. Review your strategy\'s '
                      'Health, Defense and Damage priorities alongside the run conditions. '
                      'The recorded pattern does not establish which upgrade would improve results.',
            'href': '/planner/', 'source_url': DEFEAT_MAPPING_SOURCE})
    if unknown_causes:
        cards.append({'kind': 'defeat_coverage', 'title': 'Unmapped defeat cause',
            'detail': f'{len(unknown_causes)} reports contain a defeat cause outside the verified numeric '
                      'mapping or without a supported source version. Enemy-specific lab advice is unavailable.',
            'source_url': DEFEAT_MAPPING_SOURCE})
    perk_cards = [card for card in cards if card['kind'] == 'perk_comparison'][:2]
    coverage_cards = [card for card in cards if card['kind'] == 'coverage']
    records = sorted((card for card in cards if card['kind'] == 'record'),
                     key=lambda card: -record_gaps[card['title']])[:2]
    defeats = [card for card in cards if card['kind'] == 'defeat_pattern'][:2]
    unmapped = [card for card in cards if card['kind'] == 'defeat_coverage']
    # Reserve each kind of evidence before adding second comparison/gap cards.
    # The digest cap never truncates the daily totals or complete tier history.
    digest = (perk_cards[:1] or coverage_cards[:1]) + records[:1] + defeats + unmapped[:1]
    extras = perk_cards[1:2] + records[1:2]
    return digest + extras[:6 - len(digest)], len(eligible)


def farming_report(store: ExportStore, *, days: int, timezone_name: str,
                   now: float) -> dict[str, Any]:
    zone = ZoneInfo(timezone_name)
    today = datetime.fromtimestamp(now, zone).date()
    result: dict[str, Any] = {'account_id': store.account_id, 'available': False,
        'days': days, 'timezone': timezone_name, 'generated_at': now,
        'source_exported_at': None, 'source_age_seconds': None, 'balances': None,
        'daily': [], 'totals': _income([]), 'tiers': [], 'insights': [],
        'coverage': {'valid_reports': 0, 'excluded_reports': 0, 'eligible_perk_reports': 0,
                     'stone_income_available': False}}
    if db.bound_account(store.db_path) != store.account_id or not store.path.is_file():
        return {**result, 'reason': 'Select an account with a matching official export store.'}
    projection = store.projection(now=now)
    if not projection.get('available'):
        return {**result, 'reason': projection.get('reason', 'Official export unavailable.')}
    runs, excluded = [], 0
    try:
        with db.reader(store.path) as conn:
            source_versions = {row[0]: json.loads(row[1]) for row in conn.execute(
                "SELECT digest,json_extract(normalized,'$.versions') FROM export_snapshots WHERE account_id=?",
                (store.account_id,)) if row[1] is not None}
            matched = {row[0]: json.loads(row[1]) for row in conn.execute(
                'SELECT report_id,detail FROM export_report_perks WHERE account_id=?', (store.account_id,))} if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='export_report_perks'").fetchone() else {}
            for row in conn.execute('SELECT report_id,detail FROM export_reports WHERE account_id=?', (store.account_id,)):
                try:
                    run = json.loads(row['detail'])
                    end = _number(run.get('battle_at'))
                    if (run.get('account_id') != store.account_id or end is None or end <= 0
                            or end > now + 30 or run.get('active') is True):
                        excluded += 1
                        continue
                    datetime.fromtimestamp(end, zone)  # Reject invalid platform dates.
                    if row['report_id'] in matched:
                        run['perks'] = matched[row['report_id']]
                    run['_source_versions'] = source_versions.get(run.get('source_key'))
                    runs.append(run)
                except (ValueError, TypeError, AttributeError, OverflowError, OSError):
                    excluded += 1
    except (sqlite3.Error, ValueError, TypeError):
        return {**result, 'reason': 'Official report store is unavailable or incompatible.'}
    if db.bound_account(store.db_path) != store.account_id:
        return {**result, 'reason': 'Selected account changed while reading reports.'}
    calendar = {(today - timedelta(days=offset)).isoformat(): [] for offset in reversed(range(days))}
    for run in runs:
        day = datetime.fromtimestamp(run['battle_at'], zone).date().isoformat()
        if day in calendar:
            calendar[day].append(run)
    window = [run for group in calendar.values() for run in group]
    tier_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        tier = _value(run, 'tier', 'Tier')
        if tier is not None and tier >= 1 and int(tier) == tier:
            tier_groups[int(tier)].append(run)
    records = projection.get('tier_records') or {}
    highs = {item['tier']: _number(item.get('best_wave')) for item in records.get('items', [])
             if isinstance(item, dict) and type(item.get('tier')) is int} if (
                 records.get('mapping_verified') is True and records.get('source') == 'HighestWaveThisTier') else {}
    tiers = []
    for tier, samples in sorted(tier_groups.items()):
        waves = [wave for run in samples if (wave := _value(run, 'wave', 'Wave')) is not None]
        peaks = [peak for run in samples if (peak := _number(_fields(run).get('HighestCPM'))) is not None]
        item = {'tier': tier, 'runs': len(samples), 'best_recorded_wave': max(waves) if waves else None,
                'best_exported_wave': highs.get(tier), 'peak_coins_per_minute': max(peaks) if peaks else None}
        for resource in ('coins', 'cells'):
            rates = [rate for run in samples if (rate := _rate(run, resource)) is not None]
            item[f'mean_{resource}_per_hour'] = statistics.mean(rates) if rates else None
            item[f'median_{resource}_per_hour'] = _median(rates)
            item[f'{resource}_rate_runs'] = len(rates)
        tiers.append(item)
    insights, eligible = _insights(runs, tiers)
    return {**result, 'available': True, 'source_exported_at': projection.get('exported_at'),
        'source_age_seconds': projection.get('age_seconds'), 'balances': projection.get('wallet'),
        'daily': [{'date': day, 'runs': len(samples), 'income': _income(samples)} for day, samples in calendar.items()],
        'totals': _income(window), 'tiers': tiers, 'insights': insights,
        'coverage': {'valid_reports': len(runs), 'excluded_reports': excluded,
                     'eligible_perk_reports': eligible, 'stone_income_available': False}}


def register_account_farming_routes(app: FastAPI, *,
        selected: Callable[[Request], AccountChoice | None]) -> None:
    @app.get('/api/account/farming')
    async def account_farming(request: Request, days: int = Query(default=14, ge=1, le=90),
                              timezone: str = 'UTC') -> dict[str, Any]:
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, 'Use a valid IANA timezone.') from exc

        def read() -> dict[str, Any]:
            choice = selected(request)
            expected = request.headers.get('x-expected-account-id')
            if (choice is None or choice.kind != 'worker' or not choice.account_id
                    or (expected is not None and choice.account_id != expected)):
                raise HTTPException(409, 'selected_account_changed')
            if db.bound_account(choice.db_path) != choice.account_id:
                raise HTTPException(409, 'selected_account_changed')
            result = farming_report(ExportStore(choice.db_path, choice.account_id),
                                    days=days, timezone_name=timezone, now=time.time())
            if selected(request) != choice or db.bound_account(choice.db_path) != choice.account_id:
                raise HTTPException(409, 'selected_account_changed')
            return result

        return await asyncio.to_thread(read)
