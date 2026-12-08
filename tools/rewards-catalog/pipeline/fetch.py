#!/usr/bin/env python3
"""Fetch each catalog card's issuer page and report which pages changed.

    python3 tools/rewards-catalog/pipeline/fetch.py
    python3 tools/rewards-catalog/pipeline/fetch.py --issuer chase --limit 5
    python3 tools/rewards-catalog/pipeline/fetch.py --only chase-sapphire-preferred
    python3 tools/rewards-catalog/pipeline/fetch.py --retry      # just the ones that failed or came back thin last time
    python3 tools/rewards-catalog/pipeline/fetch.py --missing    # pick up where an interrupted run stopped
    python3 tools/rewards-catalog/pipeline/fetch.py --images     # note the card images of cards fetched before they were noted

reads catalog-seed.json and fetches each chosen card's sourceUrl, one page at a time
(once per distinct URL). It prints each card's result as it finishes and saves
fetch-state.json after every page, so a run can be stopped and resumed at any point.
It keeps two things:

    fetch-state.json   committed: per card, the hash of the page's visible text,
                       so a run on any machine can tell whether a page changed.
    cache/             not committed: the page text itself (latest and previous),
                       and the HTTP validators used for conditional requests.

A run also writes cache/report.md and prints the same summary. It stops only for
a reason that means the run itself broke: more than 25% of cards failing to fetch.
A page that refuses us, blocks us in robots.txt, or needs a real browser is
reported, but is an expected outcome, not a failure.

A card whose fetch did not succeed keeps its last hash. Failure never erases.

Every full read of a card's page also notes where its likely card images are (cache/<id>/images.json:
the page's og:image, then images whose alt text or file name names the card or says "card", at most
MAX_IMAGES), for colors.py to read the card's color from. A page the server says is unchanged isn't read,
so a card fetched before this has none: `--images` reads in full just the pages of cards without them.

A card can name a second page, `calendarUrl`, for its quarterly calendar. It is read after the
card's page, saved as cache/<id>/calendar.txt, and hashed on its own (`calendarHash`).

Only the standard library is used, apart from Playwright for pages that need a browser (requirements.txt).
"""

from __future__ import annotations

import argparse
import difflib
import gzip
import hashlib
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).parent.parent
INPUTS = ROOT / "inputs"  # what a person writes by hand
DATA = ROOT / "data"  # what the scripts and the page write, committed
SEED = DATA / "catalog-seed.json"
STATE = DATA / "fetch-state.json"
CACHE = ROOT / "cache"

USER_AGENT = "GroshRewardsCatalog/0.1 (personal finance app; github.com/Leoxoo)"
TIMEOUT_SECONDS = 20
MAX_BYTES = 5_000_000
ATTEMPTS = 3
DELAY_SECONDS = 1.0
# A page with less visible text than this is a shell that a browser would fill in
# (or a bot wall), not something we can extract rules from.
MIN_TEXT_CHARS = 400
# A card page says what it earns. Text with none of these words is a menu or a shell, however long it is.
# Navigation says "Points Rewards"; a rewards description says what you earn. Only the latter counts.
REWARD_WORDS = re.compile(r"\b(earn|earns|earning|receive)\b|\d+(\.\d+)?\s*%\s*cash ?back|\bfor every \$?1\b|\bper \$1\b", re.I)
FAILURE_LIMIT = 0.25

SKIPPED_TAGS = {"script", "style", "noscript", "template", "svg"}
BLOCK_TAGS = {
    "address", "article", "aside", "br", "dd", "div", "dl", "dt", "footer", "h1", "h2", "h3",
    "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "section", "table",
    "td", "th", "tr", "ul",
}


# --- Reading a page ----------------------------------------------------------------


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in SKIPPED_TAGS:
            self.skipping += 1
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED_TAGS:
            self.skipping = max(0, self.skipping - 1)
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            # A newline inside a paragraph's source is just a space; only block tags end a line.
            self.parts.append(re.sub(r"\s+", " ", data))


IMAGES_FILE = "images.json"
MAX_IMAGES = 4
# Formats a vision model can't be shown, or that are never a photo of a card (icons, spacers, animations).
NOT_CARD_IMAGES = (".svg", ".gif", ".ico")
_OG_IMAGES = {"og:image", "og:image:url", "og:image:secure_url", "twitter:image"}


class _Images(HTMLParser):
    """The page's og:image addresses, and each <img> with its alt text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.og: list[str] = []
        self.imgs: list[tuple[str, str]] = []  # (address, alt)

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = {name.lower(): value or "" for name, value in attrs}
        if tag == "meta" and (values.get("property") or values.get("name") or "").lower() in _OG_IMAGES:
            if values.get("content"):
                self.og.append(values["content"].strip())
        elif tag == "img":
            address = values.get("src") or values.get("data-src") or values.get("srcset", "").split(",")[0].strip().split(" ")[0]
            if address:
                self.imgs.append((address.strip(), values.get("alt", "")))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def card_images(html: str, base_url: str, card_name: str, limit: int = MAX_IMAGES) -> list[str]:
    """The page's likely pictures of the card, best first, as absolute addresses: its og:image, then <img> elements whose
    alt text or file name has every word of the card's name, then those that say "card". Never an SVG, GIF or icon, nor
    data inside the page, and at most `limit`. A page that shows other cards beside this one may offer theirs too; the
    model picks the one that is this card, or none (colors.py)."""
    parser = _Images()
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError):  # a page too broken to read for images still has its text
        pass
    name = [word for word in _words(card_name) if word not in ("card", "the")]

    def describes(address: str, alt: str) -> tuple[bool, bool]:
        said = set(_words(f"{alt} {urlparse(address).path}"))
        return bool(name) and all(word in said for word in name), "card" in said or "cards" in said

    named = [address for address, alt in parser.imgs if describes(address, alt)[0]]
    carded = [address for address, alt in parser.imgs if describes(address, alt)[1]]
    found: list[str] = []
    for address in [*parser.og, *named, *carded]:
        absolute = urljoin(base_url, unescape(address))
        if not absolute.startswith(("http://", "https://")) or urlparse(absolute).path.lower().endswith(NOT_CARD_IMAGES):
            continue
        if absolute not in found:
            found.append(absolute)
    return found[:limit]


def visible_text(html: str) -> str:
    """The text a reader sees: one line per block, spacing collapsed, no scripts or styles.

    Hashing this rather than the HTML means a changed script bundle or tracking id
    doesn't look like a changed page.
    """
    parser = _VisibleText()
    parser.feed(html)
    parser.close()
    lines: list[str] = []
    for line in "".join(parser.parts).splitlines():
        line = " ".join(line.split())
        if line and (not lines or lines[-1] != line):
            lines.append(line)
    return "\n".join(lines)


META_DESCRIPTIONS = {"description", "og:description", "twitter:description"}
EMBEDDED_CHARS_LIMIT = 200_000
# `window.NAME = ` or `window.NAME = JSON.parse(`: where a page hands its content to its own scripts.
_STATE_ASSIGNMENT = re.compile(r"window\.[\w$]+\s*=\s*(?:JSON\.parse\()?")
# Markup, code and style rather than something a reader would read.
_NOT_PROSE = re.compile(r"[{}]|=>|\bfunction\b|\bvar \w|^(?:https?:)?//|^[~#/.]")
_LINE_BREAK = re.compile(r"<br\s*/?>", re.I)


class _Embedded(HTMLParser):
    """Collects the places a page keeps its content out of sight: meta descriptions and script bodies."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.descriptions: list[str] = []
        self.scripts: list[tuple[str, str]] = []  # (type, body)
        self._type: str | None = None
        self._body: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = dict(attrs)
        if tag == "meta" and (values.get("name") or values.get("property")) in META_DESCRIPTIONS:
            if values.get("content"):
                self.descriptions.append(values["content"])
        elif tag == "script":
            self._type, self._body = (values.get("type") or "").lower(), []

    def handle_data(self, data: str) -> None:
        if self._type is not None:
            self._body.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._type is not None:
            self.scripts.append((self._type, "".join(self._body)))
            self._type = None


def _embedded_json(script_type: str, body: str):
    """Every JSON value a script carries: the whole body of a JSON script, or what `window.X = ...` assigns."""
    if script_type.endswith("json"):
        try:
            yield json.loads(body)
        except ValueError:
            pass
        return
    decoder = json.JSONDecoder()
    for assignment in _STATE_ASSIGNMENT.finditer(body):
        try:
            yield decoder.raw_decode(body, assignment.end())[0]
        except ValueError:
            continue  # the assignment was code, not data


def _strings(value, found: list[str], depth: int = 0) -> None:
    """Every string in a JSON value, in order. A string that is itself JSON (as in Amex's state) is opened up."""
    if depth > 30:
        return
    if isinstance(value, str):
        if value[:1] in "[{" and len(value) > 2:
            try:
                _strings(json.loads(value), found, depth + 1)
                return
            except ValueError:
                pass
        found.append(value)
    elif isinstance(value, list):
        for item in value:
            _strings(item, found, depth + 1)
    elif isinstance(value, dict):
        for item in value.values():
            _strings(item, found, depth + 1)


def _prose(text: str) -> str:
    """The sentence a string holds, or "" if it is an id, a URL, a style or code."""
    text = visible_text(text) if "<" in text else " ".join(text.split())
    words = text.split()
    # A 40-letter "word" is a hash, a token or a path, never something said to a reader.
    if len(words) < 2 or len(text) > 1000 or max(map(len, words)) > 40 or _NOT_PROSE.search(text):
        return ""
    return text if sum(c.isalpha() for c in text) >= len(text) / 2 else ""


def embedded_text(html: str) -> str:
    """Text a page carries in its meta descriptions and in JSON its scripts use to build it.

    Many issuer pages are built in the browser, so their visible text is nearly empty, yet their
    sentences (and rates) arrive inside the HTML as data. Only prose is kept: strings of at least
    two words that look like sentences, once, in the order the page gives them.
    """
    parser = _Embedded()
    parser.feed(html)
    parser.close()
    found = list(parser.descriptions)
    for script_type, body in parser.scripts:
        for value in _embedded_json(script_type, body):
            _strings(value, found)
    return _prose_lines(found)


def data_text(reply: str) -> str:
    """The sentences a JSON reply carries, kept the way embedded_text keeps them. A calendar a script builds from its
    own data (Discover's) has no visible text to read, so this is its text. A <br> or an &nbsp; in a sentence is only
    spacing, so a sentence stays on one line. Raises ValueError if it isn't JSON."""
    found: list[str] = []
    _strings(json.loads(reply), found)
    return _prose_lines([_LINE_BREAK.sub(" ", unescape(string)) for string in found])


def _is_json(reply: str) -> bool:
    """Whether a reply's body is a JSON object or list, whatever its content type says."""
    try:
        return isinstance(json.loads(reply), (dict, list))
    except ValueError:
        return False


def _prose_lines(found: list[str]) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    total = 0
    for string in found:
        line = _prose(string)
        if line and line not in seen:
            seen.add(line)
            lines.append(line)
            total += len(line)
            if total > EMBEDDED_CHARS_LIMIT:
                break
    return "\n".join(lines)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def changed_line_count(old: str, new: str) -> int:
    """How many lines were added or removed, so a reviewer can tell a rate change from page churn."""
    diff = difflib.unified_diff(old.splitlines(), new.splitlines(), n=0, lineterm="")
    return sum(1 for line in diff if line[0] in "+-" and not line.startswith(("+++", "---")))


# --- Talking to the network ----------------------------------------------------------


@dataclass
class Response:
    status: int
    headers: dict[str, str]  # lower-case names
    body: bytes
    url: str


def http_get(url: str, headers: dict[str, str]) -> Response:
    """One GET. HTTP error statuses come back as a Response; network errors raise OSError."""
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as reply:
            return _response(reply.status, reply.headers, reply.read(MAX_BYTES + 1), reply.geturl())
    except urllib.error.HTTPError as error:
        try:
            body = error.read(MAX_BYTES + 1)
        except (OSError, http.client.HTTPException):
            body = b""
        return _response(error.code, error.headers, body, url)
    except http.client.HTTPException as problem:
        # A reply cut off mid-body (IncompleteRead) or a malformed one: retry it like a dropped connection.
        raise OSError(f"{type(problem).__name__}: {problem}") from problem


def _response(status: int, headers, body: bytes, url: str) -> Response:
    return Response(status, {name.lower(): value for name, value in headers.items()}, body, url)


def decode(response: Response) -> str:
    body = response.body
    if response.headers.get("content-encoding", "").lower() == "gzip":
        body = gzip.decompress(body)
    charset = "utf-8"
    for part in response.headers.get("content-type", "").split(";")[1:]:
        name, _, value = part.strip().partition("=")
        if name.lower() == "charset" and value:
            charset = value.strip("\"' ")
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


class Throttle:
    """Keeps at least `delay` seconds between requests to the same host."""

    def __init__(self, delay: float = DELAY_SECONDS, clock=time.monotonic, sleep=time.sleep) -> None:
        self.delay = delay
        self.clock = clock
        self.sleep = sleep
        self.last: dict[str, float] = {}

    def wait(self, host: str) -> None:
        due = self.last.get(host, float("-inf")) + self.delay
        now = self.clock()
        if now < due:
            self.sleep(due - now)
        self.last[host] = self.clock()


class Robots:
    """robots.txt for each host, fetched once per run.

    An unreadable robots.txt (network error or server error) means we don't fetch, but
    that is recorded in `problems` so it is reported as a failure, not as a ban.
    """

    def __init__(self, get, throttle: Throttle) -> None:
        self.get = get
        self.throttle = throttle
        self.parsers: dict[str, RobotFileParser] = {}
        self.problems: dict[str, str] = {}

    @staticmethod
    def origin(url: str) -> str:
        parts = urlparse(url)
        return f"{parts.scheme}://{parts.netloc}"

    def allowed(self, url: str) -> bool:
        origin = self.origin(url)
        if origin not in self.parsers:
            self.parsers[origin] = self._load(origin, urlparse(url).netloc)
        return self.parsers[origin].can_fetch(USER_AGENT, url)

    def _load(self, origin: str, host: str) -> RobotFileParser:
        parser = RobotFileParser()
        self.throttle.wait(host)
        try:
            response = self.get(f"{origin}/robots.txt", {"User-Agent": USER_AGENT})
        except OSError as problem:
            self.problems[origin] = f"robots.txt unreachable: {problem}"
            parser.disallow_all = True
            return parser
        if 200 <= response.status < 300:
            parser.parse(decode(response).splitlines())
        elif 400 <= response.status < 500:
            parser.allow_all = True
        else:
            self.problems[origin] = f"robots.txt answered HTTP {response.status}"
            parser.disallow_all = True
        return parser


@dataclass
class PageResult:
    """What came of fetching one URL. `status` is one of:

    ok, not-modified    the page was read (or the server says it is unchanged)
    gone                404 or 410: the card's page moved or was removed
    refused             401, 403 or 429: the site turned us away
    robots              robots.txt does not let us fetch it
    needs-browser       too little text: a script builds the page, or a bot wall answered
    failed              network error, timeout, server error or an unreadable reply
    """

    status: str
    text: str = ""
    final_url: str = ""
    etag: str = ""
    last_modified: str = ""
    error: str = ""
    embedded: bool = False  # the text includes what the page carried as data (embedded_text)
    html: str = ""  # the page as read, for its card images; never saved


BROWSER_INSTALL = "python3 -m pip install playwright && python3 -m playwright install chromium"


def render_with_browser(url: str, timeout_ms: int = 45_000) -> str:
    """The page's HTML after its scripts have run, in a headless Chromium (Playwright).

    Some issuer pages are built in the browser, so their HTML has no rewards text until a browser runs the
    scripts. Needs the optional `playwright` package and its Chromium (BROWSER_INSTALL); without them this
    raises RuntimeError saying what to install, and nothing else in the pipeline depends on it."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as problem:
        raise RuntimeError(f"the browser option needs Playwright; install it with: {BROWSER_INSTALL}") from problem
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=USER_AGENT)
                page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                return page.content()
            finally:
                browser.close()
    except Exception as problem:
        if "Executable doesn't exist" in str(problem):
            raise RuntimeError(f"Chromium for Playwright isn't installed; run: {BROWSER_INSTALL}") from problem
        raise RuntimeError(f"the browser couldn't load the page: {type(problem).__name__}: {problem}") from problem


def fetch_page(
    url: str, get, robots: Robots, throttle: Throttle, validators: dict[str, str], render=None, accepts_json: bool = False,
) -> PageResult:
    """Read one page. `render(url) -> html` is tried when the plain fetch comes back as a shell (needs-browser):
    it can turn that into a read page, or leave it needs-browser with the reason. With `accepts_json` (a calendar page)
    a reply whose body is JSON is read too (data_text), however short: one quarter is a whole reply. It only has to say
    something about earning. A card page that answers JSON isn't a web page."""
    if not robots.allowed(url):
        problem = robots.problems.get(robots.origin(url))
        return PageResult("failed", error=problem) if problem else PageResult("robots")
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json,text/html,application/xhtml+xml" if accepts_json else "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        # Uncompressed: some issuers cut a gzip body off mid-stream, and half a page must not pass as a page.
        "Accept-Encoding": "identity",
    }
    if validators.get("etag"):
        headers["If-None-Match"] = validators["etag"]
    if validators.get("last_modified"):
        headers["If-Modified-Since"] = validators["last_modified"]

    host = urlparse(url).netloc
    error = ""
    for attempt in range(ATTEMPTS):
        if attempt:
            throttle.sleep(2**attempt)
        throttle.wait(host)
        try:
            response = get(url, headers)
        except OSError as problem:
            error = str(problem) or type(problem).__name__
            continue
        status = response.status
        if status == 304:
            return PageResult("not-modified", final_url=response.url)
        if 200 <= status < 300:
            if len(response.body) > MAX_BYTES:
                return PageResult("failed", error="page larger than the size limit")
            content_type = response.headers.get("content-type", "")
            try:
                reply = decode(response)
                is_json = accepts_json and ("json" in content_type or _is_json(reply))
                if content_type and not is_json and "html" not in content_type and "text" not in content_type:
                    return PageResult("failed", error=f"not a web page ({content_type})")
                text = data_text(reply) if is_json else visible_text(reply)
                embedded = False
                if len(text) < MIN_TEXT_CHARS and not is_json:
                    # A page built in the browser: look for its content in the data it ships with.
                    data = embedded_text(reply)
                    text, embedded = (f"{text}\n{data}".strip(), True) if data else (text, False)
            except (OSError, EOFError, ValueError, zlib.error) as problem:
                return PageResult("failed", error=f"unreadable reply: {problem}")
            if is_json and not REWARD_WORDS.search(text):
                return PageResult("failed", error="the JSON reply says nothing about earning")
            result = PageResult(
                "ok" if is_json or (len(text) >= MIN_TEXT_CHARS and REWARD_WORDS.search(text)) else "needs-browser",
                text=text,
                embedded=embedded and len(text) >= MIN_TEXT_CHARS,
                final_url=response.url,
                etag=response.headers.get("etag", ""),
                last_modified=response.headers.get("last-modified", ""),
                html="" if is_json else reply,
            )
            if result.status == "needs-browser" and render is not None:
                # The plain fetch saw a shell. Let a browser run the page's scripts, then judge what it shows.
                try:
                    rendered_html = render(response.url)
                    rendered = visible_text(rendered_html)
                except RuntimeError as problem:
                    return PageResult("needs-browser", text=text, error=str(problem))
                if len(rendered) >= MIN_TEXT_CHARS and REWARD_WORDS.search(rendered):
                    return PageResult("ok", text=rendered, final_url=response.url, etag="", last_modified="", html=rendered_html)
                return PageResult("needs-browser", text=text, error="the browser loaded the page, but it has no rewards description")
            return result
        if status in (404, 410):
            return PageResult("gone", error=f"HTTP {status}")
        if status in (401, 403, 429):
            return PageResult("refused", error=f"HTTP {status}")
        error = f"HTTP {status}"
    return PageResult("failed", error=error)


# --- One run ---------------------------------------------------------------------------

CALENDAR_FILE = "calendar.txt"
READ_DATES_FILE = "read-dates.json"  # in cache/, not committed: {card id: when its page was last asked for here}
CALENDAR_FIELDS = ("calendarUrl", "calendarHash", "calendarStatus")  # what fetch-state.json holds of a card's calendar page


@dataclass
class CardOutcome:
    card_id: str
    url: str
    status: str  # new, unchanged, changed, or one of PageResult's non-ok statuses
    detail: str = ""
    reading_changed: bool | None = None  # for a changed card: whether what the model reads changed, or only the rest of the page

    @property
    def nothing_to_extract(self) -> bool:
        """The page changed only where the model doesn't read it (menus, scripts' text)."""
        return self.status == "changed" and self.reading_changed is False
    calendar_error: str = ""  # why the card's calendar page wasn't read; "" if it was, or the card has none


@dataclass
class RunSummary:
    outcomes: list[CardOutcome] = field(default_factory=list)

    def by_status(self) -> dict[str, list[CardOutcome]]:
        groups: dict[str, list[CardOutcome]] = {}
        for outcome in self.outcomes:
            groups.setdefault(outcome.status, []).append(outcome)
        return groups

    @property
    def failure_rate(self) -> float:
        if not self.outcomes:
            return 0.0
        failed = sum(1 for o in self.outcomes if o.status in ("failed", "gone"))
        return failed / len(self.outcomes)


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def json_text(value) -> str:
    """How every JSON file here is written: keys sorted, two-space indents, one trailing newline, so equal values are equal bytes."""
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json_text(value), encoding="utf-8")


def redirected_up(entry: dict) -> str | None:
    """Where a card's page ended up when its address sent the reader up to a parent page on the same site: Amex's
    /card/amex-everyday-preferred/ lands on /us/credit-cards/, a listing of every card. Such a page isn't this card's, and
    the rates on it are other cards' (a card the issuer no longer sells is redirected this way). None when the page
    stayed where it was asked for, or went somewhere else that is no parent of it (a renamed address, another host)."""
    url, final = entry.get("url"), entry.get("finalUrl")
    if not url or not final:
        return None
    asked, ended = urlparse(url), urlparse(final)
    wanted = [part for part in asked.path.lower().split("/") if part]
    got = [part for part in ended.path.lower().split("/") if part]
    same_site = asked.netloc.lower().removeprefix("www.") == ended.netloc.lower().removeprefix("www.")
    return final if same_site and len(got) < len(wanted) and wanted[: len(got)] == got else None


def text_reading_hash(text: str) -> str:
    """The hash of what a model reads of a page's text (extract.model_text: the lines that state a rate or a condition
    on one, with the line before and after each). Menus, scripts' text and other page churn leave it as it was."""
    import extract  # here, not at the top: extract imports this module

    return text_hash(extract.model_text(text))


def reading_hash(entry: dict) -> str | None:
    """What a card's text that a model reads hashes to, for telling whether it needs extracting: its page's reading, joined
    with its calendar page's hash when it has one (a calendar is read whole). None for a card fetched before readings were kept."""
    if not entry.get("readingHash"):
        return None
    if not entry.get("calendarHash"):
        return entry["readingHash"]
    return text_hash(f'{entry["readingHash"]}\n{entry["calendarHash"]}')


def read_dates(cache: Path) -> dict[str, str]:
    """When each card's page was last asked for on this machine, whatever came of it ({card id: ISO time with its UTC
    offset}). It is kept in cache/, apart from the committed fetch-state.json, so a run that changes nothing leaves that
    file as it was."""
    return read_json(cache / READ_DATES_FILE, {})


def saved_reading_hash(card_id: str, entry: dict, cache: Path) -> str | None:
    """A card's reading (reading_hash) as fetch-state.json has it, or else worked out from its saved text when that text
    is still the page's (its hash is the entry's): for a card fetched before readings were kept."""
    if entry.get("readingHash"):
        return reading_hash(entry)
    saved = cache / card_id / "latest.txt"
    if not entry.get("hash") or not saved.exists():
        return None
    text = saved.read_text(encoding="utf-8")
    if text_hash(text) != entry["hash"]:
        return None
    return reading_hash({**entry, "readingHash": text_reading_hash(text)})


def pages_hash(entry: dict) -> str | None:
    """What a card's text hashes to, for telling whether it needs extracting: its page's hash, joined with its calendar
    page's when it has one, so either page changing is the card changing."""
    if not entry.get("calendarHash"):
        return entry.get("hash")
    return text_hash(f'{entry.get("hash")}\n{entry["calendarHash"]}')


def run(
    cards: list[dict], state: dict, cache: Path, get, throttle: Throttle, today: str, after_each=None,
    before_each=None, should_stop=None, render=None, full_read: bool = False, clock=lambda: datetime.now().astimezone(),
) -> RunSummary:
    """Fetch the given cards' pages one at a time, update `state` and `cache` in place, and say what happened.
    `full_read` never asks "has it changed?", so every page is read and its card images noted (`--images`).

    `after_each(outcomes)` is called as soon as each page is done, with the outcomes of the
    cards that share it, so the caller can show progress and save `state` before the next page.
    `before_each(url, cards)` is called just before a page is fetched, and the run ends cleanly
    between pages once `should_stop()` says so.
    """
    robots = Robots(get, throttle)
    summary = RunSummary()
    calendars: dict[str, PageResult] = {}  # like a card page, a calendar page that cards share is read once
    by_url: dict[str, list[dict]] = {}
    for card in cards:
        by_url.setdefault(card["sourceUrl"], []).append(card)

    for url, sharing in by_url.items():
        if should_stop and should_stop():
            break
        if before_each:
            before_each(url, sharing)
        # Ask "has it changed?" only when every card on this page has a hash and a cached copy to
        # fall back on; otherwise a 304 would leave some card with nothing to compare against.
        known = all(state.get(c["id"], {}).get("hash") and (cache / c["id"] / "latest.txt").exists() for c in sharing)
        validators = read_json(cache / sharing[0]["id"] / "http.json", {}) if known and not full_read else {}
        # A validator describes one page. If the card now points somewhere else, it says nothing about this one.
        if validators.get("url") != url:
            validators = {}
        if render is not None and state.get(sharing[0]["id"], {}).get("lastStatus") == "needs-browser":
            validators = {}  # last time the server's "not modified" hid a shell: ask for the whole page again
        page = fetch_page(url, get, robots, throttle, validators, render=render)
        outcomes = [_record(card, url, page, state, cache, today) for card in sharing]
        for card, outcome in zip(sharing, outcomes):
            if calendar_url := card.get("calendarUrl"):
                if calendar_url not in calendars:
                    calendars[calendar_url] = fetch_page(calendar_url, get, robots, throttle, {}, accepts_json=True)
                _record_calendar(card, calendars[calendar_url], outcome, state, cache, today)
        summary.outcomes.extend(outcomes)
        dates = read_dates(cache)
        asked_at = clock().isoformat(timespec="seconds")
        write_json(cache / READ_DATES_FILE, {**dates, **{card["id"]: asked_at for card in sharing}})
        if after_each:
            after_each(outcomes)
    return summary


def _record(card: dict, url: str, page: PageResult, state: dict, cache: Path, today: str) -> CardOutcome:
    card_id = card["id"]
    entry = state.get(card_id, {})
    folder = cache / card_id
    status = page.status

    if page.status == "ok":
        new_hash = text_hash(page.text)
        old_hash = entry.get("hash")
        # A page whose text is the same keeps the reading it has: the lines model_text picks are tuned now and then, and
        # that must not mark every card Out of date (or rewrite the committed state) while no page changed.
        new_reading = entry.get("readingHash") if old_hash == new_hash and entry.get("readingHash") else text_reading_hash(page.text)
        reading_changed = None
        latest = folder / "latest.txt"
        via = "text from the page's embedded data" if page.embedded else ""
        if old_hash is None:
            status, detail = "new", via
        elif old_hash == new_hash:
            status, detail = "unchanged", ""
        else:
            previous_text = latest.read_text(encoding="utf-8") if latest.exists() else ""
            old_reading = entry.get("readingHash") or (text_reading_hash(previous_text) if previous_text else None)
            if previous_text:
                (folder / "previous.txt").write_text(previous_text, encoding="utf-8")
                detail = f"{changed_line_count(previous_text, page.text)} lines changed"
            else:
                detail = "no earlier copy to compare"
            detail = f"{detail}; {via}" if via else detail
            status = "changed"
            reading_changed = old_reading != new_reading
            if not reading_changed:
                detail = f"{detail}; only outside the rates: nothing to extract"
        folder.mkdir(parents=True, exist_ok=True)
        latest.write_text(page.text, encoding="utf-8")
        # Noted on every full read, a JSON reply's too (with none), so --images doesn't read the page again.
        images = card_images(page.html, page.final_url or url, card.get("name", "")) if page.html else []
        write_json(folder / IMAGES_FILE, {"url": url, "images": images})
        write_json(folder / "http.json", {"url": url, "etag": page.etag, "last_modified": page.last_modified})
        state[card_id] = {
            "url": url,
            "hash": new_hash,
            "readingHash": new_reading,
            "textChars": len(page.text),
            "finalUrl": page.final_url,
            "changedAt": today if status in ("new", "changed") else entry.get("changedAt", today),
            "lastStatus": "ok",
            **({"embedded": True} if page.embedded else {}),
            **{name: entry[name] for name in CALENDAR_FIELDS if name in entry},
        }
        return CardOutcome(card_id, url, status, detail, reading_changed=reading_changed)

    if page.status == "not-modified":
        # The server says nothing changed, but the saved text is still judged by today's rules: a page saved
        # before the reward-words check existed is a shell, and "not modified" must not keep it "ok".
        saved = (cache / card_id / "latest.txt")
        text = saved.read_text(encoding="utf-8") if saved.exists() else ""
        if len(text) < MIN_TEXT_CHARS or not REWARD_WORDS.search(text):
            state[card_id] = {**entry, "url": url, "lastStatus": "needs-browser"}
            return CardOutcome(card_id, url, "needs-browser", "saved text has no rewards description")
        # A page saved before readings were kept gets its reading from the saved text, so its next change can be told apart.
        reading = entry.get("readingHash") or text_reading_hash(text)
        state[card_id] = {**entry, "url": url, "lastStatus": "ok", "readingHash": reading}
        return CardOutcome(card_id, url, "unchanged", "not modified since last fetch")

    # Anything else leaves the last good hash alone and records only why this fetch fell short.
    state[card_id] = {**entry, "url": url, "lastStatus": page.status}
    return CardOutcome(card_id, url, page.status, page.error)


def _record_calendar(card: dict, page: PageResult, outcome: CardOutcome, state: dict, cache: Path, today: str) -> None:
    """Save a card's calendar page beside its own and fold what came of it into the card's outcome. A changed calendar
    is a changed card, whatever its page did; one that wasn't read keeps its last text and hash, like a card's page,
    and the outcome's `calendar_error` says why: the card's own status is about its own page."""
    entry = state[card["id"]]
    entry.update(calendarUrl=card["calendarUrl"], calendarStatus=page.status)
    if page.status == "ok" and text_hash(page.text) == entry.get("calendarHash"):
        return
    if page.status == "ok":
        saved = cache / card["id"] / CALENDAR_FILE
        note = f'calendar page: {changed_line_count(saved.read_text(encoding="utf-8") if saved.exists() else "", page.text)} lines changed'
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(page.text, encoding="utf-8")
        entry.update(calendarHash=text_hash(page.text), changedAt=today)
        if outcome.status == "unchanged":
            outcome.status = "changed"
        if outcome.status == "changed":
            outcome.reading_changed = True  # a calendar is read whole: any change to it is one the reading sees
    else:
        outcome.calendar_error = f"{page.status}: {page.error}" if page.error else page.status
        note = f"calendar page: {outcome.calendar_error}"
    outcome.detail = f"{outcome.detail}; {note}" if outcome.detail else note


NOTHING_TO_EXTRACT = "changed, nothing to extract"  # the report's group for a page that changed only where the model doesn't read


def report(summary: RunSummary, total_cards: int) -> str:
    order = ["changed", NOTHING_TO_EXTRACT, "new", "unchanged", "needs-browser", "refused", "robots", "gone", "failed"]
    groups: dict[str, list[CardOutcome]] = {}
    for outcome in summary.outcomes:
        groups.setdefault(NOTHING_TO_EXTRACT if outcome.nothing_to_extract else outcome.status, []).append(outcome)
    lines = ["# Fetch report", "", f"{len(summary.outcomes)} of {total_cards} cards fetched.", ""]
    lines.append("| Status | Cards |")
    lines.append("|---|---|")
    for status in order + sorted(set(groups) - set(order)):
        if status in groups:
            lines.append(f"| {status} | {len(groups[status])} |")
    unread = [outcome for outcome in summary.outcomes if outcome.calendar_error]
    if unread:
        lines.append(f"| calendar page not read | {len(unread)} |")
    for status in order:
        if status in groups and status != "unchanged":
            lines += ["", f"## {status}", ""]
            for outcome in groups[status]:
                note = f": {outcome.detail}" if outcome.detail else ""
                lines.append(f"- `{outcome.card_id}` {outcome.url}{note}")
    if unread:
        lines += ["", "## calendar page not read", ""]
        lines += [f"- `{outcome.card_id}` {outcome.calendar_error}" for outcome in unread]
    return "\n".join(lines) + "\n"


RETRYABLE = ("failed", "gone", "needs-browser")


def text_saved(card_id: str, entry: dict, cache: Path) -> bool:
    """Whether a card's fetched text is in the cache, its calendar page's too. A card that never got a page has
    nothing to save."""
    folder = cache / card_id
    return (not entry.get("hash") or (folder / "latest.txt").exists()) and (
        not entry.get("calendarHash") or (folder / CALENDAR_FILE).exists()
    )


def saved_calendar(card: dict, cache: Path) -> str | None:
    """The saved text of the card's calendar page, or None if it has no calendar page, or none saved yet."""
    saved = cache / card["id"] / CALENDAR_FILE
    return saved.read_text(encoding="utf-8") if card.get("calendarUrl") and saved.exists() else None


def images_noted(card_id: str, cache: Path) -> bool:
    """Whether a card's page was read in full since fetch began noting card images (even if it found none)."""
    return (cache / card_id / IMAGES_FILE).exists()


def saved_images(card_id: str, cache: Path) -> list[str]:
    """The card images noted on the card's page, best first, or [] if none were (or the page wasn't read since)."""
    return read_json(cache / card_id / IMAGES_FILE, {}).get("images", [])


def select(
    cards: list[dict],
    only: list[str],
    issuer: str,
    limit: int | None,
    state: dict | None = None,
    missing: bool = False,
    retry: bool = False,
    cache: Path | None = None,
    images: bool = False,
) -> list[dict]:
    """The cards to fetch. `missing` keeps those never fetched and `retry` those whose last fetch
    failed, found the page gone or came back too thin; with both, a card qualifies under either.
    `images` keeps cards whose page was read but whose card images weren't noted (`--images`).
    Given the cache, `missing` also keeps cards fetched before whose saved text isn't there (a new
    checkout has fetch-state.json but not the ignored cache/)."""
    state = state or {}
    chosen = []
    for card in cards:
        if only and card["id"] not in only:
            continue
        if issuer and issuer.lower() not in card["issuer"].lower():
            continue
        if missing or retry or images:
            entry = state.get(card["id"])
            wanted = (missing and (entry is None or (cache is not None and not text_saved(card["id"], entry, cache)))) or (
                retry and entry is not None and (entry["lastStatus"] in RETRYABLE or entry.get("calendarStatus") in RETRYABLE)
            ) or (images and entry is not None and bool(entry.get("hash")) and cache is not None and not images_noted(card["id"], cache))
            # A card whose page moved in the seed since it was fetched needs a fresh look too, and so does its calendar page.
            wanted = wanted or (entry is not None and entry.get("url") != card["sourceUrl"])
            wanted = wanted or (entry is not None and card.get("calendarUrl") not in (None, entry.get("calendarUrl")))
            if not wanted:
                continue
        chosen.append(card)
    return chosen[:limit] if limit else chosen


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch issuer pages and report which changed.")
    parser.add_argument("--only", nargs="+", default=[], metavar="ID", help="fetch just these card ids")
    parser.add_argument("--issuer", default="", help="fetch just cards whose issuer contains this text")
    parser.add_argument("--limit", type=int, help="fetch at most this many cards")
    parser.add_argument("--missing", action="store_true", help="only cards never fetched, or whose saved text is missing (resumes an interrupted run)")
    parser.add_argument("--retry", action="store_true", help="only cards whose last fetch failed, found the page gone, or came back too thin")
    parser.add_argument("--images", action="store_true", help="only cards fetched before their card images were noted: reads each page in full, without asking whether it changed")
    parser.add_argument("--delay", type=float, default=DELAY_SECONDS, help="seconds between requests to one host")
    parser.add_argument("--no-browser", action="store_true", help="don't load shell pages in headless Chromium (faster; needs Playwright otherwise)")
    args = parser.parse_args()

    cards = read_json(SEED, {"cards": []})["cards"]
    state = read_json(STATE, {})
    chosen = select(cards, args.only, args.issuer, args.limit, state, args.missing, args.retry, CACHE, args.images)
    if not chosen:
        sys.exit("No cards match.")

    import extract  # here, not at the top: extract imports this module

    extract.note_readings(chosen, state, CACHE, extract.CANDIDATES)  # before the pages they were read from can change
    done = 0

    def checkpoint(outcomes: list[CardOutcome]) -> None:
        # Saved after every page, so stopping a run at any point loses nothing already fetched.
        nonlocal done
        write_json(STATE, state)
        for outcome in outcomes:
            done += 1
            note = f"  {outcome.detail}" if outcome.detail else ""
            print(f"[{done}/{len(chosen)}] {outcome.status:<13} {outcome.card_id}{note}", flush=True)

    summary = run(chosen, state, CACHE, http_get, Throttle(args.delay), date.today().isoformat(), checkpoint,
                  render=None if args.no_browser else render_with_browser, full_read=args.images)

    text = report(summary, len(chosen))
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "report.md").write_text(text, encoding="utf-8")
    print(text)

    # A --retry run holds only cards that already failed, so its failure rate says nothing about the run.
    if not args.retry and summary.failure_rate > FAILURE_LIMIT:
        print(f"{summary.failure_rate:.0%} of cards failed to fetch (limit {FAILURE_LIMIT:.0%}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
