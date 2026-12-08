#!/usr/bin/env python3
"""Score candidate files against hand-checked rules in bench/expected.json.

    python3 tools/rewards-catalog/bench/score.py cache/candidates        # the current candidates
    python3 tools/rewards-catalog/bench/score.py some/other/dir          # any folder of <card id>.json files

A rule matches an expected rule when its categories, selection, rate and every other field the expectation
names all agree (PIPELINE.md, "The accuracy benchmark", lists them). Recall is expected rules found / expected
rules, leaving out the optional ones. Precision is accepted rules that match something expected, optional
ones included / accepted rules.

Only the model's reading is scored: a candidate left from when some cards' rules were typed in by hand (status
"manual") is listed as needing extraction, not counted, and a quarter rule read from a calendar (verified
"calendar") is left out, since code wrote it.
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


def load_expected(path: Path = HERE / "expected.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


FIELD_ORDER = ("categories", "categoriesAtLeast", "merchants", "selection", "rate", "paysWith", "picks", "capAmount", "capPeriod",
               "requires", "or", "optional")


def in_order(rule: dict) -> dict:
    """A rule's fields in one order, whoever wrote it, so saving a rule unchanged changes nothing in the file."""
    return {**{key: rule[key] for key in FIELD_ORDER if key in rule}, **{key: value for key, value in rule.items() if key not in FIELD_ORDER}}


def dump_expected(expected: dict) -> str:
    """expected.json as people write it: one card a key, one rule a line (its fields in FIELD_ORDER), so a diff shows each
    rule changed."""
    cards = []
    for card_id, wanted in expected.items():
        if not wanted:
            cards.append(f"  {json.dumps(card_id)}: []")
            continue
        rules = ",\n".join(f"    {json.dumps(in_order(rule), ensure_ascii=False)}" for rule in wanted)
        cards.append(f"  {json.dumps(card_id)}: [\n{rules}\n  ]")
    return "{\n" + ",\n".join(cards) + "\n}\n"


def from_rule(rule: dict) -> dict:
    """An expected rule that a candidate's rule matches, as a person would write it: what the rule says, its
    requirements (none is a requirement too), and its cap, merchants, way of paying and picks when it has them."""
    expected = {"categories": sorted(rule["categories"]), "selection": rule["selection"], "rate": rule["rate"]}
    for field in ("capAmount", "capPeriod", "paysWith", "picks"):
        if rule.get(field) is not None:
            expected[field] = rule[field]
    if rule.get("merchants"):
        expected["merchants"] = list(rule["merchants"])
    expected["requires"] = sorted(rule.get("requires") or [])
    return expected


def reading(base: dict, rule: dict) -> dict:
    """The fields that make `rule` match `base` as another reading of it (its "or"): every field the rule's
    expectation gives differently, plus no cap, merchants or picks where the base asks for them and the rule has none."""
    other = {**{"capAmount": None, "capPeriod": None, "picks": None, "merchants": [], "paysWith": None}, **from_rule(rule)}
    if "categoriesAtLeast" in base:
        other["categoriesAtLeast"] = other.pop("categories")
    return {key: value for key, value in other.items()
            if base.get(key) != value and (key in base or value not in (None, []))}


def compare(wanted: list[dict], candidate: dict) -> dict:
    """One card's candidate against its expected rules: each expected rule with whether a rule matched it, and each of
    the model's rules with whether it matched an expected one."""
    rules = [rule for rule in candidate.get("rules", []) if rule.get("verified") not in NOT_SCORED]
    return {
        "expected": [{"rule": want, "found": any(matches(want, rule) for rule in rules)} for want in wanted],
        "rules": [{"rule": rule, "right": any(matches(want, rule) for want in wanted)} for rule in rules],
    }


def score(folder: Path, expected: dict | None = None) -> dict:
    if expected is None:
        expected = load_expected()
    totals = {"expected": 0, "found": 0, "accepted": 0, "precise": 0, "rejected": 0, "calls": 0, "seconds": 0.0, "cards": 0,
              "promptTokens": 0, "replyTokens": 0}
    per_card = {}
    for card_id, wanted in expected.items():
        path = folder / f"{card_id}.json"
        if not path.exists():
            per_card[card_id] = "no candidate file"
            continue
        candidate = json.loads(path.read_text(encoding="utf-8"))
        if candidate.get("status") == "manual":
            per_card[card_id] = "typed in by hand: extract it again"
            continue
        found = compare(wanted, candidate)
        required = [entry for entry in found["expected"] if not entry["rule"].get("optional")]
        hit = [entry for entry in required if entry["found"]]
        right = [entry for entry in found["rules"] if entry["right"]]
        stats = candidate.get("stats") or {}
        totals["cards"] += 1
        totals["expected"] += len(required)
        totals["found"] += len(hit)
        totals["accepted"] += len(found["rules"])
        totals["precise"] += len(right)
        totals["rejected"] += len(candidate.get("rejected", []))
        totals["calls"] += stats.get("calls", 0)
        totals["seconds"] += stats.get("seconds", 0.0)
        totals["promptTokens"] += stats.get("promptTokens", 0)
        totals["replyTokens"] += stats.get("replyTokens", 0)
        per_card[card_id] = {
            "status": candidate.get("status"), "recall": f"{len(hit)}/{len(required)}", "accepted": len(found["rules"]),
            "right": len(right), "calls": stats.get("calls", 0), "seconds": stats.get("seconds", 0.0),
            "missed": [describe(entry["rule"]) for entry in required if not entry["found"]],
            "wrong": [describe(entry["rule"]) for entry in found["rules"] if not entry["right"]],
        }
    totals["seconds"] = round(totals["seconds"], 1)
    totals["recall"] = round(totals["found"] / totals["expected"], 2) if totals["expected"] else None
    totals["precision"] = round(totals["precise"] / totals["accepted"], 2) if totals["accepted"] else None
    return {"totals": totals, "cards": per_card}


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "cache" / "candidates"
    print(json.dumps(score(folder), indent=2))
