"""Offline tests for extract.py (no LM Studio needed): python3 -m unittest discover -s tools/rewards-catalog"""

from __future__ import annotations

import io
import json
import re
import unittest
from pathlib import Path
import urllib.error

import extract
import fetch
from extract import extract_card, normalize, validate_rule

CARD = {"id": "bank-savor", "name": "Savor Rewards", "issuer": "Bank", "rewardKind": "cashback", "sourceUrl": "https://x.test/savor"}
CHOICE = "Earn 3% cash back in the category of your choice: gas, online shopping, dining, travel, drug stores or home improvement."
TOP = "Earn 5% cash back on your top eligible spend category each billing cycle, from restaurants, gas stations and grocery stores."
ROTATING = "Earn 5% cash back on gas stations from October 1 through December 31, 2026. Activate each quarter."
APPLE = "Get 2% Daily Cash back when you use Apple Card with Apple Pay."
BOOKED = "Earn 5% cash back on hotels and rental cars booked through Bank Travel."
EXCLUSION = "Earn unlimited 3% cash back at grocery stores (excluding superstores like Walmart and Target), on dining."
FIRST_YEAR = "Earn 6% cash back in the category of your choice for the first year, then 3%."
WALLETS = "Purchases made through mobile or digital wallets may not receive a higher percentage reward."
GROCERY_QUOTE = "Earn 2X points on groceries at U.S. supermarkets on up to $6,000 per year in purchases."
PAGE = "\n".join([
    "Savor® Rewards Credit Card",
    "Earn unlimited 3% cash back on dining, entertainment and popular streaming services.",
    BOOKED,
    GROCERY_QUOTE,
    "Earn 1% cash back on all other purchases.",
    "Earn unlimited 3% cash back at grocery stores (excluding superstores like Walmart® and Target®), on dining.",
    APPLE, CHOICE, TOP, ROTATING, WALLETS, FIRST_YEAR,
    "Menu\nContact us\nPrivacy",
])
PAGE_NORM = normalize(PAGE)

# Blue Cash Everyday's page, cut down: each rate has a heading over the sentence that states it.
BLUE_CASH_CARD = {**CARD, "name": "Blue Cash Everyday"}
BLUE_GROCERIES = "Card Members can earn 3% cash back on eligible purchases at U.S. supermarkets, on up to $6,000 per year in purchases (then 1%)."
BLUE_GAS = "3% cash back on gas at U.S. gas stations on up to $6,000 per year in purchases (then 1%)"
BLUE_BASE = "Card Members can earn 1% cash back on other eligible purchases."
BLUE_CASH = "\n".join([
    "Blue Cash Everyday® Card",
    "Rewards",
    "3% Cash Back at U.S. Supermarkets",
    BLUE_GROCERIES + "‡",
    "3% Cash Back on gas at U.S. Gas Stations",
    BLUE_GAS + "‡",
    "1% Cash Back on Other Eligible Purchases",
    BLUE_BASE + "‡",
])


def rule(**overrides) -> dict:
    base = {
        "categories": ["dining"], "selection": "fixed", "picks": None, "hasOtherChoices": False,
        "rate": 3, "unit": "percent", "capAmount": None, "capPeriod": None, "requires": [],
        "paysWith": None, "merchants": [], "validFrom": None, "validTo": None, "firstMonths": None, "tier": None, "conditions": [],
        "quote": "Earn unlimited 3% cash back on dining, entertainment and popular streaming services.",
    }
    return {**base, **overrides}


def choice_rule(**overrides) -> dict:
    base = {"categories": ["gas", "online-shopping", "dining", "travel", "drugstores"], "selection": "choose",
            "picks": 1, "hasOtherChoices": True, "quote": CHOICE}
    return rule(**{**base, **overrides})


BLUE_CASH_RULES = [
    rule(categories=["groceries"], capAmount=6000, capPeriod="year", quote=BLUE_GROCERIES),
    rule(categories=["gas"], capAmount=6000, capPeriod="year", quote=BLUE_GAS),
    rule(categories=["everything-else"], rate=1, quote=BLUE_BASE),
]


DISCOVER_OCTOBER = "Earn 5% Cashback Bonus at Restaurants, Entertainment and Utilities, now to December 31, 2026, on up to $1,500 in purchases when you activate."


class ValidateRuleTests(unittest.TestCase):
    def check(self, **overrides) -> str | None:
        return validate_rule(rule(**overrides), PAGE_NORM)

    def test_accepts_a_rule_the_page_backs(self):
        self.assertIsNone(self.check())

    def test_accepts_a_cap_that_is_written_differently(self):
        self.assertIsNone(self.check(categories=["groceries"], rate=2, unit="per-dollar", capAmount=6000, capPeriod="year", quote=GROCERY_QUOTE))

    def test_quote_must_be_on_the_page_whatever_the_spacing_or_marks(self):
        self.assertIsNone(self.check(categories=["travel"], rate=5, quote="earn 5%  cash back on hotels and rental cars booked through bank travel."))
        self.assertIsNone(validate_rule(rule(quote="Earn 3% cash back on “Dining”"), normalize("Earn 3% cash back on \"Dining\"®")))
        self.assertIn("not on the page", self.check(quote="Earn unlimited 3% cash back on everything."))

    def test_without_a_page_only_the_page_free_checks_run(self):
        self.assertIsNone(validate_rule(rule(quote="Earn 3% cash back on dining at Zed's."), None))
        self.assertIn("not in the quote", validate_rule(rule(quote="Earn 4% cash back on dining."), None))

    def test_rate_must_be_in_the_quote(self):
        self.assertIn("not in the quote", self.check(rate=4))

    def test_a_longer_number_does_not_count_as_the_rate(self):
        page = normalize("Earn 13% cash back on dining.")
        self.assertIn("not in the quote", validate_rule(rule(quote="Earn 13% cash back on dining."), page))

    def test_category_must_fit_the_quote(self):
        self.assertIn("doesn't mention gas", self.check(categories=["gas"]))
        self.assertIsNone(self.check(categories=["everything-else"], rate=1, quote="Earn 1% cash back on all other purchases."))

    def test_a_base_rate_may_leave_out_all_other_if_it_names_no_other_category(self):
        self.assertIsNone(self.check(categories=["everything-else"], rate=2, quote=APPLE))
        self.assertIn("doesn't mention everything-else", self.check(categories=["everything-else"], rate=3))

    def test_category_words_must_start_a_word(self):
        page = normalize("Earn 3% cash back in Las Vegas.")
        self.assertIn("doesn't mention gas", validate_rule(rule(categories=["gas"], quote="Earn 3% cash back in Las Vegas."), page))

    def test_unit_must_match_the_quote(self):
        self.assertIn("no points", self.check(unit="per-dollar"))
        self.assertIn("no %", self.check(unit="percent", categories=["groceries"], rate=2, quote=GROCERY_QUOTE))

    def test_rate_range_and_types(self):
        for bad in (0, -1, 11, True, "3", None):
            self.assertIn("not a number", self.check(rate=bad), bad)

    def test_each_category_is_backed_by_its_own_words(self):
        def fits(category: str, quote: str) -> bool:
            return validate_rule(rule(categories=[category], quote=quote), None) is None
        self.assertTrue(fits("ev-charging", "Earn 3% at EV charging stations."))
        self.assertFalse(fits("gas", "Earn 3% at EV charging stations."))
        self.assertTrue(fits("hotels", "Earn 3% on hotel stays."))
        self.assertTrue(fits("phone-internet", "Earn 3% on your wireless phone bill."))
        self.assertFalse(fits("utilities", "Earn 3% on your wireless phone bill."))
        self.assertTrue(fits("utilities", "Earn 3% on electricity and water bills."))
        self.assertFalse(fits("utilities", "Earn 3% at electric vehicle charging stations."))
        self.assertTrue(fits("wholesale-clubs", "Earn 3% at wholesale clubs."))
        self.assertTrue(fits("home-improvement", "Earn 3% at home improvement stores."))
        self.assertTrue(set(extract.CATEGORY_LABELS) == set(extract.CATEGORY_HELP) == set(extract.CATEGORIES))

    def test_the_categories_are_the_apps_reward_categories_in_the_same_order(self):
        swift = (Path(__file__).resolve().parents[3] / "Grosh" / "Domain" / "Rewards" / "RewardCategory.swift").read_text(encoding="utf-8")
        listed = re.search(r"static let fixed: \[RewardCategory\] = \[(.*?)\n    \]", swift, re.S).group(1)
        app = [*re.findall(r'RewardCategory\("([a-z-]+)"', listed), *(["everything-else"] if "everythingElse," in listed else [])]
        self.assertEqual(list(extract.CATEGORIES), app, "extract.CATEGORIES and RewardCategory.fixed must list the same ids in the same order")

    def test_a_category_added_on_the_page_is_listed_before_everything_else_and_a_rule_can_use_it(self):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "extra-categories.json"
        self.addCleanup(extract.load_extra_categories, Path(tempfile.mkdtemp()) / "none.json")  # the live lists are the module's: put them back
        entry = extract.add_category("Pet stores", ["Pet store", "veterinar"], "pet stores and veterinary care", path)
        self.assertEqual(entry, {"id": "pet-stores", "label": "Pet stores", "help": "pet stores and veterinary care",
                                 "words": ["pet store", "veterinar"]})
        self.assertEqual(list(extract.CATEGORIES)[-2:], ["pet-stores", "everything-else"])
        self.assertEqual((extract.CATEGORY_LABELS["pet-stores"], "pet-stores" in extract.RULE_SCHEMA["properties"]["categories"]["items"]["enum"]),
                         ("Pet stores", True))
        self.assertEqual(json.loads(path.read_text())[0]["id"], "pet-stores")
        quote = "Earn 3% at pet stores and veterinarians."
        self.assertIsNone(validate_rule(rule(categories=["pet-stores"], quote=quote), None))
        self.assertIn("doesn't mention", validate_rule(rule(categories=["pet-stores"], quote="Earn 3% at gas stations."), None))
        extract.load_extra_categories(path)  # a restart reads what was saved
        self.assertIn("pet-stores", extract.CATEGORIES)
        self.assertIn("pet-stores", extract.build_messages({"name": "A", "rewardKind": "cashback", "issuer": "I", "sourceUrl": "u"}, "x")[0]["content"])

    def test_a_category_that_cannot_be_used_is_refused_with_why(self):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "extra-categories.json"
        self.addCleanup(extract.load_extra_categories, Path(tempfile.mkdtemp()) / "none.json")
        for label, words, help, why in (("", ["pets"], "pets", "name"), ("Dining", ["x food"], "food", "already a category"),
                                        ("Pets", [], "pets", "words"), ("Pets", ["pe"], "pets", "words"), ("Pets", ["pets"], "", "covers"),
                                        ("123", ["pets"], "pets", "letters")):
            with self.assertRaisesRegex(ValueError, why):
                extract.add_category(label, words, help, path)
        self.assertFalse(path.exists())

    def test_unknown_category_and_unit(self):
        for bad in (["pets"], [], "dining", ["dining", "dining"], [["dining"]]):
            self.assertIn("categories", self.check(categories=bad), bad)
        self.assertIn("percent or per-dollar", self.check(unit="points"))

    def test_caps_need_both_parts_and_both_in_the_quote(self):
        groceries = dict(categories=["groceries"], rate=2, unit="per-dollar", quote=GROCERY_QUOTE)
        self.assertIn("needs both", self.check(**groceries, capAmount=6000))
        self.assertIn("cap 5000", self.check(**groceries, capAmount=5000, capPeriod="year"))
        self.assertIn("period month", self.check(**groceries, capAmount=6000, capPeriod="month"))

    def test_a_condition_must_be_the_issuers_own_words(self):
        self.assertIsNone(self.check(conditions=[EXCLUSION]))  # the page has ® marks the model dropped
        self.assertIn("not on the page", self.check(conditions=["Excludes superstores like Walmart."]))
        self.assertIn("not on the page", self.check(conditions=[EXCLUSION, "Made up."]))

    def test_conditions_must_be_a_short_list_of_text(self):
        for bad in (None, "excluding Walmart", [""], [3], ["x"] * 6, ["a" * 401]):
            self.assertIn("condition", self.check(conditions=bad), bad)
        self.assertIn("condition", validate_rule({k: v for k, v in rule().items() if k != "conditions"}, PAGE_NORM))

    def test_a_quote_is_one_sentence_not_a_page(self):
        # A quote that runs from the page's title through its menu is "on the page", and shows a reviewer nothing.
        menu = "Menu Contact us Privacy " * 30
        long_quote = menu + "Earn unlimited 3% cash back on dining, entertainment and popular streaming services."
        problem = validate_rule(rule(quote=long_quote), normalize(long_quote))
        self.assertIn("quote is over 600 characters", problem)

    def test_not_a_rule(self):
        self.assertEqual(validate_rule("3% on dining", PAGE_NORM), "not an object")
        self.assertIn("no quote", self.check(quote=" "))


class SelectionTests(unittest.TestCase):
    def test_a_rule_the_cardholder_chooses(self):
        self.assertIsNone(validate_rule(choice_rule(), PAGE_NORM))

    def test_a_rule_the_card_applies_to_the_top_category(self):
        top = rule(categories=["dining", "gas", "groceries"], selection="top-spend", picks=1, rate=5, quote=TOP)
        self.assertIsNone(validate_rule(top, PAGE_NORM))

    def test_the_quote_must_say_who_chooses(self):
        self.assertIn("who chooses", validate_rule(choice_rule(quote=ROTATING, rate=5), PAGE_NORM))
        top = rule(categories=["dining", "gas"], selection="top-spend", picks=1, quote=CHOICE)
        self.assertIn("who chooses", validate_rule(top, PAGE_NORM))

    def test_every_choice_must_be_on_the_page(self):
        quote = "Earn 3% cash back in the category of your choice."
        page = normalize(quote)  # a page that never names the choices
        problem = validate_rule(choice_rule(categories=["gas", "dining"], quote=quote), page)
        self.assertIn("gas is not mentioned", problem)

    def test_shape_of_each_selection(self):
        cases = {
            "a fixed rule has one category": rule(categories=["dining", "gas"]),
            "a fixed rule has one category ": rule(picks=1),
            "a fixed rule has one category  ": rule(hasOtherChoices=True),
            "at least two choices": choice_rule(categories=["gas"], hasOtherChoices=False),
            "whole number from 1": choice_rule(picks=0),
            "more than the categories": choice_rule(categories=["gas", "dining"], hasOtherChoices=False, picks=3),
            "can't be one of": choice_rule(categories=["gas", "everything-else"]),
            "selection": rule(selection="random"),
            "hasOtherChoices": rule(hasOtherChoices="no"),
        }
        for expected, bad in cases.items():
            self.assertIn(expected.strip(), validate_rule(bad, PAGE_NORM), expected)


class RequiresAndDatesTests(unittest.TestCase):
    def check(self, **overrides) -> str | None:
        return validate_rule(rule(**overrides), PAGE_NORM)

    def test_a_requirement_must_be_said_in_the_quote_or_a_condition(self):
        booked = dict(categories=["travel"], rate=5, quote=BOOKED)
        self.assertIsNone(self.check(**booked, requires=["issuer-booking"]))
        self.assertIn("requires activation", self.check(**booked, requires=["activation"]))
        self.assertIsNone(self.check(**booked, requires=["activation"], conditions=[ROTATING]))

    def test_unknown_or_repeated_requirements(self):
        for bad in (["bitcoin"], ["apple-pay"], ["activation", "activation"], "activation", [3], None):
            self.assertIn("requires must be", self.check(requires=bad), bad)

    def test_a_period_needs_its_months_and_year_in_the_quote(self):
        gas = dict(categories=["gas"], rate=5, quote=ROTATING)
        self.assertIsNone(self.check(**gas, requires=["activation"], validFrom="2026-10-01", validTo="2026-12-31"))
        self.assertIn("year 2027", self.check(**gas, validFrom="2026-10-01", validTo="2027-12-31"))
        self.assertIn("month july", self.check(**gas, validFrom="2026-07-01"))
        self.assertIn("not a date", self.check(**gas, validFrom="Q4 2026"))

    def test_a_period_must_run_forwards(self):
        text = "Earn 5% on gas stations from December 2026 to October 2026."
        page = normalize(text)
        problem = validate_rule(rule(categories=["gas"], rate=5, quote=text, validFrom="2026-12-01", validTo="2026-10-31"), page)
        self.assertIn("after validTo", problem)

    def test_months_match_whole_words_only(self):
        text = "Earn 5% on gas stations in the market during 2026."
        problem = validate_rule(rule(categories=["gas"], rate=5, quote=text, validFrom="2026-03-01"), normalize(text))
        self.assertIn("month march", problem)


FREEDOM = "Activate each quarter to earn 5% cash back on up to $1,500 in combined purchases in that quarter's bonus categories."
DISCOVER = "Earn 5% cash back on everyday purchases at different places you shop each quarter, up to the quarterly maximum when you activate."
LYFT = "Earn 2% total cash back on Lyft rides with your card through September 30, 2027."


# Bank of America Business Advantage Travel Rewards: the base rate and its Preferred Rewards boost, one sentence apart.
BOA_TRAVEL = ("Earn unlimited 1.5 points for every $1 spent on everyday purchases. Or, enroll in Preferred Rewards for Business"
              " for no fee and earn up to an unlimited 5.25 points per $1 spent on travel purchases made through BofA Travel and"
              " 2.62 points for every $1 spent on all other purchases if you have a Bank of America® business checking account"
              " and qualify for Preferred Rewards for Business Platinum Honors4 tier.")
BOA_PLUS_ANY = ("Earn 1.5 points for every $1 you spend on everyday purchases and 3 points for every $1 spent on travel purchases"
                " made at BofA Travel, plus any Preferred Rewards for Business tiered bonus (if applicable).")
ATMOS = "10% rewards bonus on all points earned from card purchases if you have an eligible Bank of America® account"
# The same card's rewards table: one row per tier, each cell on its own line, no sentence saying what a row is.
BOA_TABLE = ["For illustrative purposes only.", "Not Enrolled", "No rewards bonus", "$1080", "3 points on BofA Travel",
             "1.5 points on All other purchases", "Gold", "25% rewards bonus", "$1350", "3.75 points on Travel center",
             "1.87 points on All other purchases", "Platinum Honors", "75% rewards bonus", "$1890",
             "5.25 points on Travel center", "2.62 points on All other purchases", "Calculate rewards"]
# The same card's calculator table: each cell broken in two, its rate on one line and what it is for on the next.
BOA_CALCULATOR = ["Not Enrolled", "No rewards bonus", "3.00 points", "per $1 spent on purchases at BofA Travel", "1.50 points",
                  "per $1 spent on all other purchases", "Platinum Honors", "75% rewards bonus", "5.25 points",
                  "per $1 spent on purchases at BofA Travel", "2.62 points", "per $1 spent on all other purchases",
                  "Get the card and start earning today:"]


class TierBoostTests(unittest.TestCase):
    PAGE = normalize("\n".join(["Business Advantage Travel Rewards", BOA_TRAVEL, BOA_PLUS_ANY, ATMOS]))
    BOOST = dict(categories=["everything-else"], rate=2.62, unit="per-dollar", quote=BOA_TRAVEL)

    def check(self, **overrides):
        return validate_rule(rule(**overrides), self.PAGE)

    def test_a_boost_is_never_a_base_rate(self):
        self.assertIn("preferred-rewards-tier", self.check(**self.BOOST))
        self.assertIn("preferred-rewards-tier", self.check(categories=["everything-else"], rate=10, quote=ATMOS))

    def test_a_boost_labelled_as_one_is_kept_with_its_tier(self):
        self.assertIsNone(self.check(**self.BOOST, requires=["preferred-rewards-tier"], tier="platinum-honors"))
        self.assertIsNone(self.check(**self.BOOST, requires=["preferred-rewards-tier"]))  # the tier is optional

    def test_the_tier_must_be_named_in_the_quote(self):
        labelled = dict(self.BOOST, requires=["preferred-rewards-tier"])
        self.assertIn("tier gold", self.check(**labelled, tier="gold"))
        self.assertIn("tier platinum,", self.check(**labelled, tier="platinum"))  # the quote says Platinum Honors
        self.assertIn("tier 'bronze'", self.check(**labelled, tier="bronze"))
        self.assertIn("only for a rule that requires", self.check(**self.BOOST, tier="platinum-honors"))

    def test_the_base_rate_beside_a_boost_is_still_the_base_rate(self):
        base = dict(categories=["everything-else"], rate=1.5, unit="per-dollar")
        self.assertIsNone(self.check(**base, quote=BOA_TRAVEL))  # its own sentence says nothing of the boost
        self.assertIsNone(self.check(**base, quote=BOA_PLUS_ANY))  # "plus any ... bonus": the boost comes on top

    def test_a_card_named_preferred_is_not_a_boost(self):
        chase = "Earn 3X points on dining with your Chase Sapphire Preferred® rewards card."
        self.assertIsNone(validate_rule(rule(rate=3, unit="per-dollar", quote=chase), normalize(chase)))

    def test_business_travel_rewards_keeps_its_boost_out_of_the_base_rate(self):
        card = {**CARD, "id": "boa-btr", "name": "Business Advantage Travel Rewards", "rewardKind": "points"}
        page = "\n".join(["Business Advantage Travel Rewards.", BOA_TRAVEL])
        base = rule(categories=["everything-else"], rate=1.5, unit="per-dollar", quote=BOA_TRAVEL)
        unlabelled = rule(**self.BOOST)
        labelled = rule(**self.BOOST, requires=["preferred-rewards-tier"], tier="platinum-honors")

        result = extract_card(card, page, "h", FakeModel([base, unlabelled]), "m", follow_up=False)
        self.assertEqual([r["rate"] for r in result["rules"]], [1.5])
        self.assertIn("preferred-rewards-tier", result["rejected"][0]["reason"])

        result = extract_card(card, page, "h", FakeModel([base, labelled]), "m", follow_up=False)
        boost = next(r for r in result["rules"] if r["rate"] == 2.62)
        self.assertEqual((boost["requires"], boost["tier"], boost["needs"]), (["preferred-rewards-tier"], "platinum-honors", ["preferred-rewards-tier"]))
        self.assertEqual(result["needs"], ["preferred-rewards-tier"])
        self.assertEqual(result["warnings"], [])  # the boost is not a second base rate

    def test_a_rate_in_a_tier_row_of_the_rewards_table_is_a_boost(self):
        card = {**CARD, "id": "boa-btr", "name": "Business Advantage Travel Rewards", "rewardKind": "points"}
        page = "\n".join(["Business Advantage Travel Rewards.", *BOA_TABLE])
        cell = dict(categories=["everything-else"], unit="per-dollar")
        tagged = dict(cell, requires=["preferred-rewards-tier"])
        reply = [
            rule(**cell, rate=1.5, quote="1.5 points on All other purchases"),  # the "No rewards bonus" row: the base rate
            rule(**cell, rate=2.62, quote="2.62 points on All other purchases"),  # unlabelled: rejected
            rule(**tagged, rate=2.62, tier="platinum-honors", quote="2.62 points on All other purchases"),
            rule(**tagged, rate=1.87, tier="gold", quote="1.87 points on All other purchases"),
            rule(**tagged, rate=1.87, tier="platinum-honors", quote="1.87 points on All other purchases"),  # the row says Gold
        ]
        result = extract_card(card, page, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual([(r["rate"], r["requires"], r["tier"]) for r in result["rules"]],
                         [(2.62, ["preferred-rewards-tier"], "platinum-honors"), (1.87, ["preferred-rewards-tier"], "gold"), (1.5, [], None)])
        unlabelled, wrong_tier = result["rejected"]
        self.assertIn("needs requires preferred-rewards-tier", unlabelled["reason"])
        self.assertIn("tier platinum-honors", wrong_tier["reason"])
        self.assertFalse([w for w in result["warnings"] if "nothing to tell them apart" in w or "no rate for all other" in w])

    def test_a_tier_row_cell_broken_across_two_lines_is_still_a_boost(self):
        text = "\n".join(["Business Advantage Travel Rewards", *BOA_CALCULATOR])
        cell = dict(categories=["everything-else"], unit="per-dollar")
        boost = rule(**cell, rate=2.62, quote="2.62 points per $1 spent on all other purchases")
        base = rule(**cell, rate=1.5, quote="1.50 points per $1 spent on all other purchases")
        self.assertIn("needs requires preferred-rewards-tier", validate_rule(boost, normalize(text), extract.tier_rows(text)))
        self.assertIsNone(validate_rule(base, normalize(text), extract.tier_rows(text)))  # the "No rewards bonus" row

    def test_tier_table_cells_and_up_to_more_are_not_asked_about_again_or_missed(self):
        # A tier cell read alone has lost the row that says it is a boost, and "up to 75% more" is no rate: asking the
        # model about either again can't add a rule, and the result doesn't lack them.
        card = {**CARD, "id": "boa-btr", "name": "Business Advantage Travel Rewards", "rewardKind": "points"}
        page = "\n".join(["Business Advantage Travel Rewards.", "Earn up to 75% more points with every purchase", BOA_PLUS_ANY,
                          *BOA_TABLE, *BOA_CALCULATOR])
        model = FakeModel([rule(categories=["everything-else"], rate=1.5, unit="per-dollar", quote=BOA_PLUS_ANY),
                           rule(categories=["travel"], rate=3, unit="per-dollar", quote=BOA_PLUS_ANY)])
        result = extract_card(card, page, "h", model, "m")
        self.assertEqual((len(model.asked), result["followUps"]), (1, 0))
        self.assertEqual(result["warnings"], [])

    def test_a_boost_alone_is_not_the_base_rate(self):
        boost = extract.candidate_rule(rule(**self.BOOST, requires=["preferred-rewards-tier"]), "u", "h", "page")
        self.assertIn("no rate for all other purchases was found", extract.card_warnings([boost])[0])


class WhatCountsAsWhatTests(unittest.TestCase):
    PAGE = normalize("\n".join([FREEDOM, DISCOVER, LYFT, "Earn 1% on all other purchases.", "Earn 5% on all purchases in the quarter.", "Earn 3% on Netflix."]))

    def check(self, **overrides):
        return validate_rule(rule(**overrides), self.PAGE)

    def test_a_bonus_rate_that_changes_is_never_the_base_rate(self):
        self.assertIn("doesn't mention everything-else", self.check(categories=["everything-else"], rate=5, quote=DISCOVER))
        self.assertIn("doesn't mention everything-else", self.check(categories=["everything-else"], rate=5, quote="Earn 5% on all purchases in the quarter."))
        self.assertIsNone(self.check(categories=["everything-else"], rate=1, quote="Earn 1% on all other purchases."))

    def test_a_rate_at_one_named_company_is_not_a_category_rate(self):
        self.assertIn("doesn't mention transit", self.check(categories=["transit"], rate=2, quote=LYFT))
        self.assertIn("doesn't mention streaming", self.check(categories=["streaming"], rate=3, quote="Earn 3% on Netflix."))

    def test_a_rotating_rate_is_its_own_kind(self):
        freedom = dict(categories=[], selection="rotating", rate=5, quote=FREEDOM, capAmount=1500, capPeriod="quarter", requires=["activation"])
        self.assertIsNone(self.check(**freedom))
        self.assertIsNone(self.check(categories=[], selection="rotating", rate=5, quote=DISCOVER, requires=["activation"]))
        self.assertEqual(extract.needs_of(rule(**freedom)), [])  # nobody has to answer anything: the issuer rotates them

    def test_a_card_with_a_rotating_rule_goes_through_extraction(self):
        page = "Savor Rewards\n" + FREEDOM + "\nEarn 1% on all other purchases.\n" + DISCOVER
        reply = [
            rule(categories=[], selection="rotating", rate=5, quote=FREEDOM, capAmount=1500, capPeriod="quarter", requires=["activation"]),
            rule(categories=[], selection="rotating", rate=5, quote=DISCOVER, requires=["activation"]),
            rule(categories=["everything-else"], rate=1, quote="Earn 1% on all other purchases."),
            rule(categories=["everything-else"], rate=5, quote=DISCOVER),  # the old mistake: a rotating bonus filed as the base
        ]
        result = extract_card(CARD, page, "h", FakeModel(reply), "m")
        self.assertEqual(result["status"], "ok")
        self.assertEqual([(r["selection"], r["rate"]) for r in result["rules"]], [("fixed", 1), ("rotating", 5), ("rotating", 5)])
        self.assertEqual(result["rejected"], [])  # the old mistake (a rotating bonus filed as the base) is retyped, not lost
        self.assertEqual(result["warnings"], [])  # the 5% is not a second base rate any more

    def test_a_rotating_rate_the_model_calls_top_spend_is_retyped(self):
        mislabeled = rule(categories=["dining", "gas"], selection="top-spend", picks=1, rate=5, quote=DISCOVER, requires=["activation"])
        fixed = extract.split_fixed(mislabeled)
        self.assertEqual([(p["selection"], p["categories"], p["picks"], p["hasOtherChoices"]) for p in fixed], [("rotating", [], None, False)])
        self.assertIsNone(self.check(**fixed[0]))

    def test_a_rotating_bonus_filed_as_the_base_rate_is_retyped(self):
        as_base = rule(categories=["everything-else"], rate=5, quote=DISCOVER, requires=["activation"])
        fixed = extract.split_fixed(as_base)
        self.assertEqual([(p["selection"], p["categories"]) for p in fixed], [("rotating", [])])
        self.assertIsNone(self.check(**fixed[0]))
        real_base = rule(categories=["everything-else"], rate=1, quote="Earn 1% on all other purchases.")
        self.assertEqual(extract.split_fixed(real_base), [real_base])

    def test_the_same_quote_seen_twice_is_one_rule_with_the_requirements_combined(self):
        first = rule(categories=["travel"], rate=5, quote=BOOKED, requires=["issuer-booking"])
        again = rule(categories=["travel"], rate=5, quote=BOOKED, requires=[])
        page = PAGE + "\n" + BOOKED
        for order in ((first, again), (again, first)):
            result = extract_card(CARD, page, "h", FakeModel([order[0]], [order[1]]), "m", max_chars=150)
            two = [r for r in result["rules"] if r["rate"] == 5]
            self.assertEqual([r["requires"] for r in two], [["issuer-booking"]])

    def test_a_base_rate_left_uncategorized_is_everything_else(self):
        base = rule(categories=[], rate=1, quote="Earn 1% on all other purchases.")
        self.assertEqual([p["categories"] for p in extract.split_fixed(base)], [["everything-else"]])
        dining = rule(categories=[], rate=3, quote="Earn 3% on dining.")
        self.assertEqual([p["categories"] for p in extract.split_fixed(dining)], [["dining"]])  # one named category: read from the quote

    def test_an_uncategorized_rule_is_read_from_its_quote(self):
        base = rule(categories=[], selection="choose", picks=1, hasOtherChoices=True, rate=1, quote="Earn unlimited 1% cash back on all other purchases.")
        self.assertEqual([(p["selection"], p["categories"]) for p in extract.split_fixed(base)], [("fixed", ["everything-else"])])
        travel = rule(categories=[], selection="rotating", rate=5, quote="Earn unlimited 5% cash back on hotels, vacation rentals and rental cars booked through Capital One Travel.")
        self.assertEqual([(p["selection"], p["categories"]) for p in extract.split_fixed(travel)], [("fixed", ["travel"])])
        bonus = rule(categories=[], selection="rotating", rate=5, quote=DISCOVER)
        self.assertEqual([(p["selection"], p["categories"]) for p in extract.split_fixed(bonus)], [("rotating", [])])  # says the categories change: stays rotating
        unclear = rule(categories=[], rate=3, quote="Earn 3% on dining.")
        self.assertEqual([p["categories"] for p in extract.split_fixed(unclear)], [["dining"]])

    def test_a_sentence_broken_across_lines_is_one_sentence(self):
        text = "3% Cash Back at U.S.\nsupermarkets\u2021\nCard Members can earn 3% cash back on eligible purchases at U.S.\nsupermarkets\u2021, on up to $6,000 per year."
        sentences = extract.rate_sentences(text)
        body = [s for s in sentences if "Card Members can earn 3% cash back" in s]
        self.assertEqual(len(body), 1)  # the heading may run into it (no full stop between), the body is whole
        self.assertIn("at U.S. supermarkets", body[0])
        self.assertIn("on up to $6,000 per year.", body[0])

    def test_a_rate_the_result_lacks_is_a_warning_even_when_the_card_is_ok(self):
        page = "Blue Cash\nEarn 3% cash back at U.S. supermarkets, on up to $6,000 per year.\nEarn 1% cash back on other purchases."
        only_base = rule(categories=["everything-else"], rate=1, quote="Earn 1% cash back on other purchases.")
        result = extract_card({**CARD, "name": "Blue Cash"}, page, "h", FakeModel([only_base]), "m", follow_up=False)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(any("aren't in the result" in w for w in result["warnings"]))

    def test_headings_over_rates_the_result_has_are_not_missing_rates(self):
        result = extract_card(BLUE_CASH_CARD, BLUE_CASH, "h", FakeModel(BLUE_CASH_RULES), "m", follow_up=False)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["warnings"], [])

    def test_a_line_with_no_full_stop_does_not_run_into_the_next_one(self):
        menu = "My Account\nCards\nBanking\nTravel\nRewards & Benefits"  # "Travel" would make the heading about travel
        page = BLUE_CASH.replace("Rewards\n", menu + "\n", 1)
        result = extract_card(BLUE_CASH_CARD, page, "h", FakeModel(BLUE_CASH_RULES), "m", follow_up=False)
        self.assertEqual(result["warnings"], [])
        self.assertIn("3% Cash Back at U.S. Supermarkets", extract.rate_sentences(page))

    def test_a_rate_the_result_lacks_is_reported_from_a_list_of_footnoted_sentences(self):
        faq = "\n".join([
            "With the American Express Blue Cash Everyday® Card, you can earn:",
            "3% cash back on purchases at U.S. supermarkets, on up to $6,000 per year in purchases (then 1%).‡",
            "3% cash back on U.S. online retail purchases, on up to $6,000 per year in purchases (then1%).‡",
            "3% cash back on gas purchases at U.S. gas stations on up to $6,000 per year in purchases (then 1%).‡",
            "1% cash back on other eligible purchases.‡",
        ])
        result = extract_card(BLUE_CASH_CARD, BLUE_CASH + "\n" + faq, "h", FakeModel(BLUE_CASH_RULES), "m", follow_up=False)
        missing = [w for w in result["warnings"] if "aren't in the result" in w]
        self.assertEqual(len(missing), 1)
        self.assertIn("1 rate sentence(s)", missing[0])
        self.assertIn("online retail", missing[0])

    def test_the_model_reads_rates_conditions_and_their_neighbours_only(self):
        menu = "\n".join(f"Locations and hours for branch {n}." for n in range(50))
        page = "\n".join([menu, "Earn 3% cash back at U.S. supermarkets, on up to $6,000 per year.", "Member FDIC.",
                           "Excludes superstores like Walmart and Target.", menu])
        sent = extract.model_text(page)
        self.assertIn("Earn 3% cash back", sent)
        self.assertIn("Excludes superstores", sent)  # a condition with no number
        self.assertNotIn("Locations and hours for branch 20.", sent)
        self.assertLess(len(sent), len(page) // 4)

    def test_quotes_are_still_checked_against_the_whole_page(self):
        page = "Savor Rewards\n" + "".join(f"Branch hours item {n}.\n" for n in range(30)) + "Earn 3% on dining."
        seen = []

        def complete(messages):
            seen.append(messages[-1]["content"])
            return json.dumps({"cardConditions": [], "rules": [rule(categories=["dining"], rate=3, quote="Earn 3% on dining.")]})

        result = extract_card(CARD, page, "h", complete, "m", follow_up=False)
        self.assertEqual(len(result["rules"]), 1)  # accepted: the quote is on the full page
        self.assertNotIn("Branch hours item 10.", seen[0])  # far from the name and the rate: not sent
        self.assertIn("Branch hours item 29.", seen[0])  # the line just before the rate is sent as context

    def test_rate_sentences_are_the_ones_that_state_a_reward(self):
        text = "Earn 5% cash back on everyday purchases.\nAPR 18.74% variable.\nGet 3X points on travel. Earn 2% on gas"
        self.assertEqual(extract.rate_sentences(text), ["Earn 5% cash back on everyday purchases.", "Get 3X points on travel.", "Earn 2% on gas"])

    def test_a_rate_the_model_skipped_in_a_chunk_is_asked_about_alone(self):
        sentence = "Earn 5% cash back on everyday purchases at different places you shop each quarter, up to the quarterly maximum when you activate."
        page = "Discover It\nEarn 1% on all other purchases.\n" + sentence
        base = rule(categories=["everything-else"], rate=1, quote="Earn 1% on all other purchases.")
        bonus = rule(categories=[], selection="rotating", rate=5, quote=sentence, requires=["activation"])

        def complete(messages):
            body = messages[-1]["content"]
            alone = '"""\n' + sentence + '\n"""' in body  # the follow-up sends the sentence by itself
            return json.dumps({"cardConditions": [], "rules": [bonus if alone else base]})

        discover = {**CARD, "name": "Discover It"}
        result = extract_card(discover, page, "h", complete, "m", max_chars=10_000)
        self.assertEqual(sorted((r["selection"], r["rate"]) for r in result["rules"]), [("fixed", 1), ("rotating", 5)])
        self.assertEqual(result["followUps"], 1)
        self.assertEqual(result["status"], "ok")

    def test_covered_sentences_are_not_asked_again(self):
        page = "Savor Rewards\nEarn unlimited 3% cash back on dining, entertainment and popular streaming services."
        model = FakeModel([rule(quote="Earn unlimited 3% cash back on dining, entertainment and popular streaming services.")])
        result = extract_card(CARD, page, "h", model, "m")
        self.assertEqual(result["followUps"], 0)
        self.assertEqual(len(model.asked), 1)

    def test_a_heading_with_us_in_it_is_one_sentence(self):
        text = "3% Cash Back on gas at U.S. Gas Stations\n3% cash back on gas at U.S. gas stations on up to $6,000 per year."
        self.assertEqual(extract.rate_sentences(text), [
            "3% Cash Back on gas at U.S. Gas Stations", "3% cash back on gas at U.S. gas stations on up to $6,000 per year.",
        ])

    def test_follow_ups_are_asked_together_longest_first_and_a_heading_doesnt_drop_a_cap(self):
        # Blue Cash Everyday: the model returned nothing for the chunk, and each heading sits above the sentence
        # that states its cap. The sentences no rule covers are asked about in one call, the longest first, and the
        # gas heading's uncapped reading of the capped gas rate is dropped.
        stated = [
            ("3% Cash Back at U.S. Supermarkets", None),
            ("Card Members can earn 3% cash back on eligible purchases at U.S. supermarkets, on up to $6,000 per year in purchases (then 1%).", "groceries"),
            ("3% Cash Back on U.S. Online Retail Purchases", None),
            ("Card Members can earn 3% cash back on eligible U.S. online retail purchases, on up to $6,000 per year in purchases (then 1%).", "online-shopping"),
            ("3% Cash Back on gas at U.S. Gas Stations", None),
            ("3% cash back on gas at U.S. gas stations on up to $6,000 per year in purchases (then 1%)", "gas"),
            ("1% Cash Back on Other Eligible Purchases", None),
            ("Card Members can earn 1% cash back on other eligible purchases.", "everything-else"),
        ]
        page = "\n".join(["Blue Cash Everyday"] + [line for line, _ in stated])
        rules = {}
        for line, category in stated:
            if category == "everything-else":
                rules[line] = rule(categories=[category], rate=1, quote=line)
            elif category:
                rules[line] = rule(categories=[category], rate=3, quote=line, capAmount=6000, capPeriod="year")
        rules["3% Cash Back on gas at U.S. Gas Stations"] = rule(categories=["gas"], rate=3, quote="3% Cash Back on gas at U.S. Gas Stations")
        asked = []

        def complete(messages):
            text = messages[-1]["content"].split('"""\n')[-1].rsplit('\n"""', 1)[0]
            asked.append(text.splitlines())
            if text == extract.model_text(page):
                return json.dumps({"rules": []})  # the chunk
            return json.dumps({"rules": [rules[line] for line in text.splitlines() if line in rules]})

        result = extract_card(BLUE_CASH_CARD, page, "h", complete, "m")
        self.assertEqual(
            sorted((r["categories"][0], r["rate"], r["capAmount"]) for r in result["rules"]),
            [("everything-else", 1, None), ("gas", 3, 6000), ("groceries", 3, 6000), ("online-shopping", 3, 6000)],
        )
        self.assertEqual(len(asked), 2)  # the chunk, then every follow-up in one call
        self.assertEqual(asked[1], sorted(asked[1], key=len, reverse=True))
        self.assertEqual(result["followUps"], len(asked[1]))
        self.assertEqual(result["warnings"], [])

    def test_a_follow_up_sentence_inside_a_longer_one_is_not_asked_again(self):
        longer = "Earn 3% cash back on dining, on up to $6,000 per year."
        self.assertEqual(extract.follow_up_sentences(["Earn 3% cash back on dining", longer], []), [longer])

    def test_a_part_the_model_returns_nothing_for_is_asked_again_in_smaller_pieces(self):
        # qwen answered Blue Cash Everyday's whole rates section (5,151 characters) with no rules in 3 seconds, and
        # its first 24 lines with 4.
        grocery = "Earn 3% cash back at U.S. supermarkets, on up to $6,000 per year."
        base = "Earn 1% cash back on all other purchases."
        terms = [f"Excludes purchases of type {n} and anything like them." for n in range(40)]
        page = "\n".join(["Blue Cash Everyday", grocery, *terms, base])
        replies = {grocery: rule(categories=["groceries"], rate=3, quote=grocery, capAmount=6000, capPeriod="year"),
                   base: rule(categories=["everything-else"], rate=1, quote=base)}
        sizes = []

        def complete(messages):
            part = messages[-1]["content"].split('"""\n', 1)[1].rsplit('\n"""', 1)[0]
            sizes.append(len(part))
            found = [] if len(part) > extract.RETRY_CHUNK_CHARS else [r for q, r in replies.items() if q in part]
            return json.dumps({"cardConditions": [], "rules": found})

        result = extract_card(BLUE_CASH_CARD, page, "h", complete, "m", follow_up=False)
        self.assertEqual(sorted(r["rate"] for r in result["rules"]), [1, 3])
        self.assertGreater(sizes[0], extract.RETRY_CHUNK_CHARS)
        self.assertTrue(all(size <= extract.RETRY_CHUNK_CHARS for size in sizes[1:]))
        self.assertEqual((result["status"], result["warnings"]), ("ok", []))

    def test_a_piece_with_no_rate_of_this_cards_left_to_find_is_not_asked(self):
        # A long part with no rules is asked again only in the pieces that state a rate of this card's that no rule covers
        # yet: a restatement of a rate already found adds nothing (nor does another card's rate).
        base = "Earn 1% cash back on all other purchases."
        terms = [f"Excludes purchases of type {n} and anything like them." for n in range(40)]
        page = "\n".join(["Blue Cash Everyday", base, *terms, base])
        asked = []

        def complete(messages):
            part = messages[-1]["content"].split('"""\n', 1)[1].rsplit('\n"""', 1)[0]
            asked.append(part)
            if len(part) > extract.RETRY_CHUNK_CHARS:
                return json.dumps({"rules": []})
            return json.dumps({"rules": [rule(categories=["everything-else"], rate=1, quote=base)] if base in part else []})

        result = extract_card(BLUE_CASH_CARD, page, "h", complete, "m", follow_up=False)
        self.assertEqual([r["rate"] for r in result["rules"]], [1])
        self.assertEqual(len(extract.chunk_lines(asked[0], extract.RETRY_CHUNK_CHARS)), 2)  # two pieces, both with the base rate
        self.assertEqual(len(asked), 2)  # the part, then only its first piece: the second's rate is covered by then

    def test_a_short_part_with_no_rules_is_not_asked_again(self):
        model = FakeModel([])
        extract_card(CARD, "Savor Rewards\nEarn 3% on dining.", "h", model, "m", follow_up=False)
        self.assertEqual(len(model.asked), 1)

    def test_the_quarterly_calendar_gives_the_rotating_rule_a_dated_rule_for_each_quarter_still_to_come(self):
        rotating = "Earn 5% cash back on up to $1,500 in rotating categories each quarter you activate."
        page = "\n".join(["Chase Freedom Flex", rotating, "Earn 1% on all other purchases.",
                           "JUL-SEP", "2026", "Gas Stations", "Activation period closed",
                           "OCT-DEC", "2026", "CURRENT Quarter", "Grocery Stores", "(excluding Walmart® and Target®)",
                           "Dining", "American Red Cross®", "Activate starting September 15, 2026",
                           "Your 5% quarterly cash back 2026 calendar", "October – December", "Grocery Stores | Dining | American Red Cross®"])
        model = FakeModel([rule(categories=[], selection="rotating", rate=5, quote=rotating, capAmount=1500, capPeriod="quarter",
                                requires=["activation"]),
                           rule(categories=["everything-else"], rate=1, quote="Earn 1% on all other purchases.")])
        result = extract_card({**CARD, "name": "Chase Freedom Flex"}, page, "h", model, "m", follow_up=False, today="2026-11-02")
        dated = [r for r in result["rules"] if r["validFrom"]]
        self.assertEqual(len(model.asked), 1)  # the calendar is read, not asked about
        self.assertEqual([(r["validFrom"], r["validTo"], r["categories"], r["merchants"]) for r in dated],
                         [("2026-10-01", "2026-12-31", ["groceries", "dining"], ["American Red Cross®"])])  # July is over
        (october,) = dated
        self.assertEqual((october["rate"], october["capAmount"], october["requires"], october["verified"]),
                         (5, 1500, ["activation"], "calendar"))
        self.assertIn("Grocery Stores (excluding Walmart® and Target®)", october["conditions"])
        self.assertEqual(result["warnings"], [])  # the second calendar names October the same way: one rule

    def test_a_calendar_page_gives_the_rotating_rule_its_quarters(self):
        rotating = "Earn 5% cash back on everyday purchases at different places you shop each quarter, up to the quarterly maximum when you activate."
        calendar = ("Earn 5% Cashback Bonus at Gas Stations, Transportation and Drug Stores, July 1 to September 30, 2026, on up to $1,500 in purchases.\n"
                    "Earn 5% Cashback Bonus at Restaurants, Entertainment and Utilities, now to December 31, 2026, on up to $1,500 in purchases when you activate.")
        card = {**CARD, "name": "Discover It", "calendarUrl": "https://x.test/calendar"}
        model = FakeModel([rule(categories=[], selection="rotating", rate=5, quote=rotating, requires=["activation"])])
        result = extract_card(card, f"Discover it Cash Back\n{rotating}", "h", model, "m", follow_up=False, today="2026-11-03", calendar=calendar)
        (october,) = [r for r in result["rules"] if r["validFrom"]]  # July is over
        self.assertEqual((october["validFrom"], october["validTo"], october["categories"], october["verified"]),
                         ("2026-10-01", "2026-12-31", ["dining", "entertainment", "utilities"], "calendar"))
        self.assertIn(october["evidence"]["quote"], calendar.splitlines())
        self.assertEqual(october["evidence"]["url"], "https://x.test/calendar")  # the page the quote is on
        self.assertEqual(len(model.asked), 1)  # the calendar is read, not asked about

    def test_no_calendar_rule_without_a_rotating_rule_to_take_the_rate_from(self):
        page = "Savor Rewards\nEarn 3% on dining.\nOCT-DEC\n2026\nDining"
        result = extract_card(CARD, page, "h", FakeModel([rule(quote="Earn 3% on dining.")]), "m", follow_up=False, today="2026-11-02")
        self.assertEqual([r["selection"] for r in result["rules"]], ["fixed"])

    def test_a_quarter_that_states_its_cap_uses_it(self):
        base = extract.candidate_rule(rule(categories=[], selection="rotating", rate=5, requires=["activation"], quote=FREEDOM), "u", "h", "page")
        (october,) = extract.calendar_rules([base], DISCOVER_OCTOBER, "2026-11-03")
        self.assertEqual((october["capAmount"], october["capPeriod"], october["capUnknown"]), (1500, "quarter", False))

    def test_a_quarter_that_states_no_cap_keeps_the_rotating_rules(self):
        base = extract.candidate_rule(rule(categories=[], selection="rotating", rate=5, capAmount=1500, capPeriod="quarter", quote=FREEDOM), "u", "h", "page")
        (january,) = extract.calendar_rules([base], "JAN-MAR\n2027\nGrocery Stores\nActivate", "2026-12-24")
        self.assertEqual((january["capAmount"], january["capPeriod"]), (1500, "quarter"))

    def test_a_saved_quarter_rule_read_without_its_cap_is_replaced_not_doubled(self):
        base = extract.candidate_rule(rule(categories=[], selection="rotating", rate=5, requires=["activation"], quote=FREEDOM), "u", "h", "page")
        (saved,) = extract.calendar_rules([base], DISCOVER_OCTOBER, "2026-11-03")
        saved.update(capAmount=None, capPeriod=None)
        candidate = {"rules": [base, saved], "needs": [], "warnings": []}
        self.assertEqual(extract.add_calendar_rules(candidate, DISCOVER_OCTOBER, "2026-11-03"), 1)
        self.assertEqual([r["capAmount"] for r in candidate["rules"] if r["validFrom"]], [1500])

    def test_a_candidate_with_an_undated_rotating_rule_gains_the_quarters_its_saved_page_names(self):
        base = extract.candidate_rule(rule(categories=[], selection="rotating", rate=5, requires=["activation"], quote=FREEDOM), "u", "h", "page")
        base_rate = extract.candidate_rule(rule(categories=["everything-else"], rate=1, quote=BASE), "u", "h", "page")
        candidate = {"rules": [base, base_rate], "needs": [], "warnings": ["1 rate sentence(s) on the page aren't in the result"]}
        added = extract.add_calendar_rules(candidate, "JAN-MAR\n2027\nGrocery Stores\nActivate", "2026-12-24")
        self.assertEqual(added, 1)
        self.assertEqual([(r["validFrom"], r["categories"], r["verified"]) for r in candidate["rules"]],
                         [(None, ["everything-else"], "page"), ("2027-01-01", ["groceries"], "calendar"), (None, [], "page")])
        self.assertEqual(candidate["warnings"], ["1 rate sentence(s) on the page aren't in the result"])  # what the extraction found stays

    def test_a_quarter_the_candidate_already_has_is_not_added_again(self):
        base = extract.candidate_rule(rule(categories=[], selection="rotating", rate=5, quote=FREEDOM), "u", "h", "page")
        candidate = {"rules": [base], "needs": [], "warnings": []}
        text = "JAN-MAR\n2027\nGrocery Stores\nActivate"
        extract.add_calendar_rules(candidate, text, "2026-12-24")
        kept = list(candidate["rules"])
        self.assertEqual(extract.add_calendar_rules(candidate, text, "2026-12-24"), 0)
        self.assertEqual(candidate["rules"], kept)

    def test_no_rotating_rule_or_no_calendar_adds_nothing(self):
        fixed = {"rules": [extract.candidate_rule(rule(quote="Earn 3% on dining."), "u", "h", "page")], "needs": [], "warnings": []}
        self.assertEqual(extract.add_calendar_rules(fixed, "JAN-MAR\n2027\nGrocery Stores", "2026-12-24"), 0)
        rotating = extract.candidate_rule(rule(categories=[], selection="rotating", rate=5, quote=FREEDOM), "u", "h", "page")
        self.assertEqual(extract.add_calendar_rules({"rules": [rotating], "needs": [], "warnings": []}, "No calendar here.", "2026-12-24"), 0)

    def test_two_calendars_that_disagree_on_a_quarter_are_a_warning(self):
        base = rule(categories=[], selection="rotating", rate=5, quote="5% in rotating categories each quarter.")
        text = "OCT-DEC\n2026\nDining\nActivate\nYour 2026 calendar\nOctober – December\nGas Stations"
        made = extract.calendar_rules([extract.candidate_rule(base, "u", "h", "page")], text, "2026-11-02")
        self.assertEqual(len(made), 2)
        self.assertTrue(any("two ways" in w for w in extract.card_warnings(made)))

    def test_sentences_saying_a_bonus_is_on_top_of_the_base_are_found_for_the_reviewer(self):
        page = ("You'll earn 3% Cash Back rewards total on dining (2% additional Cash Back rewards on top of the 1% Cash Back "
                "rewards earned on each purchase).\nEarn 5% on travel.")
        self.assertEqual(len(extract.stacking_quotes(page)), 1)
        self.assertEqual(extract.stacking_quotes("Earn 5% on travel."), [])

    def test_a_cap_the_page_does_not_state_is_unknown_not_invented(self):
        invented = rule(categories=[], selection="rotating", rate=5, quote=DISCOVER, requires=["activation"], capAmount=6000, capPeriod="quarter")
        kept = extract.split_fixed(invented)[0]
        self.assertIsNone(kept["capAmount"])
        self.assertTrue(kept["capUnknown"])
        page = PAGE + "\n" + DISCOVER
        result = extract_card(CARD, page, "h", FakeModel([invented]), "m", follow_up=False)
        rotating = [r for r in result["rules"] if r["selection"] == "rotating"]
        self.assertEqual([(r["rate"], r["capAmount"], r["capUnknown"]) for r in rotating], [(5, None, True)])
        self.assertTrue(any("cap but doesn't state the amount" in w for w in result["warnings"]))

    def test_a_cap_the_page_states_is_kept(self):
        stated = rule(categories=["dining"], rate=2, quote="You will earn 2% cash back on your first $1000 in combined purchases at restaurants.", capAmount=1000, capPeriod="quarter")
        self.assertEqual(extract.split_fixed(stated)[0]["capAmount"], 1000)
        self.assertNotIn("capUnknown", extract.split_fixed(stated)[0])

    def test_the_same_rule_worded_differently_is_one_rule_with_one_quote(self):
        a = rule(categories=["dining"], rate=3, quote="Earn 3% on dining at restaurants.")
        b = rule(categories=["dining"], rate=3, quote="You'll earn 3% Cash Back rewards on dining purchases.")
        page = PAGE + "\n" + a["quote"] + "\n" + b["quote"]
        result = extract_card(CARD, page, "h", FakeModel([a], [b]), "m", max_chars=150)
        self.assertEqual(len([r for r in result["rules"] if r["categories"] == ["dining"]]), 1)

    def test_the_same_rule_quoted_two_ways_is_still_one_rule(self):
        a = rule(categories=["dining"], rate=3, quote="Earn unlimited 3% cash back on dining, entertainment and popular streaming services.")
        b = rule(categories=["dining"], rate=3, quote=EXCLUSION)  # a different sentence on the page that says the same thing
        result = extract_card(CARD, PAGE, "h", FakeModel([a], [b]), "m", max_chars=150)
        self.assertEqual(len([r for r in result["rules"] if r["categories"] == ["dining"]]), 1)

    def test_a_cap_that_says_each_quarter_is_not_a_rotating_rate(self):
        capped = rule(categories=["dining", "gas"], selection="top-spend", picks=1, rate=2,
                      quote="Earn 2% cash back at gas stations and restaurants on up to $1,000 in combined purchases each quarter.")
        self.assertEqual(extract.split_fixed(capped), [capped])  # left as it was, so the checks reject it for what it is
        self.assertIn("who chooses", validate_rule(capped, normalize(capped["quote"])))

    def test_a_real_top_spend_or_choice_is_not_retyped(self):
        for selection, quote in (("top-spend", TOP), ("choose", CHOICE)):
            real = rule(categories=["dining", "gas"], selection=selection, picks=1, quote=quote)
            self.assertEqual(extract.split_fixed(real), [real])
        both = rule(categories=["dining", "gas"], selection="top-spend", picks=1, quote="Earn 5% on your top spend category each quarter.")
        self.assertEqual(extract.split_fixed(both), [both])  # it says who picks, so leave it
        self.assertEqual(extract.split_fixed(rule(quote=None, selection="choose", picks=1, categories=["gas", "dining"])), [rule(quote=None, selection="choose", picks=1, categories=["gas", "dining"])])

    def test_a_rotating_rule_must_say_the_categories_change(self):
        self.assertIn("categories change", self.check(categories=[], selection="rotating", rate=1, quote="Earn 1% on all other purchases."))

    def test_a_rotating_rule_may_name_this_periods_categories_if_the_quote_does(self):
        quote = "Earn 5% cash back on gas stations, this quarter's bonus category, from October 1 through December 31, 2026. Activate each quarter."
        page = PAGE_NORM + " " + normalize(quote)
        named = rule(categories=["gas"], selection="rotating", rate=5, quote=quote, requires=["activation"], validFrom="2026-10-01", validTo="2026-12-31")
        self.assertIsNone(validate_rule(named, page))
        self.assertIn("doesn't mention dining", validate_rule({**named, "categories": ["gas", "dining"]}, page))

    def test_rotating_rules_have_no_picks_or_everything_else_and_other_kinds_need_a_category(self):
        for bad in (dict(picks=1), dict(hasOtherChoices=True), dict(categories=["everything-else"])):
            self.assertIn("rotating bonus has no", self.check(**{"categories": [], "selection": "rotating", "rate": 5, "quote": FREEDOM, **bad}))
        self.assertIn("categories must be", self.check(categories=[], selection="fixed"))
        self.assertIn("categories must be", self.check(categories=[], selection="choose", picks=1, hasOtherChoices=True))

    def test_the_output_schema_allows_a_rotating_rule_with_no_categories(self):
        self.assertIn("rotating", extract.RULE_SCHEMA["properties"]["selection"]["enum"])
        self.assertNotIn("minItems", extract.RULE_SCHEMA["properties"]["categories"])


class ReviewWarningTests(unittest.TestCase):
    def rules(self, *specs):
        return [extract.candidate_rule(rule(**spec), "u", "h", "page") for spec in specs]

    def test_two_rates_for_the_same_thing_are_flagged(self):
        base = dict(categories=["everything-else"], quote="Earn 1% on all other purchases.")
        warnings = extract.card_warnings(self.rules({**base, "rate": 1}, {**base, "rate": 5}))
        self.assertEqual(warnings, ["everything-else earns 1 and 5 with nothing to tell them apart"])

    def test_rates_with_something_to_tell_them_apart_are_not(self):
        base = dict(categories=["dining"])
        rules = self.rules({**base, "rate": 3}, {**base, "rate": 5, "requires": ["issuer-booking"]},
                           {**base, "rate": 6, "validFrom": "2026-10-01", "validTo": "2026-12-31"},
                           {**base, "rate": 4, "capAmount": 500, "capPeriod": "month"},
                           {"categories": [], "selection": "rotating", "rate": 5}, {"categories": [], "selection": "rotating", "rate": 2},
                           {"categories": ["everything-else"], "rate": 1, "quote": "Earn 1% on all other purchases."})
        self.assertEqual(extract.card_warnings(rules), [])

    def test_a_card_with_rates_but_no_base_rate_is_flagged(self):
        dining = self.rules({"categories": ["dining"], "rate": 3})
        self.assertEqual(extract.card_warnings(dining), ["no rate for all other purchases was found: check the page for what everything else earns"])
        both = self.rules({"categories": ["dining"], "rate": 3}, {"categories": ["everything-else"], "rate": 1, "quote": "Earn 1% on all other purchases."})
        self.assertEqual(extract.card_warnings(both), [])
        self.assertEqual(extract.card_warnings([]), [])  # nothing found is already no-rules

    def test_a_candidate_carries_its_warnings(self):
        reply = [rule(categories=["everything-else"], rate=1, quote="Earn 1% cash back on all other purchases."),
                 rule(categories=["everything-else"], rate=3, quote="Earn unlimited 3% cash back on everything else.")]
        page = PAGE + "\nEarn unlimited 3% cash back on everything else."
        result = extract_card(CARD, page, "h", FakeModel(reply), "m")
        self.assertIn("everything-else earns 1 and 3 with nothing to tell them apart", result["warnings"])
        self.assertEqual(len(result["rules"]), 2)  # a warning flags, it never removes


class FirstMonthsAndNeedsTests(unittest.TestCase):
    def check(self, **overrides) -> str | None:
        return validate_rule(choice_rule(**overrides), PAGE_NORM)

    def test_a_first_period_must_be_in_the_quote(self):
        year = dict(rate=6, quote=FIRST_YEAR)
        self.assertIsNone(self.check(**year, firstMonths=12))
        self.assertIn("first 6 months", self.check(**year, firstMonths=6))
        self.assertIn("first 12 months", self.check(rate=3, quote=CHOICE, firstMonths=12))

    def test_other_ways_to_say_first(self):
        for text, months in (("Earn 6% in your choice category for the first 12 months.", 12),
                             ("Earn 5% in your choice category during your first 6 months.", 6),
                             ("Earn 5% in your choice category during the first 2 years.", 24),
                             ("Earn 5% in your choice category for the first-year.", 12)):
            rate = 6 if "6%" in text else 5
            self.assertIsNone(validate_rule(choice_rule(rate=rate, quote=text, firstMonths=months), PAGE_NORM + ' ' + normalize(text)), text)

    def test_firstMonths_must_be_a_sane_whole_number(self):
        for bad in (0, -1, 61, 1.5, "12", True):
            self.assertIn("firstMonths must be", self.check(rate=6, quote=FIRST_YEAR, firstMonths=bad), bad)

    def test_needs_come_from_the_rule_not_the_model(self):
        self.assertEqual(extract.needs_of(choice_rule()), ["choice-categories"])
        self.assertEqual(extract.needs_of(choice_rule(firstMonths=12)), ["choice-categories", "account-opened"])
        self.assertEqual(extract.needs_of(rule(paysWith="Apple Pay")), [])  # the rule says it; nobody is asked
        self.assertEqual(extract.needs_of(rule(requires=["activation"])), [])
        self.assertEqual(extract.needs_of({"selection": "fixed", "requires": []}), [])
        self.assertTrue(set(extract.needs_of(choice_rule(firstMonths=12, paysWith="PayPal"))) <= set(extract.NEEDS))

    def test_a_candidate_lists_every_question_its_rules_ask(self):
        reply = [choice_rule(rate=6, quote=FIRST_YEAR, firstMonths=12), rule(), rule(categories=[], rate=2,
                 paysWith="Apple Pay", quote=APPLE)]
        result = extract_card(CARD, PAGE, "h", FakeModel(reply), "m")
        self.assertEqual(result["needs"], ["account-opened", "choice-categories"])
        by_rate = {r["rate"]: r for r in result["rules"]}
        self.assertEqual((by_rate[6]["firstMonths"], by_rate[6]["needs"]), (12, ["choice-categories", "account-opened"]))


class PageTextTests(unittest.TestCase):
    def test_numbers_in(self):
        numbers = extract.numbers_in("$6,000 or 6K, 1.5% and 3X")
        self.assertEqual(numbers, {6000.0, 1.5, 3.0})

    def test_name_on_page(self):
        self.assertTrue(extract.name_on_page("Blue Business Plus", "The Blue Business® Plus Credit Card from Amex"))
        self.assertTrue(extract.name_on_page("Delta SkyMiles Gold", "Gold Delta SkyMiles® card"))
        self.assertFalse(extract.name_on_page("Platinum", "The Gold Card"))

    def test_chunks_fit_overlap_and_lose_nothing(self):
        text = "\n".join(f"line {n:02d} " + "x" * 20 for n in range(30))
        chunks = extract.chunk_lines(text, max_chars=200, overlap=2)
        self.assertTrue(all(len(chunk) <= 200 for chunk in chunks))
        self.assertGreater(len(chunks), 1)
        for before, after in zip(chunks, chunks[1:]):
            self.assertEqual(before.splitlines()[-2:], after.splitlines()[:2])
        self.assertEqual({line for chunk in chunks for line in chunk.splitlines()}, set(text.splitlines()))

    def test_a_line_longer_than_a_chunk_is_split(self):
        chunks = extract.chunk_lines("y" * 250, max_chars=100)
        self.assertEqual([len(c) for c in chunks], [100, 100, 50])

    def test_points_for_every_dollar_is_a_rate(self):
        self.assertTrue(extract.has_rates("Earn unlimited 1.5 points for every $1 you spend on everyday purchases."))
        self.assertTrue(extract.has_rates("You earn 2 miles per dollar on travel."))
        self.assertFalse(extract.has_rates("Call us about your points balance any time."))

    def test_only_chunks_that_could_state_a_rate_are_asked(self):
        self.assertTrue(extract.has_rates("Earn 3% back"))
        self.assertTrue(extract.has_rates("Get 2X points"))
        self.assertFalse(extract.has_rates("Menu\nContact us\nCall 1-800-555-0100"))


class FakeModel:
    """Answers each chunk with the next queued reply (the last repeats) and remembers what it was asked.
    A list reply is a list of rules; a dict is the whole reply."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.asked: list[list[dict]] = []

    def __call__(self, messages: list[dict]) -> str:
        self.asked.append(messages)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, list):
            reply = {"cardConditions": [], "rules": reply}
        return reply if isinstance(reply, str) else json.dumps(reply)


class ExtractCardTests(unittest.TestCase):
    def run_card(self, model, text=PAGE, card=CARD, **kwargs) -> dict:
        return extract_card(card, text, "hash1", model, "test-model", **kwargs)

    def test_keeps_valid_rules_and_lists_rejected_ones_with_reasons(self):
        made_up = rule(categories=["gas"], rate=4, quote="Earn 4% cash back on gas.")
        result = self.run_card(FakeModel([rule(), made_up]), follow_up=False)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([r["categories"] for r in result["rules"]], [["dining"]])
        self.assertEqual(result["rules"][0]["verified"], "page")
        self.assertEqual(result["rules"][0]["evidence"], {"quote": rule()["quote"], "url": CARD["sourceUrl"], "pageHash": "hash1"})
        self.assertEqual(len(result["rejected"]), 1)
        self.assertIn("not on the page", result["rejected"][0]["reason"])
        self.assertEqual((result["model"], result["promptVersion"], result["pageHash"]), ("test-model", extract.PROMPT_VERSION, "hash1"))

    def test_selection_requirements_and_dates_survive_into_the_rule(self):
        result = self.run_card(FakeModel([choice_rule(), rule(categories=["gas"], rate=5, quote=ROTATING, requires=["activation"],
                                                             validFrom="2026-10-01", validTo="2026-12-31")]))
        by_selection = {r["selection"]: r for r in result["rules"]}
        self.assertEqual((by_selection["choose"]["picks"], by_selection["choose"]["hasOtherChoices"]), (1, True))
        fixed = by_selection["fixed"]
        self.assertEqual((fixed["requires"], fixed["validFrom"], fixed["validTo"]), (["activation"], "2026-10-01", "2026-12-31"))

    def test_card_wide_conditions_are_kept_once_and_made_up_ones_are_dropped(self):
        reply = {"cardConditions": [WALLETS, "A sentence from nowhere."], "rules": [rule()]}
        result = self.run_card(FakeModel(reply), max_chars=150)
        self.assertEqual(result["cardConditions"], [WALLETS])
        self.assertEqual([r["cardCondition"] for r in result["rejected"] if "cardCondition" in r], ["A sentence from nowhere."] * len(result["rejected"]))
        self.assertTrue(all("not on the page" in r["reason"] for r in result["rejected"]))

    def test_conditions_are_kept_and_merged_across_chunks(self):
        with_condition = rule(categories=["groceries"], quote=EXCLUSION, conditions=[EXCLUSION])
        without = rule(categories=["groceries"], quote=EXCLUSION)
        result = self.run_card(FakeModel([without], [with_condition]), max_chars=150)
        grocery = [r for r in result["rules"] if r["categories"] == ["groceries"]]
        self.assertEqual([r["conditions"] for r in grocery], [[EXCLUSION]])

    def test_a_rule_with_a_made_up_condition_is_rejected_whole(self):
        result = self.run_card(FakeModel([rule(conditions=["Not on the page at all."])]))
        self.assertEqual((result["rules"], result["status"]), ([], "no-rules"))
        self.assertIn("condition", result["rejected"][0]["reason"])

    def test_a_fixed_rule_listing_several_categories_becomes_one_rule_each(self):
        grouped = rule(categories=["dining", "groceries"], quote=EXCLUSION, rate=3)
        result = self.run_card(FakeModel([grouped]), follow_up=False)
        self.assertEqual([r["categories"] for r in result["rules"]], [["dining"], ["groceries"]])
        self.assertEqual({r["evidence"]["quote"] for r in result["rules"]}, {EXCLUSION})

    def test_each_split_category_is_checked_on_its_own(self):
        grouped = rule(categories=["dining", "gas"], quote=EXCLUSION, rate=3)  # the quote never mentions gas
        result = self.run_card(FakeModel([grouped]), follow_up=False)
        self.assertEqual([r["categories"] for r in result["rules"]], [["dining"]])
        self.assertEqual([r["reason"] for r in result["rejected"]], ["quote doesn't mention gas"])

    def test_a_split_rule_keeps_only_the_conditions_about_each_category(self):
        about_groceries = "A supermarket, meat locker, freezer, dairy product store and specialty market. Excludes superstores like Walmart and Target."
        about_nothing = "Excludes superstores like Walmart and Target."
        grouped = rule(categories=["dining", "groceries", "streaming"], rate=3, conditions=[about_groceries, about_nothing])
        parts = {p["categories"][0]: p["conditions"] for p in extract.split_fixed(grouped)}
        self.assertEqual(parts["groceries"], [about_groceries, about_nothing])
        self.assertEqual(parts["dining"], [about_nothing])  # the supermarket sentence is not about dining
        self.assertEqual(parts["streaming"], [about_nothing])

    def test_choosing_every_listed_category_is_a_fixed_rule(self):
        everything = rule(categories=["dining", "groceries", "streaming"], selection="choose", picks=3, hasOtherChoices=True, quote=EXCLUSION, rate=3)
        parts = extract.split_fixed(everything)
        self.assertEqual([(p["categories"], p["selection"], p["picks"], p["hasOtherChoices"]) for p in parts],
                         [(["dining"], "fixed", None, False), (["groceries"], "fixed", None, False), (["streaming"], "fixed", None, False)])
        result = self.run_card(FakeModel([everything]))
        self.assertEqual([r["categories"] for r in result["rules"]], [["dining"], ["groceries"]])  # streaming isn't in that quote

    def test_a_real_choice_is_left_alone(self):
        real = choice_rule()  # picks 1 of 5
        self.assertEqual(extract.split_fixed(real), [real])
        top = rule(categories=["dining", "gas"], selection="top-spend", picks=1, quote=TOP, rate=5)
        self.assertEqual(extract.split_fixed(top), [top])
        for odd in (None, True, "3"):
            kept = rule(categories=["dining", "gas"], selection="choose", picks=odd)
            self.assertEqual(extract.split_fixed(kept), [kept])

    def test_only_fixed_rules_are_split(self):
        self.assertEqual(len(extract.split_fixed(choice_rule())), 1)
        self.assertEqual(len(extract.split_fixed(rule(categories=["dining"]))), 1)
        self.assertEqual(extract.split_fixed("not a rule"), ["not a rule"])
        self.assertEqual(extract.split_fixed(rule(categories="dining, gas"))[0]["categories"], "dining, gas")

    def test_the_prompt_names_the_card_and_carries_the_page(self):
        model = FakeModel([])
        self.run_card(model)
        system, user = model.asked[0][0]["content"], model.asked[0][1]["content"]
        self.assertIn('"Savor Rewards"', user)
        self.assertIn("Earn 5% cash back on hotels", user)
        for word in ("choose", "top-spend", "paysWith", "merchants", "validFrom", "cardConditions", "preferred-rewards-tier", "tier:"):
            self.assertIn(word, system)

    def test_everything_that_is_the_same_for_every_card_is_the_system_message_so_servers_can_cache_it(self):
        # LM Studio keeps its cache at message ends: instructions in the user message beside the card were read again
        # on every call.
        a = extract.build_messages(CARD, "Earn 3% on dining.")
        b = extract.build_messages({**CARD, "name": "Another Card", "issuer": "Other Bank", "rewardKind": "points"}, "Earn 2X on gas.")
        self.assertEqual(a[0], b[0])
        self.assertGreater(len(a[0]["content"]), 3000)  # all the rules
        self.assertNotIn("Savor", a[0]["content"])
        self.assertLess(len(a[1]["content"]), 200)  # only the card line and the page text
        self.assertTrue(a[1]["content"].index('"Savor Rewards"') < a[1]["content"].index("Earn 3% on dining."))

    def test_the_same_rule_from_several_chunks_is_kept_once(self):
        model = FakeModel([rule()])
        result = self.run_card(model, max_chars=120)
        self.assertGreater(len(model.asked), 1)
        self.assertEqual(len(result["rules"]), 1)

    def test_a_page_that_does_not_name_the_card_gets_no_rules_and_no_questions(self):
        model = FakeModel([rule()])
        result = self.run_card(model, text=PAGE.replace("Savor", "Other"))
        self.assertEqual((result["status"], result["rules"]), ("wrong-page", []))
        self.assertEqual(model.asked, [])

    def test_a_page_with_no_rate_is_not_sent_to_the_model(self):
        model = FakeModel([rule()])
        result = self.run_card(model, text="Savor Rewards\nContact us\nMenu")
        self.assertEqual((result["status"], model.asked), ("no-rules", []))

    def test_a_model_that_finds_nothing_is_no_rules(self):
        self.assertEqual(self.run_card(FakeModel([]))["status"], "no-rules")

    def test_bad_json_is_retried_once_then_the_card_fails(self):
        retried = FakeModel("not json", [rule()])
        self.assertEqual(self.run_card(retried, follow_up=False)["status"], "ok")
        self.assertEqual(len(retried.asked), 2)

        broken = FakeModel("not json")
        result = self.run_card(broken, follow_up=False)
        self.assertEqual((result["status"], len(broken.asked)), ("failed", 2))

    def test_a_failed_card_says_why(self):
        result = self.run_card(FakeModel("I found some rates:"))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(result["errors"]), 1)  # the same error twice is told once
        self.assertIn("I found some rates:", result["errors"][0])
        self.assertIn("characters and began", result["errors"][0])

        refused = self.run_card(FakeModel(OSError("LM Studio answered HTTP 400: bad schema")))
        self.assertEqual(refused["errors"], ["OSError: LM Studio answered HTTP 400: bad schema"])

    def test_an_unreachable_model_fails_the_card(self):
        self.assertEqual(self.run_card(FakeModel(OSError("refused")))["status"], "failed")

    def test_fenced_replies_are_read(self):
        reply = "```json\n" + json.dumps({"cardConditions": [], "rules": [rule()]}) + "\n```"
        self.assertEqual(len(self.run_card(FakeModel(reply))["rules"]), 1)

    def test_wrong_shape_replies_are_failures(self):
        for reply in ('["x"]', '{"rules": "none"}', "{}", '{"rules": [], "cardConditions": "none"}'):
            self.assertEqual(self.run_card(FakeModel(reply))["status"], "failed", reply)

    def test_a_reply_without_card_conditions_is_still_read(self):
        self.assertEqual(len(self.run_card(FakeModel(json.dumps({"rules": [rule()]})))["rules"]), 1)


DISCOVER_IT = {"id": "discover-discover-it", "name": "Discover It", "issuer": "Discover", "rewardKind": "cashback",
               "sourceUrl": "https://x.test/discover"}
BASE = "Plus, earn 1% cash back on all other purchases."
MILES = "Earn 1.5x miles on every dollar of every purchase — from hotels to groceries and online shopping."
CHROME = "Earn 2% cash back at gas stations and restaurants on up to $1,000 in combined purchases each quarter, automatically."
# Discover's card list: one page, a section per card, and the same sentences under several of them.
DISCOVER_PAGE = "\n".join([
    "Compare Discover credit cards to find the perfect fit",
    "Discover it Cash Back Credit Card", "Check My Eligibility Apply Now", DISCOVER, BASE, "No annual fee", "Read More",
    "Discover it Miles Credit Card", "Check My Eligibility Apply Now", MILES, "No annual fee", "Read More",
    "Discover it Chrome Gas & Restaurants Credit Card", "Check My Eligibility Apply Now", CHROME, BASE, "No annual fee",
    "NHL® Discover it Credit Card", DISCOVER, BASE,
    *["Unlimited Discover Match"] * 12,
    "Discover it Miles for Good Credit", MILES,  # not a heading, so in no card's section
])


class OtherCardsTests(unittest.TestCase):
    """A page can describe several cards. A rate is kept only if the page states it for this card."""

    def test_a_rate_only_in_another_cards_section_is_rejected(self):
        reply = [
            rule(categories=[], selection="rotating", rate=5, quote=DISCOVER, requires=["activation"]),
            rule(categories=["everything-else"], rate=1, quote=BASE),
            rule(categories=["everything-else"], rate=1.5, unit="per-dollar", quote=MILES),
            rule(categories=["gas"], rate=2, quote=CHROME, capAmount=1000, capPeriod="quarter"),
        ]
        result = extract_card(DISCOVER_IT, DISCOVER_PAGE, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual([(r["selection"], r["rate"]) for r in result["rules"]], [("fixed", 1), ("rotating", 5)])
        reasons = {r["rule"]["quote"]: r["reason"] for r in result["rejected"]}
        self.assertEqual(set(reasons), {MILES, CHROME})
        self.assertIn("another card's section (Discover it Miles", reasons[MILES])
        self.assertIn("another card's section (Discover it Chrome Gas & Restaurants", reasons[CHROME])

    def test_a_quote_that_names_another_card_is_rejected_wherever_it_sits(self):
        named = "Ask about the Discover it Miles Card: earn 1.5x miles on every purchase."
        page = DISCOVER_PAGE.replace(BASE, BASE + "\n" + named, 1)  # in this card's own section
        reply = [rule(categories=["everything-else"], rate=1.5, unit="per-dollar", quote=named)]
        result = extract_card(DISCOVER_IT, page, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual(result["rules"], [])
        self.assertEqual([r["reason"] for r in result["rejected"]], ["the quote names another card (Discover it Miles Card)"])

    def test_a_footnote_belongs_to_the_cards_whose_sections_point_to_it(self):
        chrome_terms = "You will earn 2% cash back on your first $1000 in combined purchases at gas stations and restaurants each calendar quarter."
        own_terms = "You will earn 5% cash back on up to $1,500 in purchases at different places each quarter when you activate."
        page = "\n".join([
            DISCOVER_PAGE.replace(CHROME, CHROME + " 2").replace(DISCOVER, DISCOVER + " 1", 1),  # markers in the sections
            "Footnote 1:", own_terms, "Footnote 2:", "2% Cash Back at gas and restaurants: " + chrome_terms,
        ])
        reply = [rule(categories=["gas"], rate=2, quote=chrome_terms, capAmount=1000, capPeriod="quarter"),
                 rule(categories=[], selection="rotating", rate=5, quote=own_terms, capAmount=1500, capPeriod="quarter", requires=["activation"])]
        result = extract_card(DISCOVER_IT, page, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual([(r["rate"], r["capAmount"]) for r in result["rules"]], [(5, 1500)])
        self.assertEqual([r["reason"] for r in result["rejected"]],
                         ["the quote is in another card's section (Discover it Chrome Gas & Restaurants Credit Card)"])

    def test_another_cards_rates_are_not_asked_about_again_or_missed(self):
        model = FakeModel([rule(categories=[], selection="rotating", rate=5, quote=DISCOVER, requires=["activation"]),
                           rule(categories=["everything-else"], rate=1, quote=BASE)])
        result = extract_card(DISCOVER_IT, DISCOVER_PAGE, "h", model, "m")
        self.assertEqual((len(model.asked), result["followUps"]), (1, 0))  # the chunk only, no follow-up on miles or Chrome
        self.assertEqual(result["warnings"], [])

    def test_a_rate_in_the_unit_this_card_does_not_earn_is_another_cards(self):
        # Business Advantage Travel Rewards (points) carries a calculator for all three Business Advantage cards, its
        # sections under no heading: Customized Cash's percents are not this card's rates.
        card = {**CARD, "id": "boa-btr", "name": "Business Advantage Travel Rewards", "issuer": "Bank of America", "rewardKind": "points"}
        dining, base = "Earn 2.00% on dining purchases.", "Earn 1.00% on all other purchases."
        page = "\n".join(["Business Advantage Travel Rewards World Mastercard® Credit Card", BOA_PLUS_ANY, *BOA_TABLE,
                          "Change card", "Business Advantage Customized Cash Rewards Mastercard® credit card", dining, base])
        model = FakeModel([rule(categories=["everything-else"], rate=1.5, unit="per-dollar", quote=BOA_PLUS_ANY),
                           rule(categories=["travel"], rate=3, unit="per-dollar", quote=BOA_PLUS_ANY),
                           rule(categories=["dining"], rate=2, quote=dining)])
        result = extract_card(card, page, "h", model, "m")
        self.assertEqual(sorted(r["rate"] for r in result["rules"]), [1.5, 3])
        self.assertEqual([r["rule"]["quote"] for r in result["rejected"]], [dining])
        self.assertIn("another card's", result["rejected"][0]["reason"])
        self.assertEqual((result["followUps"], result["warnings"]), (0, []))  # nor is 1% on all other purchases missed

    def test_a_card_whose_page_states_its_rates_in_the_other_unit_keeps_them(self):
        # Chase's Freedom cards earn points but say "cash back"; Citi's cash-back cards say "5 points per $1".
        card = {**CARD, "id": "chase-freedom", "name": "Freedom Flex", "issuer": "Chase", "rewardKind": "points"}
        dining, base = "Earn 3% cash back on dining at restaurants.", "Earn 1% cash back on all other purchases."
        page = "\n".join(["Chase Freedom Flex Credit Card", dining, base])
        reply = [rule(rate=3, quote=dining), rule(categories=["everything-else"], rate=1, quote=base)]
        result = extract_card(card, page, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual((len(result["rules"]), result["rejected"]), (2, []))

    def test_title_case_navigation_is_not_a_card_name(self):
        # A quote that swept up the menu ("Manage Your Credit Card") names no card.
        menu = "Discover Deals Manage Your Credit Card Earn 1% cash back on all other purchases."
        page = DISCOVER_PAGE.replace(BASE, BASE + "\n" + menu, 1)
        reply = [rule(categories=["everything-else"], rate=1, quote=menu)]
        result = extract_card(DISCOVER_IT, page, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual((len(result["rules"]), result["rejected"]), (1, []))

    def test_a_shorter_name_for_this_card_is_not_another_card(self):
        card = {**DISCOVER_IT, "name": "IHG Traveler", "issuer": "Chase"}
        own, premier = "Earn 2 points per $1 spent on all other purchases.", "Earn 3 points per $1 spent on all other purchases."
        page = "\n".join([
            "IHG One Rewards Traveler Credit Card", "Apply now",
            "Why the IHG One Rewards Credit Card", own,  # the page's short name for this card
            "IHG One Rewards Premier Credit Card", premier,  # a sibling: Traveler with Premier in its place
        ])
        reply = [rule(categories=["everything-else"], rate=r, unit="per-dollar", quote=q) for r, q in ((2, own), (3, premier))]
        result = extract_card(card, page, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual([r["rate"] for r in result["rules"]], [2])
        self.assertEqual([r["rule"]["quote"] for r in result["rejected"]], [premier])

    def test_a_page_that_never_names_this_card_exactly_cannot_tell_its_cards_apart(self):
        # CardPin calls it "Breeze"; Barclays only ever says "Breeze Easy Visa". Nothing is rejected for that.
        card = {**DISCOVER_IT, "name": "Breeze", "issuer": "Barclays"}
        quote = "Earn 1 point for every $1 spent on all other purchases with the Breeze Easy Visa Credit Card."
        page = "Breeze Easy Visa Credit Card\n" + quote
        reply = [rule(categories=["everything-else"], rate=1, unit="per-dollar", quote=quote)]
        result = extract_card(card, page, "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual((len(result["rules"]), result["rejected"]), (1, []))


class QuoteRepairTests(unittest.TestCase):
    """A quote that skips a heading in a tile is the page's own words with the heading put back (repair_quote)."""

    TILES = "\n".join([
        "Gold Card", "3X", "POINTS", "On Flights & Pre-Paid Hotels\u2021", "Booked on AmexTravel.com.\u2021",
        "1X", "POINTS", "On All Other Eligible Purchases", "Made using the Gold Card.\u2021",
        "Categories Eligible to Earn 4X Points",
        "Earn 4X Membership Rewards\u00ae points on the top 2 categories where your business spends the most each billing cycle from 6 categories:",
        "Purchases at restaurants", "Purchases at gas stations",
    ])
    GOLD = {**CARD, "name": "Gold Card"}

    def reply(self, *rules):
        return lambda messages: json.dumps({"cardConditions": [], "rules": list(rules)})

    def test_the_page_words_replace_a_quote_that_left_out_the_heading(self):
        repaired = extract.repair_quote("3X POINTS Booked on AmexTravel.com.\u2021", self.TILES)
        self.assertEqual(repaired, "3X\nPOINTS\nOn Flights & Pre-Paid Hotels\u2021\nBooked on AmexTravel.com.\u2021")
        self.assertIn(normalize(repaired), normalize(self.TILES))

    def test_a_quote_that_is_not_the_pages_is_not_repaired(self):
        self.assertIsNone(extract.repair_quote("3X POINTS Booked on Expedia.com.", self.TILES))  # a word the page lacks
        self.assertIsNone(extract.repair_quote("3X Booked", self.TILES))  # too short to say anything
        self.assertIsNone(extract.repair_quote("Booked on AmexTravel.com. 3X", self.TILES))  # out of order
        far = "3X\n" + "Filler line.\n" * 8 + "Booked on AmexTravel.com."
        self.assertIsNone(extract.repair_quote("3X Booked on AmexTravel.com.", far))  # too far apart

    def test_a_tile_the_model_shortened_is_accepted_with_the_pages_words_as_its_quote(self):
        travel = rule(categories=["travel"], rate=3, unit="per-dollar", requires=["issuer-booking"], quote="3X POINTS Booked on AmexTravel.com.\u2021")
        base = rule(categories=["everything-else"], rate=1, unit="per-dollar", quote="1X POINTS Made using the Gold Card.\u2021")
        result = extract_card(self.GOLD, self.TILES, "h", self.reply(travel, base), "m", follow_up=False)
        self.assertEqual(result["rejected"], [])
        quotes = {r["categories"][0]: r["evidence"]["quote"] for r in result["rules"]}
        self.assertEqual(quotes["travel"], "3X\nPOINTS\nOn Flights & Pre-Paid Hotels\u2021\nBooked on AmexTravel.com.\u2021")
        self.assertIn("On All Other Eligible Purchases", quotes["everything-else"])

    def test_flights_and_hotels_together_are_travel(self):
        self.assertTrue(extract._category_fits("travel", normalize("3x points on flights & pre-paid hotels")))
        self.assertFalse(extract._category_fits("travel", normalize("3x points on flights")))

    def test_the_top_n_categories_of_a_list_are_a_top_spend_rule(self):
        mislabeled = rule(categories=["dining"], rate=4, unit="per-dollar", quote=self.TILES.splitlines()[10])
        result = extract_card(self.GOLD, self.TILES, "h", self.reply(mislabeled), "m", follow_up=False)
        (top,) = result["rules"]
        self.assertEqual((top["selection"], top["picks"], top["categories"], top["hasOtherChoices"]), ("top-spend", 2, ["dining"], True))

    def test_a_quote_that_says_who_chooses_is_left_as_it_was(self):
        chosen = rule(categories=["dining"], rate=3, quote=CHOICE)
        self.assertEqual(extract._retype_top_spend(chosen), chosen)

    def test_rejected_proposals_are_checked_again_without_the_model(self):
        shortened = rule(categories=["travel"], rate=3, unit="per-dollar", requires=["issuer-booking"], quote="3X POINTS Booked on AmexTravel.com.\u2021")
        candidate = {**extract._empty_candidate(self.GOLD, "m", "11", "h", "no-rules"), "rejected": [{"rule": shortened, "reason": "old"}, {"cardCondition": "x", "reason": "y"}]}
        self.assertEqual(extract.recheck_rejected(self.GOLD, candidate, self.TILES), 1)
        self.assertEqual((len(candidate["rules"]), candidate["status"]), (1, "ok"))
        self.assertEqual(candidate["rejected"], [{"cardCondition": "x", "reason": "y"}])
        self.assertEqual(extract.recheck_rejected(self.GOLD, candidate, self.TILES), 0)


class ListedCategoriesTests(unittest.TestCase):
    """A rule over "N categories" reads its categories and cap from the page (read_list)."""

    PAGE = "\n".join([
        "Gold Card",
        "Earn 4X Membership Rewards\u00ae points on the top 2 categories where your business spends the most each billing cycle from 6 categories:",
        "Purchases at U.S. media providers for advertising in select media (online, TV, radio)**",
        "U.S. purchases made from electronic goods retailers and software & cloud system providers",
        "U.S. purchases at restaurants, including takeout and delivery",
        "U.S. purchases at gas stations",
        "Transit purchases including trains, taxicabs, rideshare services, ferries, tolls, parking, buses, and subways",
        "Monthly wireless telephone service charges made directly from a wireless telephone service provider in the U.S.**",
        "While your top 2 categories may change each billing cycle based on where your business spent the most, you will earn 4X points on the first $150,000 in combined purchases from these categories each calendar year (then 1X thereafter). Only the top 2 categories from this list each billing cycle will count towards the $150,000 cap.\u2021",
    ])
    GOLD = {**CARD, "name": "Gold Card"}

    def proposal(self):
        return rule(categories=["phone-internet"], selection="top-spend", picks=2, hasOtherChoices=True, rate=4, unit="per-dollar",
                    quote=self.PAGE.splitlines()[1])

    def test_the_lines_under_the_quote_give_the_categories_and_the_next_paragraph_the_cap(self):
        page_norm = normalize(self.PAGE)
        read = extract.read_list(self.proposal(), self.PAGE, page_norm, {})
        self.assertEqual(read["categories"], ["dining", "gas", "transit", "phone-internet"])
        self.assertEqual((read["hasOtherChoices"], read["capAmount"], read["capPeriod"]), (True, 150000.0, "year"))
        self.assertTrue(read["quote"].startswith("While your top 2 categories"))
        self.assertIsNone(validate_rule(read, page_norm))

    def test_an_example_in_parentheses_is_not_a_category(self):
        read = extract.read_list(self.proposal(), self.PAGE, normalize(self.PAGE), {})
        self.assertNotIn("online-shopping", read["categories"])  # "advertising ... (online, TV, radio)"

    def test_every_listed_line_named_means_nothing_else_is_on_offer(self):
        page = "Gold Card\nEarn 3% cash back on the top 2 categories each billing cycle from 3 categories:\nGas stations\nRestaurants\nGrocery stores"
        proposal = rule(categories=["gas"], selection="top-spend", picks=2, hasOtherChoices=True, quote=page.splitlines()[1])
        read = extract.read_list(proposal, page, normalize(page), {})
        self.assertEqual((read["categories"], read["hasOtherChoices"], read["capAmount"]), (["gas", "dining", "groceries"], False, None))

    def test_a_rule_that_is_not_a_list_is_left_alone(self):
        fixed = rule()
        self.assertEqual(extract.read_list(fixed, self.PAGE, normalize(self.PAGE), {}), fixed)
        no_list = rule(selection="top-spend", picks=1, categories=["gas", "dining"], hasOtherChoices=False, quote=TOP)
        self.assertEqual(extract.read_list(no_list, PAGE, PAGE_NORM, {}), no_list)

    def test_a_saved_rule_with_too_few_categories_is_read_again_without_the_model(self):
        stored = extract.candidate_rule(self.proposal(), "https://x.test/gold", "h", "page")
        stored["capUnknown"] = True
        candidate = {**extract._empty_candidate(self.GOLD, "m", "11", "h", "ok"), "rules": [stored]}
        self.assertEqual(extract.recheck_rejected(self.GOLD, candidate, self.PAGE), 1)
        (read,) = candidate["rules"]
        self.assertEqual((read["categories"], read["capAmount"], read["capUnknown"]), (["dining", "gas", "transit", "phone-internet"], 150000.0, False))
        self.assertEqual(extract.recheck_rejected(self.GOLD, candidate, self.PAGE), 0)


class RedirectedPageTests(unittest.TestCase):
    ENTRY = {"url": "https://x.test/cards/card/savor/", "finalUrl": "https://x.test/cards/"}

    def test_a_card_whose_page_is_a_listing_is_wrong_page_and_the_model_is_not_asked(self):
        candidate = extract.redirected_candidate(CARD, self.ENTRY, "h", "m")
        self.assertEqual((candidate["status"], candidate["rules"]), ("wrong-page", []))
        self.assertIn("https://x.test/cards/", candidate["note"])
        self.assertIsNone(extract.redirected_candidate(CARD, {"url": "https://x.test/a/", "finalUrl": "https://x.test/a/"}, "h", "m"))

    def test_an_extraction_made_before_it_was_known_is_redone_and_then_stays_done(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            old = {"status": "ok", "pageHash": "h", "model": "m", "promptVersion": extract.PROMPT_VERSION}
            fetch.write_json(path, old)
            self.assertTrue(extract.up_to_date(path, {"hash": "h"}))
            self.assertFalse(extract.up_to_date(path, {**self.ENTRY, "hash": "h"}))  # its rules were another card's
            fetch.write_json(path, extract.redirected_candidate(CARD, self.ENTRY, "h", "other-model"))
            self.assertTrue(extract.up_to_date(path, {**self.ENTRY, "hash": "h"}))


class OutOfDateTests(unittest.TestCase):
    """A card is extracted again only when the text a model reads of its pages changed: not for the rest of the page,
    and not for a new model or prompt, which a person asks for by redoing cards."""

    PAGE = "Home\nCards\nHelp\nSavor Rewards\nEarn 3% cash back on dining.\nEarn 1% cash back on all other purchases."

    def setUp(self) -> None:
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache, self.asked, self.state = Path(tmp.name), [], {}
        (self.cache / CARD["id"]).mkdir()

    def save_page(self, text: str) -> None:
        (self.cache / CARD["id"] / "latest.txt").write_text(text)
        self.state[CARD["id"]] = {"hash": fetch.text_hash(text), "readingHash": fetch.text_reading_hash(text)}

    def run_cards(self, model: str = "m") -> int:
        """Extract the card unless it is up to date; how many times the model was asked."""
        def urlopen(request, timeout):
            self.asked.append(model)
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps({"cardConditions": [], "rules": []})}}],
                                          "usage": {}}).encode())
        before = len(self.asked)
        extract.process_cards([CARD], state=self.state, client=extract.ChatServer("http://x", model, urlopen=urlopen),
                              chunk_chars=12000, force=False, cache=self.cache, candidates=self.cache / "c", emit=lambda event: None,
                              follow_up=False)
        return len(self.asked) - before

    def candidate(self) -> dict:
        return json.loads((self.cache / "c" / f"{CARD['id']}.json").read_text())

    def test_only_a_change_to_what_the_model_reads_makes_a_card_out_of_date(self):
        self.save_page(self.PAGE)
        self.assertGreater(self.run_cards(), 0)
        self.assertEqual(self.run_cards(), 0)
        self.save_page(self.PAGE.replace("Home", "Start"))  # the menu changed
        self.assertEqual(self.run_cards(), 0)
        self.assertEqual(self.run_cards(model="newer"), 0)  # a new model is no reason
        self.save_page(self.PAGE.replace("3%", "4%"))
        self.assertGreater(self.run_cards(), 0)

    def test_an_extraction_from_before_readings_were_kept_stays_current_while_its_page_does(self):
        self.save_page(self.PAGE)
        entry = self.state[CARD["id"]]
        fetch.write_json(self.cache / "c" / f"{CARD['id']}.json", {"status": "ok", "pageHash": entry["hash"], "model": "m", "promptVersion": "1"})
        self.assertEqual(self.run_cards(), 0)
        self.assertEqual(self.candidate()["readingHash"], entry["readingHash"])  # noted, so a later menu change isn't a change
        self.save_page(self.PAGE.replace("Home", "Start"))
        self.assertEqual(self.run_cards(), 0)

    def test_an_extraction_from_before_readings_were_kept_whose_page_changed_is_out_of_date(self):
        self.save_page(self.PAGE)
        fetch.write_json(self.cache / "c" / f"{CARD['id']}.json", {"status": "ok", "pageHash": "older", "model": "m", "promptVersion": "1"})
        self.assertGreater(self.run_cards(), 0)
        self.assertEqual(self.candidate()["readingHash"], self.state[CARD["id"]]["readingHash"])

    def test_a_redirected_card_stays_done_when_only_the_listings_menu_changes(self):
        self.save_page(self.PAGE)
        redirect = {"url": "https://x.test/cards/card/savor/", "finalUrl": "https://x.test/cards/"}
        self.state[CARD["id"]].update(redirect)
        self.run_cards()
        self.assertEqual(self.candidate()["status"], "wrong-page")
        self.save_page(self.PAGE.replace("Home", "Start"))
        self.state[CARD["id"]].update(redirect)
        self.assertTrue(extract.up_to_date(self.cache / "c" / f"{CARD['id']}.json", self.state[CARD["id"]]))

    def test_a_failed_extraction_is_to_do_again_but_not_out_of_date(self):
        self.save_page(self.PAGE)
        self.run_cards()
        entry = self.state[CARD["id"]]
        self.assertFalse(extract.out_of_date(self.candidate(), entry))
        self.assertFalse(extract.out_of_date({**self.candidate(), "status": "failed"}, entry))
        self.assertTrue(extract.out_of_date({**self.candidate(), "readingHash": "older"}, entry))
        self.assertFalse(extract.out_of_date(None, entry))  # never extracted: that is not being out of date

    def test_readings_are_noted_on_old_extractions_before_their_pages_change(self):
        self.save_page(self.PAGE)
        entry = self.state[CARD["id"]]
        reading = entry.pop("readingHash")  # fetched, and extracted, before readings were kept
        path = self.cache / "c" / f"{CARD['id']}.json"
        fetch.write_json(path, {"status": "ok", "pageHash": entry["hash"], "model": "m", "promptVersion": "1"})
        self.assertEqual(extract.note_readings([CARD], self.state, self.cache, self.cache / "c"), 1)
        self.assertEqual(self.candidate()["readingHash"], reading)
        self.save_page(self.PAGE.replace("Home", "Start"))  # then the menu changed
        self.assertTrue(extract.up_to_date(path, self.state[CARD["id"]]))
        self.assertEqual(extract.note_readings([CARD], self.state, self.cache, self.cache / "c"), 0)

    def test_a_failed_extraction_is_tried_again(self):
        self.save_page(self.PAGE)
        self.run_cards()
        fetch.write_json(self.cache / "c" / f"{CARD['id']}.json", {**self.candidate(), "status": "failed"})
        self.assertGreater(self.run_cards(), 0)


class VouchedRuleTests(unittest.TestCase):
    def test_a_vouched_rule_only_needs_its_shape(self):
        said = rule(categories=["travel"], rate=3, quote="Earn 5% cash back on dining.")  # the quote doesn't say it
        self.assertIn("not in the quote", validate_rule(said, None))
        self.assertIsNone(validate_rule(said, None, vouched=True))
        self.assertIn("one category", validate_rule(rule(categories=["travel", "dining"]), None, vouched=True))
        self.assertIn("not a date", validate_rule(rule(validFrom="soon"), None, vouched=True))


class StatsTests(unittest.TestCase):
    def test_calls_are_totalled_including_what_a_server_leaves_out(self):
        calls = [
            {"seconds": 2.04, "usage": {"prompt_tokens": 100, "completion_tokens": 40, "prompt_tokens_details": {"cached_tokens": 60},
                                         "completion_tokens_details": {"reasoning_tokens": 25}}},
            {"seconds": 1.0, "usage": {"prompt_tokens": 50, "completion_tokens": 10}},
            {"seconds": 0.5},  # a call that failed before the server reported anything
        ]
        self.assertEqual(extract.summarize_calls(calls), {
            "calls": 3, "seconds": 3.5, "promptTokens": 150, "cachedTokens": 60, "replyTokens": 50, "reasoningTokens": 25})
        self.assertEqual(extract.summarize_calls([])["calls"], 0)

    def test_a_processed_card_carries_its_stats(self):
        import tempfile
        from pathlib import Path
        server = extract.ChatServer("http://x", "m", urlopen=lambda request, timeout: io.BytesIO(json.dumps({
            "choices": [{"message": {"content": json.dumps({"cardConditions": [], "rules": []})}}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 7, "prompt_tokens_details": {"cached_tokens": 80}}}).encode()))
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / CARD["id"]).mkdir()
            (cache / CARD["id"] / "latest.txt").write_text("Savor Rewards\nAPR 3% on purchases.")
            events = []
            extract.process_cards([CARD], state={CARD["id"]: {"hash": "h"}}, client=server, chunk_chars=12000, force=True,
                                  cache=cache, candidates=cache / "c", emit=events.append)
            saved = json.loads((cache / "c" / f"{CARD['id']}.json").read_text())
        self.assertEqual((saved["stats"]["calls"], saved["stats"]["promptTokens"], saved["stats"]["cachedTokens"]), (1, 90, 80))
        self.assertEqual(events[-1]["stats"], saved["stats"])

    def calendar_card_run(self, cache, state: dict, replies: list[dict]) -> list[dict]:
        """One extraction of a card with a calendar page. The model is asked only if the card needs it."""
        def urlopen(request, timeout):
            replies.append({})
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps({"cardConditions": [], "rules": [
                rule(categories=[], selection="rotating", rate=5, quote=self.ROTATING)]})}}], "usage": {}}).encode())
        events = []
        extract.process_cards([self.CALENDAR_CARD], state=state, client=extract.ChatServer("http://x", "m", urlopen=urlopen),
                              chunk_chars=12000, force=False, cache=cache, candidates=cache / "c", emit=events.append, follow_up=False)
        return events

    ROTATING = "Earn 5% cash back at different places you shop each quarter when you activate."
    CALENDAR_CARD = {**CARD, "calendarUrl": "https://x.test/calendar"}

    def test_a_card_is_read_with_its_saved_calendar_page_and_again_when_that_page_changes(self):
        import tempfile
        from datetime import date
        from pathlib import Path
        year = date.today().year + 1
        sentence = f"Earn 5% Cashback Bonus at Restaurants, now to December 31, {year}, on up to $1,500 in purchases."
        with tempfile.TemporaryDirectory() as tmp:
            cache, asked = Path(tmp), []
            (cache / CARD["id"]).mkdir()
            (cache / CARD["id"] / "latest.txt").write_text(f"Savor Rewards\n{self.ROTATING}")
            (cache / CARD["id"] / "calendar.txt").write_text(sentence)
            state = {CARD["id"]: {"hash": "h", "calendarHash": "one"}}
            self.calendar_card_run(cache, state, asked)
            saved = json.loads((cache / "c" / f"{CARD['id']}.json").read_text())
            self.assertEqual([r["validTo"] for r in saved["rules"] if r["validFrom"]], [f"{year}-12-31"])
            self.assertEqual(saved["pageHash"], fetch.pages_hash(state[CARD["id"]]))
            self.assertEqual(len(asked), 1)

            self.calendar_card_run(cache, state, asked)
            self.assertEqual(len(asked), 1)  # nothing changed: up to date

            state[CARD["id"]]["calendarHash"] = "two"
            self.calendar_card_run(cache, state, asked)
            self.assertEqual(len(asked), 2)  # the card's page is the same, its calendar page isn't

    def test_a_card_whose_calendar_text_is_not_saved_has_no_page_to_read_yet(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / CARD["id"]).mkdir()
            (cache / CARD["id"] / "latest.txt").write_text("Savor Rewards")
            state = {CARD["id"]: {"hash": "h", "calendarHash": "one"}}
            self.assertFalse(extract.has_page(self.CALENDAR_CARD, state, cache))  # or it would be read with no quarters, as up to date
            (cache / CARD["id"] / "calendar.txt").write_text("saved")
            self.assertTrue(extract.has_page(self.CALENDAR_CARD, state, cache))


class PaidWithAndMerchantsTests(unittest.TestCase):
    PAYPAL = "You will continue to earn 3% cash back on eligible online purchases made through PayPal and 1.5% cash back on all other eligible purchases."
    AMAZON = "Earn 5% back at Amazon.com and Whole Foods Market."

    def check(self, quote, **overrides):
        return validate_rule(rule(quote=quote, **overrides), normalize(quote))

    def test_a_rate_for_a_way_of_paying_needs_no_category(self):
        self.assertIsNone(self.check(self.PAYPAL, categories=[], paysWith="PayPal"))

    def test_a_rate_at_named_merchants_needs_no_category(self):
        self.assertIsNone(self.check(self.AMAZON, categories=[], rate=5, merchants=["Amazon", "Whole Foods Market"]))

    def test_a_category_can_also_need_a_way_of_paying(self):
        self.assertIsNone(self.check("Earn 3% on dining with Apple Pay.", paysWith="Apple Pay"))

    def test_a_fixed_rule_still_needs_something_to_apply_to(self):
        self.assertIn("categories must be", self.check(self.PAYPAL, categories=[]))

    def test_the_way_of_paying_must_be_said_in_the_quote_or_a_condition(self):
        self.assertIn("paysWith Venmo", self.check(self.PAYPAL, categories=[], paysWith="Venmo"))
        self.assertIsNone(validate_rule(rule(quote=APPLE, categories=[], rate=2, paysWith="Venmo", conditions=["Pay with Venmo."]),
                                        normalize(APPLE + " Pay with Venmo.")))

    def test_every_merchant_must_be_in_the_quote_or_a_condition(self):
        self.assertIn("merchant Target", self.check(self.AMAZON, categories=[], rate=5, merchants=["Amazon", "Target"]))

    def test_bad_values_are_refused(self):
        for bad in ("", "  ", 3, True):
            self.assertIn("paysWith must be", self.check(self.PAYPAL, categories=[], paysWith=bad), bad)
        for bad in ("Amazon", [""], [3], ["Amazon", "Amazon"]):
            self.assertIn("merchants must be", self.check(self.AMAZON, categories=[], rate=5, merchants=bad), bad)

    def test_a_rate_for_any_purchase_paid_one_way_is_not_the_base_rate(self):
        proposal = rule(categories=["everything-else"], quote=self.PAYPAL, paysWith="PayPal")
        self.assertEqual([p["categories"] for p in extract.split_fixed(proposal)], [[]])

    def test_a_rule_with_no_category_is_not_filled_in_when_it_has_a_way_of_paying_or_merchants(self):
        self.assertEqual([p["categories"] for p in extract.split_fixed(rule(categories=[], quote=self.PAYPAL, paysWith="PayPal"))], [[]])
        self.assertEqual([p["categories"] for p in extract.split_fixed(rule(categories=[], rate=5, quote=self.AMAZON, merchants=["Amazon"]))], [[]])

    def test_a_candidate_keeps_them(self):
        kept = extract.candidate_rule(rule(categories=[], quote=self.PAYPAL, paysWith="PayPal", merchants=["Etsy"]), "u", "h", "page")
        self.assertEqual((kept["paysWith"], kept["merchants"], kept["needs"]), ("PayPal", ["Etsy"], []))

    def test_a_rule_without_them_says_so(self):
        kept = extract.candidate_rule(rule(), "u", "h", "page")
        self.assertEqual((kept["paysWith"], kept["merchants"], kept["needs"]), (None, [], []))

    def test_the_same_rate_paid_two_ways_or_at_two_merchants_is_two_rules(self):
        quote = "Earn 3% with PayPal, 3% with Venmo, 3% at Amazon and 3% at Target."
        reply = [rule(categories=[], quote=quote, paysWith="PayPal"), rule(categories=[], quote=quote, paysWith="Venmo"),
                 rule(categories=[], quote=quote, merchants=["Amazon"]), rule(categories=[], quote=quote, merchants=["Target"])]
        result = extract_card(CARD, f"{PAGE}\n{quote}", "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual(len(result["rules"]), 4)

    def test_a_category_paid_one_way_gives_way_to_the_same_rate_for_any_purchase_paid_that_way(self):
        narrow = "Earn 3% on online purchases made through PayPal."
        wide = "Earn 3% when you checkout with PayPal."
        reply = [rule(categories=["online-shopping"], quote=narrow, paysWith="PayPal"), rule(categories=[], quote=wide, paysWith="PayPal")]
        result = extract_card(CARD, f"{PAGE}\n{narrow}\n{wide}", "h", FakeModel(reply), "m", follow_up=False)
        self.assertEqual([(r["categories"], r["evidence"]["quote"]) for r in result["rules"] if r["paysWith"]], [([], wide)])

    def test_a_category_paid_one_way_stays_beside_another_rate_or_way_of_paying(self):
        def paid(categories, rate, way):
            return extract.candidate_rule(rule(categories=categories, rate=rate, paysWith=way), "u", "h", "page")
        rules = [paid(["dining"], 3, "PayPal"), paid([], 2, "PayPal"), paid([], 3, "Venmo")]
        self.assertEqual(extract.without_covered(rules), rules)

    def test_two_rates_for_one_way_of_paying_are_a_warning_and_a_rule_with_no_category_is_no_base_rate(self):
        rules = [extract.candidate_rule(rule(categories=[], rate=rate, quote=self.PAYPAL, paysWith="PayPal"), "u", "h", "page") for rate in (3, 1.5)]
        warnings = extract.card_warnings(rules)
        self.assertTrue(any("PayPal earns 1.5 and 3" in w for w in warnings), warnings)
        self.assertTrue(any("no rate for all other purchases" in w for w in warnings), warnings)


class LMStudioTests(unittest.TestCase):
    def client(self, payload):
        calls = []

        def urlopen(request, timeout):
            calls.append(request)
            return io.BytesIO(json.dumps(payload).encode())

        return extract.ChatServer("http://lm.test/v1/", "m", urlopen=urlopen), calls

    def test_lists_models(self):
        client, _ = self.client({"data": [{"id": "a"}, {"id": "b"}]})
        self.assertEqual(client.models(), ["a", "b"])

    def test_asks_for_schema_constrained_output_at_temperature_zero(self):
        client, calls = self.client({"choices": [{"message": {"content": '{"rules": []}'}}]})
        self.assertEqual(client.complete([{"role": "user", "content": "hi"}]), '{"rules": []}')
        body = json.loads(calls[0].data)
        self.assertEqual((body["model"], body["temperature"]), ("m", 0))
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertEqual(calls[0].full_url, "http://lm.test/v1/chat/completions")

    def test_the_schema_offers_every_field_the_validator_reads_and_fills_the_ones_left_out(self):
        fields = set(extract.RULE_SCHEMA["properties"])
        self.assertEqual(fields, set(rule()))
        self.assertNotIn("needs", fields)  # derived from the rule, never taken from the model
        # A field the schema doesn't require has a default, or (the unit) is read from the quote.
        self.assertEqual(fields - set(extract.RULE_SCHEMA["required"]) - {"unit"}, set(extract.RULE_DEFAULTS))

    def test_a_rule_that_leaves_out_its_empty_fields_is_read_whole(self):
        short = {"categories": ["dining"], "selection": "fixed", "rate": 3, "quote": "Earn 3% cash back on dining."}
        filled = extract.with_defaults(short)
        self.assertEqual(set(filled), set(rule()))
        self.assertEqual((filled["unit"], filled["picks"], filled["requires"], filled["conditions"]), ("percent", None, [], []))
        self.assertEqual(extract.with_defaults({**short, "quote": "Earn 3X points on dining."})["unit"], "per-dollar")
        self.assertEqual(extract.with_defaults({**short, "unit": "per-dollar"})["unit"], "per-dollar")  # the model's, when given
        self.assertIsNone(extract.validate_rule(filled, extract.normalize(short["quote"])))

    def test_a_refused_request_carries_lm_studios_explanation(self):
        import urllib.error

        def refuse(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"error": "Invalid schema"}'))

        client = extract.ChatServer("http://lm.test/v1", "m", urlopen=refuse)
        with self.assertRaises(OSError) as raised:
            client.complete([])
        self.assertIn("HTTP 400", str(raised.exception))
        self.assertIn("Invalid schema", str(raised.exception))

    def test_an_empty_reply_says_why_and_what_to_try(self):
        for payload, expected in (
            ({"choices": [{"finish_reason": "length", "message": {"content": "", "reasoning_content": "Let me think " * 50}}],
              "usage": {"completion_tokens": 3000}}, ["'length'", f"3000 of {extract.DEFAULT_MAX_TOKENS}", "characters of reasoning", "raise the reply limit"]),
            ({"choices": [{"finish_reason": "stop", "message": {"content": None}}]}, ["'stop'", f"? of {extract.DEFAULT_MAX_TOKENS}", "empty reply"]),
            # qwen3.8 on LM Studio: stopped far inside the limit, everything filed as reasoning, no answer in it.
            ({"choices": [{"finish_reason": "stop", "message": {"content": "", "reasoning_content": "The page lists two rates."}}],
              "usage": {"completion_tokens": 223}}, ["'stop'", "223 of", "Turn the model's thinking off"]),
        ):
            client, _ = self.client(payload)
            with self.assertRaises(ValueError) as raised:
                client.complete([])
            for fragment in expected:
                self.assertIn(fragment, str(raised.exception))

    def test_ran_out_of_room_is_said_only_when_the_limit_was_reached(self):
        payload = {"choices": [{"finish_reason": "stop", "message": {"content": "", "reasoning_content": "hmm"}}], "usage": {"completion_tokens": 807}}
        client, _ = self.client(payload)
        with self.assertRaises(ValueError) as raised:
            client.complete([])
        self.assertNotIn("ran out of room", str(raised.exception))

    def test_an_answer_filed_under_reasoning_is_used(self):
        answer = {"cardConditions": [], "rules": [rule()]}
        reasoning = 'Draft: {"rules": "not yet"} then the answer ' + json.dumps(answer) + " done"
        client, _ = self.client({"choices": [{"finish_reason": "stop", "message": {"content": "", "reasoning_content": reasoning}}]})
        self.assertEqual(json.loads(client.complete([])), answer)
        self.assertTrue(client.last_meta["fromReasoning"])
        client, _ = self.client({"choices": [{"finish_reason": "stop", "message": {"content": "", "reasoning_content": '{"rules": [] '}}]})
        with self.assertRaises(ValueError):  # half an object is not an answer
            client.complete([])

    def test_extra_fields_and_a_prompt_suffix_reach_the_request(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(json.loads(request.data))
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())

        client = extract.ChatServer("http://lm.test/v1", "m", urlopen=urlopen, max_tokens=123,
                                  extra_body={"reasoning_effort": "low", "model": "sneaky", "messages": []}, prompt_suffix=" /no_think ")
        client.complete([{"role": "system", "content": "s"}, {"role": "user", "content": "find rates"}])
        body = calls[0]
        self.assertEqual((body["reasoning_effort"], body["max_tokens"], body["model"]), ("low", 123, "m"))
        self.assertEqual([m["content"] for m in body["messages"]], ["s", "find rates\n\n/no_think"])

    def test_reasoning_is_sent_as_reasoning_effort_and_a_try_may_change_it(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(json.loads(request.data))
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())

        client = extract.ChatServer("http://lm.test/v1", "m", urlopen=urlopen, reasoning_effort="none", extra_body={"top_p": 0.9})
        client.complete([{"role": "user", "content": "find rates"}])
        client.complete([{"role": "user", "content": "hi"}], free=True, extra_body={"reasoning_effort": "high"})
        self.assertEqual([(b["reasoning_effort"], b["top_p"]) for b in calls], [("none", 0.9), ("high", 0.9)])
        self.assertNotIn("reasoning_effort", self.client({"choices": [{"message": {"content": "{}"}}]})[0].extra_body)
        with self.assertRaises(ValueError):
            extract.ChatServer("http://x", "m", reasoning_effort="lots")

    def test_how_a_reply_ended_is_kept(self):
        client, _ = self.client({"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}], "usage": {"completion_tokens": 2}})
        client.complete([])
        self.assertEqual(client.last_meta["finishReason"], "stop")
        self.assertEqual(client.last_meta["replyChars"], 2)

    def serve(self, **options):
        """A ChatServer whose requests are recorded as (url, headers, body)."""
        calls = []

        def urlopen(request, timeout):
            calls.append((request.full_url, {k.lower(): v for k, v in request.header_items()}, json.loads(request.data) if request.data else None))
            if request.full_url.endswith("/models"):
                return io.BytesIO(b'{"data": [{"id": "m"}]}')
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())

        return extract.ChatServer("http://api.test/v1", "m", urlopen=urlopen, **options), calls

    def test_the_api_key_is_sent_as_a_bearer_token_on_every_request(self):
        client, calls = self.serve(api_key=" secret-token ")
        client.models()
        client.complete([{"role": "user", "content": "hi"}])
        self.assertEqual([c[1]["authorization"] for c in calls], ["Bearer secret-token"] * 2)

    def test_no_key_means_no_authorization_header(self):
        client, calls = self.serve()
        client.models()
        client.complete([{"role": "user", "content": "hi"}])
        self.assertTrue(all("authorization" not in c[1] for c in calls))

    def test_how_the_reply_shape_is_requested(self):
        schema_text = json.dumps(extract.SCHEMA)
        asks = {}
        for mode in extract.RESPONSE_MODES:
            client, calls = self.serve(response_mode=mode)
            client.complete([{"role": "system", "content": "s"}, {"role": "user", "content": "find rates"}])
            asks[mode] = calls[0][2]
        self.assertEqual(asks["json_schema"]["response_format"]["json_schema"]["schema"], extract.SCHEMA)
        self.assertNotIn(schema_text, asks["json_schema"]["messages"][-1]["content"])
        self.assertEqual(asks["json_object"]["response_format"], {"type": "json_object"})
        self.assertIn(schema_text, asks["json_object"]["messages"][-1]["content"])
        self.assertNotIn("response_format", asks["prompt"])
        self.assertIn(schema_text, asks["prompt"]["messages"][-1]["content"])
        self.assertEqual(asks["prompt"]["messages"][0]["content"], "s")

    def test_function_calling_mode_offers_one_strict_tool_and_reads_the_answer_from_its_call(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(json.loads(request.data))
            message = {"content": None, "tool_calls": [{"type": "function", "function": {
                "name": "report_rules", "arguments": json.dumps({"cardConditions": [], "rules": []})}}]}
            return io.BytesIO(json.dumps({"choices": [{"finish_reason": "tool_calls", "message": message}]}).encode())

        client = extract.ChatServer("http://api.test/v1", "m", urlopen=urlopen, response_mode="tool")
        reply = client.complete([{"role": "system", "content": "s"}, {"role": "user", "content": "find rates"}])
        self.assertEqual(json.loads(reply), {"cardConditions": [], "rules": []})
        self.assertTrue(client.last_meta["viaTool"])
        body = calls[0]
        self.assertNotIn("response_format", body)
        function = body["tools"][0]["function"]
        self.assertEqual((function["name"], function["strict"], function["parameters"]), ("report_rules", True, extract.SCHEMA))
        self.assertNotIn("tool_choice", body)  # some servers accept only "auto"; the settings' extra fields can add one
        self.assertIn("by calling the report_rules function", body["messages"][-1]["content"])

    def test_function_calling_mode_falls_back_to_plain_text_and_other_tools_are_ignored(self):
        def serve(message):
            return extract.ChatServer("http://x", "m", response_mode="tool", urlopen=lambda r, timeout: io.BytesIO(
                json.dumps({"choices": [{"message": message}]}).encode()))

        self.assertEqual(serve({"content": '{"rules": []}'}).complete([{"role": "user", "content": "x"}]), '{"rules": []}')
        other = {"content": "", "tool_calls": [{"function": {"name": "something_else", "arguments": "{}"}}]}
        with self.assertRaises(ValueError):
            serve(other).complete([{"role": "user", "content": "x"}])

    def test_free_requests_ask_for_no_format_and_take_extra_fields_for_one_call(self):
        client, calls = self.serve(response_mode="tool", extra_body={"top_k": 5})
        client.complete([{"role": "user", "content": "hi"}], free=True, extra_body={"seed": 1})
        body = calls[0][2]
        self.assertTrue(all(k not in body for k in ("tools", "response_format")))
        self.assertEqual((body["top_k"], body["seed"], body["messages"][-1]["content"]), (5, 1, "hi"))
        client.complete([{"role": "user", "content": "hi"}], free=True)
        self.assertNotIn("seed", calls[1][2])

    def test_the_reply_limit_field_and_temperature_follow_the_settings(self):
        client, calls = self.serve(token_field="max_completion_tokens", max_tokens=77, temperature=None)
        client.complete([{"role": "user", "content": "hi"}])
        body = calls[0][2]
        self.assertEqual(body["max_completion_tokens"], 77)
        self.assertNotIn("max_tokens", body)
        self.assertNotIn("temperature", body)
        self.assertEqual(self.serve(temperature=0.3)[0].temperature, 0.3)

    def test_unknown_response_modes_and_token_fields_are_refused(self):
        with self.assertRaises(ValueError):
            extract.ChatServer("http://x", "m", response_mode="xml")
        with self.assertRaises(ValueError):
            extract.ChatServer("http://x", "m", token_field="limit")

    def test_a_model_list_may_be_a_bare_list(self):
        client = extract.ChatServer("http://x", "m", urlopen=lambda request, timeout: io.BytesIO(b'[{"id": "a"}]'))
        self.assertEqual(client.models(), ["a"])

    def http_error(self, code: int, body: bytes = b"nope"):
        def urlopen(request, timeout):
            raise urllib.error.HTTPError(request.full_url, code, "x", {}, io.BytesIO(body))

        return extract.ChatServer("http://api.test/v1", "m", urlopen=urlopen, api_key="secret-token")

    def test_check_server_tells_a_bad_key_from_a_missing_model_list_and_a_dead_server(self):
        for code in (401, 403):
            with self.assertRaises(extract.ServerProblem) as raised:
                extract.check_server(self.http_error(code))
            self.assertIn("API key", str(raised.exception))
            self.assertNotIn("secret-token", str(raised.exception))
        self.assertEqual(extract.check_server(self.http_error(404)), [])  # no model list: the model id is taken on trust

        def down(request, timeout):
            raise urllib.error.URLError("connection refused")

        with self.assertRaises(extract.ServerProblem) as raised:
            extract.check_server(extract.ChatServer("http://api.test/v1", "m", urlopen=down))
        self.assertIn("isn't answering", str(raised.exception))

        with self.assertRaises(extract.ServerProblem) as raised:
            extract.check_server(self.serve()[0].__class__("http://x", "other", urlopen=lambda r, timeout: io.BytesIO(b'{"data": [{"id": "m"}]}')))
        self.assertIn("has no model 'other'", str(raised.exception))

    def test_errors_carry_the_servers_words_and_status_but_never_the_key(self):
        with self.assertRaises(extract.ServerHTTPError) as raised:
            self.http_error(400, b'{"error": "bad schema"}').complete([{"role": "user", "content": "hi"}])
        self.assertEqual(raised.exception.code, 400)
        self.assertIn("bad schema", str(raised.exception))
        self.assertNotIn("secret-token", str(raised.exception))

    def test_an_odd_reply_is_a_value_error(self):
        client, _ = self.client({"oops": 1})
        with self.assertRaises(ValueError):
            client.complete([])


if __name__ == "__main__":
    unittest.main()
