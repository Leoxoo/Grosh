#!/usr/bin/env python3
"""OpenCard (opencardai.com) as a second opinion on our rules: fetch its public card records, match its cards to ours,
and read its earning rates as rules, so the review can show where the two disagree and the benchmark can score it.

    python3 tools/rewards-catalog/pipeline/opencard.py            # fetch the records OpenCard updated since we read them
    python3 tools/rewards-catalog/pipeline/opencard.py --force    # fetch them all again

OpenCard's public card data is licensed CC BY 4.0 ("Data: OpenCard (opencardai.com), CC BY 4.0"). It is only compared
here, never published in the catalog; if any of it ever is, the app must credit OpenCard and link to it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import extract  # noqa: E402
import fetch  # noqa: E402

ROOT = Path(__file__).parent.parent
CACHE = ROOT / "cache" / "opencard"  # <their id>.json: each card's record as the API gave it
INDEX = CACHE / "index.json"  # {"fetchedAt": …, "ids": [...], "lastmod": {their id: the sitemap's date}}
ID_OVERRIDES = ROOT / "inputs" / "opencard-ids.json"  # our id → their id, or null for "they don't have it"
ORIGIN = "https://opencardai.com"
ATTRIBUTION = "Data: OpenCard (opencardai.com), CC BY 4.0"
MAX_AGE_SECONDS = 24 * 3600  # "Please cache public API responses and keep request rates modest" (their developers page)
_CARD_URL = re.compile(r"<url>\s*<loc>https://opencardai\.com/en/cards/([a-z0-9-]+)</loc>(.*?)</url>", re.S)


def card_ids_from_sitemap(xml: str) -> list[str]:
    """Their card ids, from the card pages their sitemap lists (the API lists at most 50 cards and can't page)."""
    return sorted(set(re.findall(r"<loc>https://opencardai\.com/en/cards/([a-z0-9-]+)</loc>", xml)))


def card_dates_from_sitemap(xml: str) -> dict[str, str]:
    """Each card's date in their sitemap (`<lastmod>`), by their id. It is when OpenCard last updated the card's record
    (its `last_updated`), so the sitemap alone says which records changed."""
    return {card_id: found.group(1) for card_id, rest in _CARD_URL.findall(xml) if (found := re.search(r"<lastmod>([^<]+)</lastmod>", rest))}


def _moment(text: object) -> datetime | None:
    """A date or date and time as they write them ("2026-12-05", "2026-12-05T00:00:00.000Z", "2026-06-30T20:55:00.000-07:00"),
    in UTC; a date alone is its midnight in UTC. None if it can't be read."""
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        moment = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def dated_after(lastmod: str, record: dict) -> bool:
    """Whether the sitemap dates a card after the record we have of it: OpenCard updated it since we read it. A date
    that can't be read says yes, so a record is never kept on a guess."""
    listed, ours = _moment(lastmod), _moment(record.get("last_updated"))
    return listed is None or ours is None or listed > ours


def _get_text(url: str, throttle: fetch.Throttle, get=fetch.http_get) -> str:
    throttle.wait("opencardai.com")
    response = get(url, {"User-Agent": fetch.USER_AGENT})
    if response.status != 200:
        raise OSError(f"{url} answered HTTP {response.status}")
    return fetch.decode(response)


def fetch_all(force: bool = False, throttle: fetch.Throttle | None = None, now=time.time, cache: Path = CACHE,
              get=fetch.http_get, stopped=lambda: False, started=lambda total: None, done_one=lambda card_id, status, detail: None) -> dict:
    """Fetch into `cache` the records of the cards their sitemap lists that OpenCard updated since we read them (the
    sitemap's date is after the record's `last_updated`), and those we haven't read; every record with `force`. A card
    the sitemap gives no date is read again after a day. `stopped` ends it early, and `started` and `done_one` follow it
    (the page's job). Returns {"fetched": n, "kept": n, "failed": {id: why}, "updated": [ids whose record is new or
    says OpenCard updated it]}."""
    throttle = throttle or fetch.Throttle()
    robots = fetch.Robots(get, throttle)
    if not robots.allowed(f"{ORIGIN}/api/public/cards/x"):
        raise OSError(robots.problems.get(ORIGIN) or "opencardai.com's robots.txt doesn't let us read its API")
    sitemap = _get_text(f"{ORIGIN}/sitemap.xml", throttle, get)
    ids, dates = card_ids_from_sitemap(sitemap), card_dates_from_sitemap(sitemap)
    if not ids:
        raise OSError("opencardai.com's sitemap lists no cards")
    started(len(ids))
    done = {"fetched": 0, "kept": 0, "failed": {}, "updated": []}
    for card_id in ids:
        if stopped():
            break
        path = cache / f"{card_id}.json"
        before = fetch.read_json(path, None)
        if not force and before is not None:
            current = not dated_after(dates[card_id], before) if card_id in dates else now() - path.stat().st_mtime < MAX_AGE_SECONDS
            if current:
                done["kept"] += 1
                done_one(card_id, "kept", "")
                continue
        try:
            record = json.loads(_get_text(f"{ORIGIN}/api/public/cards/{card_id}", throttle, get))["card"]
        except (OSError, ValueError, KeyError, TypeError) as problem:
            done["failed"][card_id] = str(problem)
            done_one(card_id, "failed", str(problem))
            continue
        fetch.write_json(path, record)
        done["fetched"] += 1
        updated = before is None or record.get("last_updated") != before.get("last_updated")
        if updated:
            done["updated"].append(card_id)
        done_one(card_id, "updated" if updated else "fetched", record.get("last_updated") or "")
    fetch.write_json(cache / INDEX.name, {"fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now())), "ids": ids, "lastmod": dates})
    return done


def updated_after(record: dict, read_at: str | None) -> str | None:
    """The day OpenCard updated a card (its `last_updated`) when that was after we last asked for our own page for the card
    (`read_at`, fetch.read_dates): a reason to read it again, as the issuer may have changed it. Both are compared as moments,
    whatever their time zones; a date alone is its midnight in UTC. None when it wasn't, or the record has no date. A page
    never asked for here (`read_at` None) counts as read before any update."""
    updated = _moment(record.get("last_updated"))
    if updated is None:
        return None
    read = _moment(read_at)
    return updated.date().isoformat() if read is None or updated > read else None


def summary_line(done: dict) -> str:
    """What a fetch_all run did, in one line, with OpenCard's credit."""
    return (f"OpenCard: {len(done['updated'])} updated, {done['fetched']} fetched, {done['kept']} unchanged, "
            f"{len(done['failed'])} failed. {ATTRIBUTION}.")


def load_records(cache: Path = CACHE) -> dict[str, dict]:
    """Every cached record of a card their sitemap still lists, by their id."""
    listed = set(fetch.read_json(cache / INDEX.name, {}).get("ids") or [])
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(cache.glob("*.json"))
            if path.name != INDEX.name and (not listed or path.stem in listed)}


# --- Which of their cards is which of ours ---------------------------------------------------------------------------

# Words in a card's name that say nothing about which card it is: the network, the issuer's marks, "card".
NAME_NOISE = {"card", "credit", "the", "from", "visa", "signature", "infinite", "mastercard", "world", "american", "express",
              "amex", "r", "tm", "sm", "of", "and", "by", "a", "an", "for", "n", "na"}
# Words that tell cards apart only a little: "Savor" is "Capital One Savor Cash Rewards Credit Card" to them.
WEAK_WORDS = {"cash", "rewards", "back", "points", "miles"}
WEAK = 0.25
ISSUER_ALIASES = {"american express": "amex", "amex": "amex", "bank of america": "boa", "boa": "boa", "u.s. bank": "usbank",
                  "us bank": "usbank", "capital one": "capitalone", "wells fargo": "wellsfargo", "citi": "citi", "citibank": "citi",
                  "synchrony": "synchrony", "synchrony bank": "synchrony", "comenity": "comenity", "comenity capital bank": "comenity",
                  "bread financial": "comenity", "goldman sachs": "goldman", "navy federal": "navyfederal",
                  "navy federal credit union": "navyfederal", "column": "column", "column n.a.": "column"}
MATCH_AT = 0.6  # the least weighted share of words two names must have in common to be the same card


def issuer_key(issuer: str) -> str:
    """One name per issuer: "TD Bank, N.A." and "TD Bank USA, N.A." are TD; "PNC Bank" is PNC."""
    plain = re.sub(r"\s+", " ", re.sub(r"[®™℠,]", "", (issuer or "").lower())).strip()
    if plain in ISSUER_ALIASES:
        return ISSUER_ALIASES[plain]
    plain = re.sub(r"(?<!\w)(n\.a\.?|usa|bank|credit union|national association|financial)(?!\w)", " ", plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    return ISSUER_ALIASES.get(plain, plain)


def name_words(name: str, issuer: str = "") -> frozenset[str]:
    text = re.sub(r"[®™℠]", " ", name.lower()).replace("'", "").replace("’", "")
    words = set(re.findall(r"[a-z0-9]+", text))
    return frozenset(words - NAME_NOISE - set(re.findall(r"[a-z0-9]+", issuer.lower())))


def _weight(words) -> float:
    return sum(WEAK if word in WEAK_WORDS else 1.0 for word in words)


def likeness(a: frozenset[str], b: frozenset[str]) -> float:
    """The weighted share of their words two names have in common, 0 to 1."""
    union = _weight(a | b)
    return _weight(a & b) / union if union else 0.0


def _business(record: dict, their_id: str) -> bool:
    return "business" in (record.get("tags") or []) or bool({"biz", "business"} & set(their_id.split("-")))


def match_cards(ours: list[dict], theirs: dict[str, dict], overrides: dict[str, str | None] | None = None) -> dict[str, str]:
    """Our card id → their card id, for the cards both have. Cards of the same issuer, business with business, pair up by
    the words of their names, closest pairs first, at MATCH_AT or closer; inputs/opencard-ids.json sets a pair by hand,
    and null there says they don't have the card."""
    overrides = overrides or {}
    matched = {our_id: their_id for our_id, their_id in overrides.items() if their_id}
    taken = set(matched.values())
    theirs_words = {their_id: name_words(record.get("name", ""), record.get("issuer", "")) for their_id, record in theirs.items()}
    pairs = []
    for card in ours:
        if card["id"] in overrides:
            continue
        mine = name_words(card["name"], card["issuer"])
        for their_id, record in theirs.items():
            if their_id in taken or issuer_key(record.get("issuer", "")) != issuer_key(card["issuer"]):
                continue
            if bool(card.get("isBusiness")) != _business(record, their_id):
                continue
            close = likeness(mine, theirs_words[their_id])
            if close >= MATCH_AT:
                pairs.append((close, card["id"], their_id))
    for _, our_id, their_id in sorted(pairs, key=lambda pair: (-pair[0], pair[1], pair[2])):
        if our_id not in matched and their_id not in taken:
            matched[our_id] = their_id
            taken.add(their_id)
    return matched


def load_overrides(path: Path = ID_OVERRIDES) -> dict[str, str | None]:
    return fetch.read_json(path, {})


# --- Their earning rates as our rules -------------------------------------------------------------------------------

# Words their category names use that ours don't (theirs are free text: "U.S. Supermarkets", "Airfare", "Office supply").
EXTRA_WORDS = {"airlines": ("airfare", "flights"), "travel": ("car rental", "cruise"), "online-shopping": ("online retail",)}
BASE_WORDS = ("other", "all purchases", "everything", "everywhere", "default", "daily cash", "all eligible purchases")
_CAP = re.compile(r"(?:up to|first|on up to|maximum of|max)\s*\$([\d,.]+)\s*(k)?\b(?![^.;]*cash back)[^.;$]{0,40}?(?:per|a|each|/|in a|every)\s*"
                  r"(?:calendar\s*)?(year|quarter|month|billing cycle)", re.IGNORECASE)
_CAP_SHORT = re.compile(r"\$([\d,.]+)\s*(k)?\s*/\s*(year|quarter|month)", re.IGNORECASE)


def _categories_in(text: str) -> list[str]:
    norm = extract.normalize(text)
    found = [name for name, words in extract.CATEGORIES.items()
             if name != "everything-else" and extract.mentions(norm, (*words, *EXTRA_WORDS.get(name, ())))]
    if "travel" in found and "car-rentals" in found and not extract.mentions(
            norm, tuple(w for w in (*extract.CATEGORIES["travel"], *EXTRA_WORDS["travel"]) if w not in extract.CATEGORIES["car-rentals"])):
        found.remove("travel")  # car rentals have their own category (a person added it): "car rental" alone isn't travel
    if "travel" in found and len(found) > 1 and not extract.mentions(norm, extract.CATEGORIES["travel"]):
        found.remove("travel")  # "car rentals" named beside hotels is that, not travel in general
    return found


def _cap(notes: str) -> tuple[float | None, str | None]:
    found = _CAP.search(notes) or _CAP_SHORT.search(notes)
    if not found:
        return None, None
    amount = float(found.group(1).replace(",", "").rstrip(".")) * (1000 if found.group(2) else 1)
    period = found.group(3).lower()
    return amount, "cycle" if period == "billing cycle" else period


# Words of a card's name that aren't a brand: "Hilton" in "Hilton Honors" is the hotel chain, "Honors" is not.
NOT_BRANDS = {"honors", "rewards", "premier", "preferred", "plus", "business", "gold", "platinum", "blue", "everyday", "cash",
              "one", "select", "reserve", "elite", "secured", "student", "students", "travel", "miles", "points", "biz", "unlimited",
              "customized", "advantage", "anywhere", "double", "active", "card", "it", "x"}
ISSUER_SHORT = {"bofa", "amex", "citi", "chase", "capital", "discover", "wells", "barclays"}


def _brand(category: str, card_name: str, issuer: str) -> str | None:
    """The brand a rate is for, when its category names one from the card's own name ("Hilton Hotels" on the Hilton Honors card)."""
    for word in name_words(card_name, issuer) - NOT_BRANDS:
        found = re.search(rf"\b{re.escape(word)}\b", category, re.IGNORECASE)
        if found and word not in ISSUER_SHORT:
            return found.group(0)
    return None


def rules_of(row: dict, card_name: str = "", issuer: str = "") -> list[dict]:
    """One of their earning rates as our rules, read from its category name and notes as well as text allows: the
    categories it names (one rule each, as ours are written), or the brand or issuer service it's for; who picks the
    categories; its cap; and what it requires."""
    category, notes = row.get("category") or "", " ".join(filter(None, (row.get("notes"), row.get("description"))))
    norm, both = extract.normalize(category), extract.normalize(f"{category} {notes}")
    issuer_words = set(re.findall(r"[a-z]+", issuer.lower())) | ISSUER_SHORT
    names_issuer = any(re.search(rf"\b{word}\b", norm) for word in issuer_words) or ".com" in norm
    requires = {tag for tag, words in extract.REQUIRES.items() if tag != extract.TIER_BOOST and extract.mentions(both, words)}
    # "Earn 5x on Chase Travel purchases", "car rentals through AmexTravel.com": booked with the issuer
    if re.search(rf"\b({'|'.join(map(re.escape, sorted(issuer_words)))}) ?travel\b", both) or re.search(r"\bthrough [^.;]{0,30}(\.com|travel app|portal)", both):
        requires.add("issuer-booking")
    if "directly" in both:  # "booked through AmexTravel.com or directly with airlines": either way earns it
        requires.discard("issuer-booking")
    merchants: list[str] = []
    brand = _brand(category, card_name, issuer)
    if names_issuer and "travel" in norm:  # "Chase Travel", "CitiTravel.com", "BofA Travel Center": travel booked with the issuer
        categories, requires = ["travel"], requires | {"issuer-booking"}
    elif names_issuer:  # "Capital One Entertainment": the issuer's own service
        categories, merchants = [], [category]
    elif brand:
        categories, merchants = [], [brand]
    else:
        merchants = [found] if (found := _brand(notes, card_name, issuer)) else []  # "Hotels: at Hilton properties"
        categories = _categories_in(category) or (["everything-else"] if extract.mentions(norm, BASE_WORDS) else [])
        if not categories and extract.mentions(norm, ("categor",)):
            categories = _categories_in(notes)
        if not categories and not merchants:
            merchants = [category]
    if {"groceries", "online-shopping"} <= set(categories) and not extract.mentions(norm, ("online shopping", "online retail")):
        categories.remove("online-shopping")  # "online groceries" are groceries
    selection = ("rotating" if extract.mentions(both, extract.ROTATING_WORDS) or "each quarter you activate" in both
                 else "top-spend" if extract.mentions(both, ("top eligible", "highest eligible", "top spend", "biggest spending"))
                 else "choose" if extract.mentions(both, ("choice", "choose", "chosen", "you pick", "select a category"))
                 else "fixed")
    if selection == "rotating":
        categories, merchants = [], []
    elif selection != "fixed" and merchants == [category]:
        merchants = []  # "Two chosen Cash+ categories" names no merchant
    if "everything-else" in categories and len(categories) > 1:
        categories.remove("everything-else")
    cap_amount, cap_period = _cap(f"{category} {notes}")
    rule = {"selection": selection, "rate": float(row["rate"]), "requires": sorted(requires), "capAmount": cap_amount,
            "capPeriod": cap_period, "paysWith": None, "picks": None, "merchants": merchants,
            "quote": f"{category}: {notes}".strip(": "), "verified": "opencard"}
    if selection == "fixed" and len(categories) > 1:
        return [{"categories": [name], **rule} for name in categories]
    return [{"categories": categories, **rule}]


def candidate_of(record: dict) -> dict:
    """Their record as a candidate file, so the benchmark scores it like a run and the review can set it beside ours."""
    rows = [row for row in record.get("earning_rates") or [] if isinstance(row.get("rate"), (int, float)) and row["rate"] > 0]
    per_row = [rules_of(row, record.get("name", ""), record.get("issuer", "")) for row in rows]
    cash = "cash-back" in (record.get("tags") or []) or "cash" in ((record.get("welcome_offer") or {}).get("point_program") or "").lower()
    for rules in per_row:  # every field a rule of ours has, so the pages show theirs the same way; the quote is on their card's page
        for rule in rules:
            rule.update({**extract.RULE_DEFAULTS, **rule, "unit": "percent" if cash else "per-dollar",
                         "evidence": {"quote": rule["quote"], "url": record.get("url")}})
    return {"status": "ok", "model": "opencardai.com", "source": record.get("url"), "lastVerified": record.get("last_verified"),
            "rules": [rule for rules in per_row for rule in rules], "rejected": [], "stats": None,
            "opencard": {"id": record.get("card_id"), "name": record.get("name"), "url": record.get("url"), "rows": rows,
                         "rules": per_row, "lastVerified": record.get("last_verified"),
                         "sources": [source.get("url") for source in record.get("sources") or []]}}


# --- Theirs beside ours -------------------------------------------------------------------------------------------

def same_rate(theirs: dict, ours: dict) -> bool:
    """Whether two rules give the same rate for the same thing, loosely: the same rate on at least one shared category, or
    both the base rate, or both on no fixed category (a rotating or picked bonus, or a merchant's own rate). Their rules
    carry no caps or requirements we could trust, so only what both always say is compared."""
    if abs(float(theirs["rate"]) - float(ours["rate"])) > 0.01:
        return False
    if set(theirs["categories"]) & set(ours.get("categories") or []):
        return True
    if theirs["selection"] != "fixed" or ours.get("selection", "fixed") != "fixed":
        return theirs["selection"] == ours.get("selection") or not theirs["categories"] or not ours.get("categories")
    return not theirs["categories"] and not ours.get("categories")


def side_by_side(record: dict, our_rules: list[dict]) -> dict:
    """Their card beside our rules for it: each of their rates and whether one of ours says it, and each of our rates
    they don't list."""
    theirs = candidate_of(record)
    rows = [{"category": row.get("category"), "rate": row["rate"], "notes": " ".join(filter(None, (row.get("notes"), row.get("description")))),
             "rules": rules, "agrees": all(any(same_rate(rule, ours) for ours in our_rules) for rule in rules)}
            for row, rules in zip(theirs["opencard"]["rows"], theirs["opencard"]["rules"])]
    only_ours = [ours for ours in our_rules if not any(same_rate(rule, ours) for rule in theirs["rules"])]
    return {**{key: theirs["opencard"][key] for key in ("id", "name", "url", "lastVerified", "sources")}, "rows": rows,
            "onlyOurs": only_ours, "differs": sum(not row["agrees"] for row in rows) + len(only_ours), "attribution": ATTRIBUTION}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="fetch every record again, even those OpenCard hasn't updated")
    args = parser.parse_args(argv)
    try:
        done = fetch_all(force=args.force, done_one=lambda card_id, status, detail: print(f"{status:8} {card_id}  {detail}".rstrip(), flush=True))
    except OSError as problem:
        print(f"Couldn't read OpenCard: {problem}", file=sys.stderr)
        return 1
    print(summary_line(done))
    return 1 if done["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
