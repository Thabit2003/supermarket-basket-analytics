"""
test_insight_models.py

Tests for the five analysis classes added after the first version:
    DemandForecaster, CommunityDetector, CustomerSegmenter, ChurnMonitor.

Each uses a tiny hand-made dataset so the expected answer can be worked out on paper.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import os
import unittest
from datetime import date, timedelta

from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.churn_monitor import ChurnError, ChurnMonitor
from src.community_detector import CommunityDetector
from src.customer_segmenter import CustomerSegmenter, SegmentError
from src.database_manager import DatabaseManager
from src.demand_forecaster import DemandForecaster, ForecastError
from src.item_graph import ItemGraph

REAL_DB = os.path.join("data", "processed", "supermarket.db")


def rec(member, day, item):
    return {"Member_number": member, "Date": day, "itemDescription": item, "Quantity": 1}


def build(records):
    db = DatabaseManager(":memory:")
    db.connect()
    db.create_schema("sql/schema.sql")
    db.load_records(records, CategoryMapper())
    return db, BasketRepository(db)


class TestDemandForecaster(unittest.TestCase):

    def make(self, per_month, months=24, item_every=None):
        records, member = [], 0
        for n in range(months):
            year, month = 2014 + n // 12, n % 12 + 1
            for i in range(per_month(n)):
                member += 1
                records.append(rec(member, date(year, month, i % 27 + 1), "tea"))
        db, repo = build(records)
        self.addCleanup(db.close)
        return DemandForecaster(repo)

    def test_series_has_every_month_and_zeros_for_gaps(self):
        f = self.make(lambda n: 5 if n != 3 else 0)
        series = f.monthly_series()
        self.assertEqual(len(series), 24)
        self.assertEqual(series[3], ("2014-04", 0))
        self.assertEqual(series[0], ("2014-01", 5))

    def test_a_steady_series_is_forecast_as_steady(self):
        f = self.make(lambda n: 10)
        result = f.forecast(months=3)
        self.assertEqual([r["forecast"] for r in result["forecast"]], [10.0, 10.0, 10.0])
        self.assertEqual([r["month"] for r in result["forecast"]], ["2016-01", "2016-02", "2016-03"])

    def test_a_clear_rising_trend_is_followed(self):
        f = self.make(lambda n: 10 + 2 * n)
        result = f.forecast(months=2)
        self.assertEqual(result["method"], "linear trend")
        self.assertGreater(result["forecast"][0]["forecast"], 56)          # last month was 10 + 2*23 = 56
        self.assertTrue(result["beats_baseline"])

    def test_a_repeating_season_is_learned(self):
        f = self.make(lambda n: 20 if n % 12 in (10, 11) else 5)           # busy every Nov and Dec
        result = f.forecast(months=2, holdout=6)
        self.assertEqual(result["method"], "trend + month")
        self.assertGreater(result["forecast"][0]["forecast"], 3)           # January is a quiet month
        self.assertLess(result["forecast"][0]["forecast"], 10)

    def test_range_surrounds_the_forecast_and_is_never_negative(self):
        result = self.make(lambda n: 3 + (n % 3)).forecast(months=3)
        for row in result["forecast"]:
            self.assertLessEqual(row["low"], row["forecast"])
            self.assertGreaterEqual(row["high"], row["forecast"])
            self.assertGreaterEqual(row["low"], 0)

    def test_the_backtest_lists_every_method(self):
        result = self.make(lambda n: 10).forecast()
        self.assertEqual(set(result["scores"]), set(DemandForecaster.METHODS))
        self.assertEqual(len(result["backtest"]), 6)

    # ---- the regression itself, checked against numbers worked out on paper ----
    def test_an_exact_line_is_recovered_with_r2_of_one(self):
        result = self.make(lambda n: 5 + 2 * n).forecast()              # y = 5 + 2t exactly
        trend = result["trend"]
        self.assertAlmostEqual(trend["terms"][0]["coefficient"], 5.0, places=2)
        self.assertAlmostEqual(trend["slope"], 2.0, places=2)
        self.assertAlmostEqual(trend["r2"], 1.0, places=3)
        self.assertEqual(trend["observations"], 24)
        self.assertEqual(trend["parameters"], 2)

    def test_a_clear_trend_is_significant_and_flat_noise_is_not(self):
        rising = self.make(lambda n: 20 + 2 * n + (n % 3)).forecast()
        self.assertTrue(rising["trend"]["slope_significant"])
        noisy = self.make(lambda n: 20 + (3 if n % 2 else -3)).forecast()
        self.assertFalse(noisy["trend"]["slope_significant"])
        self.assertLess(abs(noisy["trend"]["slope"]), 0.5)

    def test_regression_matches_numpy_polyfit(self):
        import numpy as np
        values = [10, 14, 9, 15, 12, 18, 11, 17, 14, 19, 13, 20] * 2
        result = self.make(lambda n: values[n]).forecast()
        slope, intercept = np.polyfit(np.arange(24), values, 1)
        self.assertAlmostEqual(result["trend"]["slope"], slope, places=2)
        self.assertAlmostEqual(result["trend"]["terms"][0]["coefficient"], intercept, places=2)

    def test_the_model_report_has_every_quality_number(self):
        model = self.make(lambda n: 10 + (n * 7 % 5) + n // 6).forecast()["model"]
        for key in ("terms", "r2", "adjusted_r2", "residual_std", "durbin_watson", "slope_t", "residuals"):
            self.assertIn(key, model)
        self.assertEqual(len(model["residuals"]), 24)
        self.assertLessEqual(model["adjusted_r2"], model["r2"])
        self.assertTrue(0 <= model["durbin_watson"] <= 4)

    def test_decomposition_finds_the_season_and_the_trend(self):
        d = self.make(lambda n: 10 + (8 if n % 12 == 11 else 0)).forecast()["decomposition"]   # a busy December
        december = next(s["effect"] for s in d["seasonal"] if s["month"] == "Dec")
        january = next(s["effect"] for s in d["seasonal"] if s["month"] == "Jan")
        self.assertGreater(december, 5)
        self.assertGreater(december, january)
        self.assertEqual(len(d["trend"]), 24)

    def test_a_rolling_backtest_scores_every_hidden_month(self):
        result = self.make(lambda n: 10 + n).forecast(holdout=6)
        self.assertEqual(len(result["backtest"]), 6)
        self.assertEqual(result["scores"]["linear trend"]["mae"], 0.0)   # a line is predicted perfectly
        self.assertGreater(result["scores"]["last value"]["mae"], 0.9)   # the naive guess is always 1 behind

    # ---- the stocking table ----
    def make_two_items(self):
        records, member = [], 0
        for n in range(24):
            year, month = 2014 + n // 12, n % 12 + 1
            for i in range(5 + 2 * n):                                   # "rising" grows every month
                member += 1
                records.append(rec(member, date(year, month, i % 27 + 1), "rising"))
            for i in range(10 + (3 if n % 2 else -3)):                   # "flat" only wobbles
                member += 1
                records.append(rec(member, date(year, month, i % 27 + 1), "flat"))
        db, repo = build(records)
        self.addCleanup(db.close)
        return DemandForecaster(repo)

    def test_stocking_table_labels_rising_and_steady_items(self):
        result = self.make_two_items().forecast_items()
        by_item = {r["item"]: r for r in result["items"]}
        self.assertEqual(by_item["rising"]["status"], "rising")
        self.assertEqual(by_item["flat"]["status"], "steady")
        self.assertEqual(result["month"], "2016-01")
        self.assertAlmostEqual(by_item["rising"]["forecast"], 5 + 2 * 24, delta=0.5)   # the line continues
        self.assertEqual(result["tested"], 2)
        self.assertEqual(result["expected_by_chance"], 0.1)

    def test_stocking_table_is_sorted_by_forecast_and_trimmed(self):
        result = self.make_two_items().forecast_items(top=1)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["item"], "rising")           # 53 beats about 10
        self.assertEqual([m["item"] for m in result["movers"]], ["rising"])

    def test_stocking_table_skips_rare_items_and_checks_input(self):
        f = self.make_two_items()
        with self.assertRaises(ForecastError):
            f.forecast_items(top=0)
        with self.assertRaises(ForecastError):
            f.forecast_items(min_baskets=10**6)                          # nothing sells that often
        with self.assertRaises(ForecastError):
            self.make(lambda n: 5, months=10).forecast_items()           # under a year of history

    def test_bad_input(self):
        f = self.make(lambda n: 5)
        with self.assertRaises(ForecastError):
            f.forecast(months=0)
        with self.assertRaises(ForecastError):
            f.forecast(holdout=1)
        with self.assertRaises(ForecastError):
            self.make(lambda n: 5, months=10).forecast()                   # not enough history
        with self.assertRaises(ForecastError):
            f.forecast(item="caviar")                                      # no sales at all


class TestCommunityDetector(unittest.TestCase):
    """Two groups (a,b,c) and (x,y,z) that are strongly tied inside; one weak bridge c-x."""

    def graph(self):
        baskets = []
        for group in (("a", "b", "c"), ("x", "y", "z")):
            baskets += [list(group)] * 12
        baskets += [["c", "x"]] * 3                           # the weak bridge
        baskets += [["filler"]] * 60                          # dilutes the bridge, so its lift stays small
        return ItemGraph.from_baskets(baskets)

    def test_the_bridge_is_cut_but_components_would_join_everything(self):
        result = CommunityDetector(self.graph).detect(min_together=3, min_lift=1.0, min_size=3)
        self.assertEqual([c["items"] for c in result["communities"]], [["a", "b", "c"], ["x", "y", "z"]])
        self.assertEqual(result["components"]["count"], 1)                 # one weak link glues them
        self.assertEqual(result["components"]["largest"], 6)
        self.assertGreater(result["modularity"], result["components"]["modularity"])

    def test_the_answer_is_the_same_every_time(self):
        d = CommunityDetector(self.graph)
        self.assertEqual(d.detect(3, 1.0, 3), d.detect(3, 1.0, 3))

    def test_small_groups_are_dropped(self):
        result = CommunityDetector(self.graph).detect(3, 1.0, min_size=4)
        self.assertEqual(result["communities"], [])

    def test_no_edges_gives_an_empty_answer(self):
        result = CommunityDetector(lambda: ItemGraph.from_baskets([["a"], ["b"]])).detect()
        self.assertEqual(result["communities"], [])
        self.assertEqual(result["modularity"], 0.0)

    def test_modularity_of_a_perfect_split_is_positive(self):
        self.assertGreater(CommunityDetector(self.graph).detect(3, 1.0, 3)["modularity"], 0.3)


class TestCustomerSegmenter(unittest.TestCase):
    """30 loyal members (many baskets, recent) and 30 lapsed one-time members (one basket, long ago)."""

    def setUp(self):
        records = []
        for m in range(1, 31):
            for n in range(8):
                records += [rec(m, date(2015, 6, 1) + timedelta(days=n * 14 + m % 5), "tea"),
                            rec(m, date(2015, 6, 1) + timedelta(days=n * 14 + m % 5), "coffee")]
        for m in range(31, 61):
            records.append(rec(m, date(2014, 1, 1) + timedelta(days=m), "whole milk"))
        self.db, self.repo = build(records)
        self.seg = CustomerSegmenter(self.repo)

    def tearDown(self):
        self.db.close()

    def test_member_table_features(self):
        rows = {r["member"]: r for r in self.seg.member_table()}
        self.assertEqual(rows[1]["baskets"], 8)
        self.assertEqual(rows[1]["avg_basket_size"], 2.0)
        self.assertEqual(rows[31]["baskets"], 1)
        self.assertGreater(rows[31]["recency_days"], rows[1]["recency_days"])

    def test_two_obvious_groups_are_separated(self):
        result = self.seg.segment(2)
        by_member = {r["member"]: r["segment"] for r in result["member_segments"]}
        self.assertEqual(len({by_member[m] for m in range(1, 31)}), 1)
        self.assertEqual(len({by_member[m] for m in range(31, 61)}), 1)
        self.assertNotEqual(by_member[1], by_member[31])
        self.assertEqual(sorted(s["size"] for s in result["segments"]), [30, 30])

    def test_segments_are_named_from_their_numbers(self):
        names = [s["name"] for s in self.seg.segment(2)["segments"]]
        self.assertTrue(any(n.startswith("Loyal regulars") for n in names), names)
        self.assertIn("Lapsed occasionals", names)

    def test_every_member_is_in_exactly_one_segment(self):
        result = self.seg.segment(3)
        self.assertEqual(sum(s["size"] for s in result["segments"]), 60)
        self.assertEqual(len(result["member_segments"]), 60)

    def test_the_result_is_repeatable(self):
        self.assertEqual(self.seg.segment(3), self.seg.segment(3))

    def test_the_elbow_curve_never_rises(self):
        curve = [c["inertia"] for c in self.seg.elbow_curve(5)]
        self.assertEqual(curve, sorted(curve, reverse=True))

    def test_segment_of_one_member(self):
        self.assertTrue(self.seg.segment_of(1, 2)["segment"]["name"].startswith("Loyal regulars"))
        with self.assertRaises(SegmentError):
            self.seg.segment_of(999, 2)

    def test_bad_k(self):
        for k in (1, 9):
            with self.assertRaises(SegmentError):
                self.seg.segment(k)


class TestChurnMonitor(unittest.TestCase):
    """Member 1 visits every 7 days up to 2015-03-01 then stops. Member 2 keeps visiting.
    Member 3 visits every 120 days (a slow rhythm). Member 4 has only 2 visits."""

    def setUp(self):
        records = []
        for n in range(9):                                    # member 1: 2015-01-04 .. 2015-03-01
            records.append(rec(1, date(2015, 1, 4) + timedelta(days=7 * n), "tea"))
        for n in range(40):                                   # member 2: weekly to the end of the data
            records.append(rec(2, date(2015, 1, 1) + timedelta(days=7 * n), "tea"))
        for n in range(3):
            records.append(rec(3, date(2015, 1, 1) + timedelta(days=120 * n), "tea"))
        records += [rec(4, date(2015, 1, 1), "tea"), rec(4, date(2015, 1, 8), "tea")]
        self.db, self.repo = build(records)
        self.monitor = ChurnMonitor(self.repo)

    def tearDown(self):
        self.db.close()

    def rows(self, **kwargs):
        return {r["member"]: r for r in self.monitor.assess(**kwargs)["rows"]}

    def test_a_member_who_stopped_is_at_risk(self):
        rows = self.rows()
        self.assertEqual(rows[1]["typical_gap_days"], 7)
        self.assertEqual(rows[1]["status"], "At risk")
        self.assertEqual(rows[2]["status"], "Active")

    def test_the_same_absence_is_judged_against_each_members_own_rhythm(self):
        rows = self.rows(as_of="2015-09-01")                # member 3 last visited 2015-08-30 on a 120-day rhythm
        self.assertEqual(rows[3]["status"], "Active")

    def test_members_with_too_few_visits_are_not_judged(self):
        self.assertNotIn(4, self.rows())

    def test_only_what_was_known_at_the_date_is_used(self):
        rows = self.rows(as_of="2015-02-01")
        self.assertEqual(rows[1]["status"], "Active")         # still visiting then
        self.assertLess(rows[1]["visits"], 9)

    def test_most_overdue_first(self):
        ratios = [r["ratio"] for r in self.monitor.assess()["rows"]]
        self.assertEqual(ratios, sorted(ratios, reverse=True))

    def test_evaluation_counts_who_did_not_return(self):
        result = self.monitor.evaluate("2015-04-30", horizon_days=90)
        by = result["by_status"]
        self.assertEqual(by["At risk"]["did_not_return"], 1)               # member 1 never came back
        self.assertEqual(by["Active"]["did_not_return"], 0)                # member 2 kept visiting
        self.assertTrue(result["predictive"])

    def test_a_useless_rule_is_reported_as_useless(self):
        # nobody ever stops: flagged members come back as often as the others
        records = []
        for m in range(1, 7):
            for n in range(30):
                records.append(rec(m, date(2015, 1, 1) + timedelta(days=7 * n + (m % 2) * 40 * (n == 10)), "tea"))
        db, repo = build(records)
        result = ChurnMonitor(repo).evaluate("2015-04-30", horizon_days=60)
        db.close()
        self.assertFalse(result["predictive"])
        self.assertIn("NOT", result["verdict"])

    def test_bad_input(self):
        with self.assertRaises(ChurnError):
            self.monitor.assess(as_of="yesterday")
        with self.assertRaises(ChurnError):
            self.monitor.evaluate("2015-12-30", horizon_days=180)         # no data after that
        with self.assertRaises(ChurnError):
            self.monitor.evaluate(horizon_days=1)


@unittest.skipUnless(os.path.exists(REAL_DB), "the real database has not been built")
class TestOnRealData(unittest.TestCase):

    def setUp(self):
        self.db = DatabaseManager(REAL_DB)
        self.db.connect()
        self.repo = BasketRepository(self.db)

    def tearDown(self):
        self.db.close()

    def test_every_member_gets_a_segment(self):
        result = CustomerSegmenter(self.repo).segment(4)
        self.assertEqual(sum(s["size"] for s in result["segments"]), 3898)

    def test_communities_beat_components_on_loose_settings(self):
        graph = lambda: ItemGraph.from_baskets([b["items"] for b in self.repo.search_baskets()])
        result = CommunityDetector(graph).detect(10, 1.2, 3)
        self.assertEqual(result["components"]["largest"], 71)          # the giant group the old method makes
        self.assertLess(max(c["size"] for c in result["communities"]), 20)
        self.assertGreater(result["modularity"], result["components"]["modularity"])

    def test_the_shop_trend_is_a_significant_fall(self):
        """The shop sells fewer baskets per month in 2015 (but bigger ones): the straight line
        finds that fall, and its residuals still show a pattern (Durbin-Watson well below 2)."""
        result = DemandForecaster(self.repo).forecast(months=3)
        self.assertEqual(len(result["forecast"]), 3)
        self.assertTrue(result["trend"]["slope_significant"])
        self.assertLess(result["trend"]["slope"], -3)
        self.assertLess(result["trend"]["durbin_watson"], 1.6)
        self.assertTrue(result["beats_baseline"])                  # a regression beats "same as last month"
        self.assertIn(result["method"], DemandForecaster.METHODS)

    def test_stocking_table_finds_more_movers_than_chance_would(self):
        result = DemandForecaster(self.repo).forecast_items(5)
        self.assertEqual(result["month"], "2016-01")
        self.assertGreater(result["rising"] + result["falling"], 2 * result["expected_by_chance"])

    def test_churn_status_is_reported_as_not_predictive(self):
        result = ChurnMonitor(self.repo).evaluate()
        self.assertFalse(result["predictive"])
