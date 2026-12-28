"""Add price tables from TheTowerSDK for the labs the wiki import does not cover.

Usage:
    npm pack thetowersdk@0.14.3 && tar xzf thetowersdk-0.14.3.tgz -C <folder>
    node tools/sdk_lab_tables.cjs <folder>/package > tables.json
    uv run python tools/import_sdk_lab_tables.py tables.json --checked 2026-12-28

A lab that already has a table keeps it. A table that skips a level, falls in price or time,
or ends at another level than the game's own list says, is not used: that lab stays unpriced.
A lab with no known unlock condition is left out.
Run it again after import_wiki_lab_tables.py, which writes only its own labs.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from concepts import REGISTRY  # noqa: E402

CATALOG = ROOT / "catalog" / "labs.v2.json"
SOURCE = "https://www.npmjs.com/package/thetowersdk"
_UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
# The unlock list spells these its own way: its words, the game's words.
_SPELLINGS = {"Gold Bot": "Golden Bot", "Amp Bot": "Amplify Bot", "Package Chance Mastery": "Package Mastery",
              "Super Crit Multi": "Super Crit Mult", "Missile ": "Missiles ", "Module Shards Cost": "Module Shard Costs",
              "Orb Boss Hit": "Orbs Boss Hit", "Swamp Rend": "Swamp Rend - Basic Enemies",
              "Swamp Rend - Basic Enemies - Additional Enemies": "Swamp Rend - Additional Enemies"}
# Not in the unlock list because every account has them. Any other lab missing there is left out.
_OPEN = {"Cash / Wave", "Health Regen", "Defense Absolute"}


def letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def seconds(text: str) -> int:
    """'27:46:00', '1144:12:17.000' or '10d 19h 11m'."""
    if match := re.fullmatch(r"(\d+):(\d\d):(\d\d)(?:\.0+)?", text):
        hours, minutes, rest = map(int, match.groups())
        return hours * 3600 + minutes * 60 + rest
    if re.fullmatch(r"(\d+[dhms]\s*)+", text):
        return sum(int(number) * _UNITS[unit] for number, unit in re.findall(r"(\d+)([dhms])", text))
    raise ValueError(f"unreadable duration: {text!r}")


def levels(rows: list[dict[str, Any]], highest: int) -> list[dict[str, int]] | None:
    # Masteries list a free level 0 for "not researched".
    found = [{"level": row["level"], "coins": round(row["cost"]), "seconds": seconds(row["duration"])}
             for row in rows if row["level"] > 0]
    rising = all(a["coins"] <= b["coins"] and a["seconds"] <= b["seconds"] for a, b in zip(found, found[1:]))
    if [row["level"] for row in found] != list(range(1, highest + 1)) or not rising or found[0]["coins"] <= 0:
        return None
    return found


def build(tables: dict[str, Any], known: list[dict[str, Any]], checked: str) -> list[dict[str, Any]]:
    """The catalog's labs, with the unpriced and missing ones filled in."""
    concepts = {letters(label): concept.concept_id for concept in REGISTRY.concepts
                if concept.domain == "labs" for label in (concept.name, *concept.aliases)}
    names = {row["slug"]: row for row in tables["research"]}
    unlocks = {}
    for name, need in tables["unlocks"].items():
        for theirs, games in _SPELLINGS.items():
            name = name.replace(theirs, games)
        if not isinstance(need, dict):  # needs an ultimate weapon: no condition the catalog can hold
            continue
        unlocks[letters(name)] = [{"tier": need["tier"], "wave": need["wave"]}]
    result = {lab["id"]: lab for lab in known}
    for lab in tables["catalog"]:
        row = names.get(tables["aliases"].get(lab["slug"], lab["slug"]))
        lab_id = concepts.get(letters(row["displayName"])) if row and row["displayName"] else None
        if lab_id is None or (result.get(lab_id) or {}).get("levels"):
            continue
        old = result.get(lab_id)
        unlock = old["unlock"] if old else [] if row["displayName"] in _OPEN else unlocks.get(letters(row["displayName"]))
        if unlock is None:
            continue
        table = levels(lab["levels"], row["levelMax"])
        result[lab_id] = {
            "id": lab_id, "name": row["displayName"], "unlock": unlock,
            "max_level": len(table) if table else None, "levels": table, "source_url": SOURCE, "checked": checked}
    return list(result.values())


def main() -> None:
    import lab_catalog  # imported here: it loads the shipped catalog at import time
    from tools.import_wiki_lab_tables import render
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tables", type=Path)
    parser.add_argument("--checked", required=True)
    args = parser.parse_args()
    payload = json.loads(CATALOG.read_text(encoding="utf-8"))
    payload["labs"] = build(json.loads(args.tables.read_text(encoding="utf-8")), payload["labs"], args.checked)
    lab_catalog.load(payload)  # never write a catalog that won't load
    CATALOG.write_text(render(payload), encoding="utf-8")
    print(len(payload["labs"]), "labs, unpriced:", [lab["id"] for lab in payload["labs"] if not lab["levels"]])


if __name__ == "__main__":
    main()
