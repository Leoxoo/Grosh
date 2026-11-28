#!/usr/bin/env python3
"""The publish step: write the rules a person accepted into rewards-catalog.json, the one file the app reads.

    python3 tools/rewards-catalog/pipeline/publish.py
    python3 tools/rewards-catalog/pipeline/publish.py --major 2     # start Catalog version 2.01

reads catalog-seed.json (the cards), cache/candidates/ (each card's rules), review-decisions.json (what
a person accepted), card-options.json (whether a card's bonuses add up), color-decisions.json (each card's
accepted color) and bank-colors.json (each bank's Bank color), and writes
Grosh/Resources/rewards-catalog.json, the one file the app bundles and the only copy of the catalog.

The catalog carries its Catalog version, `{"major", "minor"}`, which the app shows as 1.01, 1.02 ... 1.99, 1.100:
each publish whose catalog changed raises the minor number by one, and one that changed nothing keeps it. The major
number changes only when a person says so (`--major 2`), and the minor number then starts again at 1 (2.01).
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))
import colors  # noqa: E402
import extract  # noqa: E402
import fetch  # noqa: E402
import review  # noqa: E402

# The file the app bundles (RewardsCatalog.bundled), and the pipeline's own catalog: there is no second copy to keep current.
OUT = Path(__file__).resolve().parents[3] / "Grosh" / "Resources" / "rewards-catalog.json"
SEED = fetch.SEED
# Raised when the file's shape changes in a way an older app can't read (a field renamed or retyped).
# Adding a field doesn't need it: the app's reader ignores fields it doesn't know.
FORMAT_VERSION = 1

# What the app needs of a card and of a rule. The rest (the page's hash, whether the quote was confirmed on
# the saved page, the seed's sourceHost and verified) was for the checks and the review, which are over by now.
CARD_FIELDS = ("id", "name", "issuer", "network", "isBusiness", "annualFee", "rewardKind", "rewardProgram", "baseEarnRate",
               "discontinued", "sourceUrl")
RULE_FIELDS = ("categories", "selection", "picks", "hasOtherChoices", "rate", "unit", "capAmount", "capPeriod",
               "capUnknown", "requires", "paysWith", "validFrom", "validTo", "firstMonths", "tier", "needs", "conditions", "merchants")


def number(value):
    """3.0 is written 3, so a model that says 3.0 doesn't change the file."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


# What a rule always says. Every other field is left out when it is null, false or empty, and the app reads a missing one as
# that (CatalogRule.init(from:)), so most rules are a few lines.
ALWAYS = ("categories", "selection", "rate", "unit")


def published_rule(rule: dict) -> dict:
    published = {field: rule.get(field) for field in RULE_FIELDS}
    for field in review.SET_FIELDS:
        published[field] = sorted(published[field] or [])
    published["merchants"] = sorted(published["merchants"] or [])
    published["rate"], published["capAmount"] = number(published["rate"]), number(published["capAmount"])
    published = {field: value for field, value in published.items()
                 if field in ALWAYS or not (value is None or value is False or value == [])}  # 0 is a value, and `0 == False`
    published["evidence"] = {"quote": rule["evidence"]["quote"], "url": rule["evidence"]["url"]}
    return published


def lost_rules(old: dict, candidate: dict, entries: list, decisions: dict) -> list[dict]:
    """The rules `old` (a card's published entry) would lose if it were rebuilt from `candidate`: each published rule that
    is neither still accepted (in `entries`), nor one a person rejected, nor replaced by a new accepted rule. A reworded
    quote is another rule (review.rule_key hashes it), so until the new wording is accepted, the old rule is lost.
    A page that failed or went to the wrong card has no rules, so it loses them all."""
    def text(rule):
        return json.dumps(published_rule(rule), sort_keys=True)
    now = {text(rule) for rule, _ in entries}
    rejected = {text(row["rule"]) for row in review.card_review(candidate, decisions)["rules"] if row["decision"] == "reject"}
    lost = [rule for rule in old.get("rules", []) if text(rule) not in now | rejected]
    new = len(now - {text(rule) for rule in old.get("rules", [])})  # accepted rules the old entry didn't have: they take a lost one's place
    return lost if candidate.get("status") in ("failed", "wrong-page") or len(lost) > new else []


def catalog(cards: list[dict], candidates: dict[str, dict], decisions: dict, previous: dict | None, today: str,
            options: dict | None = None, kept: list | None = None, color_decisions: dict | None = None,
            bank_colors: dict | None = None, major: int | None = None) -> dict:
    """The catalog the app reads: every seed card a person accepted at least one rule on, with only those
    rules, and its options (review.CARD_OPTIONS, off unless `options` turns them on). `previous` is the catalog published last time, or None.

    A failed run never deletes a published card. A card with no candidate (cache/ isn't committed, so a fresh clone has
    none) keeps its last published entry, even when a person has added a rule since: that rule waits for a candidate to publish
    beside the rest. So does a card whose candidate would lose a published rule that no person
    rejected and no new accepted rule replaces (`lost_rules`): the page redirected up to a listing ("wrong-page"), the
    fetch or extraction "failed", or the model reworded a quote, which makes the rule a new one that waits for review.
    Each such card is added to `kept` as
    {"id", "status", "lost"} (the rules it would have lost, as published), so publish can say what it held back.
    To drop a published rule on purpose, Reject it: a rejected rule is not lost.

    Its `catalogVersion` is `previous`'s if nothing changed, its minor number plus one if something did, or `major`.01
    when a person starts a new major number (catalog_version). The first catalog to carry one is 1.01.

    Each card carries the `color` a person accepted for it (colors.accepted_color), on a kept entry too, and none
    without one. `bankColors` holds the Bank color of each bank that has a card in it (ADR-0017)."""
    before = {card["id"]: card for card in (previous or {}).get("cards", [])}
    published = []
    for card in sorted(cards, key=lambda c: c["id"]):
        shown = candidates.get(card["id"]) or review.empty_candidate(card["id"])
        entries = review.accepted_entries(shown, decisions)
        lost = lost_rules(before[card["id"]], shown, entries, decisions) if card["id"] in before else []
        if lost:
            published.append(before[card["id"]])
            if kept is not None and card["id"] in candidates:  # no candidate is the usual state of a fresh clone: nothing to report
                kept.append({"id": card["id"], "status": shown.get("status"), "lost": lost})
            continue
        if not entries:  # nobody has checked this card, so its seed facts aren't ours to ship
            continue
        published.append({
            **{field: card[field] for field in CARD_FIELDS},
            "verifiedAt": max(day for _, day in entries),
            "cardConditions": sorted(shown.get("cardConditions") or before.get(card["id"], {}).get("cardConditions", [])),
            **{name: bool((options or {}).get(card["id"], {}).get(name)) for name in review.CARD_OPTIONS},
            "rules": sorted((published_rule(r) for r, _ in entries), key=lambda r: json.dumps(r, sort_keys=True)),
        })
    published = [with_color(entry, color_decisions or {}) for entry in published]
    banks = {entry["issuer"] for entry in published}
    shown_banks = {bank: color for bank, color in (bank_colors or {}).items() if bank in banks}
    # The date says when the catalog last changed, so a rerun that changes nothing else keeps it.
    unchanged = bool(previous and previous.get("formatVersion") == FORMAT_VERSION and previous.get("cards") == published
                     and previous.get("bankColors", {}) == shown_banks)
    version = catalog_version((previous or {}).get("catalogVersion"), unchanged, major)
    unchanged = unchanged and major is None
    document = {"formatVersion": FORMAT_VERSION, "catalogVersion": version,
                "publishedAt": previous["publishedAt"] if unchanged else today, "cards": published}
    return {**document, "bankColors": shown_banks} if shown_banks else document


def catalog_version(previous: dict | None, unchanged: bool, major: int | None = None) -> dict:
    """The Catalog version to publish after `previous`: the same when nothing changed, the minor number plus one when
    something did, and `major`.01 when a person starts a new major number, which must be above the one before.
    A catalog with no version yet starts at 1.01, whether or not it changed."""
    if major is not None:
        if major < 1 or (previous and major <= previous["major"]):
            raise ValueError(f"The major number must go up: the catalog is at {version_text(previous)}")
        return {"major": major, "minor": 1}
    if not previous:
        return {"major": 1, "minor": 1}
    return dict(previous) if unchanged else {"major": previous["major"], "minor": previous["minor"] + 1}


def version_text(version: dict | None) -> str:
    """A Catalog version as people read it: 1.01, 1.99, 1.100, 2.01."""
    return f"{version['major']}.{version['minor']:02d}" if version else "none"


def with_color(entry: dict, color_decisions: dict) -> dict:
    """`entry` with the color a person accepted for its card, or without any."""
    entry = {field: value for field, value in entry.items() if field != "color"}
    color = colors.accepted_color(entry["id"], color_decisions)
    return {**entry, "color": color} if color else entry


# Where publish reads and writes: the seed, the candidates, the decisions, the card options and the catalog. ui.Paths has the same
# fields, for the web page's own (test) folders.
PATHS = SimpleNamespace(seed=SEED, candidates=extract.CANDIDATES, decisions=review.DECISIONS, options=review.OPTIONS, catalog=OUT,
                        color_decisions=colors.DECISIONS, bank_colors=colors.BANK_COLORS)


def publish(paths=PATHS, today: str = "", kept: list | None = None, major: int | None = None) -> dict:
    """Build the catalog from the files in `paths` and write it to `paths.catalog` (fetch.write_json: keys sorted,
    so equal catalogs are equal bytes). Returns what was written. The cards it held back (see `catalog`) are added to `kept`."""
    cards = fetch.read_json(paths.seed, {"cards": []})["cards"]
    found = {path.stem: fetch.read_json(path, None) for path in sorted(paths.candidates.glob("*.json"))}
    document = catalog(cards, found, review.load_decisions(paths.decisions), fetch.read_json(paths.catalog, None),
                       today or date.today().isoformat(), review.load_options(paths.options), kept,
                       colors.load_decisions(paths.color_decisions), colors.load_bank_colors(paths.bank_colors), major)
    fetch.write_json(paths.catalog, document)
    return document


def held_back(kept: list) -> str:
    """What to tell the person about the cards publish left as they were, one line each, or "" if there were none."""
    return "".join(f"Kept {card['id']} as published ({card['status'] or 'no status'}): the new candidate would lose "
                   f"{len(card['lost'])} published rule(s), e.g. {card['lost'][0]['evidence']['quote'][:80]!r}. "
                   "Fix the page or the review, or Reject a rule to drop it.\n" for card in kept)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the accepted rules to rewards-catalog.json.")
    parser.add_argument("--major", type=int, help="start a new major Catalog version (2 makes it 2.01)")
    args = parser.parse_args()
    kept = []
    try:
        document = publish(kept=kept, major=args.major)
    except ValueError as problem:
        sys.exit(str(problem))
    rules = sum(len(card["rules"]) for card in document["cards"])
    print(f"Wrote Catalog version {version_text(document['catalogVersion'])}: {len(document['cards'])} cards and "
          f"{rules} accepted rules to {OUT}")
    print(held_back(kept), end="")


if __name__ == "__main__":
    main()
