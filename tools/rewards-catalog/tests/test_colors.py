"""Offline tests for colors.py: python3 -m unittest discover -s tools/rewards-catalog"""

import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import colors
import extract
import fetch
import review
from fetch import Response, Throttle

PNG = b"\x89PNG\r\n\x1a\n fake card art"
ALLOW = Response(200, {"content-type": "text/plain"}, b"User-agent: *\nAllow: /\n", "")
CARD = {"id": "amex-gold", "name": "Gold Card", "issuer": "American Express", "sourceUrl": "https://x.test/gold"}


class FakeWeb:
    def __init__(self, **routes) -> None:
        self.routes = {"https://x.test/robots.txt": ALLOW, **routes}
        self.requests: list[str] = []

    def __call__(self, url: str, headers: dict) -> Response:
        self.requests.append(url)
        return self.routes.get(url) or Response(404, {}, b"", url)


def image(body: bytes = PNG, kind: str = "image/png") -> Response:
    return Response(200, {"content-type": kind}, body, "")


class FakeModel:
    def __init__(self, *replies: str, model: str = "vision-1") -> None:
        self.replies, self.model, self.asked = list(replies), model, []

    def complete(self, messages, answer=None):
        self.asked.append((messages, answer))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def throttle() -> Throttle:
    return Throttle(delay=0, sleep=lambda seconds: None)


class HexTests(unittest.TestCase):
    def test_a_color_is_written_in_capitals_with_its_hash(self):
        self.assertEqual(colors.hex_color("c9a45c"), "#C9A45C")
        self.assertEqual(colors.hex_color(" #c9a45c "), "#C9A45C")
        for bad in ("#C9A45", "gold", "", None, 12):
            self.assertIsNone(colors.hex_color(bad), bad)

    def test_bank_colors_must_be_written_as_the_app_reads_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bank-colors.json"
            path.write_text(json.dumps({"Chase": "#117ACA"}))
            self.assertEqual(colors.load_bank_colors(path), {"Chase": "#117ACA"})
            path.write_text(json.dumps({"Chase": "#117aca", "Citi": "blue"}))
            with self.assertRaisesRegex(ValueError, "Chase, Citi"):
                colors.load_bank_colors(path)


class ReplyTests(unittest.TestCase):
    def test_the_chosen_image_and_its_color(self):
        self.assertEqual(colors.read_reply('{"image": 2, "color": "#c9a45c"}', 3), (2, "#C9A45C"))

    def test_no_image_is_no_card(self):
        self.assertEqual(colors.read_reply('{"image": null, "color": null}', 3), (None, None))
        self.assertEqual(colors.read_reply('{"image": null, "color": "#C9A45C"}', 3), (None, None))  # its color is ignored

    def test_a_reply_that_breaks_a_check_is_refused(self):
        for reply in ('{"image": 4, "color": "#C9A45C"}', '{"image": 0, "color": "#C9A45C"}',
                      '{"image": true, "color": "#C9A45C"}', '{"image": 1, "color": "gold"}',
                      '{"image": 1, "color": null}', "not json", "[1]"):
            with self.assertRaises(ValueError, msg=reply):
                colors.read_reply(reply, 3)


class ProposeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = Path(self.dir.name)
        self.cache, self.proposals = root / "cache", root / "colors"
        self.note("https://x.test/og.jpg", "https://x.test/logo.png", "https://x.test/art.png")
        self.web = FakeWeb(**{"https://x.test/og.jpg": image(b"beach", "image/jpeg"),
                              "https://x.test/logo.png": image(b"x" * 10, "text/html"),
                              "https://x.test/art.png": image()})

    def note(self, *urls: str) -> None:
        fetch.write_json(self.cache / CARD["id"] / fetch.IMAGES_FILE, {"url": CARD["sourceUrl"], "images": list(urls)})

    def propose(self, model, force=False) -> dict:
        return colors.propose(CARD, model, self.cache, self.proposals, self.web, throttle(), fetch.Robots(self.web, throttle()),
                              force=force, today="2026-11-28")

    def test_the_model_sees_the_images_that_could_be_read_and_its_answer_is_saved(self):
        model = FakeModel('{"image": 2, "color": "#c9a45c"}')
        proposal = self.propose(model)
        self.assertEqual((proposal["status"], proposal["color"], proposal["image"]), ("ok", "#C9A45C", "https://x.test/art.png"))
        messages, answer = model.asked[0]
        pictures = [part["image_url"]["url"] for part in messages[-1]["content"] if part["type"] == "image_url"]
        self.assertEqual([p.split(";")[0] for p in pictures], ["data:image/jpeg", "data:image/png"])  # not the HTML "logo"
        self.assertIs(answer, colors.ANSWER)
        self.assertEqual(json.loads((self.proposals / "amex-gold.json").read_text())["color"], "#C9A45C")
        self.assertTrue((self.cache / "amex-gold" / "images" / "2.png").exists())

    def test_unchanged_images_and_model_are_not_asked_again_but_a_new_image_or_model_is(self):
        self.propose(FakeModel('{"image": 2, "color": "#C9A45C"}'))
        again = FakeModel()
        self.assertEqual(self.propose(again)["status"], "unchanged")
        self.assertEqual(again.asked, [])
        self.assertEqual(self.propose(FakeModel('{"image": 2, "color": "#C9A45C"}', model="vision-2"))["status"], "ok")
        self.web.routes["https://x.test/art.png"] = image(b"\x89PNG new art")
        self.assertEqual(self.propose(FakeModel('{"image": 2, "color": "#B0B0B0"}', model="vision-2"))["color"], "#B0B0B0")

    def test_only_the_chosen_image_changing_asks_again(self):
        self.propose(FakeModel('{"image": 2, "color": "#C9A45C"}'))
        self.web.routes["https://x.test/og.jpg"] = image(b"another beach", "image/jpeg")
        again = FakeModel()
        self.assertEqual(self.propose(again)["status"], "unchanged")
        self.assertEqual(again.asked, [])
        self.note("https://x.test/art.png", "https://x.test/og.jpg")  # the chosen image is first now
        moved = self.propose(FakeModel())
        self.assertEqual((moved["status"], moved["imageFile"], moved["color"]), ("unchanged", "1.png", "#C9A45C"))
        self.assertEqual(json.loads((self.proposals / "amex-gold.json").read_text())["imageFile"], "1.png")

    def test_with_no_card_chosen_any_image_changing_asks_again(self):
        self.propose(FakeModel('{"image": null, "color": null}'))
        self.assertEqual(self.propose(FakeModel())["status"], "unchanged")
        self.web.routes["https://x.test/og.jpg"] = image(b"the card at last", "image/jpeg")
        self.assertEqual(self.propose(FakeModel('{"image": 1, "color": "#B0B0B0"}'))["status"], "ok")

    def test_no_card_among_the_images_no_images_and_a_bad_reply(self):
        self.assertEqual(self.propose(FakeModel('{"image": null, "color": null}'))["status"], "no-card")
        failed = self.propose(FakeModel('{"image": 9, "color": "#C9A45C"}'), force=True)
        self.assertEqual(failed["status"], "failed")
        self.assertIn("shown 2", failed["error"])
        self.assertEqual(self.propose(FakeModel('{"image": 1, "color": "#000000"}'))["status"], "ok")  # a failure is asked again
        self.note()
        self.assertEqual(self.propose(FakeModel())["status"], "no-images")


class DecisionTests(unittest.TestCase):
    PROPOSAL = {"status": "ok", "color": "#C9A45C", "image": "https://x.test/art.png", "imageHash": "h1"}

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "review-decisions.json"

    def test_accepting_takes_the_proposals_color_or_the_one_typed(self):
        decisions = colors.decide("amex-gold", self.PROPOSAL, "accept", path=self.path, today="2026-11-28")
        self.assertEqual(colors.accepted_color("amex-gold", decisions), "#C9A45C")
        decisions = colors.decide("amex-gold", self.PROPOSAL, "accept", "b0b0b0", path=self.path)
        self.assertEqual((decisions["amex-gold"]["color"], decisions["amex-gold"]["proposed"]), ("#B0B0B0", "#C9A45C"))
        self.assertEqual(colors.accepted_color("amex-gold", colors.decide("amex-gold", None, "accept", "#123456", path=self.path)), "#123456")

    def test_rejecting_publishes_no_color_and_nothing_to_accept_is_refused(self):
        self.assertIsNone(colors.accepted_color("amex-gold", colors.decide("amex-gold", self.PROPOSAL, "reject", path=self.path)))
        with self.assertRaises(ValueError):
            colors.decide("amex-gold", None, "accept", path=self.path)
        with self.assertRaises(ValueError):
            colors.decide("amex-gold", self.PROPOSAL, "accept", "gold", path=self.path)

    def test_a_proposal_from_a_new_image_waits_again(self):
        decisions = colors.decide("amex-gold", self.PROPOSAL, "accept", path=self.path)
        self.assertFalse(colors.waiting(self.PROPOSAL, decisions["amex-gold"]))
        self.assertTrue(colors.waiting({**self.PROPOSAL, "imageHash": "h2"}, decisions["amex-gold"]))
        self.assertTrue(colors.waiting(self.PROPOSAL, None))
        self.assertFalse(colors.waiting({"status": "no-card"}, None))

    def test_by_default_only_cards_with_noted_images_and_no_accepted_color_are_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            cards = [dict(CARD, id=name, issuer="X") for name in ("decided", "rejected", "open", "unfetched")]
            for name in ("decided", "rejected", "open"):
                fetch.write_json(cache / name / fetch.IMAGES_FILE, {"images": []})
            decisions = {"decided": {"decision": "accept", "color": "#000000"}, "rejected": {"decision": "reject"}}
            self.assertEqual([c["id"] for c in colors.choose(cards, cache, decisions, [], "", False)], ["rejected", "open"])
            self.assertEqual([c["id"] for c in colors.choose(cards, cache, decisions, [], "", True)], ["decided", "rejected", "open"])
            self.assertEqual([c["id"] for c in colors.choose(cards, cache, decisions, ["decided"], "", False)], ["decided"])

    def test_a_color_decision_sits_beside_the_cards_rule_decisions_in_review_decisions(self):
        rules = {"amex-gold": {"0343f81063c8648b": {"decision": "accept", "decidedAt": "2026-11-14", "rule": "r", "quote": "q"}}}
        fetch.write_json(self.path, rules)
        colors.decide("amex-gold", self.PROPOSAL, "accept", path=self.path, today="2026-11-28")
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved["amex-gold"]["0343f81063c8648b"], rules["amex-gold"]["0343f81063c8648b"])
        self.assertEqual(saved["amex-gold"]["color"]["color"], "#C9A45C")
        self.assertEqual(colors.load_decisions(self.path), {"amex-gold": saved["amex-gold"]["color"]})
        self.assertEqual(review.card_review({"cardId": "amex-gold", "rules": [], "rejected": []}, saved)["rules"], [])


class AfterExtractTests(unittest.TestCase):
    def test_extract_on_the_command_line_reads_the_colors_of_cards_without_an_accepted_one(self):
        ran = []
        with mock.patch.object(colors, "load_decisions", return_value={}), \
                mock.patch.object(colors, "choose", side_effect=lambda cards, *rest: cards[:1]), \
                mock.patch.object(colors, "run", side_effect=lambda cards, *rest, **named: ran.append(cards) or {"ok": 1}):
            extract.read_colors_after([CARD, dict(CARD, id="other")], client=None)
        self.assertEqual(ran, [[CARD]])


class ShippedBankColorsTests(unittest.TestCase):
    def test_every_bank_color_is_a_seed_bank_written_as_the_app_reads_it(self):
        shipped = colors.load_bank_colors()
        banks = {card["issuer"] for card in fetch.read_json(fetch.SEED, {"cards": []})["cards"]}
        self.assertTrue(shipped)
        self.assertLessEqual(set(shipped), banks)


if __name__ == "__main__":
    unittest.main()
