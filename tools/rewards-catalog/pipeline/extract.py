#!/usr/bin/env python3
"""Propose each card's reward rules by asking a local model to read its cached page.

    python3 tools/rewards-catalog/pipeline/extract.py --only capital-one-savor
    python3 tools/rewards-catalog/pipeline/extract.py --issuer "capital one" --limit 5
    python3 tools/rewards-catalog/pipeline/extract.py            # every card with a fetched page

Needs a server that speaks the OpenAI chat completions API: LM Studio (Developer tab, Start
Server), OpenAI itself, vLLM, or any other. Settings come from what the web page (ui.py) last
saved, and flags override them: --base-url, --model, --max-tokens, --timeout, --extra-body,
--prompt-suffix, --response-mode, --token-field, --temperature. The API key (a bearer token) comes
from the LLM_API_KEY environment variable or the page's saved settings, never from a flag, so it
stays out of your shell history and process list.

For each card it reads cache/<id>/latest.txt (written by fetch.py), asks the model for
rules in chunks, and writes cache/candidates/<id>.json. The model only PROPOSES. A rule
is kept only if validate_rule can check it against the page without trusting the model:
its quote must appear on the page word for word, and the rate (and any cap) must appear
inside that quote. Anything else is listed under "rejected" with the reason, never fixed.

A card whose page doesn't name the card is "wrong-page" and gets no rules: Amex's state
holds many cards' marketing, and a redirect can land on a different card's page. On a page
that describes several cards, a rule whose quote names another card, sits only under
another card's heading, or states its rate in the unit the page doesn't use for this card's
rates, is rejected too (CardPage).

Every card's rules are read by the model from its page: none are typed in by hand.

Re-running skips a card whose page, model and prompt are unchanged.

Afterwards it reads the colors of the cards it chose that have no accepted color (colors.py), as the review page's
Extract does.
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import fetch  # noqa: E402
import quarters  # noqa: E402

CANDIDATES = fetch.CACHE / "candidates"
SAVED_SETTINGS = fetch.CACHE / "ui-settings.json"
PROMPT_VERSION = "12"
DEFAULT_URL = "http://localhost:1234/v1"
DEFAULT_MODEL = "k2-horizon-7b-uno-uncensored"
# A reasoning model "thinks" before it answers and can spend a small reply limit on that alone (the first
# real run did: 3,000 tokens of reasoning, no answer), so the limit is generous and the wait long.
DEFAULT_MAX_TOKENS = 8000
DEFAULT_TIMEOUT = 600
CHUNK_CHARS = 12_000
CHUNK_OVERLAP_LINES = 3
RETRY_CHUNK_CHARS = 1_500  # a part the model returned no rules for is asked again in pieces this size
MAX_RATE = 10
MAX_CONDITIONS = 5
MAX_CARD_CONDITIONS = 8
MAX_CONDITION_CHARS = 400
MAX_QUOTE_CHARS = 600  # a rate's sentence (or two: a base rate and its boost), not the page around it
ATTEMPTS_PER_CHUNK = 2

# The catalog's fixed categories (PIPELINE.md), the one table of them: how each reads in the app and on the page (`label`), what
# it covers (`help`, which the model is shown), and the words a quote about it would use (`words`). A quote that uses none of
# them is filed under the wrong category. Brand names (Lyft, Netflix, Amazon...) are deliberately not words: a rate at one named
# company is not a category rate, and the catalog skips it. The ids are the app's RewardCategory.fixed
# (Grosh/Domain/Rewards/RewardCategory.swift); tests/test_extract.py reads that file and fails if the two lists differ.
# The app owns which of the user's own categories each one stands for (RewardsPrefill.defaultNames).
CATEGORY_TABLE = {
    "dining": {
        "label": "Dining",
        "help": "restaurants, takeout, delivery, bars",
        "words": ("dining", "restaurant", "takeout", "take out", "food", "bars", "eating out"),
    },
    "groceries": {
        "label": "Groceries",
        "help": "grocery stores and supermarkets",
        "words": ("grocer", "supermarket", "food at home"),
    },
    "gas": {
        "label": "Gas",
        "help": "gas stations and fuel",
        "words": ("gas", "fuel", "service station"),
    },
    "ev-charging": {
        "label": "EV charging",
        "help": "electric vehicle charging stations",
        "words": ("ev charging", "electric vehicle charging", "charging station", "ev charg"),
    },
    "travel": {
        "label": "Travel",
        "help": "travel in general (car rentals, cruises, travel booked through the issuer); use airlines or hotels when the rate is only for those",
        "words": ("travel", "rental car", "car rental", "cruise", "vacation", "trip", "airport"),
    },
    "airlines": {
        "label": "Airlines",
        "help": "airline tickets bought from the airline",
        "words": ("airline", "flight", "airfare", "air travel"),
    },
    "hotels": {
        "label": "Hotels",
        "help": "hotel stays",
        "words": ("hotel", "lodging", "resort", "motel"),
    },
    "transit": {
        "label": "Transit",
        "help": "rideshare, taxis, trains, buses, parking, tolls",
        "words": ("transit", "rideshare", "ride share", "ride-hailing", "taxi", "train", "buses", "parking", "toll", "commut"),
    },
    "streaming": {
        "label": "Streaming",
        "help": "streaming services",
        "words": ("streaming",),
    },
    "entertainment": {
        "label": "Entertainment",
        "help": "movies, concerts, theater, sporting events, amusement parks",
        "words": ("entertainment", "movie", "theater", "theatre", "concert", "sporting event", "amusement park"),
    },
    "drugstores": {
        "label": "Drugstores",
        "help": "drugstores and pharmacies",
        "words": ("drugstore", "drug store", "pharmac"),
    },
    "online-shopping": {
        "label": "Online shopping",
        "help": "online shopping and online retail",
        "words": ("online", "e-commerce", "internet retail"),
    },
    "home-improvement": {
        "label": "Home improvement",
        "help": "home improvement and hardware stores",
        "words": ("home improvement", "hardware store"),
    },
    "fitness": {
        "label": "Fitness",
        "help": "gyms and fitness clubs",
        "words": ("fitness", "gym", "health club"),
    },
    "phone-internet": {
        "label": "Phone & internet",
        "help": "phone, wireless, internet and cable bills",
        "words": ("phone", "wireless", "cable", "internet", "cell"),
    },
    "utilities": {
        "label": "Utilities",
        "help": "electricity, water, gas and trash bills",
        "words": ("utilit", "electricity", "electric bill", "electric compan", "water bill", "trash"),
    },
    "wholesale-clubs": {
        "label": "Wholesale clubs",
        "help": "wholesale and warehouse clubs",
        "words": ("wholesale club", "warehouse club", "wholesale"),
    },
    "department-stores": {
        "label": "Department stores",
        "help": "department stores",
        "words": ("department store",),
    },
    "everything-else": {
        "label": "Everything else",
        "help": "the base rate on all other purchases",
        "words": ("all other", "everything else", "other purchase", "other eligible", "every purchase", "every $1", "every dollar", "all purchase", "all eligible", "everywhere", "each purchase", "all your purchase", "on all", "on every"),
    },
}
CATEGORIES = {name: row["words"] for name, row in CATEGORY_TABLE.items()}
CATEGORY_HELP = {name: row["help"] for name, row in CATEGORY_TABLE.items()}
CATEGORY_LABELS = {name: row["label"] for name, row in CATEGORY_TABLE.items()}
# Travel covers airlines and hotels: a quote naming travel with either is about travel.
TRAVEL_FAMILY = {"travel", "airlines", "hotels"}

PERIOD_WORDS = {"month": ("month",), "quarter": ("quarter",), "year": ("year", "annual"),
                "cycle": ("billing cycle", "statement period", "each cycle")}

# Who decides which categories earn a rate. "fixed": the rate always applies to its one category.
# "choose": the cardholder picks (Bank of America Customized Cash). "top-spend": the card applies
# it to the eligible category where the cardholder spends most (Citi Custom Cash). "rotating": the issuer
# changes the bonus categories every quarter or month (Discover, Chase Freedom Flex), so the rule has no
# fixed category: `categories` lists them only if the page names them for a stated period.
SELECTIONS = ("fixed", "choose", "top-spend", "rotating")
SELECTION_WORDS = {
    "choose": ("choice", "choose", "choosing", "chosen", "select", "pick"),
    "top-spend": ("top", "highest", "most", "greatest"),
}
# A relationship boost's tag, both what the rate requires and what the app must ask (Bank of America Preferred Rewards).
TIER_BOOST = "preferred-rewards-tier"
# What a rate can require beyond the purchase itself, and the words that must back the tag up.
REQUIRES = {
    "activation": ("activate", "activation", "enroll"),
    "issuer-booking": ("booked through", "booked with", "booked on", "book through", "book with", "booking through",
                       "purchased through", "portal"),
    TIER_BOOST: ("preferred rewards", "rewards bonus", "reward bonus"),  # the bonus: a tier table's row
}
# Bank of America's Preferred Rewards tiers, and how a quote names each ("Platinum" alone is not Platinum Honors).
TIERS = {
    "gold": r"gold",
    "platinum": r"platinum(?! honors)",
    "platinum-honors": r"platinum honors",
    "diamond-honors": r"diamond honors",
}
# Questions only the cardholder can answer, with the wording the app can ask. A rule's `needs` is worked out
# from the rule itself (needs_of), never taken from the model: a choose rule needs the category picked, a
# rate for the first N months needs the date the card was opened, a Preferred Rewards boost needs the cardholder's tier.
NEEDS = {
    "choice-categories": "Which category did you choose on this card?",
    "account-opened": "When did you open this card?",
    TIER_BOOST: "Which Bank of America Preferred Rewards tier are you in?",
}
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")

RULE_SCHEMA = {
    "type": "object",
    "properties": {
        "categories": {"type": "array", "items": {"type": "string", "enum": list(CATEGORIES)}},
        "selection": {"type": "string", "enum": list(SELECTIONS)},
        "picks": {"type": ["integer", "null"]},
        "hasOtherChoices": {"type": "boolean"},
        "rate": {"type": "number"},
        "unit": {"type": "string", "enum": ["percent", "per-dollar"]},
        "capAmount": {"type": ["number", "null"]},
        "capPeriod": {"type": ["string", "null"], "enum": [*PERIOD_WORDS, None]},
        "requires": {"type": "array", "items": {"type": "string", "enum": list(REQUIRES)}},
        "paysWith": {"type": ["string", "null"]},
        "merchants": {"type": "array", "items": {"type": "string"}},
        "validFrom": {"type": ["string", "null"]},
        "validTo": {"type": ["string", "null"]},
        "firstMonths": {"type": ["integer", "null"]},
        "tier": {"type": ["string", "null"], "enum": [*TIERS, None]},
        "quote": {"type": "string"},
        "conditions": {"type": "array", "items": {"type": "string"}},
    },
    # Only what every rule says is required. The model leaves out a field that would be null, false or empty, and
    # with_defaults fills it in: a local model writes about 40 tokens a second, and the nulls were half of every rule.
    "required": ["categories", "selection", "rate", "quote"],
    "additionalProperties": False,
}
# Every field of a proposal, with what a field the model left out stands for. `unit` has none: it is read from the quote.
RULE_DEFAULTS = {
    "picks": None, "hasOtherChoices": False, "capAmount": None, "capPeriod": None, "requires": [], "paysWith": None,
    "merchants": [], "validFrom": None, "validTo": None, "firstMonths": None, "tier": None, "conditions": [],
}
RULE_FIELDS = tuple(RULE_SCHEMA["properties"])

# Categories a person added on the review page (`add_category`), kept in data/extra-categories.json and listed before Everything
# else. They are in the same dicts as the built-in ones, which are rebuilt in place when one is added, so everything reading
# CATEGORIES sees them at once. The app has to list a new category as well (RewardCategory.fixed): the test that reads that file
# fails until it does, and until then publishing a rule on it ships a category the app doesn't know.
EXTRA_CATEGORIES = fetch.DATA / "extra-categories.json"
BUILT_IN_CATEGORIES = dict(CATEGORY_TABLE)
CATEGORY_ID = re.compile(r"[a-z]+(-[a-z]+)*")


def set_extra_categories(extra: list[dict]) -> None:
    """Make the live category tables the built-in ones plus `extra` ({"id", "label", "help", "words"} each), before Everything else."""
    last = "everything-else"
    table = {name: row for name, row in BUILT_IN_CATEGORIES.items() if name != last}
    table.update({row["id"]: {"label": row["label"], "help": row["help"], "words": tuple(row["words"])} for row in extra})
    table[last] = BUILT_IN_CATEGORIES[last]
    for live, field in ((CATEGORY_TABLE, None), (CATEGORIES, "words"), (CATEGORY_HELP, "help"), (CATEGORY_LABELS, "label")):
        live.clear()
        live.update({name: (row if field is None else row[field]) for name, row in table.items()})
    RULE_SCHEMA["properties"]["categories"]["items"]["enum"][:] = list(CATEGORIES)


def load_extra_categories(path: Path = EXTRA_CATEGORIES) -> list[dict]:
    extra = fetch.read_json(path, [])
    set_extra_categories(extra)
    return extra


def add_category(label: str, words: list[str], help: str, path: Path = EXTRA_CATEGORIES, id: str = "") -> dict:
    """Add a category to the catalog's list: its `label`, what it covers (`help`, shown to the model) and the `words` a quote
    about it would use. The id is made from the label unless given. Saved to `path` and live at once. ValueError says what is wrong."""
    label, help = " ".join(str(label).split()), " ".join(str(help).split())
    words = list(dict.fromkeys(" ".join(str(w).lower().split()) for w in words if str(w).strip()))
    name = id.strip() or re.sub(r"[^a-z]+", "-", unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()).strip("-")
    if not 1 <= len(label) <= 40:
        raise ValueError("A category needs a name of up to 40 characters")
    if not CATEGORY_ID.fullmatch(name) or len(name) > 40:
        raise ValueError(f"The id must be lowercase words joined by hyphens (got {name!r}): give the category a name made of letters")
    if name in CATEGORIES:
        raise ValueError(f"There is already a category with the id {name} ({CATEGORY_LABELS[name]})")
    if label.lower() in (existing.lower() for existing in CATEGORY_LABELS.values()):
        raise ValueError(f"There is already a category called {label}")
    if not help or len(help) > 200:
        raise ValueError("Say what the category covers, in up to 200 characters: the model reads it")
    if not words or any(len(w) < 3 for w in words):
        raise ValueError("Give the words a quote about it would use, each at least 3 letters (a quote that has none of them can't be filed under it)")
    extra = fetch.read_json(path, [])
    entry = {"id": name, "label": label, "help": help, "words": words}
    fetch.write_json(path, [*extra, entry])
    set_extra_categories([*extra, entry])
    return entry


load_extra_categories()
SCHEMA = {
    "type": "object",
    "properties": {
        "cardConditions": {"type": "array", "items": {"type": "string"}},
        "rules": {"type": "array", "items": RULE_SCHEMA},
    },
    "required": ["rules"],
    "additionalProperties": False,
}


# --- Reading the page ------------------------------------------------------------------


def chunk_lines(text: str, max_chars: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP_LINES) -> list[str]:
    """Consecutive lines grouped to fit the model's context, each chunk repeating the last few
    lines of the one before so a sentence split across the boundary is whole in one of them."""
    lines: list[str] = []
    for line in text.splitlines():
        lines += [line[i : i + max_chars] for i in range(0, len(line), max_chars)] or [""]
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in lines:
        if current and size + len(line) + 1 > max_chars:
            chunks.append("\n".join(current))
            current = current[-overlap:] if overlap else []
            size = sum(len(kept) + 1 for kept in current)
            while current and size + len(line) + 1 > max_chars:  # the overlap must not crowd out the next line
                size -= len(current.pop(0)) + 1
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


# A rate: a percent, an X multiplier, or "per $1" / "for every $1" next to points or miles (or on its own).
_RATE_LOOKING = re.compile(
    r"\d\s*(?:%|[xX]\b)|\bper (?:\$1|dollar)\b|\b(?:for|every|per|each) (?:\$1|dollar)\b"
    r"|\b\d+(?:\.\d+)?\s+(?:points?|miles?)\s+(?:per|for|every|each|on)\b",
    re.I,
)


def has_rates(chunk: str) -> bool:
    """Whether a chunk could state a rate at all, so we don't ask the model about navigation menus."""
    return bool(_RATE_LOOKING.search(chunk))


def text_blocks(text: str) -> list[str]:
    """The page's lines with a line that starts in lower case joined to the one before. Pages break a sentence
    across lines ("3% Cash Back at U.S." / "supermarkets") and a table cell too ("2.62 points" / "per $1 spent on
    all other purchases"). Any other line break ends a block: headings and menus have no full stop, and joined to
    the next line they read as one sentence about something else ("Travel Rewards & Benefits 3% Cash Back")."""
    blocks: list[str] = []
    for line in text.splitlines():
        line = " ".join(line.split())
        if line and blocks and line[0].islower():
            blocks[-1] += " " + line
        elif line:
            blocks.append(line)
    return blocks


def normalize(text: str) -> str:
    """Text for comparing a quote to a page: same letters, ignoring case, spacing, curly quotes,
    dashes and the (R)/(TM) marks issuers scatter through names."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate({ord(c): "'" for c in "‘’′"} | {ord(c): '"' for c in "“”"} | {ord(c): "-" for c in "–—−"})
    text = re.sub("[®™℠©†‡​‌‍﻿]", "", text)
    return " ".join(text.casefold().split())


def _alnum_words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", normalize(text)).split()


REPAIR_LINES = 5  # a quote that skips a heading may span this many page lines
REPAIR_SKIPPED_WORDS = 12  # and leave out this many of the page's words in all


def repair_quote(quote: str, text: str) -> str | None:
    """The page's own words for a quote that isn't on the page word for word because it skips something between its
    parts, or None. Pages lay a rate out as a tile, one part a line ("3X" / "POINTS" / "On Flights & Pre-Paid Hotels" /
    "Booked on AmexTravel.com."), and the model quotes the parts it needs and leaves the heading out. If every word of
    the quote is on the page in order, starting at a line's first word and ending at a line's last, within a few lines
    and skipping few words, the quote is those whole lines: the evidence stays the page's, and what was skipped is
    shown to the reviewer instead of hidden. The checks then run on it as on any quote."""
    words = normalize(quote).split() if isinstance(quote, str) else []
    if len(words) < 3:
        return None
    lines = [line.strip() for line in text.splitlines() if normalize(line)]
    tokens = [normalize(line).split() for line in lines]
    best: tuple[int, int, int] | None = None  # (skipped words, first line, last line)
    for start, first in enumerate(tokens):
        if first[0] != words[0]:
            continue
        flat = [(number, word) for number in range(start, min(start + REPAIR_LINES, len(tokens))) for word in tokens[number]]
        at, skipped = 0, 0
        for word in words:
            while at < len(flat) and flat[at][1] != word:
                at, skipped = at + 1, skipped + 1
            if at == len(flat):
                break
            at += 1
        else:
            end = flat[at - 1][0]
            if tokens[end][-1] == words[-1] and skipped <= REPAIR_SKIPPED_WORDS and (best is None or skipped < best[0]):
                best = (skipped, start, end)
    if best is None:
        return None
    repaired = "\n".join(lines[best[1] : best[2] + 1])
    return repaired if len(repaired) <= MAX_QUOTE_CHARS and normalize(repaired) in normalize(text) else None


def name_on_page(name: str, page_text: str) -> bool:
    """Whether the card's name appears on its page, as a phrase or with every word of it present."""
    words = _alnum_words(name)
    if not words:
        return False
    page_words = _alnum_words(page_text)
    padded = " " + " ".join(page_words) + " "
    return f" {' '.join(words)} " in padded or set(words) <= set(page_words)


_NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([kKmM]\b)?")


def numbers_in(text: str) -> set[float]:
    """Every number in the text, as a value: 6,000 and 6K and $6k are all 6000."""
    found: set[float] = set()
    for digits, suffix in _NUMBER.findall(text):
        try:
            value = float(digits.replace(",", "").rstrip("."))
        except ValueError:
            continue
        found.add(value * {"k": 1_000, "m": 1_000_000}.get(suffix.lower(), 1))
    return found


def mentions(text: str, words: tuple[str, ...]) -> bool:
    """Whether any word starts a word in the text ("grocer" matches "grocery"; "gas" doesn't match "vegas")."""
    return any(re.search(r"(?<![a-z0-9])" + re.escape(word), text) for word in words)


# --- Checking what the model said ---------------------------------------------------------


# A base rate ("1% on all other purchases") holds all the time. A sentence about a quarter, activating,
# or "different places" describes a bonus rate that changes: that is a rotating rate, never the base.
NOT_A_BASE_RATE = ("quarter", "activate", "activation", "enroll", "different places", "rotating", "bonus categor")
# "Each quarter" alone is not enough: a cap ("up to $1,000 each quarter") says it too. A rotating rate says
# the categories themselves change.
ROTATING_WORDS = ("rotating", "different places", "bonus categor", "categories change", "categories that change")
# A relationship boost ("up to 75% more": Bank of America's 1.5 points become 2.62 at Platinum Honors) is a rate
# only some cardholders earn, so it is never the base rate. Pages state it in its own sentence beside the base,
# or in a tier table's row (tier_rows).
BOOST_WORDS = ("preferred rewards", "rewards bonus", "reward bonus", "platinum honors", "diamond honors")
# "1.5 points on everyday purchases, plus any Preferred Rewards tiered bonus" is the base rate, naming the boost on top;
# Chase's "Sapphire Preferred rewards" is a card's name.
NOT_A_BOOST = ("plus any", "sapphire preferred rewards", "business preferred rewards")
# Bank of America's rewards tables have one row per tier, each cell on its own line: "Gold", "25% rewards bonus",
# "$1350", "1.87 points on All other purchases". The row's bonus cell, and the tier just above it, start a row. A
# calculator's table breaks a cell in two ("2.62 points" / "per $1 spent on all other purchases"); text_blocks joins it.
_BONUS_CELL = re.compile(r"(?:no|\d+(?:\.\d+)?%) rewards? bonus")
ROW_LINES = 6  # cells after the bonus cell that still belong to its row
TABLE_CELL_CHARS = 60  # a longer line is a sentence, not a cell, and ends the table


def tier_rows(text: str) -> dict[str, str]:
    """Each rate cell of a tier table on the page (normalized) with the head of its row ("platinum honors 75%
    rewards bonus"), for the rows that are a boost. A cell's own words never say it is one, so its row must."""
    rows: dict[str, str] = {}
    head, previous, since = None, "", 0
    for line in map(normalize, text_blocks(text)):  # a cell broken in two is one cell
        since += 1
        if _BONUS_CELL.fullmatch(line):
            head, since = (None if line.startswith("no ") else f"{previous} {line}"), 0
        elif len(line) > TABLE_CELL_CHARS or since > ROW_LINES:
            head = None
        elif head and has_rates(line):
            rows.setdefault(line, head)
        previous = line
    return rows


def _rate_sentence(quote: str, rate) -> str:
    """The sentence of a quote that states the rate: one quote can hold the base rate and, a sentence later, its boost."""
    return next((s for s in re.split(r"(?<=[.!?])\s+", quote) if float(rate) in numbers_in(s)), quote)


def _category_fits(category: str, quote_norm: str, boost: bool = False) -> bool:
    if category == "everything-else":
        if not boost and mentions(quote_norm, NOT_A_BASE_RATE):  # a boost's "enroll" is in its program, not a quarter's bonus
            return False
        if mentions(quote_norm, CATEGORIES[category]):
            return True
        # "Get 2% back on every purchase" is a base rate without saying "all other purchases":
        # it fits if it names no other category.
        return not any(mentions(quote_norm, words) for name, words in CATEGORIES.items() if name != category)
    if category == "travel" and mentions(quote_norm, CATEGORIES["airlines"]) and mentions(quote_norm, CATEGORIES["hotels"]):
        return True  # "flights and hotels booked through ..." is travel in general, without the word
    return mentions(quote_norm, CATEGORIES[category])


def _date_problem(label: str, value, text: str) -> str | None:
    """Why a validFrom / validTo isn't backed by the quote and conditions, or None. The year and the
    month's name must appear there: a date the page doesn't give can't be made up."""
    if value is None:
        return None
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        return f"{label} {value!r} is not a date like 2026-10-01"
    month = MONTHS[day.month - 1]
    if float(day.year) not in numbers_in(text):
        return f"{label} year {day.year} is not in the quote"
    if not re.search(rf"(?<![a-z]){month}(?![a-z])|(?<![a-z]){month[:3]}\.?(?![a-z])", text):
        return f"{label} month {month} is not in the quote"
    return None


def _first_months_backed(months: int, text: str) -> bool:
    """Whether the text speaks of a first period of that length: "first year", "first 12 months", "first 2 years"."""
    if not re.search(r"(?<![a-z])first[ -]", text):
        return False
    if months == 12 and re.search(r"first[ -]year", text):
        return True
    numbers = numbers_in(text)
    return (months in numbers and mentions(text, ("month",))) or (
        months % 12 == 0 and months // 12 in numbers and mentions(text, ("year",))
    )


def check_condition(condition, page_norm: str | None) -> str | None:
    """Why a condition can't be kept, or None. Conditions are shown as the issuer wrote them, so each
    must be the issuer's own words (when the page is available to check against)."""
    if not isinstance(condition, str) or not condition.strip() or len(condition) > MAX_CONDITION_CHARS:
        return f"a condition is empty or over {MAX_CONDITION_CHARS} characters"
    if page_norm is not None and normalize(condition) not in page_norm:
        return "a condition is not on the page word for word"
    return None


def _dates_problem(rule: dict) -> str | None:
    """Why the dates and the first-months length can't be stored, whatever the quote says, or None."""
    first = rule.get("firstMonths")
    if first is not None and (isinstance(first, bool) or not isinstance(first, int) or not 1 <= first <= 60):
        return "firstMonths must be a whole number of months from 1 to 60"
    for label in ("validFrom", "validTo"):
        value = rule.get(label)
        if value is not None:
            try:
                date.fromisoformat(value)
            except (TypeError, ValueError):
                return f"{label} {value!r} is not a date like 2026-10-01"
    if rule.get("validFrom") and rule.get("validTo") and rule["validFrom"] > rule["validTo"]:
        return "validFrom is after validTo"
    return None


def validate_rule(rule, page_norm: str | None = None, rows: dict[str, str] | None = None, vouched: bool = False) -> str | None:
    """Why a proposed rule can't be kept, or None if every check holds. Nothing here trusts the model.

    With `page_norm` (the normalized page text) the quote and conditions must be on that page. Without
    it, only the checks that don't need the page run: used for a rule a person adds at review with no saved page. `rows` (tier_rows of the
    page) tells a rate in a tier table's boost row from the base rate. `vouched` is a person saying the rule is right
    although the checks don't back it: only the rule's shape is checked (it can be stored and published), not whether
    the quote says what the rule says."""
    if not isinstance(rule, dict):
        return "not an object"
    categories, selection, picks = rule.get("categories"), rule.get("selection"), rule.get("picks")
    other, rate, unit = rule.get("hasOtherChoices"), rule.get("rate"), rule.get("unit")
    quote, cap, period = rule.get("quote"), rule.get("capAmount"), rule.get("capPeriod")
    requires, conditions = rule.get("requires"), rule.get("conditions")
    pays_with, merchants = rule.get("paysWith"), rule.get("merchants") or []

    if selection not in SELECTIONS:
        return f"selection {selection!r} is not fixed, choose or top-spend"
    if pays_with is not None and (not isinstance(pays_with, str) or not pays_with.strip()):
        return "paysWith must be the way of paying the page names, or null"
    if (
        not isinstance(merchants, list)
        or not all(isinstance(m, str) and m.strip() for m in merchants)
        or len(set(merchants)) != len(merchants)
    ):
        return "merchants must be a list of the distinct merchants the page names"
    # A rate for a way of paying or for named merchants has no category: it isn't for a kind of purchase.
    needs_a_category = selection != "rotating" and not (selection == "fixed" and (pays_with or merchants))
    if (
        not isinstance(categories, list)
        or (not categories and needs_a_category)
        or not all(isinstance(c, str) and c in CATEGORIES for c in categories)
        or len(set(categories)) != len(categories)
    ):
        return "categories must be distinct categories from the catalog's list"
    if not isinstance(other, bool):
        return "hasOtherChoices must be true or false"
    if selection == "rotating":
        if "everything-else" in categories or picks is not None or other:
            return "a rotating bonus has no everything-else, no picks and no other choices"
    elif selection == "fixed":
        if len(categories) > 1 or picks is not None or other:
            return "a fixed rule has one category, no picks and no other choices"
    else:
        if "everything-else" in categories:
            return "everything-else can't be one of the categories to choose from"
        if isinstance(picks, bool) or not isinstance(picks, int) or picks < 1:
            return "picks must be a whole number from 1"
        if len(categories) < 2 and not other:
            return f"a {selection} rule needs at least two choices"
        if picks > len(categories) and not other:
            return "picks is more than the categories listed"
    if unit not in ("percent", "per-dollar"):
        return f"unit {unit!r} is not percent or per-dollar"
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 < rate <= MAX_RATE:
        return f"rate {rate!r} is not a number from 0 to {MAX_RATE}"
    if not isinstance(quote, str) or not quote.strip():
        return "no quote"
    if len(quote) > MAX_QUOTE_CHARS:
        return f"quote is over {MAX_QUOTE_CHARS} characters: it should be the sentence that states the rate"
    if cap is not None and (isinstance(cap, bool) or not isinstance(cap, (int, float)) or cap <= 0):
        return f"cap {cap!r} is not a positive number"
    if period not in (None, *PERIOD_WORDS):
        return f"cap period {period!r} is not one of {', '.join(PERIOD_WORDS)}"
    if (cap is None) != (period is None):
        return "a cap needs both an amount and a period"
    if (
        not isinstance(requires, list)
        or not all(isinstance(tag, str) and tag in REQUIRES for tag in requires)
        or len(set(requires)) != len(requires)
    ):
        return f"requires must be some of {', '.join(REQUIRES)}"
    tier = rule.get("tier")
    if tier is not None and tier not in TIERS:
        return f"tier {tier!r} is not one of {', '.join(TIERS)}"
    if tier is not None and TIER_BOOST not in requires:
        return f"a tier is only for a rule that requires {TIER_BOOST}"
    if not isinstance(conditions, list) or len(conditions) > MAX_CONDITIONS:
        return f"conditions must be a list of at most {MAX_CONDITIONS} quotes"
    for condition in conditions:
        problem = check_condition(condition, page_norm)
        if problem:
            return problem  # a rule with a made-up condition is dropped whole: its rate would overstate

    if vouched:
        return _dates_problem(rule)
    quote_norm = normalize(quote)
    if page_norm is not None and quote_norm not in page_norm:
        return "quote is not on the page word for word"
    if float(rate) not in numbers_in(quote):
        return f"rate {rate} is not in the quote"
    if unit == "percent" and "%" not in quote:
        return "unit is percent but the quote has no %"
    if unit == "per-dollar" and not re.search(r"\d\s*[xX]\b|\bpoints?\b|\bmiles?\b|\bper (?:\$1|dollar)", quote):
        return "unit is per-dollar but the quote has no points, miles or X"

    context = " ".join([quote_norm, *map(normalize, conditions)])
    rate_norm = normalize(_rate_sentence(quote, rate))
    row = next((head for cell, head in (rows or {}).items() if quote_norm in cell), None)
    boost = TIER_BOOST in requires
    if not boost and (row or mentions(rate_norm, BOOST_WORDS) and not mentions(rate_norm, NOT_A_BOOST)):
        return f"the rate is a relationship boost, not one every cardholder earns: it needs requires {TIER_BOOST}"
    if row:
        context += " " + row  # a table cell's tier and bonus are in its row
    if selection == "rotating":
        if not mentions(quote_norm, ROTATING_WORDS):
            return "quote doesn't say the categories change (quarter, rotating, bonus categories...)"
        for category in categories:
            if not mentions(quote_norm, CATEGORIES[category]):
                return f"quote doesn't mention {category}"
    elif selection == "fixed":
        # A base rate is judged on its own sentence, so a boost beside it ("Or, enroll in Preferred Rewards") doesn't count.
        fit_text = rate_norm if categories[:1] == ["everything-else"] else quote_norm
        if categories and not _category_fits(categories[0], fit_text, boost):
            return f"quote doesn't mention {categories[0]}"
    else:
        if not mentions(quote_norm, SELECTION_WORDS[selection]):
            return f"quote doesn't say who chooses ({selection})"
        for category in categories:  # the choices usually sit apart from the quote, so only the page can confirm them
            if page_norm is not None and not mentions(page_norm, CATEGORIES[category]):
                return f"{category} is not mentioned on the page"
    if cap is not None:
        if float(cap) not in numbers_in(quote):
            return f"cap {cap} is not in the quote"
        if not mentions(quote_norm, PERIOD_WORDS[period]):
            return f"cap period {period} is not in the quote"
    for tag in requires:
        if not mentions(context, REQUIRES[tag]):
            return f"requires {tag}, but neither the quote nor a condition says so"
    if pays_with and not mentions(context, (normalize(pays_with),)):
        return f"paysWith {pays_with}, but neither the quote nor a condition says so"
    for merchant in merchants:
        if not mentions(context, (normalize(merchant),)):
            return f"merchant {merchant}, but neither the quote nor a condition names it"
    if tier is not None and not re.search(r"(?<![a-z0-9])" + TIERS[tier], context):
        return f"tier {tier}, but neither the quote nor a condition names it"
    first = rule.get("firstMonths")
    if first is not None:
        if isinstance(first, bool) or not isinstance(first, int) or not 1 <= first <= 60:
            return "firstMonths must be a whole number of months from 1 to 60"
        if not _first_months_backed(first, context):
            return f"the quote doesn't say the rate is for the first {first} months"
    valid_from, valid_to = rule.get("validFrom"), rule.get("validTo")
    problem = _date_problem("validFrom", valid_from, context) or _date_problem("validTo", valid_to, context)
    if problem:
        return problem
    if valid_from and valid_to and valid_from > valid_to:
        return "validFrom is after validTo"
    return None


# --- Whose rate is it -----------------------------------------------------------------------
#
# A page can describe several cards: Discover's lists ten "Discover it" cards, each with its own rates, and
# the same sentence often sits under several of them. A quote on the page is not enough; it must be this
# card's. Names are compared by their distinctive words: the issuer's name and words every card name
# uses ("Credit Card", "Cash Back", "Visa Signature") don't tell two cards apart.

NAME_FILLER = {"the", "a", "an", "your", "my", "our", "this", "credit", "card", "cash", "back", "rewards", "visa",
               "mastercard", "signature", "world", "elite", "infinite", "amex", "consumer"}
NOT_IN_A_NAME = {"the", "a", "an", "your", "my", "our", "for", "with", "of", "to", "and", "on", "in", "about", "using"}
SECTION_LINES = 12  # a card's heading reaches this many lines down (or to the next heading), so a footer isn't a card's section
FOOTNOTE_LINES = 3  # "Footnote 2:" and the lines after it, up to the next footnote
# A rate stated as a percent ("2% on dining"; not a boost's "75% more" or "25% rewards bonus") or in points, miles or X.
_PERCENT_RATE = re.compile(r"\d\s*%(?!\s*(?:more|rewards? bonus))", re.I)
_POINTS_RATE = re.compile(r"\b(?:points?|miles?)\b|\d\s*x\b", re.I)
UNIT_SHARE = 2 / 3  # how many of a page's rate sentences must use this card's unit before the other unit marks another card
UNIT_OF_KIND = {"cashback": "percent", "points": "per-dollar", "miles": "per-dollar"}


def _rate_unit(text: str) -> str | None:
    """"percent" or "per-dollar" when the text states rates in only one of them, else None."""
    percent, points = bool(_PERCENT_RATE.search(text)), bool(_POINTS_RATE.search(text))
    return None if percent == points else "percent" if percent else "per-dollar"


def _name_words(name: str) -> list[str]:
    return _alnum_words(re.sub("[®™℠©†‡]", "", re.sub(r"(?<=[a-z])(?:TM|SM)\b", "", name)))  # "SmartlyTM" is Smartly


def _card_names(text: str) -> list[str]:
    """The card names in the text: the capitalized words just before "Card" ("Discover it Miles Credit Card"
    names "Discover it Miles Credit"), back to a word no name has ("Manage Your Credit Card" names nothing
    but "Credit"). "Card Members" and a lowercase "your card" name nothing."""
    text = re.sub(r"([.!?;:,|])(?=[A-Z])", r"\1 ", text)
    names = []
    for match in re.finditer(r"\bcard\b(?!\s*(?:members?|holders?)\b)", text, re.I):
        words: list[str] = []
        for word in reversed(text[: match.start()].split()[-8:]):
            if (
                re.search(r"[.!?:;,|]\W*$", word) or word.casefold() in NOT_IN_A_NAME
                or not (word[0].isupper() or word in ("it", "&"))
            ):
                break
            words.insert(0, word)
        if words:
            names.append(" ".join(words))
    return names


def _heading(line: str) -> str | None:
    """The card a line is a heading for: a short line, no numbers, that ends with a card's name."""
    line = line.strip()
    if len(line.split()) > 12 or re.search(r"\d", line) or not re.search(r"\bcard[®™℠\s]*$", line, re.I):
        return None
    names = _card_names(line)
    return names[-1] if names else None


class CardPage:
    """A card's page, read for which card each sentence is about."""

    def __init__(self, card: dict, text: str) -> None:
        issuer = set(_name_words(card["issuer"]))
        self._filler = NAME_FILLER | issuer
        self._own = set(self._distinct(card["name"]))
        self._family = (self._own - {"business"}) | issuer  # a sibling card shares one of these words
        lines = [line for line in text.splitlines() if normalize(line)]
        self._starts: list[int] = []
        self._flat = ""
        for line in lines:
            self._starts.append(len(self._flat))
            self._flat += normalize(line) + " "
        self._headings = [_heading(line) for line in lines]
        # Footnotes ("Footnote 2:" and the lines after it) belong where their marker is: a sentence ending in " 2".
        self._footnote: list[str | None] = []
        self._markers: dict[str, list[int]] = {}
        current, left = None, 0
        for number, line in enumerate(lines):
            start = re.match(r"\s*footnote\s+(\d{1,2})\b", line, re.I)
            current, left = (start.group(1), FOOTNOTE_LINES) if start else (current, left - 1)
            self._footnote.append(current if left > 0 else None)
            marker = re.search(r"[.!?)]\s+(\d{1,2})\s*$", line)
            if marker and self._footnote[-1] is None:
                self._markers.setdefault(marker.group(1), []).append(number)
        # The names the page uses for this card. A page that never names it can't say which of its cards it is.
        self._own_names = [set(self._distinct(n)) for line in lines for n in _card_names(line) if self._is_this_card(n)]
        # The unit this card's rates are in, when its page agrees: most of the page's rate sentences use it. Then a rate in
        # the other unit is another card's (Bank of America's points cards carry a calculator for its cash-back cards too).
        # The seed's kind alone can't say it: Chase's points cards say "5% cash back", Citi's cash-back cards "5 points per $1".
        self._kind = card.get("rewardKind")
        own_unit = UNIT_OF_KIND.get(self._kind)
        units = [unit for unit in map(_rate_unit, rate_sentences(text)) if unit]
        agrees = own_unit is not None and bool(units) and units.count(own_unit) >= UNIT_SHARE * len(units)
        self._other_unit = ({"percent", "per-dollar"} - {own_unit}).pop() if agrees else None

    def _distinct(self, name: str) -> list[str]:
        return [word for word in _name_words(name) if word not in self._filler]

    def _is_this_card(self, name: str) -> bool:
        """A name for this card: no word this card's name lacks ("Discover it Cash Back" for Discover It), or this
        card's name with words only in front ("Air Canada Aeroplan" for Aeroplan, "Southwest Rapid Rewards Plus")."""
        words = self._distinct(name)
        if not words:
            return False
        if set(words) <= self._own:
            return True
        return self._own <= set(words) and words[-1] in self._own

    def is_other_card(self, name: str) -> bool:
        """Whether a name is another card from the same family: "Discover it Miles" on Discover It's page. A
        shorter name for one of this card's names ("IHG One Rewards" for "IHG One Rewards Traveler") is not."""
        words = set(self._distinct(name))
        if not self._own_names or not self._sibling(name) or "gift" in words or self._is_this_card(name):
            return False
        return not any(words <= own for own in self._own_names)

    def _sibling(self, name: str) -> bool:
        return bool(set(_name_words(name)) & self._family)

    def other_card_problem(self, quote: str) -> str | None:
        """Why a quote is another card's, or None: it names another card, it sits under another card's heading
        and never under this card's, or it states its rate in the unit this card's page doesn't use for its own
        rates. A place under no heading (a footer, a list without headings) says nothing either way."""
        for name in _card_names(quote):
            if self.is_other_card(name):
                return f"the quote names another card ({name} Card)"
        section = self._section_problem(quote)
        if section:
            return section
        if self._other_unit and _rate_unit(quote) == self._other_unit:
            unit = "a percent" if self._other_unit == "percent" else "in points, miles or X"
            return f"the quote's rate is {unit}, but this card earns {self._kind} as its page's rates say: it is another card's"
        return None

    def _section_problem(self, quote: str) -> str | None:
        """The other card whose section the quote sits in, when every place it sits under a heading is another card's."""
        quote = normalize(quote)
        others = []
        at = self._flat.find(quote)
        while at >= 0:
            line = bisect.bisect_right(self._starts, at) - 1
            footnote = self._footnote[line]
            places = self._markers.get(footnote, []) if footnote else [line]
            for heading in filter(None, map(self._section_heading, places)):
                if not self.is_other_card(heading):
                    return None
                others.append(heading)
            at = self._flat.find(quote, at + 1)
        return f"the quote is in another card's section ({others[0]} Card)" if others else None

    def _section_heading(self, line: int) -> str | None:
        """The card heading a line sits under, if a heading of this card's family is close enough above it."""
        window = self._headings[max(0, line - SECTION_LINES + 1) : line + 1]
        return next((h for h in reversed(window) if h and self._sibling(h)), None)


# --- Asking the model -----------------------------------------------------------------------

SYSTEM_PROMPT = "You extract credit card reward rules from web page text. Reply with JSON only."


def build_messages(card: dict, chunk: str) -> list[dict]:
    """The prompt for one chunk of one card's page. Everything that is the same for every card is the system message,
    and the card and its page text are the user's, so a server that caches the start of a prompt reads the long
    instructions once instead of on every request. LM Studio keeps its cache at message ends: with the instructions and
    the card in one message, `qwen/qwen4-35b-a3b` read all ~1,400 instruction tokens again on every call (about 3.5 of the
    5 seconds it took to read a 2,000-token prompt); as the system message they are read once."""
    categories = "\n".join(f"  - {name}: {CATEGORY_HELP[name]}" for name in CATEGORIES)
    unit = {"cashback": "cash back percent", "points": "points per dollar", "miles": "miles per dollar"}[card["rewardKind"]]
    instructions = f"""Find the rates a credit card earns on purchases, in the text the user gives.

Rules:
- Only rates for the card the user names. The text may also describe other cards; ignore their rates.
- One entry per rate. categories must come from this list:
{categories}
  Skip a rate that fits none of these, unless it is for a way of paying or named merchants (see paysWith and merchants).
- selection: "fixed" when the rate always applies to one category (list exactly that one), or to a way of paying or named merchants. "choose" when the cardholder picks which categories earn the rate. "top-spend" when the card applies the rate by itself to the eligible category where the cardholder spends the most. For "choose" and "top-spend", list every eligible category that is in the list above, set picks to how many categories earn the rate (1 for "your top category"), and set hasOtherChoices to true if the text also lists eligible categories that are not in the list above. For "fixed", leave out picks and hasOtherChoices.
- "rotating" when the issuer changes the bonus categories every quarter or month (such as "5% in bonus categories that change each quarter"): leave categories as [] unless the text names them for a stated period, leave out picks and hasOtherChoices, and include requires ["activation"] if the text says to activate.
- rate: the number alone (3 for "3%" and for "3X points").
- unit: "percent" when the quote gives the rate as a percent, "per-dollar" when it gives points, miles or X per dollar.
- quote: copy the exact words of one sentence or phrase from the text that states the rate. Do not change, shorten or join them.
- capAmount and capPeriod: only if that same sentence limits how much spending earns the rate (for "up to $6,000 per year": 6000 and "year"; the period is month, quarter, year, or cycle for a billing cycle). Otherwise leave both out.
- requires: only what the text says the rate needs. "activation" (must activate or enroll), "issuer-booking" (must book through the issuer's travel site or portal), "{TIER_BOOST}" (a higher rate only for members of a banking relationship program, such as Bank of America Preferred Rewards: "earn up to 75% more", "as a Platinum Honors member"). Otherwise leave it out.
- paysWith: the wallet, app or payment service the purchase must be paid with, written as the text writes it ("Apple Pay", "PayPal", "Venmo"). Leave categories as [] if the rate is for any purchase paid that way, even when the text says online purchases. Otherwise leave it out. Paying with this card itself doesn't count.
- merchants: the stores or brands the rate applies only at, written as the text writes them ("Amazon", "Costco", "Whole Foods Market"). Leave categories as [] unless the rate also covers a whole category. Otherwise leave it out. Booking through the issuer's own travel site is requires "issuer-booking", not a merchant.
- tier: for a "{TIER_BOOST}" rate, the tier the text gives it: "gold", "platinum", "platinum-honors" or "diamond-honors". Otherwise leave it out. A boosted rate is its own entry; the rate every cardholder earns is a separate entry without it.
- validFrom and validTo: for a rate that applies only in a stated period, its first and last day as YYYY-MM-DD, and only when the text names the months and the year (October through December 2026 is 2026-10-01 and 2026-12-31). Otherwise leave them out.
- firstMonths: only if the text says the rate applies just during an introductory period after the account is opened ("first year", "first 6 months"): the length in months (12 for "first year"). Otherwise leave it out.
- conditions: copy, word for word, each sentence in the text that excludes or restricts this one rate: excluded stores, a minimum, who qualifies. These are often in footnotes, which repeat the rate with its exclusions. Never paraphrase. Leave it out if there are none.
- cardConditions (at the top level, not in a rule): copy, word for word, each sentence that limits several of this card's rates at once, such as how stores get categorized or limits on digital wallets. Do not repeat them in a rule's conditions. Leave it out if there are none.
- Ignore sign-up bonuses, statement credits, APRs, fees, and what points are worth.
- Leave out every field that would be null, false or an empty list: a rule needs only categories, selection, rate, unit and quote.
- Write the JSON on one line, with no indentation.
- If the text states no rate for the card, reply {{"rules": []}}."""
    user = f"""Card: "{card["name"]}" (issued by {card["issuer"]}; it earns {unit}).

Text:
\"\"\"
{chunk}
\"\"\""""
    return [{"role": "system", "content": f"{SYSTEM_PROMPT}\n\n{instructions}"}, {"role": "user", "content": user}]


def parse_reply(content: str) -> tuple[list, list]:
    """The model's (rules, cardConditions), or ValueError if it did not reply with the shape we asked for."""
    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
    try:
        value = json.loads(content)
    except ValueError as problem:
        # Say what the reply was, so a cut-off or chatty reply can be told from a bad schema.
        raise ValueError(f"{problem}; the reply was {len(content)} characters and began {content[:150]!r}") from problem
    if not isinstance(value, dict) or not isinstance(value.get("rules"), list):
        raise ValueError('reply is not {"cardConditions": [...], "rules": [...]}')
    card_conditions = value.get("cardConditions", [])
    if not isinstance(card_conditions, list):
        raise ValueError("cardConditions is not a list")
    return value["rules"], card_conditions


def empty_reply_message(meta: dict) -> str:
    """Why a model's reply held no text, and what to try. Reasoning models often spend their whole reply
    limit "thinking" and stop before answering."""
    used = (meta.get("usage") or {}).get("completion_tokens")
    parts = [f"finish reason {meta.get('finishReason')!r}", f"{used if used is not None else '?'} of {meta.get('maxTokens')} reply tokens used"]
    if meta.get("reasoningChars"):
        parts.append(f"{meta['reasoningChars']} characters of reasoning text")
    hint = ""
    if meta.get("finishReason") == "length" or (used is not None and meta.get("maxTokens") and used >= meta["maxTokens"]):
        hint = " The model ran out of room before answering, probably because it reasons first: raise the reply limit in the page's settings, or choose a model that answers directly."
    elif meta.get("reasoningChars"):
        hint = (" The model stopped well inside the reply limit with everything filed as reasoning, and no answer was found there"
                " either. Turn the model's thinking off where the server allows it, or try another response format in More settings.")
    return f"The model server returned an empty reply ({'; '.join(parts)}).{hint}"


def answer_in_reasoning(reasoning: str) -> str | None:
    """The answer when a server filed it under reasoning: the last JSON object in the reasoning text with a
    "rules" list. LM Studio does this with some thinking models, leaving the reply's content empty."""
    decoder, found, start = json.JSONDecoder(), None, reasoning.find("{")
    while start != -1:
        try:
            value, end = decoder.raw_decode(reasoning, start)
        except ValueError:
            start = reasoning.find("{", start + 1)
            continue
        if isinstance(value, dict) and isinstance(value.get("rules"), list):
            found = value
        start = reasoning.find("{", end)
    return None if found is None else json.dumps(found)


# How the reply's shape is requested. Not every server accepts a JSON schema, so there are fallbacks that
# describe the shape in the prompt instead; the checks on what comes back are the same either way.
REPORT_TOOL = "report_rules"


@dataclass(frozen=True)
class Answer:
    """A shape the model is asked to answer in: its JSON Schema, its name for a json_schema request, and the function
    it calls in tool mode."""
    name: str
    schema: dict
    tool: str
    description: str


RULES_ANSWER = Answer("rules", SCHEMA, REPORT_TOOL, "Report the reward rules found in the text.")
RESPONSE_MODES = {
    "json_schema": "send the output schema with each request (LM Studio, OpenAI, and others that support it)",
    "tool": f"offer a function, {REPORT_TOOL}, whose arguments are the schema, and read the answer from its call (servers that enforce tool schemas, such as rec's flint, and others without json_schema)",
    "json_object": "ask for a JSON object, and describe its shape in the prompt",
    "prompt": "send no format field: describe the shape in the prompt and read the reply",
}
TOKEN_FIELDS = ("max_tokens", "max_completion_tokens")  # newer OpenAI models want the second
# How much a model reasons before it answers, sent as reasoning_effort (OpenAI's name, which LM Studio and vLLM take too).
# "" sends nothing, so the model does what it does by default. Not every model honours it.
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high")


class ServerHTTPError(OSError):
    """The server answered with an HTTP error: `code` is its status, and the message carries its own words."""

    def __init__(self, code: int, detail: str) -> None:
        super().__init__(f"the server answered HTTP {code}: {detail}" if detail else f"the server answered HTTP {code}")
        self.code = code


class ChatServer:
    """Any server that speaks the OpenAI chat completions API: LM Studio, OpenAI itself, vLLM, a vendor's own.
    `api_key` is sent as a bearer token. It is never logged or put in an error message."""

    def __init__(
        self, base_url: str, model: str, timeout: float = DEFAULT_TIMEOUT, urlopen=urllib.request.urlopen,
        max_tokens: int = DEFAULT_MAX_TOKENS, extra_body: dict | None = None, prompt_suffix: str = "",
        api_key: str = "", response_mode: str = "json_schema", token_field: str = "max_tokens",
        temperature: float | None = 0, reasoning_effort: str = "",
    ) -> None:
        if response_mode not in RESPONSE_MODES or token_field not in TOKEN_FIELDS:
            raise ValueError(f"response_mode must be one of {list(RESPONSE_MODES)} and token_field one of {list(TOKEN_FIELDS)}")
        if reasoning_effort and reasoning_effort not in REASONING_EFFORTS:
            raise ValueError(f"reasoning_effort must be one of {list(REASONING_EFFORTS)}, or empty for the model's default")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.urlopen = urlopen
        self.max_tokens = max_tokens
        # Two ways to steer a model without changing code: fields added to every request (for example
        # {"top_p": 0.9}) and a line added to the end of every prompt (for example "/no_think").
        self.extra_body = extra_body or {}
        self.prompt_suffix = prompt_suffix.strip()
        self.api_key = api_key.strip()
        self.response_mode = response_mode
        self.token_field = token_field
        self.temperature = temperature
        self.reasoning_effort = reasoning_effort
        self.last_meta: dict = {}  # how the latest reply ended: finish reason, tokens used, reasoning text

    def _request(self, url: str, data: bytes | None = None) -> urllib.request.Request:
        headers = {"Content-Type": "application/json"} if data is not None else {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return urllib.request.Request(url, data=data, headers=headers)

    def _open(self, request: urllib.request.Request, timeout: float):
        try:
            return self.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as problem:
            # A refused request is explained in the body (a schema it can't use, no such model, a bad key).
            raise ServerHTTPError(problem.code, problem.read(600).decode("utf-8", "replace").strip()) from problem

    def models(self) -> list[str]:
        with self._open(self._request(f"{self.base_url}/models"), 10) as reply:
            data = json.load(reply)
        return [entry["id"] for entry in (data["data"] if isinstance(data, dict) else data)]

    def complete(self, messages: list[dict], free: bool = False, extra_body: dict | None = None,
                 answer: "Answer | None" = None) -> str:
        """The model's reply. `free` sends a plain chat request (no output format asked for), for trying
        a prompt by hand; `extra_body` adds fields for this call only. `answer` is the shape asked for, the rules
        (RULES_ANSWER) unless another is given (colors.py asks for a card's color). The last message's content may be
        a list of parts (text and images, as the OpenAI API takes them); the notes go in a text part of their own."""
        answer = answer or RULES_ANSWER
        notes = []
        if self.response_mode == "tool" and not free:
            notes.append(f"Report your answer by calling the {answer.tool} function, with the answer as its arguments.")
        elif self.response_mode != "json_schema" and not free:
            notes.append("Reply with only a JSON object that follows this JSON Schema, and nothing else:\n" + json.dumps(answer.schema))
        if self.prompt_suffix:
            notes.append(self.prompt_suffix)
        if notes:
            last = messages[-1]["content"]
            content = [*last, {"type": "text", "text": "\n\n".join(notes)}] if isinstance(last, list) else "\n\n".join([last, *notes])
            messages = [*messages[:-1], {**messages[-1], "content": content}]
        body: dict = {self.token_field: self.max_tokens}
        if self.temperature is not None:  # some models accept only their default
            body["temperature"] = self.temperature
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort  # a try's own extra fields may still change it
        if free:
            pass
        elif self.response_mode == "tool":
            # strict: a server that constrains tool arguments to their schema (rec's flint does for strict tools)
            # then can't return the wrong field names. tool_choice is left to the server: some accept only "auto".
            body["tools"] = [{"type": "function", "function": {
                "name": answer.tool, "description": answer.description, "strict": True, "parameters": answer.schema}}]
        elif self.response_mode == "json_schema":
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": answer.name, "strict": True, "schema": answer.schema}}
        elif self.response_mode == "json_object":
            body["response_format"] = {"type": "json_object"}
        body.update({k: v for k, v in {**self.extra_body, **(extra_body or {})}.items() if k not in ("model", "messages")})
        body.update(model=self.model, messages=messages)
        request = self._request(f"{self.base_url}/chat/completions", json.dumps(body).encode())
        self.last_meta = {}
        with self._open(request, self.timeout) as reply:
            data = json.load(reply)
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as problem:
            raise ValueError(f"unexpected reply from the model server: {problem}") from problem
        content = message.get("content") or ""
        called = False
        for call in message.get("tool_calls") or []:  # the answer, when it came as a function call
            function = (call or {}).get("function") or {}
            if function.get("name") == answer.tool and function.get("arguments"):
                arguments = function["arguments"]
                content, called = (arguments if isinstance(arguments, str) else json.dumps(arguments)), True
                break
        reasoning = message.get("reasoning_content") or message.get("reasoning") or ""
        from_reasoning = False
        if not content.strip() and reasoning and not free:
            found = answer_in_reasoning(reasoning)
            if found is not None:
                content, from_reasoning = found, True
        self.last_meta = {
            "finishReason": choice.get("finish_reason"), "usage": data.get("usage"), "reasoningChars": len(reasoning),
            "replyChars": len(content), "maxTokens": self.max_tokens, "viaTool": called, "fromReasoning": from_reasoning,
        }
        if not content.strip():
            raise ValueError(empty_reply_message(self.last_meta))
        return content


# --- One card ---------------------------------------------------------------------------------


def needs_of(rule: dict) -> list[str]:
    """The questions the cardholder must answer for this rule to be worked out (NEEDS)."""
    needs = []
    if rule["selection"] == "choose":
        needs.append("choice-categories")
    if rule.get("firstMonths") is not None:
        needs.append("account-opened")
    if TIER_BOOST in rule["requires"]:
        needs.append(TIER_BOOST)
    return needs


def candidate_rule(proposal: dict, url: str, page_hash: str | None, verified: str) -> dict:
    """A rule as the candidate stores it. `verified` is "page" when its quote was found on the page and
    "manual" when a person added it at review and no saved page could confirm the quote."""
    return {
        "categories": list(proposal["categories"]),
        "selection": proposal["selection"],
        "picks": proposal["picks"],
        "hasOtherChoices": proposal["hasOtherChoices"],
        "rate": proposal["rate"],
        "unit": proposal["unit"],
        "capAmount": proposal["capAmount"],
        "capPeriod": proposal["capPeriod"],
        "requires": list(proposal["requires"]),
        "paysWith": proposal.get("paysWith"),
        "merchants": list(proposal.get("merchants") or []),
        "validFrom": proposal["validFrom"],
        "validTo": proposal["validTo"],
        "firstMonths": proposal.get("firstMonths"),
        "tier": proposal.get("tier"),
        "capUnknown": bool(proposal.get("capUnknown")),
        "needs": needs_of(proposal),
        "conditions": [c.strip() for c in proposal["conditions"]],
        "verified": verified,
        "evidence": {"quote": proposal["quote"].strip(), "url": url, "pageHash": page_hash},
    }


def _merge_key(rule: dict) -> tuple:
    """What makes two rules the same rule. The quote and the requirements are left out on purpose: the model
    words the same sentence differently in different parts of a page, and the requirements it finds in one
    part are merged into the rule (see extract_card)."""
    return (
        tuple(rule["categories"]), rule["selection"], rule["picks"], float(rule["rate"]), rule["unit"],
        rule["capAmount"], rule["capPeriod"], rule["validFrom"], rule["validTo"], rule["firstMonths"], rule["tier"],
        rule.get("paysWith"), tuple(sorted(rule.get("merchants") or [])),
    )


def card_warnings(rules: list[dict]) -> list[str]:
    """Things that pass every check but that a person should look at before trusting the card: the same
    thing earning two different rates with nothing to tell them apart (two base rates, say). Each of the
    rates is on the page; at most one is probably the right reading."""
    groups: dict[tuple, set] = {}
    for rule in rules:
        if rule["selection"] != "fixed" or rule["capAmount"] is not None:
            continue
        where = ", ".join([*rule["categories"], *(rule.get("merchants") or []), *filter(None, [rule.get("paysWith")])])
        key = (where, tuple(rule["requires"]), rule["validFrom"], rule["validTo"], rule["firstMonths"], rule["tier"])
        groups.setdefault(key, set()).add(rule["rate"])
    warnings = [
        f"{rule['categories'] or 'a rotating bonus'} at {rule['rate']:g}%: the page says it has a cap but doesn't state the amount"
        for rule in rules if rule.get("capUnknown")
    ]
    warnings += [
        f"{key[0]} earns {' and '.join(f'{rate:g}' for rate in sorted(rates))} with nothing to tell them apart"
        for key, rates in sorted(groups.items(), key=lambda item: repr(item[0])) if len(rates) > 1
    ]
    listed: dict[str, set] = {}
    for rule in rules:
        if rule.get("verified") == "calendar":
            listed.setdefault(rule["validFrom"], set()).add((tuple(rule["categories"]), tuple(rule.get("merchants", []))))
    warnings += [
        f"the page's calendars list the quarter from {quarter} two ways: keep the one that is right"
        for quarter, lists in sorted(listed.items()) if len(lists) > 1
    ]
    if rules and not any(
        r["selection"] == "fixed" and r["categories"] == ["everything-else"] and TIER_BOOST not in r["requires"]
        for r in rules
    ):  # a boost is not the base rate: most cardholders don't earn it
        warnings.append("no rate for all other purchases was found: check the page for what everything else earns")
    return warnings


def _empty_candidate(card: dict, model: str, prompt_version: str | None, page_hash: str | None, status: str) -> dict:
    return {
        "cardId": card["id"], "model": model, "promptVersion": prompt_version, "pageHash": page_hash,
        "status": status, "needs": [], "warnings": [], "cardConditions": [], "rules": [], "rejected": [],
    }


def _unstated_cap(proposal):
    """A cap the quote doesn't state is not made up into a rule: the rate is kept and the cap is marked unknown.
    The model sometimes invents a number ("up to the quarterly maximum" became $6,000); dropping the rule would
    lose the rate, and keeping the number would state something the page doesn't. Unknown is what is true."""
    if not isinstance(proposal, dict) or proposal.get("capAmount") is None or not isinstance(proposal.get("quote"), str):
        return proposal
    try:
        cap = float(proposal["capAmount"])
    except (TypeError, ValueError):
        return proposal
    if cap in numbers_in(proposal["quote"]):
        return proposal
    return {**proposal, "capAmount": None, "capPeriod": None, "capUnknown": True}


def _fill_base_category(proposal):
    """A rule the model left with no category, read from its quote. The quote decides:
    - "all other purchases" (and no other category named) is the base rate, everything-else;
    - a rotating rule whose quote says the categories change is left alone for the checks;
    - otherwise a single named category (a booking, "hotels", "gas") makes it a fixed rule for that category.
    The model sometimes gives a fixed rate the wrong selection and no categories; the words carry the meaning.
    A rule for a way of paying or for named merchants has none on purpose: any purchase paid that way isn't the base rate."""
    if not isinstance(proposal, dict):
        return proposal
    if proposal.get("paysWith") or proposal.get("merchants"):
        return {**proposal, "categories": []} if proposal.get("categories") == ["everything-else"] else proposal
    if proposal.get("categories") != []:
        return proposal
    quote = normalize(proposal["quote"]) if isinstance(proposal.get("quote"), str) else ""
    named = [name for name, words in CATEGORIES.items() if name != "everything-else" and mentions(quote, words)]
    if "travel" in named and set(named) <= TRAVEL_FAMILY:  # "hotels and rental cars booked through ... Travel" is travel
        named = ["travel"]
    if mentions(quote, ROTATING_WORDS):
        return proposal
    if mentions(quote, ("all other purchases", "everything else", "all other")) and not named:
        return {**proposal, "selection": "fixed", "picks": None, "hasOtherChoices": False, "categories": ["everything-else"]}
    if len(named) == 1:
        return {**proposal, "selection": "fixed", "picks": None, "hasOtherChoices": False, "categories": named}
    return proposal


def _retype_rotating(proposal):
    """A "choose" or "top-spend" rule, or a base rate, whose quote says the categories change and says nothing
    about who picks them, is a rotating rule that was mislabeled (the model reads "different places you shop
    each quarter" as "top spend", or as "everything else"). Its categories were guessed, so they are dropped."""
    if not isinstance(proposal, dict):
        return proposal
    selection = proposal.get("selection")
    base_rate = selection == "fixed" and proposal.get("categories") == ["everything-else"]
    if selection not in ("choose", "top-spend") and not base_rate:
        return proposal
    quote = normalize(proposal["quote"]) if isinstance(proposal.get("quote"), str) else ""
    says_who_picks = bool(selection in SELECTION_WORDS) and mentions(quote, SELECTION_WORDS[selection])
    if mentions(quote, ROTATING_WORDS) and not says_who_picks:
        # A base rate never says "at different places you shop each quarter": it is the rotating bonus.
        return {**proposal, "selection": "rotating", "categories": [], "picks": None, "hasOtherChoices": False}
    return proposal


_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_TOP_N = re.compile(r"\btop (\d+|two|three|four|five) (?:eligible )?categor")
_FROM_N = re.compile(r"\bfrom (\d+|two|three|four|five|six|seven|eight|nine|ten) (?:eligible )?categories")


def _count(word: str) -> int:
    return int(word) if word.isdigit() else _NUMBER_WORDS[word]


def _retype_top_spend(proposal):
    """A "fixed" rule whose quote says the card picks the top N categories by spending ("Earn 4X points on the top 2
    categories where your business spends the most each billing cycle from 6 categories:") is a top-spend rule that was
    mislabeled: the model reads one of the listed categories as the rule's. It keeps the categories it named, picks is
    N, and when the quote says the list has more categories than the rule names, hasOtherChoices is true: the rest are
    for the reviewer to add. Rules that rotate, or say who chooses, are left alone."""
    if not isinstance(proposal, dict) or proposal.get("selection") != "fixed" or not isinstance(proposal.get("quote"), str):
        return proposal
    if proposal.get("paysWith") or proposal.get("merchants") or proposal.get("categories") in (None, [], ["everything-else"]):
        return proposal
    quote = normalize(proposal["quote"])
    top = _TOP_N.search(quote)
    if not top or mentions(quote, ROTATING_WORDS) or not mentions(quote, SELECTION_WORDS["top-spend"]):
        return proposal
    categories = proposal["categories"]
    listed = _FROM_N.search(quote)
    return {**proposal, "selection": "top-spend", "picks": _count(top.group(1)),
            "hasOtherChoices": bool(listed and _count(listed.group(1)) > len(categories))}


def with_defaults(proposal):
    """A proposal with every field the model left out (RULE_DEFAULTS), and its unit read from its quote when it gave
    none: a percent in the quote is percent, points, miles or X are per-dollar. A field the model did give is kept."""
    if not isinstance(proposal, dict):
        return proposal
    filled = {**{field: (list(value) if isinstance(value, list) else value) for field, value in RULE_DEFAULTS.items()}, **proposal}
    if filled.get("unit") is None and isinstance(filled.get("quote"), str):
        quote = filled["quote"]
        filled["unit"] = _rate_unit(quote) or ("percent" if "%" in quote else "per-dollar")
    return filled


def split_fixed(proposal) -> list:
    """Tidy-ups of what the model proposed that change nothing about its meaning: a rotating rule mislabeled
    as choose or top-spend is retyped, and a "fixed" rule that lists several categories says the rate applies to each, so it becomes one rule
    per category with the same quote, and each is then checked on its own. The model does this often
    ("3% on dining, groceries and streaming"); nothing about the rule changes. A "choose" or "top-spend" rule
    that picks as many categories as it lists is fixed in the same way."""
    proposal = _unstated_cap(_retype_rotating(_fill_base_category(with_defaults(proposal))))
    categories = proposal.get("categories") if isinstance(proposal, dict) else None
    picks = proposal.get("picks") if isinstance(proposal, dict) else None
    if (
        isinstance(proposal, dict) and proposal.get("selection") in ("choose", "top-spend") and isinstance(categories, list)
        and categories and isinstance(picks, int) and not isinstance(picks, bool) and picks >= len(categories)
    ):
        # "Choose 3 of these 3" leaves nothing to choose: every listed category earns the rate. (Categories
        # the model saw but the catalog lacks, such as entertainment, stay out, as in any fixed rule.)
        proposal = {**proposal, "selection": "fixed", "picks": None, "hasOtherChoices": False}
    proposal = _retype_top_spend(proposal)
    categories = proposal.get("categories") if isinstance(proposal, dict) else None
    if isinstance(proposal, dict) and proposal.get("selection") == "fixed" and isinstance(categories, list) and len(categories) > 1:
        return [
            {**proposal, "categories": [category], "conditions": _conditions_about(proposal.get("conditions"), category)}
            for category in categories
        ]
    return [proposal]


def _conditions_about(conditions, category) -> list:
    """The conditions that apply to one category of a split rule: those about it, and those that name no
    category at all. A sentence about supermarkets belongs to groceries, not to dining."""
    if not isinstance(conditions, list) or category not in CATEGORIES:
        return conditions
    kept = []
    for condition in conditions:
        text = normalize(condition) if isinstance(condition, str) else ""
        about_this = mentions(text, CATEGORIES[category])
        about_another = any(mentions(text, words) for name, words in CATEGORIES.items() if name not in (category, "everything-else"))
        if about_this or not about_another:
            kept.append(condition)
    return kept


def calendar_rules(rules: list[dict], text: str, today: str, url: str | None = None) -> list[dict]:
    """A dated rotating rule for each quarter the page's calendar names (quarters.read_calendar) that hasn't ended
    by `today`: the card's rotating rule, with its rate, cap and activation, given that quarter's dates and the
    categories its names stand for, and its cap if the quarter states one. A name that is no category (a charity, Amazon: brands aren't category words)
    is kept in "merchants", so the bonus still says where it applies. No calendar rule without a rotating rule:
    the calendar names no rate. Each is marked verified "calendar": its quote is the calendar's lines, which
    usually name no rate, so the quote checks (and fixing it in the review) don't apply. `url` is the calendar's page,
    when that isn't the page the rotating rule came from."""
    rotating = [r for r in rules if r["selection"] == "rotating" and not r["categories"] and r["validFrom"] is None]
    if not rotating:
        return []
    base = max(rotating, key=lambda r: (r["capAmount"] is not None, len(r["requires"]), len(r["conditions"])))
    made = []
    for quarter in quarters.read_calendar(text):
        if quarter.end < today:
            continue
        categories, merchants = [], []
        for name in quarter.names:
            flat = normalize(name)
            named = [c for c, words in CATEGORIES.items() if c != "everything-else" and mentions(flat, words)]
            if "travel" in named and set(named) <= TRAVEL_FAMILY:  # "Chase Travel", "Norwegian Cruise Line"
                named = ["travel"]
            if len(named) == 1:
                categories += [c for c in named if c not in categories]
            else:
                merchants.append(name)
        conditions = base["conditions"] + [note for note in quarter.notes if note not in base["conditions"]]
        cap = {} if quarter.cap is None else {"capAmount": quarter.cap, "capPeriod": "quarter", "capUnknown": False}
        made.append({
            **base, **cap, "categories": categories, "merchants": merchants, "validFrom": quarter.start, "validTo": quarter.end,
            "conditions": conditions[:MAX_CONDITIONS], "verified": "calendar",
            "evidence": {**base["evidence"], "quote": quarter.quote, "url": url or base["evidence"]["url"]},
        })
    return made


def rotates(candidate: dict | None) -> bool:
    """Whether a candidate has a Rotating bonus, or an earlier extraction of the card did (its `rotated`, which
    process_cards keeps). One bad extraction can lose the rule, and that must not drop the card from the refresh."""
    candidate = candidate or {}
    return bool(candidate.get("rotated")) or any(rule["selection"] == "rotating" for rule in candidate.get("rules", []))


def quarters_page(card: dict, page_text: str, calendar: str | None) -> tuple[str, str | None]:
    """The text a card's quarters are read from and, for calendar_rules, that page's URL when it isn't the card's own:
    its calendar page's if one is saved (`calendar`), else its own page's."""
    return (calendar, card.get("calendarUrl")) if calendar else (page_text, None)


def add_calendar_rules(candidate: dict, text: str, today: str, url: str | None = None) -> int:
    """Give a candidate the dated rules its saved page's calendar has for it and it lacks, and say how many. The
    calendar is read, not asked about, so a card extracted before its calendar could be read gets its quarters
    without a model run, and the rules a person has already decided on stay exactly as they are. A saved quarter
    rule the calendar now reads differently (the same quarter and names, another cap) is replaced, so it waits for
    review again. `url` is the calendar's page, as for calendar_rules."""
    read = calendar_rules(candidate["rules"], text, today, url)
    named = {_quarter_names(rule): _merge_key(rule) for rule in read}
    rules = {_merge_key(rule): rule for rule in candidate["rules"]
             if rule["verified"] != "calendar" or named.get(_quarter_names(rule), _merge_key(rule)) == _merge_key(rule)}
    before = len(rules)
    for rule in read:
        rules.setdefault(_merge_key(rule), rule)
    added = len(rules) - before
    if added:
        candidate["rules"] = _in_order(rules.values())
        candidate["needs"] = _needs(candidate["rules"])
        candidate["warnings"] += [w for w in card_warnings(candidate["rules"]) if w not in candidate["warnings"]]
    return added


def without_covered(rules: list[dict]) -> list[dict]:
    """The rules without any that says less than another: a category paid one way, beside the same rate for any
    purchase paid that way. A page says both ("3% on online purchases made through PayPal", "3% when you checkout
    with PayPal"), and only the wider one is needed."""
    def terms(rule):
        return _merge_key(rule)[1:]  # all it says but its categories

    wide = {terms(rule) for rule in rules if rule.get("paysWith") and not rule["categories"] and not rule.get("merchants")}
    return [rule for rule in rules if not (rule.get("paysWith") and rule["categories"] and terms(rule) in wide)]


def _quarter_names(rule: dict) -> tuple:
    """Which quarter a calendar's rule is about, and what it names for it."""
    return rule["validFrom"], rule["validTo"], tuple(rule["categories"]), tuple(rule.get("merchants") or [])


def _needs(rules: list[dict]) -> list[str]:
    return sorted({need for rule in rules for need in rule["needs"]})


def _in_order(rules) -> list[dict]:
    return sorted(rules, key=lambda r: (r["categories"][0] if r["categories"] else "~", -r["rate"]))  # "~" sorts rotating rules last


# Rate sentences no rule covers after the chunks, asked about together in one call. One call per sentence cost a whole
# reply each (497 of 1,066 calls on the full run of 2026-11); together they share one.
MAX_FOLLOW_UPS = 12
_REWARD_SENTENCE = re.compile(r"\b(earn|earns|earning|cash back|points|miles)\b", re.I)


# Lines the model needs to read a rate: reward words, exclusions and limits (footnotes often say "excludes ..." with no number).
# Rates are found by has_rates; these words only catch the conditions and limits that sit beside a rate.
_RELEVANT = re.compile(
    r"\b(exclud\w*|not eligible|does not|may not|limit\w*|each (?:quarter|month|billing cycle)|activat\w*|enroll\w*)\b",
    re.I,
)


def model_text(text: str) -> str:
    """What the model reads: the lines that state a rate or a condition on one, and the line before and after
    each. Navigation, legal boilerplate and marketing with no rate are left out. The quote checks still use the
    whole saved page, so nothing here can make a quote look valid that isn't on the page."""
    lines = text.splitlines()
    keep: set[int] = set()
    for i, line in enumerate(lines):
        if has_rates(line) or _RELEVANT.search(line):
            keep.update(j for j in (i - 1, i, i + 1) if 0 <= j < len(lines))
    return "\n".join(lines[i] for i in sorted(keep) if lines[i].strip())


# "2% additional Cash Back rewards on top of the 1%": the page saying a bonus is added to the base rate.
_ON_TOP = re.compile(r"\badditional\b.*\bon top of\b|\bin addition to (?:the|your) (?:base|\d)", re.I)


def stacking_quotes(text: str, limit: int = 3) -> list[str]:
    """Rate sentences that say a bonus is on top of the base rate. They are what a person reads before turning on
    "bonuses add up" for a card (review.set_option); no rule is changed by them."""
    return [sentence for sentence in rate_sentences(text) if _ON_TOP.search(sentence)][:limit]


def rate_sentences(text: str) -> list[str]:
    """Sentences that state a reward rate (a percent or an X multiplier next to earn, cash back, points or miles)."""
    found: list[str] = []
    # A split needs a capital or digit after the full stop, so "U.S. supermarkets" stays whole, and never follows an
    # abbreviation like "U.S.", so a heading's "U.S. Gas Stations" does too. Footnote marks after the full stop
    # ("(then 1%).‡") still end the sentence: otherwise a list of them runs together past MAX_CONDITION_CHARS and its
    # rates are never looked for.
    for block in text_blocks(text):
        for piece in re.split(r"(?<=[.!?])(?<!\b[A-Z]\.[A-Z]\.)[‡†¤*§]*\s+(?=[A-Z0-9\"“‘])", block):
            if (
                piece and len(piece) <= MAX_CONDITION_CHARS and has_rates(piece) and _REWARD_SENTENCE.search(piece)
                and piece not in found
            ):
                found.append(piece)
    return found


# "Earn up to 75% more points": the size of a relationship boost, not a rate.
_UP_TO_MORE = re.compile(r"up to (?:an? )?\d+(?:\.\d+)?% more")


def _only_a_boost(sentence: str, rows: dict[str, str]) -> bool:
    """Whether a rate sentence is a boost the result needn't have and the model can't add by reading it alone: a
    tier table's cell (tier_rows: the row that makes it a boost isn't in the sentence) or "up to 75% more"."""
    flat = normalize(sentence)
    return flat in rows or bool(_UP_TO_MORE.search(flat))


def _covered(sentence: str, rules: list[dict]) -> bool:
    """Whether the result has the rate this sentence states: an accepted rule quotes it (or part of it, or all
    of it), or accepted rules give a rate the sentence states to every category it names. Pages state a rate
    several times (a heading, the sentence under it, an FAQ) and a rule keeps one quote, so the restatements
    aren't missing rates. A sentence that names no category, such as a heading cut short at "U.S." ("3% Cash
    Back at U.S."), is covered by any rule at a rate it states. A rate the result lacks is never covered."""
    flat = normalize(sentence)
    if any(normalize(rule["evidence"]["quote"]) in flat or flat in normalize(rule["evidence"]["quote"]) for rule in rules):
        return True
    rates = numbers_in(sentence)
    named = [name for name, words in CATEGORIES.items() if name != "everything-else" and mentions(flat, words)]
    if not named and mentions(flat, CATEGORIES["everything-else"]):
        named = ["everything-else"]  # "on all eligible purchases" inside a category's sentence isn't the base rate
    stated = [rule for rule in rules if float(rule["rate"]) in rates]
    if not named:
        return bool(stated)
    return all(any(name in rule["categories"] for rule in stated) for name in named)


LIST_ITEMS_MAX = 10
_DOLLARS = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")


def read_list(proposal, text: str, page_norm: str, rows: dict[str, str]):
    """A top-spend or choose rule whose quote says the categories are a list of N ("... on the top 2 categories where your
    business spends the most each billing cycle from 6 categories:"), read from the page: the N lines under the quote
    (the page's bullets) give the rule's categories, and the sentence after them gives its cap. The model names one or
    two of the list and leaves the cap, which is in a paragraph apart from the quote.

    A line gives a category only when its words, outside parentheses (those are examples: "advertising in select media
    (online, TV, radio)" is not online shopping), name exactly one catalog category. The others are left for the reviewer, and
    hasOtherChoices says the list has more than the rule names. The cap comes from the first sentence in the next three
    lines that states a dollar amount and a period after it and that makes the whole rule pass the checks as its quote; the
    sentence replaces the quote, so the evidence is still the page's own words."""
    if not isinstance(proposal, dict) or proposal.get("selection") not in ("choose", "top-spend") or not isinstance(proposal.get("quote"), str):
        return proposal
    quote = normalize(proposal["quote"])
    listed = _FROM_N.search(quote)
    if not listed or not 2 <= _count(listed.group(1)) <= LIST_ITEMS_MAX:
        return proposal
    count = _count(listed.group(1))
    lines = [line for line in text.splitlines() if normalize(line)]
    at = next((number for number, line in enumerate(lines) if quote in normalize(line)), None)
    if at is None or len(lines) < at + 1 + count:
        return proposal
    found, matched = [], 0
    for item in lines[at + 1 : at + 1 + count]:
        words = normalize(re.sub(r"\([^)]*\)", " ", item))
        named = [name for name, group in CATEGORIES.items() if name != "everything-else" and mentions(words, group)]
        if len(named) == 1:
            matched += 1
            if named[0] not in found:
                found.append(named[0])
    if found:
        proposal = {**proposal, "categories": found, "hasOtherChoices": matched < count}
    if proposal.get("capAmount") is None:
        for sentence in (s for line in lines[at + 1 + count : at + 4 + count] for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line)):
            amount = _DOLLARS.search(sentence)
            if not amount:
                continue
            after = normalize(sentence[amount.end():])
            periods = [(after.find(word), period) for period, words in PERIOD_WORDS.items() for word in words if word in after]
            if not periods:
                continue
            capped = {**proposal, "quote": sentence.strip(), "capAmount": float(amount.group(1).replace(",", "")), "capPeriod": min(periods)[1]}
            capped.pop("capUnknown", None)
            if validate_rule(capped, page_norm, rows) is None:
                return capped
    return proposal


def judge(proposal, text: str, page_norm: str, rows: dict[str, str], page: "CardPage") -> tuple:
    """(the proposal, why it can't be kept or None). When the quote isn't on the page word for word because the model
    skipped part of a tile, the page's own words replace it first (repair_quote); then every check runs."""
    quote = proposal.get("quote") if isinstance(proposal, dict) else None
    if isinstance(quote, str) and quote.strip() and normalize(quote) not in page_norm:
        repaired = repair_quote(quote, text)
        if repaired:
            proposal = {**proposal, "quote": repaired}
    proposal = read_list(proposal, text, page_norm, rows)
    return proposal, validate_rule(proposal, page_norm, rows) or page.other_card_problem(proposal["quote"])


def merge_rule(accepted: dict[tuple, dict], rule: dict) -> None:
    """Keep a rule once. The same rule seen again (the model words a quote a little differently in each part of a page)
    may carry a condition or requirement the first time lacked."""
    entry = accepted.setdefault(_merge_key(rule), rule)
    entry["conditions"] += [c for c in rule["conditions"] if c not in entry["conditions"]]
    entry["requires"] += [q for q in rule["requires"] if q not in entry["requires"]]
    entry["needs"] = needs_of(entry)


def extract_card(
    card: dict, text: str, page_hash: str, complete, model: str, max_chars: int = CHUNK_CHARS, progress=None,
    follow_up: bool = True, today: str | None = None, calendar: str | None = None,
) -> dict:
    """The candidate for one card: accepted rules, card-wide conditions, rejected proposals with reasons,
    and a status: ok, no-rules (the page states none), wrong-page (it doesn't name the card) or failed
    (the model could not be read for at least one chunk, so the result is incomplete).

    After the chunks, the sentences that state a rate but that no accepted rule covers yet are asked about together,
    in one call (up to MAX_FOLLOW_UPS of them, the longest first). The model skips sentences in a long chunk; asking
    about them apart from the page catches them. Before that, a long part the model returned no rules for is asked again in pieces
    (RETRY_CHUNK_CHARS). Last, the page's quarterly calendar gives the rotating rule a dated rule for each quarter
    it names that hasn't ended by `today` (calendar_rules); `calendar` is the text of the card's calendar page, if
    it has one, and only that page is read for quarters then.
    Another card's sentences and a boost's tier cells or "up to N% more" are neither asked about nor missed."""
    candidate = _empty_candidate(card, model, PROMPT_VERSION, page_hash, "ok")
    if not name_on_page(card["name"], text):
        candidate["status"] = "wrong-page"
        return candidate

    page_norm, rows = normalize(text), tier_rows(text)
    page = CardPage(card, text)
    accepted: dict[tuple, dict] = {}
    errors: list[str] = []

    def ask(chunk: str):
        """The model's (proposals, card conditions) for one piece of text, or None after its attempts."""
        for _ in range(ATTEMPTS_PER_CHUNK):
            try:
                return parse_reply(complete(build_messages(card, chunk)))
            except (OSError, ValueError) as problem:
                message = f"{type(problem).__name__}: {problem}"[:700]
                if message not in errors:
                    errors.append(message)
        return None

    def take(reply) -> None:
        proposals, card_conditions = reply
        for proposal in (split for raw in proposals for split in split_fixed(raw)):
            proposal, reason = judge(proposal, text, page_norm, rows, page)
            if reason:
                candidate["rejected"].append({"rule": proposal, "reason": reason})
                continue
            merge_rule(accepted, candidate_rule(proposal, card["sourceUrl"], page_hash, "page"))
        for condition in card_conditions:
            problem = check_condition(condition, page_norm) or (
                None if len(candidate["cardConditions"]) < MAX_CARD_CONDITIONS else "too many card conditions"
            )
            if problem:
                candidate["rejected"].append({"cardCondition": condition, "reason": problem})
            elif condition.strip() not in candidate["cardConditions"]:
                candidate["cardConditions"].append(condition.strip())

    def uncovered(piece: str) -> bool:
        rules = list(accepted.values())
        return any(not _covered(sentence, rules) for sentence in _this_cards_sentences(piece, page, rows))

    failures = 0
    to_ask = [c for c in chunk_lines(model_text(text), max_chars) if has_rates(c)]
    for number, chunk in enumerate(to_ask, 1):
        if progress:
            progress(number, len(to_ask))  # may raise Stopped to end the card early
        reply = ask(chunk)
        if reply is None:
            failures += 1
            continue
        take(reply)
        if not reply[0] and len(chunk) > RETRY_CHUNK_CHARS:
            # No rules for a part that states rates: qwen answers a long part with none at once and finds them in
            # its pieces. Follow-ups alone can't make up for it: they stop at MAX_FOLLOW_UPS.
            # Only pieces with a rate sentence of this card's that no rule covers yet: a piece of another card's rates,
            # or one the rules already cover, can add nothing (Discover's page asked 11 times, Wells Fargo Reflect's 6).
            for piece in (p for p in chunk_lines(chunk, RETRY_CHUNK_CHARS) if uncovered(p)):
                retry = ask(piece)  # like a follow-up, a miss here is no failure: the part's own reply was read
                if retry is not None:
                    take(retry)

    this_cards = _this_cards_sentences(text, page, rows)
    asked = follow_up_sentences(this_cards, list(accepted.values())) if follow_up else []
    candidate["followUps"] = len(asked)
    if asked:
        reply = ask("\n".join(asked))  # a miss here is not a failure of the card: the chunks already covered the rest
        if reply is not None:
            take(reply)
    quarters_text, quarters_url = quarters_page(card, text, calendar)
    for rule in calendar_rules(list(accepted.values()), quarters_text, today or date.today().isoformat(), quarters_url):
        accepted.setdefault(_merge_key(rule), rule)  # two calendars naming a quarter the same way are one rule
    still_missing = [s for s in this_cards if not _covered(s, list(accepted.values()))]

    candidate["rules"] = _in_order(without_uncapped_twins(without_covered(list(accepted.values()))))
    candidate["needs"] = _needs(candidate["rules"])
    candidate["warnings"] = card_warnings(candidate["rules"]) + _missing_warning(still_missing)
    if failures:
        candidate["status"] = "failed"
        candidate["errors"] = errors
    elif not accepted:
        candidate["status"] = "no-rules"
    return candidate


def follow_up_sentences(sentences: list[str], rules: list[dict]) -> list[str]:
    """The rate sentences to ask about after the chunks: those no rule covers, the longest first, up to MAX_FOLLOW_UPS.
    The longest go first because a sentence carries the cap and terms its heading leaves out ("3% Cash Back at U.S. Gas
    Stations" above "3% cash back at U.S. gas stations on up to $6,000 per year"), and a sentence already inside a longer
    one that is asked adds nothing."""
    chosen: list[str] = []
    for sentence in sorted(sentences, key=len, reverse=True):
        if len(chosen) == MAX_FOLLOW_UPS:
            break
        flat = normalize(sentence)
        if _covered(sentence, rules) or any(flat in normalize(longer) for longer in chosen):
            continue
        chosen.append(sentence)
    return chosen


def without_uncapped_twins(rules: list[dict]) -> list[dict]:
    """The rules without one that is another with its cap left out: the same fixed rate on the same category, once from
    a sentence that states the cap and once from a heading or tile that doesn't. A rate can't be both capped and not, and
    the sentence that names the cap is the fuller reading. Rotating and chosen rates are left alone."""
    def terms(rule):
        key = list(_merge_key(rule))
        key[5] = key[6] = None  # capAmount, capPeriod
        return tuple(key)

    def fixed(rule):
        return rule["selection"] == "fixed" and rule["categories"]

    capped = {terms(rule) for rule in rules if fixed(rule) and rule.get("capAmount") is not None}
    return [rule for rule in rules
            if not fixed(rule) or rule.get("capAmount") is not None or rule.get("capUnknown") or terms(rule) not in capped]


def _this_cards_sentences(text: str, page: "CardPage", rows: dict[str, str]) -> list[str]:
    """The page's rate sentences that are this card's. Another card's rates are no loss, and a boost's tier cell or
    "up to N% more" is no rate the model can add alone."""
    return [s for s in rate_sentences(text) if not page.other_card_problem(s) and not _only_a_boost(s, rows)]


def _missing_warning(still_missing: list[str]) -> list[str]:
    """The page states these rates and the result doesn't have them: an "ok" that isn't complete must say so."""
    if not still_missing:
        return []
    return [f"{len(still_missing)} rate sentence(s) on the page aren't in the result, e.g. {still_missing[0][:120]!r}"]


def recheck_rejected(card: dict, candidate: dict, text: str) -> int:
    """Run a candidate's rejected proposals through the checks again, without asking the model, and keep the ones that
    now pass: the checks improve (a quote that skipped a heading is repaired, a top-2 rule is retyped) and a saved
    extraction shouldn't need the model again to benefit. A top-spend or choose rule is read again too: its list of
    categories and its cap come from the page (read_list). Changes `candidate` in place and returns how many rules were
    gained or changed. A decision already made stays with its rule: a rule's key is its content, and these are new rules."""
    page_norm, rows = normalize(text), tier_rows(text)
    page = CardPage(card, text)
    accepted = {_merge_key(rule): rule for rule in candidate["rules"]}
    read_again = 0
    for key, rule in list(accepted.items()):  # a list the extraction named too few of is read from the page now
        if rule["selection"] in ("choose", "top-spend") and rule["verified"] == "page":
            proposal = {**{f: rule.get(f) for f in RULE_FIELDS if f != "quote"}, "quote": rule["evidence"]["quote"]}
            read = read_list(proposal, text, page_norm, rows)
            if read != proposal and validate_rule(read, page_norm, rows) is None:
                del accepted[key]
                read_again += 1
                merge_rule(accepted, candidate_rule({**read, "capUnknown": False}, rule["evidence"]["url"], rule["evidence"]["pageHash"], "page"))
    before, still_rejected = len(accepted), []
    for entry in candidate["rejected"]:
        if "rule" not in entry:
            still_rejected.append(entry)
            continue
        for proposal in split_fixed(entry["rule"]):
            proposal, reason = judge(proposal, text, page_norm, rows, page)
            if reason:
                still_rejected.append({"rule": proposal, "reason": reason})
            else:
                merge_rule(accepted, candidate_rule(proposal, card["sourceUrl"], candidate.get("pageHash"), "page"))
    gained = len(accepted) - before + read_again
    candidate["rejected"] = still_rejected
    if gained:
        candidate["rules"] = _in_order(without_covered(list(accepted.values())))
        candidate["needs"] = _needs(candidate["rules"])
        candidate["warnings"] = card_warnings(candidate["rules"]) + _missing_warning(
            [s for s in _this_cards_sentences(text, page, rows) if not _covered(s, candidate["rules"])])
        if candidate.get("status") == "no-rules":
            candidate["status"] = "ok"
    return gained


def redirected_candidate(card: dict, entry: dict, page_hash: str | None, model: str) -> dict | None:
    """The candidate for a card whose page sent the reader up to a listing (fetch.redirected_up), or None. It is
    "wrong-page" with a note saying where it ended up, and the model isn't asked: the page's rates are other cards'."""
    final = fetch.redirected_up(entry)
    if final is None:
        return None
    candidate = _empty_candidate(card, model, PROMPT_VERSION, page_hash, "wrong-page")
    candidate["note"] = f"The page redirected to {final}, a page above this card's own: its rates are other cards'. Find the card's own page and set it in url-overrides.json."
    return candidate


def read_from_current_pages(candidate: dict | None, entry: dict) -> bool:
    """Whether a saved candidate was read from the text a model would read of the card's pages now (fetch.reading_hash).
    A change elsewhere on a page (menus, scripts' text) leaves it current, and so does a new model or prompt: running one on
    an unchanged page is a person's choice (force), since it would only reword rules a person may have decided on. A
    candidate saved before readings were kept is current while its pages are exactly as they were."""
    if not candidate:
        return False
    reading = fetch.reading_hash(entry)
    if reading and candidate.get("readingHash"):
        return candidate["readingHash"] == reading
    return candidate.get("pageHash") == fetch.pages_hash(entry)


def current(candidate: dict | None, entry: dict) -> bool:
    """Whether a card's saved candidate needs no extracting: it didn't fail and was read from its pages as they are now
    (read_from_current_pages). One that didn't fail and isn't current is Out of date. A card whose page redirected up to a
    listing is current only once its candidate says "wrong-page" (redirected_candidate)."""
    if not candidate or not read_from_current_pages(candidate, entry):
        return False
    if fetch.redirected_up(entry):
        return candidate.get("status") == "wrong-page"
    return candidate.get("status") != "failed"


def up_to_date(path: Path, entry: dict) -> bool:
    """Whether the candidate saved at `path` is current (current)."""
    return current(fetch.read_json(path, None), entry)


def out_of_date(candidate: dict | None, entry: dict) -> bool:
    """Whether a card's rules were read from text a model would no longer read on its pages: it has a candidate that didn't
    fail and isn't current. A failed extraction is a card to extract again, but not Out of date."""
    return bool(candidate) and candidate.get("status") != "failed" and not current(candidate, entry)


def note_readings(cards: list[dict], state: dict, cache: Path, candidates: Path) -> int:
    """Note the reading (fetch.reading_hash) on each candidate saved before readings were kept whose pages are still the
    ones it was read from, so a later change elsewhere on a page doesn't make it Out of date. Run before pages are
    fetched again: after, the pages it was read from may be gone. Returns how many were noted."""
    noted = 0
    for card in cards:
        path = candidates / f"{card['id']}.json"
        candidate, entry = fetch.read_json(path, None), state.get(card["id"], {})
        if not candidate or candidate.get("readingHash") or candidate.get("pageHash") != fetch.pages_hash(entry):
            continue
        reading = fetch.saved_reading_hash(card["id"], entry, cache)
        if reading:
            fetch.write_json(path, {**candidate, "readingHash": reading})
            noted += 1
    return noted


class ServerProblem(Exception):
    """The model server isn't answering, refuses the key, or doesn't have the chosen model."""


class Stopped(Exception):
    """A running job was asked to stop."""


def check_server(client: ChatServer) -> list[str]:
    """The model ids the server lists, or ServerProblem saying what to fix. A server with no model list
    (HTTP 404/405) is taken on trust, and the model id is used as given."""
    try:
        available = client.models()
    except ServerHTTPError as problem:
        if problem.code in (401, 403):
            raise ServerProblem(
                f"The server at {client.base_url} refused the API key (HTTP {problem.code}). Check the key in the page's settings."
            ) from problem
        if problem.code in (404, 405, 501):
            return []
        raise ServerProblem(f"The server at {client.base_url} answered badly: {problem}") from problem
    except (OSError, ValueError, KeyError, TypeError) as problem:
        raise ServerProblem(f"The model server isn't answering at {client.base_url} ({problem}). Is it running?") from problem
    if client.model not in available:
        raise ServerProblem(f"The server has no model {client.model!r}. It lists: {', '.join(available) or 'nothing'}.")
    return available


def has_page(card: dict, state: dict, cache: Path) -> bool:
    entry = state.get(card["id"], {})
    return bool(entry.get("hash")) and fetch.text_saved(card["id"], entry, cache)


def summarize_calls(calls: list[dict]) -> dict:
    """Totals for the model calls made for one card: how many, how long, and how many tokens went where."""
    def total(get) -> int:
        return sum(get(call) or 0 for call in calls)

    return {
        "calls": len(calls),
        "seconds": round(sum(call["seconds"] for call in calls), 1),
        "promptTokens": total(lambda c: (c.get("usage") or {}).get("prompt_tokens")),
        "cachedTokens": total(lambda c: ((c.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens")),
        "replyTokens": total(lambda c: (c.get("usage") or {}).get("completion_tokens")),
        "reasoningTokens": total(lambda c: ((c.get("usage") or {}).get("completion_tokens_details") or {}).get("reasoning_tokens")),
    }


def process_cards(
    chosen: list[dict], *, state: dict, client: ChatServer, chunk_chars: int, force: bool,
    cache: Path, candidates: Path, emit, ensure_server=None, progress=None, should_stop=None, follow_up: bool = True,
) -> dict[str, int]:
    """Extract rules for the chosen cards one at a time, saving each candidate as it finishes.

    `emit(event)` hears about every card: {"event": "card-start", ...} then {"event": "card", "status": ...}.
    `ensure_server()` runs once, just before the first card that needs the model (a card redirected to another
    card's page, or one already up to date, doesn't). `progress(card_id, done, total)` hears about each chunk sent. `should_stop()` is asked
    between cards, and `progress` may raise Stopped to end a card early."""
    counts: dict[str, int] = {}
    server_checked = False
    for number, card in enumerate(chosen, 1):
        if should_stop and should_stop():
            raise Stopped
        base = {"index": number, "total": len(chosen), "id": card["id"], "name": card["name"]}
        entry = state.get(card["id"], {})
        page_hash, reading = fetch.pages_hash(entry), fetch.reading_hash(entry)
        text = (cache / card["id"] / "latest.txt").read_text(encoding="utf-8") if has_page(card, state, cache) else None
        calendar = fetch.saved_calendar(card, cache)
        path = candidates / f"{card['id']}.json"
        redirected = redirected_candidate(card, entry, page_hash, client.model)
        if redirected:
            redirected["readingHash"] = reading
            emit({"event": "card-start", **base, "kind": "redirected"})
            fetch.write_json(path, redirected)
            counts["wrong-page"] = counts.get("wrong-page", 0) + 1
            emit({"event": "card", **base, "status": "wrong-page", "rules": 0, "rejected": 0, "errors": [], "warnings": [redirected["note"]]})
            continue
        previous = fetch.read_json(path, None)
        if not force and current(previous, entry):
            if reading and not previous.get("readingHash"):  # read before readings were kept: note it, so a menu change isn't a change
                fetch.write_json(path, {**previous, "readingHash": reading})
            counts["up-to-date"] = counts.get("up-to-date", 0) + 1
            emit({"event": "card", **base, "status": "up-to-date", "rules": None, "rejected": None, "errors": []})
            continue
        if not server_checked:
            if ensure_server:
                ensure_server()
            server_checked = True
        emit({"event": "card-start", **base, "kind": "model"})
        calls: list[dict] = []

        def timed(messages: list[dict]) -> str:
            started = time.monotonic()
            try:
                return client.complete(messages)
            finally:
                calls.append({"seconds": time.monotonic() - started, **client.last_meta})

        candidate = extract_card(
            card, text, page_hash, timed, client.model, chunk_chars,
            progress=(lambda done, total, _id=card["id"]: progress(_id, done, total)) if progress else None,
            follow_up=follow_up, calendar=calendar,
        )
        candidate["stats"] = summarize_calls(calls)
        candidate["readingHash"] = reading
        if rotates(previous):
            candidate["rotated"] = True
        fetch.write_json(path, candidate)
        counts[candidate["status"]] = counts.get(candidate["status"], 0) + 1
        emit({
            "event": "card", **base, "status": candidate["status"], "rules": len(candidate["rules"]), "warnings": candidate.get("warnings", []),
            "rejected": len(candidate["rejected"]), "errors": candidate.get("errors", []), "stats": candidate.get("stats"),
        })
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Propose reward rules from fetched pages, using an OpenAI-compatible model server.")
    parser.add_argument("--only", nargs="+", default=[], metavar="ID")
    parser.add_argument("--issuer", default="")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--force", action="store_true", help="redo cards that aren't out of date: to read them with a new model or prompt")
    saved = fetch.read_json(SAVED_SETTINGS, {})  # what the web page (ui.py) last saved; flags override it
    parser.add_argument("--base-url", default=os.environ.get("LLM_BASE_URL") or os.environ.get("LM_STUDIO_URL") or saved.get("baseUrl", DEFAULT_URL))
    parser.add_argument("--model", default=os.environ.get("LLM_MODEL") or os.environ.get("LM_STUDIO_MODEL") or saved.get("model", DEFAULT_MODEL))
    parser.add_argument("--chunk-chars", type=int, default=saved.get("chunkChars", CHUNK_CHARS), help="page text sent to the model at a time")
    parser.add_argument("--max-tokens", type=int, default=saved.get("maxTokens", DEFAULT_MAX_TOKENS), help="reply limit, including any reasoning")
    parser.add_argument("--timeout", type=int, default=saved.get("timeoutSeconds", DEFAULT_TIMEOUT), help="seconds to wait for one reply")
    parser.add_argument("--extra-body", default=saved.get("extraBody", ""), metavar="JSON", help='fields added to every request, e.g. \'{"top_p": 0.9}\' (reasoning has --reasoning)')
    parser.add_argument("--prompt-suffix", default=saved.get("promptSuffix", ""), help='text added to the end of every prompt, e.g. "/no_think"')
    parser.add_argument("--response-mode", default=saved.get("responseMode", "json_schema"), choices=list(RESPONSE_MODES))
    parser.add_argument("--token-field", default=saved.get("tokenField", "max_tokens"), choices=TOKEN_FIELDS, help="name of the reply-limit field")
    parser.add_argument("--reasoning", default=saved.get("reasoning", ""), choices=["", *REASONING_EFFORTS],
                        help="how much the model reasons, sent as reasoning_effort (empty: the model's default)")
    parser.add_argument("--temperature", type=float, default=saved.get("temperature", 0), help="sampling temperature (omit with the page's settings if the model accepts only its default)")
    args = parser.parse_args()
    try:
        extra_body = json.loads(args.extra_body) if args.extra_body else {}
        if not isinstance(extra_body, dict):
            raise ValueError("it must be a JSON object")
    except ValueError as problem:
        sys.exit(f"--extra-body: {problem}")

    cards = fetch.read_json(fetch.SEED, {"cards": []})["cards"]
    state = fetch.read_json(fetch.STATE, {})
    chosen = [c for c in fetch.select(cards, args.only, args.issuer, None) if has_page(c, state, fetch.CACHE)]
    chosen = chosen[: args.limit] if args.limit else chosen
    if not chosen:
        sys.exit("No fetched pages match. Run fetch.py first.")

    if saved:
        print(f"Using model settings saved by the web page ({SAVED_SETTINGS.name}); flags override them.", flush=True)
    client = ChatServer(
        args.base_url, args.model, args.timeout, max_tokens=args.max_tokens, extra_body=extra_body,
        prompt_suffix=args.prompt_suffix, api_key=os.environ.get("LLM_API_KEY") or saved.get("apiKey", ""),
        response_mode=args.response_mode, token_field=args.token_field, temperature=args.temperature,
        reasoning_effort=args.reasoning,
    )

    def ensure_server() -> None:
        try:
            check_server(client)
        except ServerProblem as problem:
            sys.exit(str(problem))

    def show(event: dict) -> None:
        if event["event"] != "card":
            return
        counts_text = "" if event["rules"] is None else f"  {event['rules']} rules, {event['rejected']} rejected"
        print(f"[{event['index']}/{event['total']}] {event['status']:<14} {event['id']}{counts_text}", flush=True)
        for message in event["errors"][:2]:
            print(f"        {message}", flush=True)

    counts = process_cards(
        chosen, state=state, client=client, chunk_chars=args.chunk_chars, force=args.force,
        cache=fetch.CACHE, candidates=CANDIDATES, emit=show, ensure_server=ensure_server,
    )
    print("\n" + ", ".join(f"{count} {status}" for status, count in sorted(counts.items())))
    read_colors_after(chosen, client)
    return 1 if counts.get("failed", 0) / len(chosen) > fetch.FAILURE_LIMIT else 0


def read_colors_after(chosen: list[dict], client: "ChatServer") -> None:
    """Read the colors of the extracted cards that have images noted and no accepted color (colors.py), as the review
    page's Extract does, so a new card gets its color without a run of its own. A color is never a reason to ask about a
    card's rules again, and a color that can't be read only warns: the extraction did what it was for."""
    import colors  # here, not at the top: colors imports this module

    undecided = colors.choose(chosen, fetch.CACHE, colors.load_decisions(), [], "", False)
    if not undecided:
        return
    print(f"\nReading the colors of {len(undecided)} card(s) without an accepted color", flush=True)
    try:
        counts = colors.run(undecided, client, fetch.CACHE, colors.PROPOSALS, fetch.http_get, fetch.Throttle(fetch.DELAY_SECONDS),
                            emit=lambda card, proposal: print(f"  {proposal['status']:<10} {card['id']}  {proposal.get('color') or proposal.get('error') or ''}", flush=True))
    except ServerProblem as problem:
        print(f"Colors not read: {problem}", flush=True)
        return
    print(", ".join(f"{count} {status}" for status, count in sorted(counts.items())), flush=True)


if __name__ == "__main__":
    sys.exit(main())
