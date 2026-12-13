"""
test_recommender_evaluator.py

Tests for RecommenderEvaluator on a tiny hand-made shop where the right answer can be worked
out on paper.

The shop has 30 baskets. The first 24 (the training baskets) are 11 baskets of {tea, water}
and 13 baskets of {p1, p2, p3, p4, p5}. The last 6 (the test baskets) are all {tea, water}.
So:
    - hiding tea (or water) leaves the other one, and the pair was bought 11 times together,
      so every method that looks at the basket finds the hidden item (6 baskets x 2 = 12 tests);
    - "popular" suggests p1 to p5 (13 baskets each, more than tea or water at 11),
      so it never finds the hidden item.
"""

import unittest
from datetime import date, timedelta

from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager
from src.recommender_evaluator import EvaluationError, RecommenderEvaluator


def build_shop():
    records, member, day = [], 0, date(2015, 1, 1)

    def basket(items):
        nonlocal member, day
        member += 1
        day += timedelta(days=1)
        for item in items:
            records.append({"Member_number": member, "Date": day,
                            "itemDescription": item, "Quantity": 1})

    for _ in range(11):
        basket(["tea", "water"])
    for _ in range(13):
        basket(["p1", "p2", "p3", "p4", "p5"])
    for _ in range(6):
        basket(["tea", "water"])
    db = DatabaseManager(":memory:")
    db.connect()
    db.create_schema("sql/schema.sql")
    db.load_records(records, CategoryMapper())
    return db, BasketRepository(db)


class TestRecommenderEvaluator(unittest.TestCase):

    def setUp(self):
        self.db, self.repo = build_shop()
        self.addCleanup(self.db.close)
        self.result = RecommenderEvaluator(self.repo).evaluate()
        self.by_method = {row["method"]: row for row in self.result["methods"]}

    def test_the_split_is_the_earliest_80_percent_for_training(self):
        self.assertEqual(self.result["train_baskets"], 24)
        self.assertEqual(self.result["test_baskets"], 6)
        self.assertLess(self.result["train_until"], self.result["test_from"])

    def test_each_item_of_each_test_basket_is_hidden_once(self):
        self.assertEqual(self.result["tested"], 12)
        for row in self.result["methods"]:
            self.assertEqual(row["tested"], 12)

    def test_methods_that_use_the_basket_find_every_hidden_item(self):
        for method in ("together", "confidence", "lift"):
            self.assertEqual(self.by_method[method]["hits"], 12, method)
            self.assertEqual(self.by_method[method]["share"], 100.0)

    def test_popular_never_finds_it_because_it_ignores_the_basket(self):
        self.assertEqual(self.by_method["popular"]["hits"], 0)

    def test_random_cannot_beat_the_best_and_is_repeatable(self):
        self.assertLessEqual(self.by_method["random"]["hits"], 12)
        again = RecommenderEvaluator(self.repo).evaluate()
        self.assertEqual(self.result["methods"], again["methods"])

    def test_methods_are_listed_best_first(self):
        hits = [row["hits"] for row in self.result["methods"]]
        self.assertEqual(hits, sorted(hits, reverse=True))

    def test_lift_ignores_pairs_seen_fewer_times_than_the_minimum(self):
        strict = RecommenderEvaluator(self.repo, min_together=12).evaluate()
        lift = {row["method"]: row for row in strict["methods"]}["lift"]
        self.assertEqual(lift["hits"], 0)    # tea and water met only 11 times, below 12

    def test_when_no_test_basket_has_two_items_the_test_is_refused(self):
        self.db.connection.execute("DELETE FROM basket_items WHERE item_id = "
                                   "(SELECT item_id FROM items WHERE name = 'water')")
        with self.assertRaises(EvaluationError):
            RecommenderEvaluator(self.repo).evaluate()

    def test_too_few_baskets_is_refused(self):
        with self.assertRaises(EvaluationError):
            RecommenderEvaluator(self.repo).evaluate(start_date="2015-01-01",
                                                     end_date="2015-01-05")

    def test_bad_settings_are_refused(self):
        with self.assertRaises(EvaluationError):
            RecommenderEvaluator(self.repo, suggestions=0)
        with self.assertRaises(EvaluationError):
            RecommenderEvaluator(self.repo, train_share=1.0)


if __name__ == "__main__":
    unittest.main()
