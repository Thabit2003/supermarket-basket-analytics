"""
test_basket_analytics.py

Tests for the BasketAnalytics class.

Almost every test uses the same tiny dataset (built in setUp). The expected
answers were worked out BY HAND on paper first, so the tests check that
the SQL and pandas code agree with simple arithmetic.

    basket  member  date        items
    B1      1       2015-01-10  tea, coffee
    B2      1       2015-01-20  tea
    B3      1       2015-02-10  tea, butter, whole milk
    B4      2       2015-01-10  tea, coffee
    B5      2       2015-02-15  coffee
    B6      3       2015-03-05  whole milk

    6 baskets, 3 members, 4 items, 10 records.
    tea is in 4 baskets, coffee in 3, whole milk in 2, butter in 1.
    One line has a quantity of 3 (B2: tea x3), so there are 12 units.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import itertools
import os
import unittest
from datetime import date

from src.basket_analytics import BasketAnalytics, AnalyticsError
from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager

SCHEMA_FILE = "sql/schema.sql"
REAL_DB = os.path.join("data", "processed", "supermarket.db")


def rec(member, day, item, quantity=1):
    return {"Member_number": member, "Date": day, "itemDescription": item, "Quantity": quantity}


SAMPLE = [
    rec(1, date(2015, 1, 10), "tea"), rec(1, date(2015, 1, 10), "coffee"),
    rec(1, date(2015, 1, 20), "tea", quantity=3),
    rec(1, date(2015, 2, 10), "tea"), rec(1, date(2015, 2, 10), "butter"),
    rec(1, date(2015, 2, 10), "whole milk"),
    rec(2, date(2015, 1, 10), "tea"), rec(2, date(2015, 1, 10), "coffee"),
    rec(2, date(2015, 2, 15), "coffee"),
    rec(3, date(2015, 3, 5), "whole milk"),
]


class AnalyticsTestCase(unittest.TestCase):

    def setUp(self):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema(SCHEMA_FILE)
        self.db.load_records(SAMPLE, CategoryMapper())
        self.analytics = BasketAnalytics(self.db)

    def tearDown(self):
        self.db.close()


class TestOverview(AnalyticsTestCase):

    def test_overview_numbers(self):
        o = self.analytics.overview()
        self.assertEqual(o["baskets"], 6)
        self.assertEqual(o["members"], 3)
        self.assertEqual(o["items"], 4)
        self.assertEqual(o["records"], 10)
        self.assertEqual(o["units"], 12)                     # 10 lines + 2 extra tea
        self.assertEqual(o["first_date"], "2015-01-10")
        self.assertEqual(o["last_date"], "2015-03-05")
        self.assertEqual(o["avg_basket_size"], 1.67)        # 10 / 6
        self.assertEqual(o["avg_baskets_per_member"], 2.0)  # 6 / 3

    def test_overview_with_a_date_range(self):
        o = self.analytics.overview(start_date="2015-02-01")
        self.assertEqual(o["baskets"], 3)    # B3, B5, B6
        self.assertEqual(o["records"], 5)    # 3 + 1 + 1

    def test_overview_with_an_end_date(self):
        o = self.analytics.overview(end_date="2015-01-31")
        self.assertEqual(o["baskets"], 3)    # B1, B2, B4

    def test_overview_of_an_empty_period(self):
        o = self.analytics.overview(start_date="2020-01-01")
        self.assertEqual(o["baskets"], 0)
        self.assertEqual(o["avg_basket_size"], 0.0)
        self.assertEqual(o["avg_baskets_per_member"], 0.0)


class TestItems(AnalyticsTestCase):

    def test_item_frequency_order_and_counts(self):
        table = self.analytics.item_frequency()
        self.assertEqual(list(table["item"]), ["tea", "coffee", "whole milk", "butter"])
        self.assertEqual(list(table["baskets"]), [4, 3, 2, 1])

    def test_percent_of_baskets(self):
        table = self.analytics.item_frequency()
        self.assertEqual(list(table["percent_of_baskets"]), [66.67, 50.0, 33.33, 16.67])

    def test_units_count_quantities_but_baskets_do_not(self):
        table = self.analytics.item_frequency().set_index("item")
        self.assertEqual(table.loc["tea", "baskets"], 4)
        self.assertEqual(table.loc["tea", "units"], 6)      # 1 + 3 + 1 + 1
        self.assertEqual(table.loc["coffee", "units"], 3)

    def test_quantity_does_not_change_pairs_or_lift(self):
        # Pairs only ask "was it in the basket?", so tea x3 must not matter.
        pair = self.analytics.top_pairs(1).iloc[0]
        self.assertEqual(pair["together"], 2)
        self.assertEqual(pair["lift"], 1.0)

    def test_basket_size_ignores_quantity(self):
        self.assertEqual(self.analytics.basket_size_stats()["largest"], 3)

    def test_item_frequency_includes_the_category(self):
        table = self.analytics.item_frequency().set_index("item")
        self.assertEqual(table.loc["butter", "category"], "dairy and eggs")
        self.assertEqual(table.loc["tea", "category"], "soft drinks, coffee and tea")

    def test_top_items(self):
        self.assertEqual(list(self.analytics.top_items(2)["item"]), ["tea", "coffee"])

    def test_least_items(self):
        self.assertEqual(list(self.analytics.least_items(2)["item"]), ["butter", "whole milk"])

    def test_item_frequency_respects_dates(self):
        # From 1 February: whole milk is in B3 and B6, the others once each.
        table = self.analytics.item_frequency(start_date="2015-02-01")
        self.assertEqual(list(table["item"]), ["whole milk", "butter", "coffee", "tea"])
        self.assertEqual(list(table["baskets"]), [2, 1, 1, 1])
        self.assertEqual(table["percent_of_baskets"].iloc[0], 66.67)  # 2 of 3 baskets

    def test_item_frequency_of_an_empty_period(self):
        self.assertTrue(self.analytics.item_frequency(start_date="2020-01-01").empty)

    def test_category_frequency(self):
        table = self.analytics.category_frequency().set_index("category")
        self.assertEqual(table.loc["soft drinks, coffee and tea", "purchases"], 7)  # 4 + 3
        self.assertEqual(table.loc["dairy and eggs", "purchases"], 3)               # 2 + 1
        self.assertEqual(table.loc["dairy and eggs", "different_items"], 2)
        self.assertEqual(table.loc["soft drinks, coffee and tea", "percent_of_purchases"], 70.0)


class TestMembers(AnalyticsTestCase):

    def test_member_activity(self):
        table = self.analytics.member_activity().set_index("member")
        self.assertEqual(table.loc[1, "baskets"], 3)
        self.assertEqual(table.loc[1, "items_bought"], 6)
        self.assertEqual(table.loc[1, "units_bought"], 8)    # 6 lines + 2 extra tea
        self.assertEqual(table.loc[1, "different_items"], 4)
        self.assertEqual(table.loc[2, "baskets"], 2)
        self.assertEqual(table.loc[3, "baskets"], 1)
        self.assertEqual(table.loc[1, "first_visit"], "2015-01-10")
        self.assertEqual(table.loc[1, "last_visit"], "2015-02-10")

    def test_most_active_member_comes_first(self):
        self.assertEqual(list(self.analytics.member_activity()["member"]), [1, 2, 3])

    def test_top_members(self):
        self.assertEqual(list(self.analytics.top_members(2)["member"]), [1, 2])


class TestTime(AnalyticsTestCase):

    def test_monthly_activity(self):
        table = self.analytics.monthly_activity()
        self.assertEqual(list(table["month"]), ["2015-01", "2015-02", "2015-03"])
        self.assertEqual(list(table["baskets"]), [3, 2, 1])
        self.assertEqual(list(table["items_bought"]), [5, 4, 1])
        self.assertEqual(list(table["active_members"]), [2, 2, 1])

    def test_daily_activity(self):
        table = self.analytics.daily_activity(start_date="2015-01-10", end_date="2015-01-10")
        self.assertEqual(len(table), 1)
        self.assertEqual(table.loc[0, "baskets"], 2)       # B1 and B4
        self.assertEqual(table.loc[0, "items_bought"], 4)

    def test_monthly_totals_match_the_overview(self):
        table = self.analytics.monthly_activity()
        overview = self.analytics.overview()
        self.assertEqual(table["baskets"].sum(), overview["baskets"])
        self.assertEqual(table["items_bought"].sum(), overview["records"])


class TestBasketSize(AnalyticsTestCase):

    def test_distribution(self):
        table = self.analytics.basket_size_distribution()
        self.assertEqual(list(table["basket_size"]), [1, 2, 3])
        self.assertEqual(list(table["baskets"]), [3, 2, 1])
        self.assertEqual(list(table["percent_of_baskets"]), [50.0, 33.33, 16.67])

    def test_stats(self):
        stats = self.analytics.basket_size_stats()
        self.assertEqual(stats["mean"], 1.67)
        self.assertEqual(stats["median"], 1.5)      # sizes 1,1,1,2,2,3
        self.assertEqual(stats["most_common"], 1)
        self.assertEqual(stats["smallest"], 1)
        self.assertEqual(stats["largest"], 3)

    def test_stats_of_an_empty_period(self):
        stats = self.analytics.basket_size_stats(start_date="2020-01-01")
        self.assertEqual(stats["mean"], 0.0)
        self.assertIsNone(stats["largest"])


class TestPairs(AnalyticsTestCase):

    def test_top_pair_and_its_measures(self):
        pair = self.analytics.top_pairs(1).iloc[0]
        self.assertEqual((pair["item_a"], pair["item_b"]), ("coffee", "tea"))
        self.assertEqual(pair["together"], 2)
        self.assertEqual(pair["support"], 0.3333)             # 2 / 6
        self.assertEqual(pair["confidence_a_to_b"], 0.6667)   # 2 / 3 coffee baskets
        self.assertEqual(pair["confidence_b_to_a"], 0.5)      # 2 / 4 tea baskets
        self.assertEqual(pair["lift"], 1.0)                   # 2*6 / (3*4)

    def test_lift_values_for_other_pairs(self):
        table = self.analytics.top_pairs(10).set_index(["item_a", "item_b"])
        self.assertEqual(table.loc[("butter", "whole milk"), "lift"], 3.0)   # 1*6 / (1*2)
        self.assertEqual(table.loc[("tea", "whole milk"), "lift"], 0.75)     # 1*6 / (4*2)

    def test_there_are_four_pairs_in_total(self):
        self.assertEqual(len(self.analytics.top_pairs(100)), 4)

    def test_sort_by_lift(self):
        # Lifts: butter+whole milk 3.0, butter+tea 1.5, coffee+tea 1.0, tea+whole milk 0.75
        table = self.analytics.top_pairs(10, sort_by="lift")
        self.assertEqual(list(table["lift"]), [3.0, 1.5, 1.0, 0.75])
        self.assertEqual((table.loc[0, "item_a"], table.loc[0, "item_b"]), ("butter", "whole milk"))

    def test_sort_by_lift_limits_to_n_after_sorting(self):
        table = self.analytics.top_pairs(2, sort_by="lift")
        self.assertEqual(list(table["lift"]), [3.0, 1.5])

    def test_sort_by_lift_with_min_together_hides_lucky_pairs(self):
        table = self.analytics.top_pairs(10, min_together=2, sort_by="lift")
        self.assertEqual(len(table), 1)   # only coffee+tea has 2 baskets

    def test_bad_sort_by_is_refused(self):
        with self.assertRaises(AnalyticsError):
            self.analytics.top_pairs(5, sort_by="lift; DROP TABLE items")

    def test_each_pair_is_counted_once(self):
        # tea+coffee must not also appear as coffee+tea.
        table = self.analytics.top_pairs(100)
        seen = {frozenset(row) for row in zip(table["item_a"], table["item_b"])}
        self.assertEqual(len(seen), len(table))

    def test_min_together(self):
        table = self.analytics.top_pairs(10, min_together=2)
        self.assertEqual(len(table), 1)

    def test_pairs_respect_dates_and_use_the_period_totals(self):
        # From 1 February there are 3 baskets; only B3 has more than one item.
        table = self.analytics.top_pairs(10, start_date="2015-02-01").set_index(["item_a", "item_b"])
        self.assertEqual(len(table), 3)
        self.assertEqual(table.loc[("butter", "whole milk"), "lift"], 1.5)  # 1*3 / (1*2)

    def test_pairs_match_an_independent_python_count(self):
        # Count the pairs a completely different way (itertools) and compare.
        baskets = {}
        for r in SAMPLE:
            baskets.setdefault((r["Member_number"], r["Date"]), set()).add(r["itemDescription"])
        expected = {}
        for items in baskets.values():
            for pair in itertools.combinations(sorted(items), 2):
                expected[pair] = expected.get(pair, 0) + 1

        table = self.analytics.top_pairs(100)
        found = {(a, b): n for a, b, n in zip(table["item_a"], table["item_b"], table["together"])}
        self.assertEqual({tuple(sorted(k)): v for k, v in found.items()}, expected)

    def test_also_bought(self):
        table = self.analytics.also_bought("tea")
        self.assertEqual(list(table["item"]), ["coffee", "butter", "whole milk"])
        self.assertEqual(list(table["together"]), [2, 1, 1])
        self.assertEqual(list(table["confidence"]), [0.5, 0.25, 0.25])   # of 4 tea baskets
        self.assertEqual(list(table["lift"]), [1.0, 1.5, 0.75])

    def test_also_bought_never_lists_the_item_itself(self):
        self.assertNotIn("tea", list(self.analytics.also_bought("tea")["item"]))

    def test_also_bought_ignores_capitals_and_spaces(self):
        self.assertEqual(len(self.analytics.also_bought("  TEA ")), 3)

    def test_also_bought_for_an_item_with_no_partners(self):
        # whole milk in the last basket only: restrict to March.
        table = self.analytics.also_bought("whole milk", start_date="2015-03-01")
        self.assertTrue(table.empty)

    def test_also_bought_unknown_item_raises_error(self):
        with self.assertRaises(AnalyticsError):
            self.analytics.also_bought("unicorn meat")

    def test_also_bought_empty_name_raises_error(self):
        with self.assertRaises(AnalyticsError):
            self.analytics.also_bought("   ")


class TestCategoryPairs(AnalyticsTestCase):
    """
    Categories in the sample: tea, coffee = 'soft drinks, coffee and tea';
    butter, whole milk = 'dairy and eggs'.
    Baskets with soft drinks: B1-B5 (5). With dairy: B3 and B6 (2). Both: B3 only.
    lift = 1 * 6 / (2 * 5) = 0.6
    """

    def test_the_only_pair_and_its_lift(self):
        table = self.analytics.category_pair_lift()
        self.assertEqual(len(table), 1)
        row = table.iloc[0]
        self.assertEqual((row["category_a"], row["category_b"]),
                         ("dairy and eggs", "soft drinks, coffee and tea"))
        self.assertEqual(row["together"], 1)
        self.assertEqual(row["lift"], 0.6)

    def test_each_pair_appears_once(self):
        table = self.analytics.category_pair_lift()
        pairs = {frozenset((a, b)) for a, b in zip(table["category_a"], table["category_b"])}
        self.assertEqual(len(pairs), len(table))

    def test_empty_period_gives_an_empty_table(self):
        self.assertTrue(self.analytics.category_pair_lift(start_date="2020-01-01").empty)

    def test_respects_dates(self):
        # From March only basket B6 exists, so no basket has two categories.
        self.assertTrue(self.analytics.category_pair_lift(start_date="2015-03-01").empty)


class TestRepeatPurchases(AnalyticsTestCase):

    def test_repeat_customer_summary(self):
        s = self.analytics.repeat_customer_summary()
        self.assertEqual(s["members"], 3)
        self.assertEqual(s["repeat_members"], 2)              # members 1 and 2
        self.assertEqual(s["repeat_rate_percent"], 66.67)
        # gaps: member 1 has 10 and 21 days, member 2 has 36 days. (10+21+36)/3
        self.assertEqual(s["avg_days_between_visits"], 22.3)
        self.assertEqual(s["longest_gap_days"], 36)

    def test_repeat_summary_of_an_empty_period(self):
        s = self.analytics.repeat_customer_summary(start_date="2020-01-01")
        self.assertEqual(s["members"], 0)
        self.assertEqual(s["repeat_rate_percent"], 0.0)
        self.assertIsNone(s["avg_days_between_visits"])

    def test_repeat_items(self):
        table = self.analytics.repeat_items(min_buyers=1).set_index("item")
        self.assertEqual(table.loc["tea", "buyers"], 2)
        self.assertEqual(table.loc["tea", "repeat_buyers"], 1)       # member 1
        self.assertEqual(table.loc["tea", "repeat_rate"], 50.0)
        self.assertEqual(table.loc["coffee", "repeat_buyers"], 1)    # member 2
        self.assertEqual(table.loc["butter", "repeat_rate"], 0.0)

    def test_repeat_items_min_buyers_filter(self):
        table = self.analytics.repeat_items(min_buyers=2)
        self.assertNotIn("butter", list(table["item"]))   # only one buyer
        self.assertEqual(len(table), 3)


class TestInputChecking(AnalyticsTestCase):

    def test_bad_n_is_refused(self):
        for bad in (0, -1, "5", None, 2.5, True):
            with self.assertRaises(AnalyticsError):
                self.analytics.top_items(bad)

    def test_bad_date_is_refused(self):
        with self.assertRaises(AnalyticsError):
            self.analytics.overview(start_date="10-01-2015")

    def test_malicious_item_name_is_harmless(self):
        with self.assertRaises(AnalyticsError):
            self.analytics.also_bought("tea'; DROP TABLE items; --")
        self.assertEqual(self.analytics.overview()["items"], 4)

    def test_malicious_date_is_refused(self):
        with self.assertRaises(AnalyticsError):
            self.analytics.monthly_activity(start_date="2015-01-01'; DELETE FROM transactions; --")
        self.assertEqual(self.analytics.overview()["baskets"], 6)

    def test_closed_database_raises_error(self):
        analytics = BasketAnalytics(DatabaseManager(":memory:"))
        with self.assertRaises(AnalyticsError):
            analytics.overview()


@unittest.skipUnless(os.path.exists(REAL_DB), "run main.py first to build the real database")
class TestOnRealData(unittest.TestCase):
    """Checks on the real database. Run main.py first so it exists."""

    @classmethod
    def setUpClass(cls):
        cls.db = DatabaseManager(REAL_DB)
        cls.db.connect()
        cls.analytics = BasketAnalytics(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_headline_numbers_match_the_brief(self):
        o = self.analytics.overview()
        self.assertEqual(o["baskets"], 14963)
        self.assertEqual(o["members"], 3898)
        self.assertEqual(o["records"], 38006)
        self.assertEqual(o["items"], 165)

    def test_units_equal_the_rows_in_the_raw_file(self):
        # 38,006 distinct lines + 759 repeated rows = all 38,765 raw rows.
        o = self.analytics.overview()
        self.assertEqual(o["units"], 38765)
        self.assertEqual(o["units"] - o["records"], 759)

    def test_whole_milk_is_the_top_item(self):
        top = self.analytics.top_items(1).iloc[0]
        self.assertEqual(top["item"], "whole milk")
        self.assertEqual(top["baskets"], 2363)

    def test_item_counts_add_up_to_the_records(self):
        self.assertEqual(self.analytics.item_frequency()["baskets"].sum(), 38006)

    def test_basket_sizes_add_up_to_the_baskets(self):
        self.assertEqual(self.analytics.basket_size_distribution()["baskets"].sum(), 14963)

    def test_monthly_baskets_add_up_to_the_baskets(self):
        self.assertEqual(self.analytics.monthly_activity()["baskets"].sum(), 14963)


if __name__ == "__main__":
    unittest.main()
