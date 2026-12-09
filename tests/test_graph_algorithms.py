"""
test_graph_algorithms.py

Tests for the algorithms in graph_algorithms.py: the heap ranking, the
recommendations, the breadth-first search and the shopping missions.

Besides hand-worked examples, two kinds of "cross-check" test are used:
    * the heap must give the SAME answer as simply sorting everything;
    * the graph must give the SAME pairs as the independent SQL query.
Two different methods agreeing is strong evidence both are right.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import os
import random
import unittest
from datetime import date

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager
from src.graph_algorithms import GraphAlgorithms, top_k, _Ranked
from src.item_graph import ItemGraph, GraphError

REAL_DB = os.path.join("data", "processed", "supermarket.db")

# Same baskets as test_item_graph.py. Lifts (worked out by hand):
#   butter+whole milk 3.0, butter+tea 1.5, coffee+tea 1.0, tea+whole milk 0.75
BASKETS = [
    ["tea", "coffee"],
    ["tea"],
    ["tea", "butter", "whole milk"],
    ["tea", "coffee"],
    ["coffee"],
    ["whole milk"],
]


class TestTopK(unittest.TestCase):
    """The heap helper on its own."""

    def make(self, numbers):
        return [_Ranked((n,), (str(n),), n) for n in numbers]

    def test_returns_the_best_k_best_first(self):
        result = top_k(self.make([5, 1, 9, 3, 7]), 3)
        self.assertEqual([entry.payload for entry in result], [9, 7, 5])

    def test_k_larger_than_the_data(self):
        result = top_k(self.make([2, 1]), 10)
        self.assertEqual([entry.payload for entry in result], [2, 1])

    def test_empty_input(self):
        self.assertEqual(top_k([], 3), [])

    def test_ties_are_broken_by_name_a_before_b(self):
        entries = [_Ranked((1,), ("b",), "b"), _Ranked((1,), ("a",), "a"),
                   _Ranked((1,), ("c",), "c")]
        result = top_k(entries, 2)
        self.assertEqual([entry.payload for entry in result], ["a", "b"])

    def test_heap_gives_the_same_answer_as_a_full_sort(self):
        # Try many random lists and several values of k.
        random.seed(42)
        for _ in range(200):
            numbers = [random.randint(0, 20) for _ in range(random.randint(0, 40))]
            entries = [_Ranked((n,), (f"{i:03d}",), (n, i)) for i, n in enumerate(numbers)]
            k = random.randint(1, 15)
            # The plain way: sort everything, best first (higher number, then earlier name).
            expected = sorted(entries, key=lambda e: (-e.scores[0], e.names))[:k]
            got = top_k(entries, k)
            self.assertEqual([e.payload for e in got], [e.payload for e in expected])


class TestTopPairs(unittest.TestCase):

    def setUp(self):
        self.graph = ItemGraph.from_baskets(BASKETS)
        self.alg = GraphAlgorithms(self.graph)

    def test_top_pair_by_count(self):
        best = self.alg.top_pairs(1)[0]
        self.assertEqual((best["item_a"], best["item_b"]), ("coffee", "tea"))
        self.assertEqual(best["together"], 2)
        self.assertAlmostEqual(best["support"], 2 / 6)
        self.assertAlmostEqual(best["confidence_a_to_b"], 2 / 3)
        self.assertAlmostEqual(best["confidence_b_to_a"], 2 / 4)
        self.assertAlmostEqual(best["lift"], 1.0)

    def test_equal_counts_are_ordered_by_name(self):
        rows = self.alg.top_pairs(10)
        pairs = [(r["item_a"], r["item_b"]) for r in rows]
        self.assertEqual(pairs, [("coffee", "tea"), ("butter", "tea"),
                                 ("butter", "whole milk"), ("tea", "whole milk")])

    def test_top_pairs_by_lift(self):
        rows = self.alg.top_pairs(10, by="lift")
        self.assertEqual([round(r["lift"], 2) for r in rows], [3.0, 1.5, 1.0, 0.75])

    def test_k_limits_the_result(self):
        self.assertEqual(len(self.alg.top_pairs(2)), 2)

    def test_min_together(self):
        self.assertEqual(len(self.alg.top_pairs(10, min_together=2)), 1)

    def test_bad_arguments(self):
        for bad_k in (0, -1, "3", None, True):
            with self.assertRaises(GraphError):
                self.alg.top_pairs(bad_k)
        with self.assertRaises(GraphError):
            self.alg.top_pairs(3, by="size")

    def test_empty_graph_gives_no_pairs(self):
        self.assertEqual(GraphAlgorithms(ItemGraph()).top_pairs(5), [])

    def test_most_connected_items(self):
        rows = self.alg.most_connected_items(2)
        self.assertEqual(rows[0]["item"], "tea")                 # 3 different partners
        self.assertEqual(rows[0]["different_partners"], 3)
        self.assertEqual(len(rows), 2)


class TestRecommendations(unittest.TestCase):

    def setUp(self):
        self.alg = GraphAlgorithms(ItemGraph.from_baskets(BASKETS))

    def test_recommend_by_lift(self):
        rows = self.alg.recommend("tea", k=5, by="lift", min_together=1)
        self.assertEqual([r["item"] for r in rows], ["butter", "coffee", "whole milk"])
        self.assertEqual([round(r["lift"], 2) for r in rows], [1.5, 1.0, 0.75])

    def test_recommend_by_count(self):
        rows = self.alg.recommend("tea", k=5, by="together", min_together=1)
        self.assertEqual(rows[0]["item"], "coffee")
        self.assertEqual(rows[0]["together"], 2)
        self.assertAlmostEqual(rows[0]["confidence"], 0.5)

    def test_recommend_never_includes_the_item_itself(self):
        rows = self.alg.recommend("tea", k=10, min_together=1)
        self.assertNotIn("tea", [r["item"] for r in rows])

    def test_recommend_min_together_filters(self):
        rows = self.alg.recommend("tea", k=10, min_together=2)
        self.assertEqual([r["item"] for r in rows], ["coffee"])

    def test_recommend_unknown_item_raises_error(self):
        with self.assertRaises(GraphError):
            self.alg.recommend("unicorn meat")

    def test_recommend_bad_by_raises_error(self):
        with self.assertRaises(GraphError):
            self.alg.recommend("tea", by="size")


class TestTwoHop(unittest.TestCase):
    """
    A small chain:  a - b - c - d     (a and c were never bought together)
    Baskets: a+b twice, b+c twice, c+d once.
    """

    def setUp(self):
        graph = ItemGraph.from_baskets([["a", "b"], ["a", "b"], ["b", "c"], ["b", "c"], ["c", "d"]])
        self.alg = GraphAlgorithms(graph)

    def test_finds_the_friend_of_a_friend(self):
        rows = self.alg.two_hop_recommendations("a", k=5, min_together=2)
        self.assertEqual([r["item"] for r in rows], ["c"])
        self.assertEqual(rows[0]["shared_partners"], 1)
        self.assertEqual(rows[0]["via"], ["b"])

    def test_weak_links_are_not_followed(self):
        # c-d was seen only once, so d is not reachable with min_together=2.
        items = [r["item"] for r in self.alg.two_hop_recommendations("a", k=5, min_together=2)]
        self.assertNotIn("d", items)

    def test_direct_partners_are_not_recommended(self):
        items = [r["item"] for r in self.alg.two_hop_recommendations("b", k=5, min_together=1)]
        self.assertNotIn("a", items)
        self.assertNotIn("c", items)
        self.assertIn("d", items)    # d is two steps from b, via c

    def test_item_with_no_strong_partners_gives_nothing(self):
        self.assertEqual(self.alg.two_hop_recommendations("d", k=5, min_together=2), [])

    def test_more_shared_partners_ranks_higher(self):
        # x links to m and n; y links only to m. Starting from s (linked to m and n),
        # x is reached through two items, y through one.
        baskets = [["s", "m"], ["s", "m"], ["s", "n"], ["s", "n"],
                   ["x", "m"], ["x", "m"], ["x", "n"], ["x", "n"], ["y", "m"], ["y", "m"]]
        alg = GraphAlgorithms(ItemGraph.from_baskets(baskets))
        rows = alg.two_hop_recommendations("s", k=5, min_together=2)
        self.assertEqual([r["item"] for r in rows], ["x", "y"])
        self.assertEqual([r["shared_partners"] for r in rows], [2, 1])

    def test_unknown_item_raises_error(self):
        with self.assertRaises(GraphError):
            self.alg.two_hop_recommendations("zzz")


class TestShoppingMissions(unittest.TestCase):

    def setUp(self):
        self.alg = GraphAlgorithms(ItemGraph.from_baskets(BASKETS))

    def test_one_mission_when_links_are_loose(self):
        # Strong edges (lift >= 1.0): coffee-tea, butter-tea, butter-whole milk.
        missions = self.alg.shopping_missions(min_together=1, min_lift=1.0, min_size=2)
        self.assertEqual(len(missions), 1)
        self.assertEqual(missions[0]["items"], ["butter", "coffee", "tea", "whole milk"])
        self.assertEqual(missions[0]["strong_links"], 3)
        self.assertEqual(missions[0]["average_lift"], 1.83)       # (1.0 + 1.5 + 3.0) / 3

    def test_stricter_lift_splits_off_items(self):
        # Edges with lift >= 1.5: butter-tea, butter-whole milk. Coffee drops out.
        missions = self.alg.shopping_missions(min_together=1, min_lift=1.5, min_size=2)
        self.assertEqual(len(missions), 1)
        self.assertEqual(missions[0]["items"], ["butter", "tea", "whole milk"])
        self.assertEqual(missions[0]["average_lift"], 2.25)       # (1.5 + 3.0) / 2

    def test_min_size_hides_small_groups(self):
        self.assertEqual(self.alg.shopping_missions(1, 1.5, min_size=4), [])

    def test_min_together_hides_rare_pairs(self):
        # Only coffee+tea were bought together twice, so only they survive a minimum of 2...
        missions = self.alg.shopping_missions(min_together=2, min_lift=1.0, min_size=2)
        self.assertEqual([m["items"] for m in missions], [["coffee", "tea"]])
        # ...and no pair was bought together 3 times, so nothing survives a minimum of 3.
        self.assertEqual(self.alg.shopping_missions(min_together=3, min_lift=1.0, min_size=2), [])

    def test_two_separate_groups_are_not_merged(self):
        baskets = ([["a", "b"]] * 5 + [["c", "d"]] * 5 + [["a"]] * 5 + [["c"]] * 5
                   + [["b"]] * 5 + [["d"]] * 5)
        alg = GraphAlgorithms(ItemGraph.from_baskets(baskets))
        missions = alg.shopping_missions(min_together=5, min_lift=1.0, min_size=2)
        self.assertEqual([m["items"] for m in missions], [["a", "b"], ["c", "d"]])

    def test_biggest_mission_comes_first(self):
        baskets = ([["a", "b", "c"]] * 6 + [["x", "y"]] * 6 + [["a"]] * 6 + [["x"]] * 6
                   + [["q"]] * 20)
        alg = GraphAlgorithms(ItemGraph.from_baskets(baskets))
        missions = alg.shopping_missions(min_together=6, min_lift=1.0, min_size=2)
        self.assertEqual([m["size"] for m in missions], [3, 2])

    def test_empty_graph_has_no_missions(self):
        self.assertEqual(GraphAlgorithms(ItemGraph()).shopping_missions(), [])

    def test_every_item_is_in_at_most_one_mission(self):
        missions = self.alg.shopping_missions(min_together=1, min_lift=0.0, min_size=1)
        seen = []
        for mission in missions:
            seen.extend(mission["items"])
        self.assertEqual(len(seen), len(set(seen)))


def rec(member, day, item):
    return {"Member_number": member, "Date": day, "itemDescription": item}


SAMPLE_RECORDS = [
    rec(1, date(2015, 1, 10), "tea"), rec(1, date(2015, 1, 10), "coffee"),
    rec(1, date(2015, 1, 20), "tea"),
    rec(1, date(2015, 2, 10), "tea"), rec(1, date(2015, 2, 10), "butter"),
    rec(1, date(2015, 2, 10), "whole milk"),
    rec(2, date(2015, 1, 10), "tea"), rec(2, date(2015, 1, 10), "coffee"),
    rec(2, date(2015, 2, 15), "coffee"),
    rec(3, date(2015, 3, 5), "whole milk"),
]


class CrossCheck:
    """Compares the graph's pairs with the SQL query's pairs."""

    def compare(self, test, graph_alg, analytics, k, min_together, by):
        graph_rows = graph_alg.top_pairs(k, min_together=min_together, by=by)
        sql_rows = analytics.top_pairs(k, min_together=min_together, sort_by=by)
        test.assertEqual(len(graph_rows), len(sql_rows))
        for g, s in zip(graph_rows, sql_rows.to_dict("records")):
            test.assertEqual((g["item_a"], g["item_b"]), (s["item_a"], s["item_b"]))
            test.assertEqual(g["together"], s["together"])
            test.assertAlmostEqual(g["lift"], s["lift"], places=2)
            test.assertAlmostEqual(g["support"], s["support"], places=4)
            test.assertAlmostEqual(g["confidence_a_to_b"], s["confidence_a_to_b"], places=4)


class TestGraphAgreesWithSQLOnSample(unittest.TestCase, CrossCheck):

    def test_same_pairs_same_order(self):
        db = DatabaseManager(":memory:")
        db.connect()
        db.create_schema("sql/schema.sql")
        db.load_records(SAMPLE_RECORDS, CategoryMapper())
        baskets = [b["items"] for b in BasketRepository(db).search_baskets()]
        alg = GraphAlgorithms(ItemGraph.from_baskets(baskets))
        analytics = BasketAnalytics(db)
        for by in ("together", "lift"):
            self.compare(self, alg, analytics, 10, 1, by)
        db.close()


@unittest.skipUnless(os.path.exists(REAL_DB), "run main.py first to build the real database")
class TestOnRealData(unittest.TestCase, CrossCheck):

    @classmethod
    def setUpClass(cls):
        cls.db = DatabaseManager(REAL_DB)
        cls.db.connect()
        baskets = [b["items"] for b in BasketRepository(cls.db).search_baskets()]
        cls.graph = ItemGraph.from_baskets(baskets)
        cls.alg = GraphAlgorithms(cls.graph)
        cls.analytics = BasketAnalytics(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_graph_size(self):
        self.assertEqual(self.graph.total_baskets, 14963)
        self.assertEqual(self.graph.node_count(), 165)
        self.assertEqual(self.graph.edge_count(), 6245)

    def test_total_edge_weight_matches_the_baskets(self):
        # A basket of n items has n*(n-1)/2 pairs, so the weights must add up to that.
        expected = sum(b["basket_size"] * (b["basket_size"] - 1) // 2
                       for b in BasketRepository(self.db).search_baskets())
        self.assertEqual(sum(w for _, _, w in self.graph.edges()), expected)

    def test_graph_matches_sql_ranked_by_count(self):
        self.compare(self, self.alg, self.analytics, 100, 1, "together")

    def test_graph_matches_sql_ranked_by_lift(self):
        self.compare(self, self.alg, self.analytics, 100, 20, "lift")

    def test_heap_matches_a_full_sort_on_real_pairs(self):
        everything = self.alg.top_pairs(10 ** 6, min_together=1)   # k so big it sorts all
        self.assertEqual(len(everything), self.graph.edge_count())
        for k in (1, 5, 25, 300):
            self.assertEqual(self.alg.top_pairs(k), everything[:k])

    def test_the_known_top_pair(self):
        best = self.alg.top_pairs(1)[0]
        self.assertEqual((best["item_a"], best["item_b"], best["together"]),
                         ("other vegetables", "whole milk", 222))


if __name__ == "__main__":
    unittest.main()
