"""Offline tests for bench/score.py and bench/expected.json: python3 -m unittest discover -s tools/rewards-catalog"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import extract
import fetch
import ui

BENCH = Path(__file__).parent.parent / "bench"
_spec = importlib.util.spec_from_file_location("score", BENCH / "score.py")
score = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(score)

KEYS = {"categories", "categoriesAtLeast", "selection", "rate", "paysWith", "merchants", "capAmount", "capPeriod", "picks",
        "requires", "or", "optional"}


def rule(**fields) -> dict:
    return {"categories": [], "selection": "fixed", "rate": 1, "requires": [], "merchants": [], "verified": "page", **fields}


class ExpectedFileTests(unittest.TestCase):
    def test_every_card_category_and_field_is_known(self):
        expected = json.loads((BENCH / "expected.json").read_text(encoding="utf-8"))
        seed = {card["id"] for card in json.loads(fetch.SEED.read_text(encoding="utf-8"))["cards"]}
        for card_id, wanted in expected.items():
            self.assertIn(card_id, seed)
            for want in wanted:
                for entry in [want, *want.get("or", [])]:
                    self.assertLessEqual(set(entry), KEYS, card_id)
                    for category in entry.get("categories", []) + entry.get("categoriesAtLeast", []):
                        self.assertIn(category, extract.CATEGORIES, card_id)
                self.assertIn(want["selection"], extract.SELECTIONS, card_id)
                self.assertTrue("categories" in want or "categoriesAtLeast" in want, card_id)
                self.assertIsNone(ui.check_expected_rule(want), (card_id, want))  # what the page's editor would accept

    def test_the_file_keeps_its_layout_when_saved(self):
        text = (BENCH / "expected.json").read_text(encoding="utf-8")
        self.assertEqual(score.dump_expected(score.load_expected(BENCH / "expected.json")), text)


    def test_a_rule_is_written_with_its_fields_in_one_order(self):
        rule = {"optional": True, "rate": 3, "merchants": ["Nike"], "selection": "fixed", "categories": [], "requires": []}
        self.assertEqual(score.dump_expected({"card": [rule]}),
                         '{\n  "card": [\n    {"categories": [], "merchants": ["Nike"], "selection": "fixed", "rate": 3, "requires": [], "optional": true}\n  ]\n}\n')


class MatchTests(unittest.TestCase):
    def test_or_allows_another_reading(self):
        want = {"categories": ["travel"], "selection": "fixed", "rate": 5, "or": [{"categories": ["hotels"]}]}
        self.assertTrue(score.matches(want, rule(categories=["travel"], rate=5)))
        self.assertTrue(score.matches(want, rule(categories=["hotels"], rate=5)))
        self.assertFalse(score.matches(want, rule(categories=["dining"], rate=5)))

    def test_merchants_match_by_name_within_the_found_one(self):
        want = {"categories": [], "merchants": ["IHG"], "selection": "fixed", "rate": 10}
        self.assertTrue(score.matches(want, rule(merchants=["IHG One Rewards"], rate=10)))
        self.assertFalse(score.matches(want, rule(merchants=["Hilton"], rate=10)))

    def test_categories_at_least(self):
        want = {"categoriesAtLeast": ["utilities", "fitness"], "selection": "choose", "rate": 5, "picks": 2}
        self.assertTrue(score.matches(want, rule(categories=["utilities", "fitness", "dining"], selection="choose", rate=5, picks=2)))
        self.assertFalse(score.matches(want, rule(categories=["utilities"], selection="choose", rate=5, picks=2)))
        self.assertFalse(score.matches(want, rule(categories=["utilities", "fitness"], selection="choose", rate=5, picks=1)))


class ScoreTests(unittest.TestCase):
    def test_optional_rules_and_calendar_rules(self):
        expected = {"card": [
            {"categories": ["dining"], "selection": "fixed", "rate": 3},
            {"categories": [], "merchants": ["Lyft"], "selection": "fixed", "rate": 2, "optional": True},
        ]}
        candidate = {"status": "ok", "rules": [
            rule(categories=["dining"], rate=3), rule(merchants=["Lyft"], rate=2),
            rule(categories=["groceries"], selection="rotating", rate=5, verified="calendar"),
        ]}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "card.json").write_text(json.dumps(candidate), encoding="utf-8")
            totals = score.score(Path(folder), expected)["totals"]
        self.assertEqual((totals["expected"], totals["found"]), (1, 1))  # the optional Lyft rule isn't required
        self.assertEqual((totals["accepted"], totals["precise"]), (2, 2))  # it counts as right; the calendar rule isn't scored


if __name__ == "__main__":
    unittest.main()
