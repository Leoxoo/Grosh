"""Offline tests for opencard.py: reading OpenCard's records, matching its cards to ours, and its rates as our rules."""

import json
import tempfile
import unittest
from pathlib import Path

import fetch
import opencard


def ours(card_id: str, name: str, issuer: str, business: bool = False) -> dict:
    return {"id": card_id, "name": name, "issuer": issuer, "isBusiness": business}


def theirs(name: str, issuer: str, tags=()) -> dict:
    return {"name": name, "issuer": issuer, "tags": list(tags)}


def row(category: str, rate: float, notes: str | None = None) -> dict:
    return {"category": category, "rate": rate, "notes": notes}


def only(rules: list[dict]) -> dict:
    assert len(rules) == 1, rules
    return rules[0]


class MatchTests(unittest.TestCase):
    def test_cards_pair_by_issuer_and_name_closest_first(self):
        records = {
            "capital-one-savor": theirs("Capital One Savor Cash Rewards Credit Card", "Capital One"),
            "capital-one-savor-student": theirs("Savor Rewards for Students", "Capital One"),
            "boa-premium-rewards": theirs("Bank of America® Premium Rewards® Credit Card", "Bank of America"),
            "boa-premium-rewards-elite": theirs("Bank of America® Premium Rewards® Elite Credit Card", "Bank of America"),
            "td-cash-credit": theirs("TD Cash Credit Card", "TD Bank, N.A."),
        }
        cards = [ours("c1-savor", "Savor", "Capital One"), ours("c1-savor-students", "Savor for Students", "Capital One"),
                 ours("boa-pr", "Premium Rewards", "Bank of America"), ours("td-cash", "Cash", "TD Bank")]
        self.assertEqual(opencard.match_cards(cards, records), {
            "c1-savor": "capital-one-savor", "c1-savor-students": "capital-one-savor-student",
            "boa-pr": "boa-premium-rewards", "td-cash": "td-cash-credit"})

    def test_another_issuer_or_a_business_card_is_never_the_same_card(self):
        records = {"chase-hyatt-biz": theirs("World of Hyatt Business Credit Card", "Chase", ["business"]),
                   "citi-hyatt": theirs("World of Hyatt", "Citi")}
        self.assertEqual(opencard.match_cards([ours("chase-hyatt", "World of Hyatt", "Chase")], records), {})

    def test_pairs_set_by_hand_win_and_null_says_they_dont_have_it(self):
        records = {"capital-one-spark-cash": theirs("Capital One Spark Cash for Business", "Capital One", ["business"]),
                   "capital-one-venture": theirs("Capital One Venture Rewards Credit Card", "Capital One")}
        cards = [ours("spark-2", "Spark 2% Cash", "Capital One", True), ours("venture", "Venture Rewards", "Capital One")]
        self.assertEqual(opencard.match_cards(cards, records), {"venture": "capital-one-venture"})
        self.assertEqual(opencard.match_cards(cards, records, {"spark-2": "capital-one-spark-cash", "venture": None}),
                         {"spark-2": "capital-one-spark-cash"})


class RuleTests(unittest.TestCase):
    def test_the_base_rate_and_a_category(self):
        self.assertEqual(only(opencard.rules_of(row("Other", 1)))["categories"], ["everything-else"])
        self.assertEqual(only(opencard.rules_of(row("All Purchases", 1.5)))["categories"], ["everything-else"])
        dining = only(opencard.rules_of(row("U.S. Restaurants", 3)))
        self.assertEqual((dining["categories"], dining["selection"], dining["rate"], dining["merchants"]), (["dining"], "fixed", 3.0, []))

    def test_a_row_naming_several_categories_is_one_rule_each_as_ours_are_written(self):
        rules = opencard.rules_of(row("Gas and EV charging", 3))
        self.assertEqual([r["categories"] for r in rules], [["gas"], ["ev-charging"]])
        self.assertEqual(only(opencard.rules_of(row("Online grocery purchases", 3)))["categories"], ["groceries"])

    def test_a_cap_in_the_notes(self):
        rule = only(opencard.rules_of(row("Groceries", 4, "U.S. supermarkets, up to $25,000 per calendar year, then 1X")))
        self.assertEqual((rule["capAmount"], rule["capPeriod"]), (25000, "year"))
        rule = only(opencard.rules_of(row("U.S. gas stations", 2, "up to $6K/year")))
        self.assertEqual((rule["capAmount"], rule["capPeriod"]), (6000, "year"))
        rule = only(opencard.rules_of(row("Gas", 5, "Maximum $350 cash back annually in the 5% category")))
        self.assertIsNone(rule["capAmount"])  # a cap on the cash back earned, not on spending

    def test_travel_booked_with_the_issuer(self):
        rule = only(opencard.rules_of(row("Travel", 5, "Earn 5x points on Chase Travel purchases"), "Chase Sapphire Preferred", "Chase"))
        self.assertEqual((rule["categories"], rule["requires"]), (["travel"], ["issuer-booking"]))
        rule = only(opencard.rules_of(row("CitiTravel.com", 10, "Bookings through CitiTravel.com"), "Citi Strata Premier", "Citi"))
        self.assertEqual((rule["categories"], rule["requires"], rule["merchants"]), (["travel"], ["issuer-booking"], []))
        rule = only(opencard.rules_of(row("Flights", 3, "Flights booked through AmexTravel.com, or directly with airlines")))
        self.assertEqual((rule["categories"], rule["requires"]), (["airlines"], []))  # either way earns it

    def test_a_brand_from_the_cards_name_is_a_merchant(self):
        rule = only(opencard.rules_of(row("Hilton Hotels", 12), "Hilton Honors Surpass Card", "American Express"))
        self.assertEqual((rule["categories"], rule["merchants"]), ([], ["Hilton"]))
        rule = only(opencard.rules_of(row("Hotels", 7, "At Hilton properties"), "Hilton Honors Card", "American Express"))
        self.assertEqual((rule["categories"], rule["merchants"]), (["hotels"], ["Hilton"]))
        rule = only(opencard.rules_of(row("Capital One Entertainment", 8), "Capital One Savor", "Capital One"))
        self.assertEqual((rule["categories"], rule["merchants"]), ([], ["Capital One Entertainment"]))

    def test_who_picks_the_categories(self):
        rule = only(opencard.rules_of(row("Bonus Categories", 5, "5% cash back in bonus categories each quarter you activate")))
        self.assertEqual((rule["selection"], rule["categories"], rule["requires"]), ("rotating", [], ["activation"]))
        rule = only(opencard.rules_of(row("Two chosen Cash+ categories", 5)))
        self.assertEqual((rule["selection"], rule["merchants"]), ("choose", []))


class BesideTests(unittest.TestCase):
    RECORD = {"card_id": "x", "name": "X Card", "issuer": "Bank", "url": "https://opencardai.com/en/cards/x",
              "earning_rates": [row("Dining", 3), row("Gas and EV charging", 2), row("Other", 1), row("Broken", None)]}

    def test_each_of_their_rates_says_whether_one_of_ours_gives_it(self):
        mine = [{"categories": ["dining"], "selection": "fixed", "rate": 3}, {"categories": ["gas"], "selection": "fixed", "rate": 2},
                {"categories": ["groceries"], "selection": "fixed", "rate": 2}, {"categories": ["everything-else"], "selection": "fixed", "rate": 1}]
        beside = opencard.side_by_side(self.RECORD, mine)
        self.assertEqual([(r["category"], r["agrees"]) for r in beside["rows"]],
                         [("Dining", True), ("Gas and EV charging", False), ("Other", True)])  # no EV charging at 2 in ours
        self.assertEqual(beside["onlyOurs"], [mine[2]])
        self.assertEqual(beside["differs"], 2)
        self.assertIn("CC BY 4.0", beside["attribution"])

    def test_the_candidate_is_scored_like_a_run(self):
        candidate = opencard.candidate_of(self.RECORD)
        self.assertEqual(len(candidate["rules"]), 4)  # dining, gas, EV charging, the base; the row with no rate is left out
        self.assertTrue(all(rule["verified"] == "opencard" for rule in candidate["rules"]))


class FetchTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.asked: list[str] = []
        self.answers = {
            "https://opencardai.com/robots.txt": (200, "User-agent: *\nAllow: /\n"),
            "https://opencardai.com/sitemap.xml": (200, "<urlset><url><loc>https://opencardai.com/en/cards/a-card</loc></url>"
                                                        "<url><loc>https://opencardai.com/en/cards/b-card</loc></url>"
                                                        "<url><loc>https://opencardai.com/en/guides/x</loc></url></urlset>"),
            "https://opencardai.com/api/public/cards/a-card": (200, json.dumps({"card": {"card_id": "a-card", "name": "A"}})),
            "https://opencardai.com/api/public/cards/b-card": (500, "oops"),
        }

    def get(self, url, headers):
        self.asked.append(url)
        self.assertEqual(headers["User-Agent"], fetch.USER_AGENT)
        status, body = self.answers[url]
        return fetch.Response(status, {}, body.encode(), url)

    def run_fetch(self, **kw) -> dict:
        return opencard.fetch_all(cache=self.cache, get=self.get, throttle=fetch.Throttle(0), **kw)

    def test_reads_the_cards_the_sitemap_lists_and_keeps_what_it_read_today(self):
        done = self.run_fetch()
        self.assertEqual((done["fetched"], done["kept"], list(done["failed"])), (1, 0, ["b-card"]))
        self.assertEqual(opencard.load_records(self.cache), {"a-card": {"card_id": "a-card", "name": "A"}})
        self.assertEqual(json.loads((self.cache / "index.json").read_text())["ids"], ["a-card", "b-card"])
        self.asked.clear()
        done = self.run_fetch()
        self.assertEqual(done["kept"], 1)
        self.assertNotIn("https://opencardai.com/api/public/cards/a-card", self.asked)
        self.run_fetch(force=True)
        self.assertIn("https://opencardai.com/api/public/cards/a-card", self.asked)

    def dated(self, lastmod: str, last_updated: str) -> None:
        """The sitemap dates a-card's page, and its record says when OpenCard last updated it."""
        self.answers["https://opencardai.com/sitemap.xml"] = (200, (
            "<urlset><url><loc>https://opencardai.com/en/cards/a-card</loc>"
            '<xhtml:link rel="alternate" hreflang="en" href="https://opencardai.com/en/cards/a-card" />'
            f"<lastmod>{lastmod}</lastmod><changefreq>weekly</changefreq></url></urlset>"))
        self.answers["https://opencardai.com/api/public/cards/a-card"] = (200, json.dumps({"card": {"card_id": "a-card", "last_updated": last_updated}}))

    def test_reads_again_only_the_records_the_sitemap_dates_after_ours(self):
        self.dated("2026-12-01T00:00:00.000Z", "2026-12-01")
        self.assertEqual(self.run_fetch()["updated"], ["a-card"])  # new to us
        self.asked.clear()
        done = self.run_fetch(now=lambda: 10 ** 10)  # long after: age alone is no reason
        self.assertEqual((done["kept"], done["updated"]), (1, []))
        self.assertNotIn("https://opencardai.com/api/public/cards/a-card", self.asked)
        self.dated("2026-07-01T00:00:00.000Z", "2026-06-30T20:55:00.000-07:00")  # the same day, written in two time zones
        self.run_fetch(force=True)
        self.asked.clear()
        self.assertEqual(self.run_fetch()["kept"], 1)
        self.dated("2026-12-05T00:00:00.000Z", "2026-12-05")
        done = self.run_fetch()
        self.assertEqual((done["fetched"], done["updated"]), (1, ["a-card"]))
        self.assertEqual(opencard.load_records(self.cache)["a-card"]["last_updated"], "2026-12-05")

    def test_updated_after_our_read_goes_by_the_moment_whatever_the_time_zone(self):
        record = {"last_updated": "2026-12-08T01:00:00.000Z"}
        self.assertEqual(opencard.updated_after(record, None), "2026-12-08")  # never read here
        self.assertEqual(opencard.updated_after(record, "2026-12-07T09:00:00-08:00"), "2026-12-08")
        self.assertIsNone(opencard.updated_after(record, "2026-12-07T18:00:00-08:00"))  # 02:00 UTC on the 8th: after their update
        self.assertEqual(opencard.updated_after({"last_updated": "2026-12-07T15:00:00Z"}, "2026-12-07T09:00:00+00:00"), "2026-12-07")  # later the same day
        self.assertIsNone(opencard.updated_after({}, None))

    def test_stops_when_asked_and_refuses_what_robots_txt_forbids(self):
        self.assertEqual(self.run_fetch(stopped=lambda: True)["fetched"], 0)
        self.answers["https://opencardai.com/robots.txt"] = (200, "User-agent: *\nDisallow: /api/\n")
        with self.assertRaises(OSError):
            self.run_fetch()

    def test_a_card_gone_from_the_sitemap_is_left_out(self):
        self.run_fetch()
        (self.cache / "old-card.json").write_text(json.dumps({"card_id": "old-card"}))
        self.assertEqual(list(opencard.load_records(self.cache)), ["a-card"])


if __name__ == "__main__":
    unittest.main()
