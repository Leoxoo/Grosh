#!/usr/bin/env python3
"""A local web page for the rewards catalog pipeline: see every card, pick the model, run and watch jobs.

    tools/rewards-catalog/start                              # opens http://127.0.0.1:8765 in your browser
    python3 tools/rewards-catalog/pipeline/ui.py            # the same, without opening it
    python3 tools/rewards-catalog/pipeline/ui.py --port 9000

It runs the same code as fetch.py and extract.py, on the same files, so the command line and the
page stay in step. Standard library only, apart from fetch.py's browser. It listens on 127.0.0.1 only, and refuses requests whose
Host isn't local or whose POSTs lack the X-Requested-With header, so a web page you visit can't
drive it.

What the page does:
  - works with any server that speaks the OpenAI chat completions API (LM Studio, OpenAI, vLLM, a
    vendor's own), including ones that need a bearer token; lists the server's models and lets you
    choose one, plus the reply limit, time limit, page size, output format and other request fields;
  - keeps the API key in cache/ui-settings.json (not committed, readable only by you) and never
    sends it back to the page;
  - tests the model on the real output schema, which shows at once whether the server accepts it;
  - runs one job at a time, either "fetch pages" or "extract rules", on all cards, the ones that
    need it, or the ones you tick, with a live log, a progress bar and a Stop button; or "refresh
    rotating cards", both stages on only the cards with a rotating bonus, which ends by saying what
    each card's quarters need;
  - runs the accuracy benchmark (bench/) with any model and settings, each run in a folder of its own under
    cache/bench/, and compares the runs, card by card, against bench/expected.json;
  - shows every card's fetch and extraction status, and for one card: the rules found, what was
    rejected and why, any error, the page's rate lines, and a "try" that shows the model's raw reply;
  - reviews: every rule with its quote, source and warnings, to accept or reject (review.py), and
    publishes the accepted ones to rewards-catalog.json (publish.py);
  - reads each card's color from its card art ("read card colors", colors.py), after extracting too, and
    shows it beside the image it came from to accept, reject or fix.
"""

from __future__ import annotations

import argparse
import base64
import http.client
import importlib.util
import json
import os
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from dataclasses import dataclass
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).parent))
import colors  # noqa: E402
import extract  # noqa: E402
import fetch  # noqa: E402
import opencard  # noqa: E402
import publish  # noqa: E402
import review  # noqa: E402

PAGE = Path(__file__).with_name("ui.html")
BENCH = Path(__file__).parent.parent / "bench"
# The server keeps the code it started with; the page it serves is read then too, so the two always match.
CODE = (*Path(__file__).parent.glob("*.py"), PAGE, BENCH / "score.py")
RESTART = "This page server started before its code changed: stop it (Ctrl-C) and start it again."


def code_stamp() -> float:
    """When the page server's code last changed: a server older than its code may not know what the page asks."""
    return max(f.stat().st_mtime for f in CODE if f.exists())


_score_spec = importlib.util.spec_from_file_location("bench_score", BENCH / "score.py")
bench_score = importlib.util.module_from_spec(_score_spec)
_score_spec.loader.exec_module(bench_score)
SAVED_RUN = "saved"  # the benchmark's name for cache/candidates: the results the Cards tab and the review use
OPENCARD_RUN = "opencard"  # the benchmark's name for OpenCard's rates (opencard.py), scored as a reference beside the runs
# The settings a benchmark run records (never the key), and those the Benchmark tab may set for one run.
RUN_SETTINGS = ("baseUrl", "model", "chunkChars", "followUps", "maxTokens", "timeoutSeconds", "responseMode", "tokenField",
                "temperature", "reasoning", "extraBody", "promptSuffix")
RUN_OVERRIDES = ("model", "chunkChars", "followUps", "maxTokens", "responseMode", "temperature", "reasoning", "extraBody", "promptSuffix")
# What an expected rule in bench/expected.json may say (PIPELINE.md, "The accuracy benchmark"); "optional" and "or" are about the rule.
EXPECTED_FIELDS = {"categories", "categoriesAtLeast", "selection", "rate", "paysWith", "merchants", "capAmount", "capPeriod", "picks", "requires"}
MAX_EXPECTED_RATE = 100


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_expected_rule(rule, reading: bool = False) -> str | None:
    """Why an expected rule (or, with `reading`, one of its "or" readings: only the fields that differ) can't be saved."""
    if not isinstance(rule, dict) or not rule:
        return "a rule is a set of fields"
    unknown = set(rule) - EXPECTED_FIELDS - (set() if reading else {"optional", "or"})
    if unknown:
        return f"unknown field(s): {', '.join(sorted(unknown))}"
    if not reading:
        if "selection" not in rule or "rate" not in rule:
            return "a rule needs a selection and a rate"
        if ("categories" in rule) == ("categoriesAtLeast" in rule):
            return "give its categories, or the categories it has at least: one of the two"
    for key in ("categories", "categoriesAtLeast"):
        if key in rule:
            if not isinstance(rule[key], list) or any(c not in extract.CATEGORIES for c in rule[key]):
                return f"{key} must list catalog categories"
    if "categoriesAtLeast" in rule and not rule["categoriesAtLeast"]:
        return "categoriesAtLeast needs at least one category"
    if "selection" in rule and rule["selection"] not in extract.SELECTIONS:
        return f"selection must be one of: {', '.join(extract.SELECTIONS)}"
    if "rate" in rule and not (_number(rule["rate"]) and 0 < rule["rate"] <= MAX_EXPECTED_RATE):
        return f"the rate must be a number above 0 and up to {MAX_EXPECTED_RATE}"
    if rule.get("capAmount") is not None and not (_number(rule["capAmount"]) and rule["capAmount"] > 0):
        return "a cap is an amount above 0"
    if rule.get("capPeriod") is not None and rule["capPeriod"] not in extract.PERIOD_WORDS:
        return f"capPeriod must be one of: {', '.join(extract.PERIOD_WORDS)}"
    if rule.get("picks") is not None and (isinstance(rule["picks"], bool) or not isinstance(rule["picks"], int) or rule["picks"] < 1):
        return "picks is a whole number from 1"
    if "requires" in rule and (not isinstance(rule["requires"], list) or any(r not in extract.REQUIRES for r in rule["requires"])):
        return f"requires lists any of: {', '.join(extract.REQUIRES)}"
    if "merchants" in rule and (not isinstance(rule["merchants"], list) or any(not isinstance(m, str) or not m.strip() for m in rule["merchants"])):
        return "merchants is a list of names"
    if rule.get("paysWith") is not None and (not isinstance(rule["paysWith"], str) or not rule["paysWith"].strip()):
        return "paysWith is the name of a way to pay"
    if "optional" in rule and not isinstance(rule["optional"], bool):
        return "optional is true or false"
    if "or" in rule:
        if not isinstance(rule["or"], list) or not rule["or"]:
            return "or lists other readings"
        for other in rule["or"]:
            problem = check_expected_rule(other, reading=True)
            if problem:
                return f"a reading in or: {problem}"
    return None
DEFAULT_PORT = 8765
LOG_LIMIT = 2000
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
REQUEST_HEADER = "rewards-ui"


@dataclass
class Paths:
    seed: Path = fetch.SEED
    state: Path = fetch.STATE
    cache: Path = fetch.CACHE
    decisions: Path = review.DECISIONS  # committed: a person's accept or reject on each rule, and on each card's color
    options: Path = review.OPTIONS  # committed: what a person turned on for a whole card (bonuses add up)
    url_overrides: Path = fetch.INPUTS / "url-overrides.json"  # committed: {card id: the page to read for it}, applied by build_seed.py
    extra_categories: Path = extract.EXTRA_CATEGORIES  # committed: the catalog categories a person added on this page
    catalog: Path = publish.OUT  # committed, in Grosh/Resources: the accepted rules, as the app reads and bundles them
    bank_colors: Path = colors.BANK_COLORS  # committed, written by hand: each bank's Bank color
    expected: Path = BENCH / "expected.json"  # committed, written by hand: the benchmark cards' rules
    opencard_ids: Path = opencard.ID_OVERRIDES  # committed, written by hand: {our card id: OpenCard's id, or null}

    @property
    def bench_runs(self) -> Path:
        """One folder per benchmark run: its run.json and its candidates, apart from the ones the review uses."""
        return self.cache / "bench"

    @property
    def candidates(self) -> Path:
        return self.cache / "candidates"

    @property
    def settings(self) -> Path:
        return self.cache / "ui-settings.json"

    @property
    def opencard(self) -> Path:
        """OpenCard's card records as its API gave them (opencard.fetch_all)."""
        return self.cache / "opencard"

    @property
    def opencard_candidates(self) -> Path:
        """OpenCard's rates for the benchmark cards, written as candidates so the benchmark scores them like a run."""
        return self.cache / "opencard-candidates"

    @property
    def color_proposals(self) -> Path:
        return self.cache / "colors"


def default_settings() -> dict:
    return {
        "baseUrl": os.environ.get("LLM_BASE_URL") or os.environ.get("LM_STUDIO_URL") or extract.DEFAULT_URL,
        "model": os.environ.get("LLM_MODEL") or os.environ.get("LM_STUDIO_MODEL") or extract.DEFAULT_MODEL,
        "apiKey": os.environ.get("LLM_API_KEY", ""),
        "responseMode": "json_schema",
        "tokenField": "max_tokens",
        "followUps": True,
        "browser": True,  # a page that is only a shell is loaded in headless Chromium (needs Playwright; see fetch.py)
        "temperature": 0,
        "reasoning": "",  # reasoning_effort, or "" to send nothing (extract.REASONING_EFFORTS)
        "chunkChars": extract.CHUNK_CHARS,
        "maxTokens": extract.DEFAULT_MAX_TOKENS,
        "timeoutSeconds": extract.DEFAULT_TIMEOUT,
        "extraBody": "",
        "promptSuffix": "",
    }


MAX_PROFILES = 20


def _same_server(a: dict, b: dict) -> bool:
    """Whether two settings point at the same server, key and model (the other settings are tuning)."""
    return all(a.get(k) == b.get(k) for k in ("baseUrl", "model", "apiKey"))


def public_settings(settings: dict) -> dict:
    """The settings as the page may see them: everything except the API key, which is only ever reported as set or not."""
    return {**{k: v for k, v in settings.items() if k != "apiKey"}, "apiKey": "", "apiKeySet": bool(settings.get("apiKey"))}


def write_private(path: Path, data: str) -> None:
    """Write a file only its owner can read: it may hold an API key. The new file takes the old one's place in one
    step, so nobody reads it half written and a write that fails leaves the old one whole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def clean_settings(raw: dict, current: dict) -> dict:
    """`current` with the given settings applied, or ValueError saying which one is wrong."""
    merged = {**current, **{key: raw[key] for key in current if key in raw}}
    url, model = merged["baseUrl"], merged["model"]
    if not isinstance(url, str) or not re.match(r"^https?://", url.strip()):
        raise ValueError("The server address must start with http:// or https://")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Choose a model")
    ranges = {"chunkChars": (1_000, 60_000), "maxTokens": (200, 32_000), "timeoutSeconds": (10, 3_600)}
    for key, (low, high) in ranges.items():
        value = merged[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"{key} must be a whole number from {low} to {high}")
    key = merged["apiKey"]
    if not isinstance(key, str) or len(key) > 500 or not key.isascii() or any(c.isspace() or not c.isprintable() for c in key):
        raise ValueError("The API key must be a single line of plain characters (up to 500)")
    if merged["responseMode"] not in extract.RESPONSE_MODES:
        raise ValueError(f"responseMode must be one of: {', '.join(extract.RESPONSE_MODES)}")
    if merged["tokenField"] not in extract.TOKEN_FIELDS:
        raise ValueError(f"tokenField must be one of: {', '.join(extract.TOKEN_FIELDS)}")
    temperature = merged["temperature"]
    if temperature in ("", None):
        merged["temperature"] = None  # leave it out of requests: some models accept only their default
    elif isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
        raise ValueError("temperature must be a number from 0 to 2, or empty to leave it out")
    extra, suffix, reasoning = merged["extraBody"], merged["promptSuffix"], merged["reasoning"]
    if not isinstance(extra, str) or not isinstance(suffix, str) or len(suffix) > 500:
        raise ValueError("Extra request fields and the prompt suffix must be text (the suffix at most 500 characters)")
    if reasoning not in ("", *extract.REASONING_EFFORTS):
        raise ValueError(f"reasoning must be one of: {', '.join(extract.REASONING_EFFORTS)}, or empty for the model's default")
    if extra.strip():
        try:
            parsed = json.loads(extra)
        except ValueError as problem:
            raise ValueError(f"Extra request fields aren't valid JSON: {problem}") from problem
        if not isinstance(parsed, dict):
            raise ValueError('Extra request fields must be a JSON object, like {"top_p": 0.9}')
        if "reasoning_effort" in parsed:
            if not reasoning and parsed["reasoning_effort"] in extract.REASONING_EFFORTS:
                # From before Reasoning was a setting of its own: it becomes that, and leaves the extra fields.
                merged["reasoning"] = parsed.pop("reasoning_effort")
                extra = json.dumps(parsed) if parsed else ""
            elif reasoning:
                raise ValueError("Reasoning is chosen in its own setting: take reasoning_effort out of the extra fields")
    merged["baseUrl"], merged["model"] = url.strip().rstrip("/"), model.strip()
    merged["extraBody"], merged["promptSuffix"] = extra.strip(), suffix.strip()
    return merged


class Job:
    """One running (or finished) fetch, extract or refresh job, safe to read while it runs."""

    def __init__(self, kind: str, label: str, total: int, clock=time.time) -> None:
        self.kind, self.label, self.total = kind, label, total
        self.state = "running"  # running, done, stopped, failed
        self.done = 0
        self.current: str | None = None
        self.chunk: dict | None = None
        self.counts: dict[str, int] = {}
        self.error: str | None = None
        self.stop = threading.Event()
        self.clock = clock
        self.started = clock()
        self.finished: float | None = None
        self._log: list[dict] = []
        self._count = 0  # lines ever logged: each line's number never changes, even after old ones are dropped
        self._lock = threading.Lock()

    def log(self, text: str, level: str = "info") -> None:
        with self._lock:
            self._log.append({"n": self._count, "t": round(self.clock() - self.started, 1), "level": level, "text": text})
            self._count += 1
            del self._log[: max(0, len(self._log) - LOG_LIMIT)]

    def start_card(self, name: str, detail: str = "") -> None:
        with self._lock:
            self.current, self.chunk = name, None
        self.log(f"{name}  {detail}".rstrip())

    def card_done(self, card_id: str, status: str, detail: str = "", level: str = "info") -> None:
        with self._lock:
            self.done += 1
            self.counts[status] = self.counts.get(status, 0) + 1
            self.chunk = None
        self.log(f"  → {status}  {card_id}{('  ' + detail) if detail else ''}", level)

    def next_stage(self, total: int) -> None:
        """A refresh fetches, then extracts: the same cards twice, so the count starts again for the second stage."""
        with self._lock:
            self.done, self.total, self.current, self.chunk = 0, total, None, None

    def set_chunk(self, done: int, total: int) -> None:
        with self._lock:
            self.chunk = {"done": done, "total": total}

    def finish(self, state: str, error: str | None = None) -> None:
        with self._lock:
            self.state, self.error, self.finished = state, error, self.clock()
            self.current, self.chunk = None, None
        self.log({"done": "Finished.", "stopped": "Stopped.", "failed": f"Failed: {error}"}[state], "error" if state == "failed" else "info")

    def snapshot(self, since: int = 0, with_log: bool = True) -> dict:
        """The job's state, and the log lines numbered `since` or later (`logNext` is what to ask for next)."""
        with self._lock:
            end = self.finished or self.clock()
            return {
                "kind": self.kind, "label": self.label, "state": self.state, "total": self.total, "done": self.done,
                "current": self.current, "chunk": self.chunk, "counts": dict(self.counts), "error": self.error,
                "seconds": round(end - self.started, 1), "logNext": self._count,
                "log": [line for line in self._log if line["n"] >= since] if with_log else [],
            }


def format_stats(stats: dict | None) -> str:
    """One line on what a card cost: "2 calls, 12.2s, 2,486 prompt tokens (2,400 cached), 403 reply tokens"."""
    if not stats or not stats.get("calls"):
        return ""
    prompt = f"{stats['promptTokens']:,} prompt tokens" + (f" ({stats['cachedTokens']:,} cached)" if stats.get("cachedTokens") else "")
    reply = f"{stats['replyTokens']:,} reply tokens" + (f" ({stats['reasoningTokens']:,} reasoning)" if stats.get("reasoningTokens") else "")
    return f"{stats['calls']} call{'s' if stats['calls'] != 1 else ''}, {stats['seconds']}s, {prompt}, {reply}"


class Problem(Exception):
    """A request the page should be told is wrong: carries the HTTP status."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class App:
    """Everything the page can ask for. `handle` is the whole API, so it can be tested without a socket."""

    def __init__(
        self, paths: Paths | None = None, http_get=None, throttle_delay: float = fetch.DELAY_SECONDS, lm_urlopen=None
    ) -> None:
        self.paths = paths or Paths()
        extract.load_extra_categories(self.paths.extra_categories)  # the live category lists are this app's: the built-in ones and its own
        self.http_get = http_get or fetch.http_get
        self.lm_urlopen = lm_urlopen or urllib.request.urlopen
        self.throttle_delay = throttle_delay
        self.job: Job | None = None
        self._job_lock = threading.Lock()
        self._saved_file: tuple = (None, {})
        self._thread: threading.Thread | None = None
        self._bench_run: str | None = None  # the benchmark run the current job writes, if it is one
        self._opencard_read: tuple = (None, {}, {})  # (what it was read from, their records, our id → theirs)
        self.code_at_start, self.page = code_stamp(), PAGE.read_bytes()

    def stale(self) -> bool:
        return code_stamp() > self.code_at_start

    # --- reading the files -------------------------------------------------------------

    def cards(self) -> list[dict]:
        return fetch.read_json(self.paths.seed, {"cards": []})["cards"]

    def card(self, card_id: str) -> dict:
        for card in self.cards():
            if card["id"] == card_id:
                return card
        raise Problem(f"No card {card_id!r}", 404)

    def _saved(self) -> dict:
        """What cache/ui-settings.json holds, kept until the file changes. Nearly every request needs the settings,
        so one slow open of that file would otherwise hold up the whole page."""
        try:
            info = self.paths.settings.stat()
        except FileNotFoundError:
            return {}
        stamp = (info.st_mtime_ns, info.st_size)
        if self._saved_file[0] != stamp:
            self._saved_file = (stamp, fetch.read_json(self.paths.settings, {}))
        return self._saved_file[1]

    def settings(self) -> dict:
        saved = {k: v for k, v in self._saved().items() if k != "profiles"}
        try:
            return clean_settings(saved, default_settings())
        except ValueError:
            return default_settings()

    def _profiles(self) -> dict:
        profiles = self._saved().get("profiles", {})
        return dict(profiles) if isinstance(profiles, dict) else {}

    def _write_settings(self, active: dict, profiles: dict) -> None:
        # One private file holds the active settings, the saved profiles, and every key in them.
        write_private(self.paths.settings, json.dumps({**active, "profiles": profiles}, indent=2, sort_keys=True) + "\n")

    def profile_list(self) -> dict:
        """Saved profiles (a server address, key and model kept together), without their keys."""
        current, profiles = self.settings(), self._profiles()
        names = sorted(profiles)
        same = [n for n in names if _same_server(profiles[n], current)]
        return {
            "profiles": [{"name": n, "baseUrl": profiles[n].get("baseUrl"), "model": profiles[n].get("model"),
                          "apiKeySet": bool(profiles[n].get("apiKey"))} for n in names],
            "active": same[0] if same else None,
        }

    def change_profile(self, body: dict) -> dict:
        action, name = body.get("action"), body.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40 or not name.isprintable():
            raise Problem("A profile name is 1 to 40 plain characters")
        name = name.strip()
        profiles = self._profiles()
        if action == "save":
            if name not in profiles and len(profiles) >= MAX_PROFILES:
                raise Problem(f"At most {MAX_PROFILES} profiles")
            profiles[name] = self.settings()
        elif action in ("use", "delete"):
            if name not in profiles:
                raise Problem(f"No profile {name!r}", 404)
            if action == "delete":
                del profiles[name]
            else:
                try:
                    self._write_settings(clean_settings(profiles[name], default_settings()), profiles)
                except ValueError as problem:
                    raise Problem(f"That profile is no longer valid: {problem}") from problem
                return {**self.profile_list(), "settings": public_settings(self.settings())}
        else:
            raise Problem("action must be save, use or delete")
        self._write_settings(self.settings(), profiles)
        return {**self.profile_list(), "settings": public_settings(self.settings())}

    def save_settings(self, raw: dict) -> dict:
        """Apply and save settings; returns them without the API key. A blank key in `raw` keeps the saved
        key, so the page need not hold it; `clearApiKey` removes it."""
        current = self.settings()
        raw = {k: v for k, v in raw.items() if not (k == "apiKey" and not v)}
        if raw.get("clearApiKey"):
            raw["apiKey"] = ""
        try:
            merged = clean_settings(raw, current)
        except ValueError as problem:
            raise Problem(str(problem)) from problem
        if merged != current:  # every job saves first, nearly always with nothing new
            self._write_settings(merged, self._profiles())
        return public_settings(merged)

    def client(self, settings: dict | None = None) -> extract.ChatServer:
        s = settings or self.settings()
        return extract.ChatServer(
            s["baseUrl"], s["model"], s["timeoutSeconds"], urlopen=self.lm_urlopen, max_tokens=s["maxTokens"],
            extra_body=json.loads(s["extraBody"]) if s["extraBody"] else {}, prompt_suffix=s["promptSuffix"],
            api_key=s["apiKey"], response_mode=s["responseMode"], token_field=s["tokenField"], temperature=s["temperature"],
            reasoning_effort=s["reasoning"],
        )

    def candidate(self, card_id: str) -> dict | None:
        return fetch.read_json(self.paths.candidates / f"{card_id}.json", None)

    # --- OpenCard, a second opinion ------------------------------------------------------

    def opencard(self) -> tuple[dict[str, dict], dict[str, str]]:
        """OpenCard's records and which of ours each is, read again only when a fetch, the hand-made matches or the seed change."""
        stamp = tuple(path.stat().st_mtime if path.exists() else None
                      for path in (self.paths.opencard / opencard.INDEX.name, self.paths.opencard_ids, self.paths.seed))
        if self._opencard_read[0] != stamp:
            records = opencard.load_records(self.paths.opencard) if self.paths.opencard.exists() else {}
            matched = opencard.match_cards(self.cards(), records, opencard.load_overrides(self.paths.opencard_ids)) if records else {}
            self._opencard_read = (stamp, records, {ours: theirs for ours, theirs in matched.items() if theirs in records})
        return self._opencard_read[1], self._opencard_read[2]

    def opencard_beside(self, card_id: str, review_rules: list[dict]) -> dict | None:
        """OpenCard's rates for a card beside the rules a person hasn't rejected; None when OpenCard has no such card."""
        records, matched = self.opencard()
        if card_id not in matched:
            return None
        ours = [entry["rule"] for entry in review_rules if entry.get("decision") != "reject"]
        beside = opencard.side_by_side(records[matched[card_id]], ours)
        return {**beside, "onlyOurs": [review.describe(rule) for rule in beside["onlyOurs"]]}

    def _opencard_folder(self) -> Path:
        """The benchmark cards' OpenCard rates as candidates, written again whenever they changed."""
        records, matched = self.opencard()
        folder = self.paths.opencard_candidates
        folder.mkdir(parents=True, exist_ok=True)
        for card_id in self._expected():
            path = folder / f"{card_id}.json"
            if card_id in matched:
                text = fetch.json_text(opencard.candidate_of(records[matched[card_id]]))
                if not path.exists() or path.read_text(encoding="utf-8") != text:
                    path.write_text(text, encoding="utf-8")
            elif path.exists():
                path.unlink()
        return folder

    # --- the overview ----------------------------------------------------------------------

    def overview(self) -> dict:
        cards, state, settings = self.cards(), fetch.read_json(self.paths.state, {}), self.settings()
        decisions = review.load_decisions(self.paths.decisions)
        color_decisions, bank_colors = colors.load_decisions(self.paths.decisions), self._bank_colors()
        records, matched = self.opencard()
        read_dates = fetch.read_dates(self.paths.cache)
        rows = []
        for card in cards:
            entry = state.get(card["id"], {})
            candidate = self.candidate(card["id"])
            page = extract.has_page(card, state, self.paths.cache)
            pending = (
                False if not page
                else not extract.up_to_date(self.paths.candidates / f"{card['id']}.json", entry)
            )
            rows.append({
                "id": card["id"], "name": card["name"], "issuer": card["issuer"], "kind": card["rewardKind"],
                "sourceUrl": card["sourceUrl"], "needsInfo": card.get("needsInfo"),
                "fetch": {
                    # fetch-state.json is committed but cache/ isn't, so a new checkout knows a page it doesn't have.
                    "status": "not-saved" if not fetch.text_saved(card["id"], entry, self.paths.cache) else entry.get("lastStatus", "never"),
                    "chars": entry.get("textChars"),
                    "embedded": bool(entry.get("embedded")), "changedAt": entry.get("changedAt"), "hasPage": page,
                },
                "extract": None if candidate is None else {
                    "status": candidate.get("status"), "rules": len(candidate.get("rules", [])),
                    "rejected": len(candidate.get("rejected", [])), "model": candidate.get("model"),
                    "promptVersion": candidate.get("promptVersion"), "needs": candidate.get("needs", []),
                    "errors": candidate.get("errors", [])[:1], "stats": candidate.get("stats"),
                    "warnings": candidate.get("warnings", []),
                    "statsText": format_stats(candidate.get("stats")),
                },
                "pending": pending,
                # its rules were read from text a model would no longer read on its pages (a failed one is pending, not this)
                "outOfDate": page and extract.out_of_date(candidate, entry),
                # how many of its rules wait for a person, or were accepted or rejected (None: nothing to review)
                "review": self._counts(card["id"], candidate, decisions),
                "color": self._color_row(card, color_decisions, bank_colors),
                "opencard": self._opencard_count(card["id"], candidate, decisions),
                # the day OpenCard updated the card, when that is after we last read its page here: a reason to fetch it
                "opencardUpdated": opencard.updated_after(records[matched[card["id"]]], read_dates.get(card["id"])) if card["id"] in matched else None,
            })
        summary: dict[str, int] = {"cards": len(rows), "fetched": 0, "pending": 0, "extracted": 0, "failed": 0,
                                   "colorsWaiting": 0, "opencardDiffers": 0, "opencardUpdated": 0, "outOfDate": 0, "notExtracted": 0,
                                   **dict.fromkeys(review.COUNTS, 0)}
        for row in rows:
            summary["fetched"] += row["fetch"]["hasPage"]
            summary["pending"] += row["pending"]
            summary["outOfDate"] += row["outOfDate"]
            summary["notExtracted"] += row["pending"] and row["extract"] is None
            summary["extracted"] += bool(row["extract"] and row["extract"]["status"] == "ok")
            summary["failed"] += bool(row["extract"] and row["extract"]["status"] == "failed")
            for name, count in (row["review"] or {}).items():
                summary[name] += count
            summary["colorsWaiting"] += row["color"]["waiting"]
            summary["opencardDiffers"] += bool(row["opencard"] and row["opencard"]["differs"])
            summary["opencardUpdated"] += bool(row["opencardUpdated"])
        return {
            "cards": rows, "summary": summary, "settings": public_settings(settings), "promptVersion": extract.PROMPT_VERSION, "restart": RESTART if self.stale() else None,
            "catalog": catalog_terms(),
            "opencard": {"cards": len(records), "matched": len(matched), "attribution": opencard.ATTRIBUTION,
                         "fetchedAt": fetch.read_json(self.paths.opencard / opencard.INDEX.name, {}).get("fetchedAt")} if records else None,
            "job": self.job.snapshot(with_log=False) if self.job else None,
        }

    def _opencard_count(self, card_id: str, candidate: dict | None, decisions: dict) -> dict | None:
        """How many rates OpenCard and we disagree on for a card (None: OpenCard hasn't the card, or we've no rules yet)."""
        if candidate is None:
            return None
        beside = self.opencard_beside(card_id, review.card_review(candidate, decisions)["rules"])
        return None if beside is None else {"differs": beside["differs"], "rates": len(beside["rows"])}

    def _bank_colors(self) -> dict[str, str]:
        try:
            return colors.load_bank_colors(self.paths.bank_colors)
        except ValueError as problem:
            raise Problem(str(problem)) from problem

    def color_proposal(self, card_id: str) -> dict | None:
        return fetch.read_json(self.paths.color_proposals / f"{card_id}.json", None)

    def _color_row(self, card: dict, decisions: dict, bank_colors: dict) -> dict:
        """Where a card's color stands: what it shows (the accepted color, else its Bank color), the model's proposal,
        and whether that waits for a person."""
        proposal, decided = self.color_proposal(card["id"]), decisions.get(card["id"])
        accepted = colors.accepted_color(card["id"], decisions)
        return {"shown": accepted or bank_colors.get(card["issuer"]), "accepted": accepted,
                "bankColor": bank_colors.get(card["issuer"]), "status": (proposal or {}).get("status"),
                "proposed": (proposal or {}).get("color"), "waiting": colors.waiting(proposal, decided),
                "imagesNoted": fetch.images_noted(card["id"], self.paths.cache)}

    def _color_detail(self, card: dict) -> dict:
        """A card's color for its view: where it stands (_color_row), the decision, the proposal, and the images the model
        was shown, each as data the page can show (they are in cache/, which the page can't read)."""
        proposal, decisions = self.color_proposal(card["id"]), colors.load_decisions(self.paths.decisions)
        folder = self.paths.cache / card["id"] / "images"
        types = {extension: kind for kind, extension in colors.IMAGE_TYPES.items()}
        images = []
        for path in sorted(folder.iterdir()) if folder.exists() else []:
            kind = types.get(path.suffix.lstrip("."))
            if kind:
                images.append({"file": path.name, "chosen": bool(proposal and proposal.get("imageFile") == path.name),
                               "data": f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"})
        return {**self._color_row(card, decisions, self._bank_colors()), "proposal": proposal,
                "decision": decisions.get(card["id"]), "images": images}

    def decide_color(self, body: dict) -> dict:
        """Accept a card's proposed color, or one the person typed (`color`), or reject it (colors.decide)."""
        card = self.card(str(body.get("cardId")))
        color = body.get("color") or None
        try:
            colors.decide(card["id"], self.color_proposal(card["id"]), str(body.get("decision")), color,
                          self.paths.decisions, date.today().isoformat())
        except ValueError as problem:
            raise Problem(str(problem)) from problem
        return self._color_detail(card)

    @staticmethod
    def _counts(card_id: str, candidate: dict | None, decisions: dict) -> dict | None:
        """How many of a card's rules (the model's and the ones a person added) wait or were decided; None if it has none."""
        counts = review.card_review(candidate or review.empty_candidate(card_id), decisions)["counts"]
        return counts if sum(counts.values()) else None

    def card_detail(self, card_id: str) -> dict:
        card = self.card(card_id)
        state = fetch.read_json(self.paths.state, {}).get(card_id)
        page_file = self.paths.cache / card_id / "latest.txt"
        page = None
        if page_file.exists():
            text = page_file.read_text(encoding="utf-8")
            lines = [line for line in text.splitlines() if extract.has_rates(line)]
            page = {"chars": len(text), "rateLines": [line[:400] for line in lines[:60]], "rateLineCount": len(lines),
                    "head": text[:1200], "stackingQuotes": extract.stacking_quotes(text)}
        candidate = self.candidate(card_id)
        return {
            "card": card, "fetch": state, "candidate": candidate,
            # each rule with its decision, as the person fixed it if they did (review.card_review)
            "review": review.card_review(candidate or review.empty_candidate(card_id), review.load_decisions(self.paths.decisions)),
            "page": page,
            "options": review.load_options(self.paths.options).get(card_id, {}),
            "color": self._color_detail(card),
            "opencard": self.opencard_beside(card_id, review.card_review(candidate or review.empty_candidate(card_id),
                                                                        review.load_decisions(self.paths.decisions))["rules"]),
        }

    def set_card_url(self, body: dict) -> dict:
        """Point a card at another page: the address is saved in url-overrides.json (so rebuilding the seed keeps it) and in
        the seed's card, which the fetcher reads. Fetch the card next to read it."""
        card = self.card(str(body.get("cardId")))
        url = body.get("url")
        parts = urlparse(url.strip()) if isinstance(url, str) else None
        if not parts or parts.scheme not in ("http", "https") or not parts.netloc or len(url) > 2000 or any(c.isspace() for c in url.strip()):
            raise Problem("The page address must be one web address starting with http:// or https://")
        url = url.strip()
        overrides = fetch.read_json(self.paths.url_overrides, {})
        overrides[card["id"]] = url
        fetch.write_json(self.paths.url_overrides, overrides)
        seed = fetch.read_json(self.paths.seed, {"cards": []})
        for entry in seed["cards"]:
            if entry["id"] == card["id"]:
                entry["sourceUrl"], entry["sourceHost"] = url, parts.netloc
        fetch.write_json(self.paths.seed, seed)
        return {"sourceUrl": url}

    def add_category(self, body: dict) -> dict:
        """Add a category to the catalog's list (extract.add_category); returns the lists the page's forms draw, and the new id."""
        words = body.get("words")
        if isinstance(words, str):
            words = words.split(",")
        if not isinstance(words, list):
            raise Problem("Give the words a quote about it would use")
        entry = extract.add_category(str(body.get("label", "")), words, str(body.get("help", "")), self.paths.extra_categories)
        return {"id": entry["id"], "catalog": catalog_terms()}

    def set_card_option(self, body: dict) -> dict:
        """Turn a card option (review.CARD_OPTIONS) on or off; returns the card's options."""
        card = self.card(str(body.get("cardId")))
        try:
            options = review.set_option(card["id"], str(body.get("name")), body.get("value"), self.paths.options, date.today().isoformat())
        except ValueError as problem:
            raise Problem(str(problem)) from problem
        return {"options": options.get(card["id"], {})}

    # --- review ---------------------------------------------------------------------------------

    def review_list(self) -> dict:
        """Every card that has rules, each rule with its quote, source, warnings and decision (review.card_review)."""
        decisions = review.load_decisions(self.paths.decisions)
        entries = []
        for card in self.cards():
            view = review.card_review(self.candidate(card["id"]) or review.empty_candidate(card["id"]), decisions)
            if view["rules"]:
                entries.append({**view, "name": card["name"], "issuer": card["issuer"]})
        return {"cards": entries, "summary": review.summarize(entries)}

    def decide(self, body: dict) -> dict:
        card = self.card(str(body.get("cardId")))
        key, decision, today = str(body.get("key")), str(body.get("decision")), date.today().isoformat()
        candidate = self.candidate(card["id"])
        mine = key in review.load_decisions(self.paths.decisions).get(card["id"], {})  # a rule a person added needs no candidate
        if not candidate and decision != "add" and not mine:
            raise Problem(f"{card['name']} has no candidate to review: extract it first.", 404)
        candidate = candidate or review.empty_candidate(card["id"])
        page_file = self.paths.cache / card["id"] / "latest.txt"
        page_text = page_file.read_text(encoding="utf-8") if page_file.exists() else None
        if decision == "add":  # a rule the model missed, or one the checks rejected and a person uses anyway
            fields = body.get("rule")
            if not isinstance(fields, dict):
                raise Problem("A new rule needs its fields")
            decisions = review.add_rule(card, candidate, fields, page_text, body.get("vouch") is True, self.paths.decisions, today)
        elif decision == "edit":
            changes = body.get("changes")
            if not isinstance(changes, dict):
                raise Problem("An edit needs the changes")
            decisions = review.edit(candidate, key, changes, page_text, self.paths.decisions, today, body.get("vouch") is True)
        else:
            decisions = review.decide(candidate, key, decision, self.paths.decisions, today)
        return {**review.card_review(candidate, decisions), "name": card["name"], "issuer": card["issuer"]}

    def recheck_card(self, card_id: str) -> dict:
        """Run the card's rejected proposals through the checks again, without the model (extract.recheck_rejected), and
        save what now passes. The checks improve, and a saved extraction shouldn't need the model again to benefit."""
        card = self.card(card_id)
        candidate = self.candidate(card_id)
        page_file = self.paths.cache / card_id / "latest.txt"
        if not candidate or not candidate.get("rejected"):
            return {"gained": 0, "rejected": 0}
        if not page_file.exists():
            raise Problem("The page isn't saved on this machine: fetch it first.", 404)
        gained = extract.recheck_rejected(card, candidate, page_file.read_text(encoding="utf-8"))
        if gained:
            fetch.write_json(self.paths.candidates / f"{card_id}.json", candidate)
        return {"gained": gained, "rejected": len(candidate["rejected"])}

    def publish_catalog(self) -> dict:
        """Write the accepted rules to the catalog file (publish.py) and say how much went in."""
        kept = []
        document = publish.publish(self.paths, kept=kept)
        return {"cards": len(document["cards"]), "rules": sum(len(c["rules"]) for c in document["cards"]),
                "version": publish.version_text(document["catalogVersion"]),
                "publishedAt": document["publishedAt"], "file": self.paths.catalog.name,
                "kept": [{"id": card["id"], "status": card["status"], "lost": len(card["lost"])} for card in kept]}

    # --- the model server ---------------------------------------------------------------------

    def lm_models(self) -> dict:
        settings = self.settings()
        try:
            models = self.client(settings).models()
        except extract.ServerHTTPError as problem:
            if problem.code in (404, 405, 501):  # some servers have no model list: typing a model id still works
                return {"ok": True, "models": [], "error": None, "note": "This server doesn't list its models; type the model id."}
            hint = " Check the API key." if problem.code in (401, 403) else ""
            return {"ok": False, "models": [], "error": f"The server at {settings['baseUrl']} refused the request: {problem}.{hint}"}
        except (OSError, ValueError, KeyError, TypeError) as problem:
            return {"ok": False, "models": [], "error": f"Can't reach the model server at {settings['baseUrl']}: {problem}"}
        return {"ok": True, "models": models, "error": None}

    def test_model(self) -> dict:
        """Ask the chosen model for an empty list of rules, using the real output schema. This is the
        quickest way to learn whether the server accepts the schema and the model answers in time."""
        client = self.client()
        messages = [
            {"role": "system", "content": extract.SYSTEM_PROMPT},
            {"role": "user", "content": 'There are no rates in this text. Reply {"cardConditions": [], "rules": []}.'},
        ]
        started = time.time()
        try:
            reply = client.complete(messages)
        except (OSError, ValueError) as problem:
            return {"ok": False, "seconds": round(time.time() - started, 1), "meta": client.last_meta,
                    "error": f"{type(problem).__name__}: {problem}"}
        seconds = round(time.time() - started, 1)
        try:
            extract.parse_reply(reply)
        except ValueError as problem:
            return {"ok": False, "seconds": seconds, "meta": client.last_meta, "reply": reply[:600],
                    "error": f"The reply isn't in the shape we need: {problem}"}
        return {"ok": True, "seconds": seconds, "meta": client.last_meta, "reply": reply[:600], "error": None}

    def ask(self, body: dict) -> dict:
        """Send any prompt to the chosen model, with extra request fields for this one try. For finding out
        what a server accepts: which field shortens its thinking, how fast it answers, how much it reasons."""
        prompt, extra = body.get("prompt"), body.get("extraBody") or ""
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 6000:
            raise Problem("Write a prompt (up to 6,000 characters)")
        try:
            extra_fields = json.loads(extra) if isinstance(extra, str) and extra.strip() else (extra if isinstance(extra, dict) else {})
        except ValueError as problem:
            raise Problem(f"The extra fields aren't valid JSON: {problem}") from problem
        if not isinstance(extra_fields, dict):
            raise Problem("The extra fields must be a JSON object")
        client = self.client()
        started = time.time()
        try:
            reply = client.complete([{"role": "user", "content": prompt}], free=True, extra_body=extra_fields)
        except (OSError, ValueError) as problem:
            return {"ok": False, "seconds": round(time.time() - started, 1), "meta": client.last_meta,
                    "error": f"{type(problem).__name__}: {problem}"}
        return {"ok": True, "seconds": round(time.time() - started, 1), "meta": client.last_meta, "reply": reply[:4000]}

    def try_card(self, card_id: str) -> dict:
        """Send the card's first rate-bearing chunk to the model and show the raw reply and what the
        checks make of each rule. Nothing is saved."""
        card = self.card(card_id)
        page_file = self.paths.cache / card_id / "latest.txt"
        if not page_file.exists():
            raise Problem("This card has no fetched page yet.")
        text = page_file.read_text(encoding="utf-8")
        settings = self.settings()
        chunks = [c for c in extract.chunk_lines(text, settings["chunkChars"]) if extract.has_rates(c)]
        if not chunks:
            return {"chunks": 0, "message": "No part of this page states a rate, so the model would not be asked."}
        messages = extract.build_messages(card, chunks[0])
        result = {"chunks": len(chunks), "promptChars": sum(len(m["content"]) for m in messages)}
        started = time.time()
        client = self.client(settings)
        try:
            reply = client.complete(messages)
        except (OSError, ValueError) as problem:
            return {**result, "seconds": round(time.time() - started, 1), "meta": client.last_meta,
                    "error": f"{type(problem).__name__}: {problem}"}
        result.update(seconds=round(time.time() - started, 1), reply=reply[:8000], replyChars=len(reply), meta=client.last_meta)
        try:
            proposals, card_conditions = extract.parse_reply(reply)
        except ValueError as problem:
            return {**result, "error": str(problem)}
        page_norm = extract.normalize(text)
        rows = extract.tier_rows(text)
        # The model leaves out a rule's empty fields; the checks read them filled in, as extraction does.
        result["rules"] = [{"rule": rule, "problem": extract.validate_rule(extract.with_defaults(rule), page_norm, rows)} for rule in proposals]
        result["cardConditions"] = [
            {"text": c, "problem": extract.check_condition(c, page_norm)} for c in card_conditions
        ]
        return result

    # --- jobs ---------------------------------------------------------------------------------

    def choose_cards(self, body: dict) -> tuple[list[dict], str]:
        kind, which, ids = body.get("kind"), body.get("which"), body.get("ids") or []
        cards, state = self.cards(), fetch.read_json(self.paths.state, {})
        if kind == "refresh":
            rotating = [c["id"] for c in cards if c.get("calendarUrl") or extract.rotates(self.candidate(c["id"]))]
            if not rotating:  # fetch.select would take no ids to mean every card
                raise Problem("No card has a rotating bonus yet: extract rules first.")
            chosen = fetch.select(cards, rotating, "", None)
            return chosen, f"{len(chosen)} card(s) with a rotating bonus"
        if kind == "opencard":
            return [{"id": "opencard"}], "every card on opencardai.com, for comparison"
        if kind == "check":
            return cards, "every card's page, and OpenCard; nothing is extracted"
        if kind == "images":
            chosen = fetch.select(cards, [], "", None, state, cache=self.paths.cache, images=True)
            return chosen, "cards fetched before their card images were noted"
        if kind == "colors" and which != "ids":
            chosen = colors.choose(cards, self.paths.cache, colors.load_decisions(self.paths.decisions), [], "", which == "all")
            if not chosen:
                raise Problem("No card to read: fetch pages first (Note card images, for cards fetched before).")
            return chosen, {"all": "every card with noted images", "missing": "cards without an accepted color"}[which]
        if which == "ids":
            chosen = [card for card in cards if card["id"] in set(ids)]
            if kind == "colors":
                ticked = len(chosen)
                chosen = [c for c in chosen if fetch.images_noted(c["id"], self.paths.cache)]
                if ids and not chosen:
                    raise Problem("None of the ticked cards has its card images noted. Fetch them first.")
                if len(chosen) < ticked:
                    return chosen, f"{len(chosen)} ticked card(s); {ticked - len(chosen)} skipped, no images noted (fetch them first)"
            if kind == "extract":
                ticked = len(chosen)
                chosen = [c for c in chosen if extract.has_page(c, state, self.paths.cache)]
                if ids and not chosen:
                    raise Problem("None of the ticked cards has a fetched page here. Fetch them first.")
                if len(chosen) < ticked:
                    return chosen, f"{len(chosen)} ticked card(s); {ticked - len(chosen)} skipped, no saved page (fetch them first)"
            if not chosen:
                raise Problem("Tick at least one card first.")
            return chosen, f"{len(chosen)} ticked card(s)"
        if kind == "fetch":
            chosen = fetch.select(cards, [], "", None, state, missing=which == "missing", retry=which == "retry", cache=self.paths.cache)
            if which == "all":
                chosen = cards
            return chosen, {"missing": "cards never fetched", "retry": "cards that failed or came back thin", "all": "every card"}.get(which, "")
        with_pages = [c for c in cards if extract.has_page(c, state, self.paths.cache)]
        if which == "all":
            return with_pages, "every card with a page"
        return [c for c in with_pages if not self._extracted(c, state)], "cards that need extracting"

    def _extracted(self, card: dict, state: dict) -> bool:
        return extract.up_to_date(self.paths.candidates / f"{card['id']}.json", state[card["id"]])

    def start_job(self, body: dict) -> dict:
        kinds = {  # each kind of job: its name in the log, the `which` it takes, and what runs it
            "fetch": ("Fetch pages", ("ids", "missing", "retry", "all"), self._run_fetch),
            "extract": ("Extract rules", ("ids", "pending", "all"), self._run_extract),
            "refresh": ("Refresh rotating cards", ("rotating",), self._run_refresh),
            "images": ("Note card images", ("missing",), self._run_images),
            "colors": ("Read card colors", ("ids", "missing", "all"), self._run_colors),
            "opencard": ("Fetch OpenCard's rates", ("all",), self._run_opencard),
            "check": ("Check for changes", ("all",), self._run_check),
        }
        kind = body.get("kind")
        if kind not in kinds:
            raise Problem(f"kind must be one of: {', '.join(kinds)}")
        label, allowed, target = kinds[kind]
        if body.get("which") not in allowed:
            raise Problem(f"For {kind}, which must be one of: {', '.join(allowed)}")
        with self._job_lock:
            if self.job and self.job.state == "running":
                raise Problem("A job is already running. Stop it or wait for it to finish.", 409)
            try:
                chosen, what = self.choose_cards(body)
            except ValueError as problem:
                raise Problem(str(problem)) from problem
            if not chosen:
                raise Problem("Nothing to do: no cards match.")
            job = Job(kind, f"{label}: {what}", len(chosen))
            self.job = job
            self._thread = threading.Thread(target=target, args=(job, chosen, bool(body.get("force"))), daemon=True)
            self._thread.start()
        return job.snapshot()

    def stop_job(self) -> dict:
        if not self.job or self.job.state != "running":
            raise Problem("No job is running.", 409)
        self.job.stop.set()
        self.job.log("Stopping after the current step...")
        return self.job.snapshot()

    def _run_fetch(self, job: Job, chosen: list[dict], force: bool) -> None:
        self._guarded(job, lambda: self._fetch_pages(job, chosen))

    def _run_extract(self, job: Job, chosen: list[dict], force: bool) -> None:
        """Extract the chosen cards, then read the colors of those without an accepted color: the normal run
        brings a new card's color in too. A color is never a reason to ask about a card's rules again."""
        def work() -> None:
            self._extract_rules(job, chosen, force)
            self._colors_after(job, chosen)
        self._guarded(job, work)

    def _run_opencard(self, job: Job, chosen: list[dict], force: bool) -> None:
        self._guarded(job, lambda: self._fetch_opencard(job, force))

    def _fetch_opencard(self, job: Job, force: bool) -> dict:
        done = opencard.fetch_all(force=force, cache=self.paths.opencard, get=self.http_get,
                                  throttle=fetch.Throttle(self.throttle_delay), stopped=job.stop.is_set, started=job.next_stage,
                                  done_one=lambda card_id, status, detail: job.card_done(card_id, status, detail, "error" if status == "failed" else "info"))
        job.log(opencard.summary_line(done))
        return done

    def _run_check(self, job: Job, chosen: list[dict], force: bool) -> None:
        """Check for changes: read the OpenCard records it updated since we read them, then fetch every card's page, and say
        what needs a person: the cards Out of date (what the model reads of their pages changed), the pages that changed
        only outside the rates, and the cards OpenCard had updated since we last read our page, with what our page turned out
        to be. OpenCard goes first because reading our pages clears its marks. Nothing is extracted: that is a person's
        choice, from the cards this marks. OpenCard not answering only warns; the pages are what count."""
        def work() -> None:
            try:
                self._fetch_opencard(job, force=False)
            except (OSError, ValueError, http.client.HTTPException) as problem:
                job.log(f"OpenCard not read: {problem}", "warn")
            if job.stop.is_set():
                return
            flagged = {row["id"]: row["name"] for row in self.overview()["cards"] if row["opencardUpdated"]}
            job.next_stage(len(chosen))
            fetched = self._fetch_pages(job, chosen)
            if job.stop.is_set():
                return
            outcomes = {outcome.card_id: outcome for outcome in fetched.outcomes}

            def came_to(card_id: str) -> str:
                outcome = outcomes.get(card_id)
                return "not read" if outcome is None else "nothing to extract" if outcome.nothing_to_extract else outcome.status

            if flagged:
                job.log(f"OpenCard had updated {len(flagged)} card(s) since we last read our page: "
                        + ", ".join(f"{name} ({came_to(card_id)})" for card_id, name in flagged.items()), "warn")
            s = self.overview()["summary"]
            quiet = sum(outcome.nothing_to_extract for outcome in fetched.outcomes)
            job.log(f"Check done: {s['notExtracted']} card(s) not extracted yet, {s['outOfDate']} out of date, {quiet} page(s) "
                    "changed only outside the rates (nothing to extract). Extract rules when you're ready.",
                    "warn" if s["outOfDate"] else "info")
        self._guarded(job, work)

    def _run_images(self, job: Job, chosen: list[dict], force: bool) -> None:
        self._guarded(job, lambda: self._fetch_pages(job, chosen, full_read=True))

    def _run_colors(self, job: Job, chosen: list[dict], force: bool) -> None:
        self._guarded(job, lambda: self._read_colors(job, chosen, force))

    def _colors_after(self, job: Job, chosen: list[dict]) -> None:
        """Read the colors of the chosen cards that have images noted and no accepted color, as a stage of its own. With
        the model server down this only warns: the run it follows did what it was for, and colors can be read later."""
        undecided = colors.choose(chosen, self.paths.cache, colors.load_decisions(self.paths.decisions), [], "", False)
        if not undecided or job.stop.is_set():
            return
        job.next_stage(len(undecided))
        job.log(f"Reading the colors of {len(undecided)} card(s) without an accepted color")
        try:
            self._read_colors(job, undecided, force=False)
        except extract.ServerProblem as problem:
            job.log(f"Colors not read: {problem}", "warn")

    def _read_colors(self, job: Job, chosen: list[dict], force: bool) -> None:
        client = self.client(self.settings())
        extract.check_server(client)
        names = {card["id"]: card["name"] for card in chosen}

        def emit(card: dict, proposal: dict) -> None:
            detail = proposal.get("color") or proposal.get("error") or ""
            job.card_done(names[card["id"]], f"color {proposal['status']}", detail, "error" if proposal["status"] == "failed" else "info")

        def before(card: dict) -> None:
            job.start_card(card["name"], f"reading its color · {client.model}")

        colors.run(chosen, client, self.paths.cache, self.paths.color_proposals, self.http_get,
                   fetch.Throttle(self.throttle_delay), force, emit, should_stop=job.stop.is_set, before_each=before)

    def _run_refresh(self, job: Job, chosen: list[dict], force: bool) -> None:
        """Fetch the chosen cards, extract those Out of date (extract.up_to_date), then say where each stands.
        Nothing is forced: on an unchanged page a model run would only risk rewording rules a person has decided on,
        and a calendar doesn't need one. A card whose page can't be had keeps its candidate, and the report says so. With
        the model server down the report still comes: of the cards that needed no model, and naming those that did. The
        job then fails, with the server's problem."""
        def work() -> None:
            fetched = self._fetch_pages(job, chosen)
            state = fetch.read_json(self.paths.state, {})
            ready = [c for c in chosen if extract.has_page(c, state, self.paths.cache)]
            job.next_stage(len(ready))
            server_problem, not_extracted = None, set()
            try:
                self._extract_rules(job, ready, force=False)
            except extract.ServerProblem as problem:
                server_problem = problem
                not_extracted = {c["id"] for c in ready if not self._extracted(c, state)}
            self._add_quarter_rules(chosen, not_extracted)
            self._report_quarters(job, chosen, fetched, not_extracted)
            if server_problem:
                raise server_problem
            self._colors_after(job, ready)

        self._guarded(job, work)

    def _guarded(self, job: Job, work) -> None:
        """Run a job's work and finish it, whatever happens: the page shows any failure instead of dying silently."""
        try:
            work()
            job.finish("stopped" if job.stop.is_set() and job.done < job.total else "done")
        except extract.Stopped:
            job.finish("stopped")
        except extract.ServerProblem as problem:
            job.finish("failed", str(problem))
        except Exception as problem:
            job.log(traceback.format_exc(limit=3), "error")
            job.finish("failed", f"{type(problem).__name__}: {problem}")

    def _fetch_pages(self, job: Job, chosen: list[dict], full_read: bool = False) -> fetch.RunSummary:
        state = fetch.read_json(self.paths.state, {})
        # while their pages are still the ones they were read from, so a menu change after this doesn't mark them
        extract.note_readings(chosen, state, self.paths.cache, self.paths.candidates)
        names = {card["id"]: card["name"] for card in chosen}

        def before(url: str, sharing: list[dict]) -> None:
            job.start_card(sharing[0]["name"], f"fetching {url}")

        def after(outcomes) -> None:
            fetch.write_json(self.paths.state, state)  # saved after every page, as on the command line
            for outcome in outcomes:
                bad = outcome.status in ("failed", "gone") or outcome.calendar_error
                job.card_done(names.get(outcome.card_id, outcome.card_id), outcome.status, outcome.detail, "error" if bad else "info")

        render = fetch.render_with_browser if self.settings()["browser"] else None
        return fetch.run(chosen, state, self.paths.cache, self.http_get, fetch.Throttle(self.throttle_delay),
                         date.today().isoformat(), after_each=after, before_each=before, should_stop=job.stop.is_set,
                         render=render, full_read=full_read)

    def _extract_rules(
        self, job: Job, chosen: list[dict], force: bool, settings: dict | None = None, candidates: Path | None = None,
    ) -> None:
        settings = settings or self.settings()
        client = self.client(settings)
        cards = self.cards()
        state = fetch.read_json(self.paths.state, {})

        def emit(event: dict) -> None:
            if event["event"] == "card-start":
                job.start_card(event["name"], f"· {client.model}")
            else:
                detail = "" if event["rules"] is None else f"{event['rules']} rules, {event['rejected']} rejected"
                if event.get("stats"):
                    detail += f"  [{format_stats(event['stats'])}]"
                failed = event["status"] == "failed"
                job.card_done(event["name"], event["status"], detail, "error" if failed else "info")
                for message in event["errors"][:2]:
                    job.log(f"      {message}", "error")
                for message in event.get("warnings", []):
                    job.log(f"      check: {message}", "warn")

        def progress(card_id: str, done: int, total: int) -> None:
            job.set_chunk(done, total)
            if job.stop.is_set():
                raise extract.Stopped

        extract.process_cards(
            chosen, state=state, client=client, chunk_chars=settings["chunkChars"], force=force,
            cache=self.paths.cache, candidates=candidates or self.paths.candidates, emit=emit,
            ensure_server=lambda: extract.check_server(client), progress=progress, should_stop=job.stop.is_set,
            follow_up=settings["followUps"],
        )

    def _quarters_page(self, card: dict) -> tuple[str, str | None]:
        """The saved text a card's quarters are read from, and that page's URL if it is a calendar page of its own."""
        page = self.paths.cache / card["id"] / "latest.txt"
        text = page.read_text(encoding="utf-8") if page.exists() else ""
        return extract.quarters_page(card, text, fetch.saved_calendar(card, self.paths.cache))

    def _add_quarter_rules(self, chosen: list[dict], not_extracted: set[str]) -> None:
        """Give each card's candidate the quarter rules its saved page has and it lacks. No model is asked: a calendar
        is read, so a rotating rule with no quarter rules gets them here even when nothing changed. A card in
        `not_extracted` is left for its extraction: its candidate is of an older page."""
        today = date.today().isoformat()
        for card in chosen:
            candidate = None if card["id"] in not_extracted else self.candidate(card["id"])
            text, url = self._quarters_page(card)
            if candidate and extract.add_calendar_rules(candidate, text, today, url):
                fetch.write_json(self.paths.candidates / f"{card['id']}.json", candidate)

    def _report_quarters(self, job: Job, chosen: list[dict], fetched: fetch.RunSummary, not_extracted: set[str]) -> None:
        """End a refresh by saying what each card's quarters need. "Coming Soon" is the issuer not having said yet, so it
        is reported like any other news; a page that couldn't be read or a card that wasn't or couldn't be extracted
        (`not_extracted`: the model server is down) is what shows as an error."""
        today, decisions = date.today().isoformat(), review.load_decisions(self.paths.decisions)
        outcomes = {outcome.card_id: outcome for outcome in fetched.outcomes}
        waiting = []
        job.log("Quarters:")
        for card in chosen:
            name, outcome = card["name"], outcomes.get(card["id"])
            text, calendar_url = self._quarters_page(card)
            candidate = self.candidate(card["id"])
            page_unread = outcome and outcome.status not in ("new", "changed", "unchanged")
            calendar_unread = outcome and outcome.calendar_error
            # What the page its quarters come from says now isn't known, so neither is what it leaves out.
            unread = calendar_unread or (page_unread and not calendar_url)
            if page_unread:
                job.log(f"  {name}: page not read ({outcome.status}), so this is from the saved copy. {outcome.detail}".rstrip(), "error")
            if calendar_unread:
                copy = "so this is from the saved copy" if calendar_url else "and no copy is saved"
                job.log(f"  {name}: calendar page not read ({outcome.calendar_error}), {copy}", "error")
            if card["id"] in not_extracted:
                job.log(f"  {name}: couldn't be extracted, as the model server isn't available: extract it when it is", "error")
                continue
            if candidate is None:
                job.log(f"  {name}: not extracted yet, so it has no quarters to report", "error")
                continue
            if candidate.get("status") != "ok":
                job.log(f"  {name}: extraction says {candidate.get('status')}. {' '.join(candidate.get('errors', [])[:1])}".rstrip(), "error")
            status = review.quarter_status(candidate, text, decisions, today)
            for summary in status["waiting"]:
                job.log(f"  {name}: waiting for review: {summary}", "warn")
            for quarter in status["comingSoon"]:
                job.log(f"  {name}: {quarter['start']} to {quarter['end']} is Coming Soon on its page: nothing named yet, run this again nearer then")
            if status["notAnnounced"] and not unread:
                job.log(f"  {name}: next quarter not announced yet: run this again nearer then")
            if status["waiting"]:
                waiting.append(name)
            elif not status["rotating"]:
                job.log(f"  {name}: its rotating bonus is no longer in the candidate: check the card", "warn")
            elif status["decided"]:
                job.log(f"  {name}: nothing waiting, {status['decided']} quarter rule(s) decided")
            elif not status["comingSoon"] and not status["notAnnounced"] and not unread:
                job.log(f"  {name}: no quarter rules: its page names no quarter ahead")
        job.log(f"Quarter rules waiting for review on: {', '.join(waiting)}." if waiting else "No quarter rules are waiting for review.")

    # --- the benchmark ---------------------------------------------------------------------------

    def _expected(self) -> dict:
        try:
            return bench_score.load_expected(self.paths.expected)
        except (OSError, ValueError) as problem:
            raise Problem(f"Can't read {self.paths.expected.name}: {problem}") from problem

    def _bench_folder(self, run_id: str) -> Path:
        if run_id == SAVED_RUN:
            return self.paths.candidates
        if run_id == OPENCARD_RUN:
            return self._opencard_folder()
        folder = self.paths.bench_runs / run_id
        if not re.fullmatch(r"[\w-]+", run_id) or not (folder / "run.json").exists():
            raise Problem(f"No benchmark run {run_id!r}", 404)
        return folder

    def _run_meta(self, folder: Path) -> dict | None:
        meta = fetch.read_json(folder / "run.json", None)
        if not isinstance(meta, dict):
            return None
        if meta.get("state") == "running":
            ours = self.job and self._bench_run == meta.get("id")
            # Its job may have just ended, a moment before run.json says so; with no job, the page's server stopped while it ran.
            meta["state"] = self.job.state if ours else "interrupted"
        return meta

    def _sources(self) -> list[dict]:
        """Where a run's settings can start from: the current ones or a saved profile, each as the page may see it."""
        sources = [{"name": "", "label": "Current settings", "settings": public_settings(self.settings())}]
        for name, saved in sorted(self._profiles().items()):
            try:
                sources.append({"name": name, "label": name, "settings": public_settings(clean_settings(saved, default_settings()))})
            except ValueError:
                continue
        return sources

    def bench_overview(self) -> dict:
        """The benchmark cards, and every run scored: the saved results first, then the runs, newest first."""
        expected, cards = self._expected(), {card["id"]: card for card in self.cards()}
        state = fetch.read_json(self.paths.state, {})
        rows = []
        for card_id, wanted in expected.items():
            card = cards.get(card_id, {"id": card_id, "name": card_id, "issuer": ""})
            rows.append({
                "id": card_id, "name": card["name"], "issuer": card["issuer"],
                "expected": sum(1 for want in wanted if not want.get("optional")), "optional": sum(1 for want in wanted if want.get("optional")),
                "hasPage": card_id in cards and extract.has_page(card, state, self.paths.cache),
            })
        saved_models = sorted({c.get("model") for c in (self.candidate(i) for i in expected)
                               if c and c.get("model") and c.get("status") != "manual"})  # one typed in by hand, from before the model read every card
        runs = [{"id": SAVED_RUN, "label": "Saved results", "note": "what the Cards tab and the review use", "state": "done",
                 "model": ", ".join(saved_models) or None, "score": bench_score.score(self.paths.candidates, expected)}]
        records, _ = self.opencard()
        if records:
            fetched = fetch.read_json(self.paths.opencard / opencard.INDEX.name, {}).get("fetchedAt")
            runs.append({"id": OPENCARD_RUN, "label": "OpenCard", "reference": True, "state": "done", "model": "opencardai.com", "startedAt": fetched,
                         "note": f"its rates, for comparison · {opencard.ATTRIBUTION}",
                         "score": bench_score.score(self._opencard_folder(), expected)})
        metas = [meta for meta in (self._run_meta(f) for f in self.paths.bench_runs.glob("*")) if meta] if self.paths.bench_runs.exists() else []
        for meta in sorted(metas, key=lambda m: m.get("startedAt", ""), reverse=True):
            runs.append({**meta, "score": bench_score.score(self.paths.bench_runs / meta["id"], expected)})
        return {"cards": rows, "runs": runs, "sources": self._sources(), "promptVersion": extract.PROMPT_VERSION, "restart": RESTART if self.stale() else None}

    def bench_card(self, run_id: str, card_id: str) -> dict:
        """One card in one run: its expected rules and whether each was found, and the model's rules and whether each is right."""
        expected = self._expected()
        if card_id not in expected:
            raise Problem(f"{card_id!r} isn't a benchmark card", 404)
        folder = self._bench_folder(run_id)
        candidate = fetch.read_json(folder / f"{card_id}.json", None)
        card = next((c for c in self.cards() if c["id"] == card_id), {"id": card_id, "name": card_id, "issuer": ""})
        run = ({"id": SAVED_RUN, "label": "Saved results"} if run_id == SAVED_RUN
               else {"id": OPENCARD_RUN, "label": "OpenCard", "reference": True} if run_id == OPENCARD_RUN else self._run_meta(folder))
        result = {"card": card, "run": run,
                  "candidate": None, "expected": [{"rule": want, "found": False} for want in expected[card_id]], "rules": []}
        if candidate:
            result.update(bench_score.compare(expected[card_id], candidate))
            result["candidate"] = {key: candidate.get(key) for key in ("status", "model", "promptVersion", "stats", "warnings", "errors", "followUps")}
            result["rejected"] = candidate.get("rejected", [])
        return result

    def edit_expected(self, body: dict) -> dict:
        """Change one benchmark card's expected rules in bench/expected.json, which is committed like any input. Each change
        names the rule by its place and, as `was`, by what it said when the page read it, so a rule edited in the file
        meanwhile isn't overwritten. The checks are the ones the tests make; a change that fails them saves nothing."""
        expected, card_id, action = self._expected(), body.get("card"), body.get("action")
        if card_id not in expected:
            raise Problem(f"{card_id!r} isn't a benchmark card", 404)
        wanted = expected[card_id]

        def at(key: str = "index", rules: list | None = None) -> int:
            rules = wanted if rules is None else rules
            index = body.get(key)
            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(rules):
                raise Problem("No such rule")
            if rules is wanted and "was" in body and wanted[index] != body["was"]:
                raise Problem("That rule changed in expected.json since the page read it: open the card again.", 409)
            return index

        def model_rule() -> dict:
            rule = body.get("rule")
            if not isinstance(rule, dict) or not isinstance(rule.get("categories"), list) or "selection" not in rule or "rate" not in rule:
                raise Problem("That isn't one of the model's rules")
            return rule

        if action == "add":
            wanted.append(body.get("rule"))
        elif action == "expect":
            found = model_rule()
            if any(bench_score.matches(want, found) for want in wanted):
                raise Problem("An expected rule already matches it")
            wanted.append(bench_score.from_rule(found))
        elif action == "update":
            index, rule = at(), body.get("rule")
            if isinstance(rule, dict) and "or" in wanted[index] and "or" not in rule:
                rule = {**rule, "or": wanted[index]["or"]}  # the form edits the rule; its other readings stay
            wanted[index] = rule
        elif action == "remove":
            del wanted[at()]
        elif action == "optional":
            index = at()
            if body.get("optional") is True:
                wanted[index]["optional"] = True
            else:
                wanted[index].pop("optional", None)
        elif action == "reading":
            index, found = at(), model_rule()
            if bench_score.matches(wanted[index], found):
                raise Problem("That rule already matches it")
            wanted[index].setdefault("or", []).append(bench_score.reading(wanted[index], found))
        elif action == "remove-reading":
            index = at()
            readings = wanted[index].get("or", [])
            del readings[at("reading", readings)]
            if not readings:
                del wanted[index]["or"]
        else:
            raise Problem("action must be add, expect, update, remove, optional, reading or remove-reading")
        for rule in wanted:
            problem = check_expected_rule(rule)
            if problem:
                raise Problem(f"Not saved: {problem}")
        temporary = self.paths.expected.with_name(self.paths.expected.name + ".tmp")
        temporary.write_text(bench_score.dump_expected(expected), encoding="utf-8")
        os.replace(temporary, self.paths.expected)
        return {"card": card_id, "expected": wanted}

    def delete_bench_run(self, run_id: str) -> dict:
        if run_id == SAVED_RUN:
            raise Problem("The saved results are the review's: they can't be deleted here")
        if run_id == OPENCARD_RUN:
            raise Problem("OpenCard's rates aren't a run: fetch them again to change them")
        folder = self._bench_folder(run_id)
        if self.job and self.job.state == "running" and self._bench_run == run_id:
            raise Problem("That run is still going: stop it first.", 409)
        shutil.rmtree(folder)
        return {"deleted": run_id}

    def _bench_settings(self, body: dict) -> dict:
        """The settings for one run: a saved profile's or the current ones, with the run's own changes. Nothing is saved."""
        name = body.get("profile") or ""
        if name:
            profiles = self._profiles()
            if name not in profiles:
                raise Problem(f"No profile {name!r}", 404)
            try:
                base = clean_settings(profiles[name], default_settings())
            except ValueError as problem:
                raise Problem(f"That profile is no longer valid: {problem}") from problem
        else:
            base = self.settings()
        changes = {key: body[key] for key in RUN_OVERRIDES if key in body}
        if "followUps" in changes and not isinstance(changes["followUps"], bool):
            raise Problem("followUps must be true or false")
        try:
            return {**clean_settings(changes, base), **({"followUps": changes["followUps"]} if "followUps" in changes else {})}
        except ValueError as problem:
            raise Problem(str(problem)) from problem

    def start_bench(self, body: dict) -> dict:
        """Extract the benchmark cards again into a folder of their own, with the settings given, and score them. The
        saved results and the review aren't touched, so any model can be tried."""
        expected = self._expected()
        ids = body.get("ids") or list(expected)
        if not isinstance(ids, list) or any(card_id not in expected for card_id in ids):
            raise Problem("Only benchmark cards can be run")
        settings = self._bench_settings(body)
        label = body.get("label") or ""
        if not isinstance(label, str) or len(label) > 80 or not label.isprintable():
            raise Problem("A run's name is up to 80 plain characters")
        state = fetch.read_json(self.paths.state, {})
        wanted = set(ids)
        cards = [card for card in self.cards() if card["id"] in wanted]
        ready = [card for card in cards if extract.has_page(card, state, self.paths.cache)]
        if not ready:
            raise Problem("None of these cards has a saved page here: fetch them on the Catalog tab first.")
        with self._job_lock:
            if self.job and self.job.state == "running":
                raise Problem("A job is already running. Stop it or wait for it to finish.", 409)
            stamp = time.strftime("%Y-%m-%dT%H-%M-%S")
            run_id = f"{stamp}-{re.sub(r'[^A-Za-z0-9]+', '-', settings['model']).strip('-')[:40]}"
            folder = self.paths.bench_runs / run_id
            folder.mkdir(parents=True, exist_ok=False)
            fetch.write_json(folder / "run.json", {
                "id": run_id, "label": label.strip(), "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"), "state": "running",
                "model": settings["model"], "promptVersion": extract.PROMPT_VERSION,
                "settings": {key: settings[key] for key in RUN_SETTINGS}, "profile": body.get("profile") or None,
                "cards": [card["id"] for card in ready], "skipped": sorted(wanted - {card["id"] for card in ready}),
            })
            job = Job("bench", f"Benchmark: {label.strip() or settings['model']} on {len(ready)} card(s)", len(ready))
            self.job, self._bench_run = job, run_id
            self._thread = threading.Thread(target=self._run_bench, args=(job, ready, settings, folder), daemon=True)
            self._thread.start()
        return {**job.snapshot(), "run": run_id}

    def _run_bench(self, job: Job, chosen: list[dict], settings: dict, folder: Path) -> None:
        def work() -> None:
            self._extract_rules(job, chosen, True, settings, folder)
            totals = bench_score.score(folder, self._expected())["totals"]
            job.log(f"Score: recall {totals['recall']} ({totals['found']} of {totals['expected']}), precision {totals['precision']} "
                    f"({totals['precise']} of {totals['accepted']}), {totals['calls']} calls, {totals['seconds']}s")

        try:
            self._guarded(job, work)
        finally:
            meta = fetch.read_json(folder / "run.json", {})
            fetch.write_json(folder / "run.json", {**meta, "state": job.state, "finishedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                                   **({"error": job.error} if job.error else {})})

    # --- routing --------------------------------------------------------------------------------

    def handle(self, method: str, path: str, query: dict, body: dict) -> tuple[int, dict]:
        try:
            return 200, self._route(method, path, query, body)
        except Problem as problem:
            return problem.status, {"error": str(problem)}
        except review.NeedsVouching as problem:  # the page offers "use it anyway"
            return 400, {"error": str(problem), "canVouch": True}
        except ValueError as problem:
            return 400, {"error": str(problem)}

    def _route(self, method: str, path: str, query: dict, body: dict):
        if method == "GET":
            if path == "/api/overview":
                return self.overview()
            if path == "/api/settings":
                return public_settings(self.settings())
            if path == "/api/models":
                return self.lm_models()
            if path == "/api/profiles":
                return self.profile_list()
            if path == "/api/review":
                return self.review_list()
            if path == "/api/job":
                since = int((query.get("since") or ["0"])[0] or 0)
                return {"job": self.job.snapshot(since) if self.job else None}
            if match := re.fullmatch(r"/api/card/([\w.-]+)", path):
                return self.card_detail(match.group(1))
            if path == "/api/bench":
                return self.bench_overview()
            if match := re.fullmatch(r"/api/bench/([\w-]+)/([\w.-]+)", path):
                return self.bench_card(match.group(1), match.group(2))
        elif method == "POST":
            if path == "/api/settings":
                return self.save_settings(body)
            if path == "/api/profiles":
                return self.change_profile(body)
            if path == "/api/review":
                return self.decide(body)
            if path == "/api/publish":
                return self.publish_catalog()
            if path == "/api/card-url":
                return self.set_card_url(body)
            if path == "/api/card-options":
                return self.set_card_option(body)
            if path == "/api/color":
                return self.decide_color(body)
            if path == "/api/category":
                return self.add_category(body)
            if path == "/api/test-model":
                return self.test_model()
            if path == "/api/ask":
                return self.ask(body)
            if path == "/api/job":
                return self.start_job(body)
            if path == "/api/job/stop":
                return self.stop_job()
            if path == "/api/bench":
                return self.start_bench(body)
            if path == "/api/bench/expected":
                return self.edit_expected(body)
            if match := re.fullmatch(r"/api/bench/([\w-]+)/delete", path):
                return self.delete_bench_run(match.group(1))
            if match := re.fullmatch(r"/api/card/([\w.-]+)/try", path):
                return self.try_card(match.group(1))
            if match := re.fullmatch(r"/api/card/([\w.-]+)/recheck", path):
                return self.recheck_card(match.group(1))
        raise Problem(f"Not found. {RESTART}" if self.stale() else "Not found", 404)


def catalog_terms() -> dict:
    """The catalog's fixed lists, for the page's card view and its fix form: each category with its label, what it
    covers; what a rate can require; tiers; cap periods; what the app asks."""
    return {
        "categories": [{"id": name, "label": extract.CATEGORY_LABELS[name], "help": extract.CATEGORY_HELP[name]} for name in extract.CATEGORIES],
        "requires": list(extract.REQUIRES), "tiers": list(extract.TIERS), "periods": list(extract.PERIOD_WORDS),
        "needs": extract.NEEDS, "options": review.CARD_OPTIONS,
    }


def host_name(header: str) -> str:
    """The host in a Host header, without its port: "localhost:8765" -> "localhost", "[::1]:8765" -> "[::1]"."""
    return header.split("]")[0] + "]" if header.startswith("[") else header.split(":")[0]


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # the page polls often; keep the terminal quiet
            pass

        def _send(self, status: int, payload, content_type: str = "application/json") -> None:
            data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _dispatch(self, method: str) -> None:
            if host_name(self.headers.get("Host", "")) not in LOCAL_HOSTS:
                return self._send(403, {"error": "Only local requests are accepted."})
            parsed = urlparse(self.path)
            if method == "GET" and parsed.path in ("/", "/index.html"):
                return self._send(200, app.page, "text/html")
            body: dict = {}
            if method == "POST":
                if self.headers.get("X-Requested-With") != REQUEST_HEADER:
                    return self._send(403, {"error": "Missing X-Requested-With header."})
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._send(400, {"error": "The request body isn't JSON."})
                if not isinstance(body, dict):
                    return self._send(400, {"error": "The request body must be a JSON object."})
            status, payload = app.handle(method, parsed.path, parse_qs(parsed.query), body)
            self._send(status, payload)

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="A local web page for the rewards catalog pipeline.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="open the page in the default browser once it is listening")
    args = parser.parse_args()
    app = App()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(app))
    address = f"http://127.0.0.1:{args.port}"
    print(f"Rewards catalog page: {address}   (Ctrl-C to stop)", flush=True)
    if args.open:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if app.job and app.job.state == "running":
            app.job.stop.set()
        print("\nStopped.")


if __name__ == "__main__":
    main()
