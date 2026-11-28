#!/usr/bin/env python3
"""Read each catalog card's color from its card art, with the vision model: a stage of its own, apart from extract.

    python3 tools/rewards-catalog/pipeline/colors.py                     # cards whose color isn't settled
    python3 tools/rewards-catalog/pipeline/colors.py --only amex-gold    # specific cards
    python3 tools/rewards-catalog/pipeline/colors.py --all [--force]     # every card with noted images

For each chosen card it downloads the card images fetch.py noted on its page (cache/<id>/images.json) into
cache/<id>/images/, shows them to the model the page's settings name, and asks which one shows this card and the card's
main color. It writes the proposal to cache/colors/<id>.json. It never asks about the card's Rules, so cards a person
already reviewed aren't read again (ADR-0017). A card is asked again only when its images or the model change.

Nothing here trusts the model's color: code checks only that the image it chose is one it was shown and that the
color is written #RRGGBB. A person accepts, rejects or fixes each color on the review page, saved in
data/color-decisions.json (committed), and only an accepted color is published. A card without one shows its bank's
Bank color, from inputs/bank-colors.json. The card art is never committed or published.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).parent))
import extract  # noqa: E402
import fetch  # noqa: E402

PROPOSALS = fetch.CACHE / "colors"
DECISIONS = fetch.DATA / "color-decisions.json"
BANK_COLORS = fetch.INPUTS / "bank-colors.json"
PROMPT_VERSION = "1"
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
MAX_IMAGE_BYTES = 5_000_000
HEX = re.compile(r"#[0-9A-F]{6}")
DECISION_VALUES = ("accept", "reject")

SCHEMA = {
    "type": "object",
    "properties": {
        "image": {"type": ["integer", "null"]},
        "color": {"type": ["string", "null"]},
    },
    "required": ["image", "color"],
    "additionalProperties": False,
}
ANSWER = extract.Answer("card_color", SCHEMA, "report_card_color", "Report which image shows the card, and its main color.")
SYSTEM_PROMPT = "You look at pictures of credit cards and report their color. Reply with JSON only."


def hex_color(value) -> str | None:
    """`value` as #RRGGBB in capitals, or None when it isn't a color written that way."""
    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    text = text if text.startswith("#") else f"#{text}"
    return text if HEX.fullmatch(text) else None


def load_bank_colors(path: Path = BANK_COLORS) -> dict[str, str]:
    """Each bank's Bank color, by the bank's name as the seed gives its cards' issuer. Raises ValueError for a color
    that isn't #RRGGBB, so a typo never reaches the app."""
    colors = fetch.read_json(path, {})
    bad = sorted(bank for bank, color in colors.items() if hex_color(color) != color)
    if bad:
        raise ValueError(f"{path.name}: write each color as #RRGGBB in capitals: {', '.join(bad)}")
    return colors


# --- The images ------------------------------------------------------------------------------


def download_images(card: dict, cache: Path, get, throttle: fetch.Throttle, robots: fetch.Robots) -> list[dict]:
    """The card's noted images that could be read, each {"url", "file", "type", "hash"}, saved to cache/<id>/images/
    (replacing what was there). An image that is refused, too large, or not a PNG, JPEG or WebP is left out."""
    folder = cache / card["id"] / "images"
    if folder.exists():
        for old in folder.iterdir():
            old.unlink()
    found = []
    for url in fetch.saved_images(card["id"], cache):
        if not robots.allowed(url):
            continue
        throttle.wait(urlparse(url).netloc)
        try:
            response = get(url, {"User-Agent": fetch.USER_AGENT, "Accept": ", ".join(IMAGE_TYPES)})
        except OSError:
            continue
        kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not 200 <= response.status < 300 or kind not in IMAGE_TYPES or len(response.body) > MAX_IMAGE_BYTES:
            continue
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{len(found) + 1}.{IMAGE_TYPES[kind]}"
        (folder / name).write_bytes(response.body)
        found.append({"url": url, "file": name, "type": kind, "hash": hashlib.sha256(response.body).hexdigest()})
    return found


def images_hash(images: list[dict]) -> str | None:
    """What a card's images hash to together, in order, or None for none: a change to any is a change to the card's."""
    return fetch.text_hash("\n".join(image["hash"] for image in images)) if images else None


# --- Asking the model ------------------------------------------------------------------------


def build_messages(card: dict, images: list[dict], folder: Path) -> list[dict]:
    """The question for one card: the card named, then each image numbered from 1, as base64 data."""
    text = f"""These {len(images)} images are from the web page of the "{card["name"]}" credit card, issued by {card["issuer"]}. They are numbered from 1 in the order shown.

1. image: the number of the image that is a picture of the "{card["name"]}" card itself (the front of the physical card), or null if none is. A photo of people, a place or a different card is not it.
2. color: the card's main color, the color most of the card's face is, as #RRGGBB. Ignore the logo, the chip, the card number, the text and anything around the card. For a metal card give its metal's color (gold, silver, rose gold); for a card with a pattern, the color the pattern is mostly. null if image is null."""
    parts = [{"type": "text", "text": text}]
    for number, image in enumerate(images, start=1):
        data = base64.b64encode((folder / image["file"]).read_bytes()).decode()
        parts.append({"type": "text", "text": f"Image {number}:"})
        parts.append({"type": "image_url", "image_url": {"url": f"data:{image['type']};base64,{data}"}})
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": parts}]


def read_reply(content: str, image_count: int) -> tuple[int | None, str | None]:
    """The 1-based image the model chose and its color, or ValueError when the reply breaks a check: an image it
    wasn't shown, a color not written #RRGGBB, or a color for no image. Nothing here trusts the model."""
    try:
        reply = json.loads(content)
    except ValueError as problem:
        raise ValueError(f"the reply isn't JSON: {problem}") from problem
    if not isinstance(reply, dict):
        raise ValueError("the reply isn't a JSON object")
    image, color = reply.get("image"), reply.get("color")
    if image is None:
        return None, None
    if isinstance(image, bool) or not isinstance(image, int) or not 1 <= image <= image_count:
        raise ValueError(f"it chose image {image!r}, but was shown {image_count}")
    checked = hex_color(color)
    if checked is None:
        raise ValueError(f"its color {color!r} isn't written #RRGGBB")
    return image, checked


def up_to_date(path: Path, hashed: str | None, model: str) -> bool:
    """Whether a card's saved proposal is for these images, this model and this prompt (and didn't fail)."""
    previous = fetch.read_json(path, None)
    return bool(previous and previous.get("status") != "failed"
                and (previous.get("imagesHash"), previous.get("model"), previous.get("promptVersion")) == (hashed, model, PROMPT_VERSION))


def propose(card: dict, client: extract.ChatServer, cache: Path, proposals: Path, get, throttle: fetch.Throttle,
            robots: fetch.Robots, force: bool = False, today: str = "") -> dict:
    """Read one card's color and save the proposal. Its status is one of:

    ok          the model chose an image and named its color
    no-card     none of the images is the card
    no-images   fetch noted no images on its page, or none could be read
    unchanged   the images and the model are the same as last time: the saved proposal stands
    failed      the model's reply broke a check, or the server failed (`error` says which)
    """
    path = proposals / f"{card['id']}.json"
    images = download_images(card, cache, get, throttle, robots)
    hashed = images_hash(images)
    if not force and up_to_date(path, hashed, client.model):
        return {**fetch.read_json(path, {}), "status": "unchanged"}
    proposal = {"card": card["id"], "model": client.model, "promptVersion": PROMPT_VERSION, "imagesHash": hashed,
                "images": [image["url"] for image in images], "proposedAt": today or date.today().isoformat()}
    if not images:
        proposal.update(status="no-images")
    else:
        try:
            content = client.complete(build_messages(card, images, cache / card["id"] / "images"), answer=ANSWER)
            chosen, color = read_reply(content, len(images))
        except (OSError, ValueError, KeyError, TypeError) as problem:
            proposal.update(status="failed", error=str(problem)[:400])
        else:
            if chosen is None:
                proposal.update(status="no-card")
            else:
                picked = images[chosen - 1]
                proposal.update(status="ok", color=color, image=picked["url"], imageFile=picked["file"], imageHash=picked["hash"])
    fetch.write_json(path, proposal)
    return proposal


# --- Review ----------------------------------------------------------------------------------


def load_decisions(path: Path = DECISIONS) -> dict:
    return fetch.read_json(path, {})


def decide(card_id: str, proposal: dict | None, decision: str, color: str | None = None, path: Path = DECISIONS,
           today: str = "") -> dict:
    """Save a person's accept or reject of a card's color. Accepting takes the proposal's color, or `color` when they
    typed one (which needs no proposal). The decision keeps the image the proposal came from, so a new image's proposal
    waits for review again while the accepted color stays published. Returns every decision."""
    if decision not in DECISION_VALUES:
        raise ValueError(f"decision must be one of {DECISION_VALUES}")
    typed = hex_color(color) if color else None
    if color and typed is None:
        raise ValueError(f"{color!r} isn't a color written #RRGGBB")
    proposed = (proposal or {}).get("color")
    if decision == "accept" and not (typed or proposed):
        raise ValueError("There is no color to accept: type one")
    decisions = load_decisions(path)
    decisions[card_id] = {
        "decision": decision, "decidedAt": today or date.today().isoformat(),
        **({"color": typed or proposed} if decision == "accept" else {}),
        **({"proposed": proposed} if proposed else {}),
        **({"image": proposal["image"], "imageHash": proposal["imageHash"]} if proposal and proposal.get("image") else {}),
    }
    fetch.write_json(path, decisions)
    return decisions


def accepted_color(card_id: str, decisions: dict) -> str | None:
    """The color a person accepted for the card, which publish ships, or None."""
    decided = decisions.get(card_id) or {}
    return decided.get("color") if decided.get("decision") == "accept" else None


def waiting(proposal: dict | None, decided: dict | None) -> bool:
    """Whether a card's color proposal waits for a person: one with a color that no decision was made on, or made on
    another image."""
    if not proposal or proposal.get("status") != "ok":
        return False
    return not decided or decided.get("imageHash") != proposal.get("imageHash")


def settled(card_id: str, decisions: dict) -> bool:
    """Whether a person has decided the card's color, either way: the default run leaves these alone."""
    return card_id in decisions


# --- A run -----------------------------------------------------------------------------------


def choose(cards: list[dict], cache: Path, decisions: dict, only: list[str], issuer: str, every: bool) -> list[dict]:
    """The cards to read: those named or of the issuer, among cards whose images were noted; by default only those
    whose color nobody has decided."""
    chosen = [c for c in fetch.select(cards, only, issuer, None) if fetch.images_noted(c["id"], cache)]
    return chosen if every or only else [c for c in chosen if not settled(c["id"], decisions)]


def run(cards: list[dict], client: extract.ChatServer, cache: Path, proposals: Path, get, throttle: fetch.Throttle,
        force: bool = False, emit=None, should_stop=None, before_each=None) -> dict[str, int]:
    """Read each card's color, one at a time, and count the outcomes. `before_each(card)` hears each as it starts and
    `emit(card, proposal)` as it ends; the run ends between cards once `should_stop()` says so."""
    robots = fetch.Robots(get, throttle)
    counts: dict[str, int] = {}
    for card in cards:
        if should_stop and should_stop():
            break
        if before_each:
            before_each(card)
        proposal = propose(card, client, cache, proposals, get, throttle, robots, force)
        counts[proposal["status"]] = counts.get(proposal["status"], 0) + 1
        if emit:
            emit(card, proposal)
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Read each card's color from its card art, with a vision model.")
    parser.add_argument("--only", nargs="+", default=[], metavar="ID")
    parser.add_argument("--issuer", default="")
    parser.add_argument("--all", action="store_true", help="every card with noted images, not only those whose color isn't decided")
    parser.add_argument("--force", action="store_true", help="ask again even when the images and the model are unchanged")
    saved = fetch.read_json(extract.SAVED_SETTINGS, {})
    parser.add_argument("--base-url", default=os.environ.get("LLM_BASE_URL") or saved.get("baseUrl", extract.DEFAULT_URL))
    parser.add_argument("--model", default=os.environ.get("LLM_MODEL") or saved.get("model", extract.DEFAULT_MODEL))
    parser.add_argument("--timeout", type=int, default=saved.get("timeoutSeconds", extract.DEFAULT_TIMEOUT))
    args = parser.parse_args()

    cards = fetch.read_json(fetch.SEED, {"cards": []})["cards"]
    chosen = choose(cards, fetch.CACHE, load_decisions(), args.only, args.issuer, args.all)
    if not chosen:
        sys.exit("No cards to read. Cards need their images noted first: python3 tools/rewards-catalog/pipeline/fetch.py --images")
    client = extract.ChatServer(
        args.base_url, args.model, args.timeout, max_tokens=saved.get("maxTokens", extract.DEFAULT_MAX_TOKENS),
        api_key=os.environ.get("LLM_API_KEY") or saved.get("apiKey", ""), response_mode=saved.get("responseMode", "json_schema"),
        token_field=saved.get("tokenField", "max_tokens"), temperature=saved.get("temperature", 0),
    )
    try:
        extract.check_server(client)
    except extract.ServerProblem as problem:
        sys.exit(str(problem))
    done = 0

    def show(card: dict, proposal: dict) -> None:
        nonlocal done
        done += 1
        detail = proposal.get("color") or proposal.get("error") or ""
        print(f"[{done}/{len(chosen)}] {proposal['status']:<10} {card['id']}  {detail}", flush=True)

    counts = run(chosen, client, fetch.CACHE, PROPOSALS, fetch.http_get, fetch.Throttle(fetch.DELAY_SECONDS), args.force, show)
    print("\n" + ", ".join(f"{count} {status}" for status, count in sorted(counts.items())))
    return 1 if counts.get("failed", 0) / len(chosen) > fetch.FAILURE_LIMIT else 0


if __name__ == "__main__":
    sys.exit(main())
