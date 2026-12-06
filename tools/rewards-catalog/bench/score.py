#!/usr/bin/env python3
"""Score candidate files against hand-checked rules in bench/expected.json.

    python3 tools/rewards-catalog/bench/score.py cache/candidates        # the current candidates
    python3 tools/rewards-catalog/bench/score.py some/other/dir          # any folder of <card id>.json files

A rule matches an expected rule when its categories, selection, rate and every other field the expectation
names all agree (PIPELINE.md, "The accuracy benchmark", lists them). Recall is expected rules found / expected
rules, leaving out the optional ones. Precision is accepted rules that match something expected, optional
ones included / accepted rules.

Only the model's reading is scored: a card whose rules are hand-entered (status "manual") is listed but not
counted, and a quarter rule read from a calendar (verified "calendar") is left out, since code wrote it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
NOT_SCORED = {"calendar"}  # rules the model didn't write


def _matches_one(expected: dict, found: dict) -> bool:
    if "categoriesAtLeast" in expected:
        if not set(expected["categoriesAtLeast"]) <= set(found["categories"]):
            return False
    elif sorted(expected["categories"]) != sorted(found["categories"]):
        return False
    if expected["selection"] != found["selection"]:
        return False
    if abs(float(expected["rate"]) - float(found["rate"])) > 1e-9:
        return False
    if expected.get("paysWith") != found.get("paysWith"):
        return False
    if "merchants" in expected:
        named = [merchant.lower() for merchant in found.get("merchants") or []]
        if not all(any(want.lower() in merchant for merchant in named) for want in expected["merchants"]):
            return False
    for field in ("capAmount", "capPeriod", "picks"):
        if field in expected and expected[field] != found.get(field):
            return False
    if "requires" in expected and sorted(expected["requires"]) != sorted(found.get("requires", [])):
        return False
    return True


def matches(expected: dict, found: dict) -> bool:
    """Whether `found` is this expected rule, as written or in one of the readings its "or" also allows."""
    base = {key: value for key, value in expected.items() if key not in ("or", "optional")}
    return any(_matches_one({**base, **alternative}, found) for alternative in [{}, *expected.get("or", [])])


def describe(rule: dict) -> str:
    what = rule.get("categories") or rule.get("categoriesAtLeast") or rule.get("merchants") or [rule["selection"]]
    return f"{'/'.join(what)} {rule['rate']}"


def score(folder: Path, expected: dict | None = None) -> dict:
    if expected is None:
        expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    totals = {"expected": 0, "found": 0, "accepted": 0, "precise": 0, "rejected": 0, "calls": 0, "seconds": 0.0, "cards": 0}
    per_card = {}
    for card_id, wanted in expected.items():
        path = folder / f"{card_id}.json"
        if not path.exists():
            per_card[card_id] = "no candidate file"
            continue
        candidate = json.loads(path.read_text(encoding="utf-8"))
        if candidate.get("status") == "manual":
            per_card[card_id] = "hand-entered: not scored"
            continue
        rules = [rule for rule in candidate.get("rules", []) if rule.get("verified") not in NOT_SCORED]
        required = [i for i, want in enumerate(wanted) if not want.get("optional")]
        hit = {i for i in required if any(matches(wanted[i], rule) for rule in rules)}
        right = [rule for rule in rules if any(matches(want, rule) for want in wanted)]
        wrong = [rule for rule in rules if not any(matches(want, rule) for want in wanted)]
        stats = candidate.get("stats") or {}
        totals["cards"] += 1
        totals["expected"] += len(required)
        totals["found"] += len(hit)
        totals["accepted"] += len(rules)
        totals["precise"] += len(right)
        totals["rejected"] += len(candidate.get("rejected", []))
        totals["calls"] += stats.get("calls", 0)
        totals["seconds"] += stats.get("seconds", 0.0)
        per_card[card_id] = {
            "status": candidate.get("status"), "recall": f"{len(hit)}/{len(required)}", "accepted": len(rules),
            "right": len(right), "calls": stats.get("calls", 0),
            "missed": [describe(wanted[i]) for i in required if i not in hit],
            "wrong": [describe(rule) for rule in wrong],
        }
    totals["seconds"] = round(totals["seconds"], 1)
    totals["recall"] = round(totals["found"] / totals["expected"], 2) if totals["expected"] else None
    totals["precision"] = round(totals["precise"] / totals["accepted"], 2) if totals["accepted"] else None
    return {"totals": totals, "cards": per_card}


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "cache" / "candidates"
    print(json.dumps(score(folder), indent=2))
