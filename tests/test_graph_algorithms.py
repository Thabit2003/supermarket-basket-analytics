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
import re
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

    def test_recommend_defaults_to_confidence_not_lift(self):
        default = self.alg.recommend("tea", k=5, min_together=1)
        self.assertEqual(default, self.alg.recommend("tea", k=5, by="confidence", min_together=1))
        self.assertEqual([r["item"] for r in default][0], "coffee")    # the share of tea baskets: 50%
        self.assertNotEqual([r["item"] for r in default],
                            [r["item"] for r in self.alg.recommend("tea", k=5, by="lift", min_together=1)])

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

    def test_a_direct_partner_reachable_in_two_steps_is_still_left_out(self):
        # A triangle: x-y, y-z and x-z. z is a direct partner of x, but also two steps away
        # through y. The chain above cannot test this, because there no partner is two steps away.
        triangle = GraphAlgorithms(ItemGraph.from_baskets([["x", "y"], ["y", "z"], ["x", "z"], ["z", "w"]]))
        items = [r["item"] for r in triangle.two_hop_recommendations("x", k=5, min_together=1)]
        self.assertEqual(items, ["w"])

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


# ======================================================================
# Extra tests found by mutation testing: each one pins down a detail the tests above left open.
# ======================================================================

def hub_baskets():
    """13 baskets around 'hub', worked out by hand.

    hub is in 9 baskets: with zebra 4 times, with yam 3 times, with apple 2 times.
    zebra is also bought alone 4 times, so zebra is in 8 baskets, yam in 3 and apple in 2.
        confidence = together / 9 : zebra 4/9, yam 3/9, apple 2/9
        lift = together * 13 / (9 * baskets of the partner):
               zebra 4*13/(9*8) = 0.722, yam 3*13/(9*3) = 1.444, apple 2*13/(9*2) = 1.444
    """
    return [["hub", "zebra"]] * 4 + [["hub", "yam"]] * 3 + [["hub", "apple"]] * 2 + [["zebra"]] * 4


class TestRecommendRanking(unittest.TestCase):
    """The order and the scores of recommend(), on names that are NOT in alphabetical order."""

    def setUp(self):
        self.alg = GraphAlgorithms(ItemGraph.from_baskets(hub_baskets()))

    def test_confidence_order_and_scores(self):
        # Checked: best confidence first, even though that is reverse alphabetical order.
        rows = self.alg.recommend("hub", by="confidence", min_together=1)
        self.assertEqual([r["item"] for r in rows], ["zebra", "yam", "apple"])
        for row, expected in zip(rows, (4 / 9, 3 / 9, 2 / 9)):
            self.assertAlmostEqual(row["confidence"], expected)
        self.assertEqual([r["together"] for r in rows], [4, 3, 2])

    def test_lift_order_and_scores(self):
        # Checked: yam and apple tie on lift (13/9 each), and the one bought together more often wins.
        rows = self.alg.recommend("hub", by="lift", min_together=1)
        self.assertEqual([r["item"] for r in rows], ["yam", "apple", "zebra"])
        for row, expected in zip(rows, (13 / 9, 13 / 9, 4 * 13 / (9 * 8))):
            self.assertAlmostEqual(row["lift"], expected)

    def test_together_order(self):
        rows = self.alg.recommend("hub", by="together", min_together=1)
        self.assertEqual([r["item"] for r in rows], ["zebra", "yam", "apple"])

    def test_equal_scores_are_ordered_by_name_whatever_the_ranking(self):
        # 'zeta' is met before 'alpha' (the first basket holds hub and zeta), but both are bought
        # with hub once and in one basket, so every score ties and the earlier name must come first.
        graph = ItemGraph.from_baskets([["hub", "zeta"], ["alpha", "hub"]])
        self.assertEqual(list(graph.neighbours("hub")), ["zeta", "alpha"])
        for by in ("confidence", "together", "lift"):
            rows = GraphAlgorithms(graph).recommend("hub", by=by, min_together=1)
            self.assertEqual([r["item"] for r in rows], ["alpha", "zeta"], by)

    def test_for_one_item_confidence_and_together_agree_but_lift_does_not(self):
        # confidence = together / (baskets of the chosen item), and that divisor is the same for
        # every partner, so for one item the two rankings can never differ. Lift also divides by
        # the partner's own basket count, so it can.
        by = {name: [r["item"] for r in self.alg.recommend("hub", by=name, min_together=1)]
              for name in ("confidence", "together", "lift")}
        self.assertEqual(by["confidence"], by["together"])
        self.assertNotEqual(by["confidence"], by["lift"])

    def test_every_row_carries_all_three_scores(self):
        row = self.alg.recommend("hub", k=1, by="together", min_together=1)[0]
        self.assertEqual(row["item"], "zebra")
        self.assertAlmostEqual(row["confidence"], 4 / 9)
        self.assertAlmostEqual(row["lift"], 4 * 13 / (9 * 8))


class TestSkippingWeakLinks(unittest.TestCase):
    """A link below min_together is skipped, and the search carries on to the later ones."""

    def test_recommend_keeps_going_after_a_weak_partner(self):
        # The first basket gives 'hub' its first neighbour, 'aaa', seen only once.
        # So the weak partner comes BEFORE the strong one in the neighbour list.
        graph = ItemGraph.from_baskets([["hub", "aaa"]] + [["hub", "bbb"]] * 3)
        self.assertEqual(list(graph.neighbours("hub")), ["aaa", "bbb"])
        rows = GraphAlgorithms(graph).recommend("hub", min_together=2)
        self.assertEqual([r["item"] for r in rows], ["bbb"])

    def test_two_hop_keeps_going_after_a_weak_first_ring_partner(self):
        # 'weak' is the first partner of s but seen once; 'strong' follows and leads to 'goal'.
        graph = ItemGraph.from_baskets([["s", "weak"]] + [["s", "strong"]] * 2 + [["strong", "goal"]] * 2)
        self.assertEqual(list(graph.neighbours("s")), ["weak", "strong"])
        rows = GraphAlgorithms(graph).two_hop_recommendations("s", min_together=2)
        self.assertEqual([r["item"] for r in rows], ["goal"])

    def test_two_hop_keeps_going_after_a_weak_second_ring_link(self):
        # 'mid' meets 'faint' (once) before 'goal' (twice).
        graph = ItemGraph.from_baskets([["s", "mid"]] * 2 + [["mid", "faint"]] + [["mid", "goal"]] * 2)
        self.assertEqual(list(graph.neighbours("mid")), ["s", "faint", "goal"])
        rows = GraphAlgorithms(graph).two_hop_recommendations("s", min_together=2)
        self.assertEqual([r["item"] for r in rows], ["goal"])

    def test_two_hop_keeps_going_after_the_item_itself_and_a_direct_partner(self):
        # The neighbours of 'd' are, in this order: b (the item itself), c (a direct partner of b),
        # then e (a real candidate). Stopping at the first two would lose e.
        graph = ItemGraph.from_baskets([["b", "d"], ["c", "d"], ["b", "c"], ["d", "e"]])
        self.assertEqual(list(graph.neighbours("d")), ["b", "c", "e"])
        rows = GraphAlgorithms(graph).two_hop_recommendations("b", min_together=1)
        self.assertEqual([r["item"] for r in rows], ["e"])
        self.assertEqual(rows[0]["via"], ["d"])


class TestRankedOrder(unittest.TestCase):
    """The tie-break inside _Ranked and top_k: equal scores, then the earlier name wins."""

    def test_with_equal_scores_the_later_name_ranks_lower(self):
        earlier = _Ranked((1,), ("a",), "a")
        later = _Ranked((1,), ("b",), "b")
        self.assertTrue(later < earlier)
        self.assertFalse(earlier < later)

    def test_a_pair_name_is_compared_item_by_item(self):
        first = _Ranked((1,), ("a", "b"), "ab")
        second = _Ranked((1,), ("a", "c"), "ac")
        self.assertTrue(second < first)
        self.assertFalse(first < second)

    def test_a_higher_score_beats_an_earlier_name(self):
        high_but_late = _Ranked((2,), ("z",), "z")
        low_but_early = _Ranked((1,), ("a",), "a")
        self.assertTrue(low_but_early < high_but_late)
        self.assertFalse(high_but_late < low_but_early)

    def test_the_score_is_compared_before_the_name_when_both_differ(self):
        self.assertTrue(_Ranked((1, 5), ("a",), None) < _Ranked((2, 0), ("z",), None))

    def test_identical_candidates_do_not_rank_below_each_other(self):
        one = _Ranked((1,), ("a",), "x")
        two = _Ranked((1,), ("a",), "y")
        self.assertFalse(one < two)
        self.assertFalse(two < one)

    def test_top_k_gives_the_same_order_whatever_order_the_candidates_arrive_in(self):
        names = ["c", "a", "d", "b"]
        for arrival in (names, names[::-1], sorted(names)):
            entries = [_Ranked((1,), (n,), n) for n in arrival]
            self.assertEqual([e.payload for e in top_k(entries, 3)], ["a", "b", "c"])

    def test_top_k_keeps_the_earlier_name_when_the_heap_is_full_of_ties(self):
        # k = 1: 'b' arrives first, and 'a' (equal score, earlier name) must replace it.
        entries = [_Ranked((1,), ("b",), "b"), _Ranked((1,), ("a",), "a")]
        self.assertEqual([e.payload for e in top_k(entries, 1)], ["a"])
        # and a later name must NOT replace an earlier one
        entries = [_Ranked((1,), ("a",), "a"), _Ranked((1,), ("b",), "b")]
        self.assertEqual([e.payload for e in top_k(entries, 1)], ["a"])


class TestMostConnectedOrder(unittest.TestCase):

    def test_equal_partners_and_equal_baskets_come_out_alphabetically(self):
        # Four items, each with 1 partner and in 1 basket.
        graph = ItemGraph.from_baskets([["pear", "apple"], ["mango", "kiwi"]])
        alg = GraphAlgorithms(graph)
        self.assertEqual([r["item"] for r in alg.most_connected_items(10)], ["apple", "kiwi", "mango", "pear"])
        self.assertEqual([r["item"] for r in alg.most_connected_items(2)], ["apple", "kiwi"])

    def test_the_name_decides_ties_when_the_heap_is_full(self):
        # f has 2 partners; b and e both have 1 partner and 1 basket. With room for only two rows,
        # the tie between b and e must go to the earlier name, b.
        graph = ItemGraph.from_baskets([["f", "e"], ["b", "f"]])
        rows = GraphAlgorithms(graph).most_connected_items(2)
        self.assertEqual([r["item"] for r in rows], ["f", "b"])

    def test_more_baskets_beats_an_earlier_name_when_partners_are_equal(self):
        # y and z have 1 partner and 2 baskets; a and b have 1 partner and 1 basket.
        graph = ItemGraph.from_baskets([["y", "z"], ["y", "z"], ["a", "b"]])
        rows = GraphAlgorithms(graph).most_connected_items(10)
        self.assertEqual([r["item"] for r in rows], ["y", "z", "a", "b"])
        self.assertEqual([r["baskets"] for r in rows], [2, 2, 1, 1])

    def test_more_partners_beats_more_baskets(self):
        # w, x, y, z share one basket (3 partners each); p and q are together in 5 baskets (1 partner each).
        graph = ItemGraph.from_baskets([["x", "y", "z", "w"]] + [["p", "q"]] * 5)
        rows = GraphAlgorithms(graph).most_connected_items(10)
        self.assertEqual([r["item"] for r in rows], ["w", "x", "y", "z", "p", "q"])
        self.assertEqual([r["different_partners"] for r in rows], [3, 3, 3, 3, 1, 1])


class TestTwoHopRanking(unittest.TestCase):

    def test_candidates_are_ranked_by_shared_partners_not_by_name(self):
        # zz is reached through m and n, aa only through m, so zz must come first.
        baskets = ([["s", "m"]] * 2 + [["s", "n"]] * 2 + [["zz", "m"]] * 2 + [["zz", "n"]] * 2
                   + [["aa", "m"]] * 2)
        rows = GraphAlgorithms(ItemGraph.from_baskets(baskets)).two_hop_recommendations("s", min_together=2)
        self.assertEqual([r["item"] for r in rows], ["zz", "aa"])
        self.assertEqual([r["shared_partners"] for r in rows], [2, 1])
        self.assertEqual(rows[0]["via"], ["m", "n"])

    def test_equal_shared_partners_come_out_alphabetically(self):
        baskets = [["s", "m"], ["m", "zz"], ["m", "aa"]]
        rows = GraphAlgorithms(ItemGraph.from_baskets(baskets)).two_hop_recommendations("s", min_together=1)
        self.assertEqual([r["item"] for r in rows], ["aa", "zz"])

    def test_via_lists_at_most_three_partners_in_alphabetical_order(self):
        # Four partners lead to 'goal'. They are met in the order p4, p3, p2, p1, so only
        # sorting gives p1, p2, p3.
        baskets = [["s", p] for p in ("p4", "p3", "p2", "p1")] + [["goal", p] for p in ("p4", "p3", "p2", "p1")]
        graph = ItemGraph.from_baskets(baskets)
        self.assertEqual(list(graph.neighbours("s")), ["p4", "p3", "p2", "p1"])
        row = GraphAlgorithms(graph).two_hop_recommendations("s", min_together=1)[0]
        self.assertEqual(row["item"], "goal")
        self.assertEqual(row["shared_partners"], 4)
        self.assertEqual(row["via"], ["p1", "p2", "p3"])

    def test_via_lists_all_when_there_are_three_or_fewer(self):
        baskets = [["s", "p2"], ["s", "p1"], ["goal", "p2"], ["goal", "p1"]]
        row = GraphAlgorithms(ItemGraph.from_baskets(baskets)).two_hop_recommendations("s", min_together=1)[0]
        self.assertEqual(row["via"], ["p1", "p2"])


def star_baskets(partners=12, times=25):
    """A hub bought with each of `partners` different items `times` times."""
    return [["hub", f"p{i:02d}"] for i in range(partners) for _ in range(times)]


class TestDefaults(unittest.TestCase):
    """What each method does when it is called with no optional arguments."""

    def setUp(self):
        self.alg = GraphAlgorithms(ItemGraph.from_baskets(star_baskets()))    # 13 items, 12 pairs

    def test_top_pairs_defaults_to_ten_rows(self):
        self.assertEqual(len(self.alg.top_pairs()), 10)

    def test_most_connected_items_defaults_to_ten_rows(self):
        self.assertEqual(len(self.alg.most_connected_items()), 10)

    def test_recommend_defaults_to_five_rows(self):
        self.assertEqual(len(self.alg.recommend("hub")), 5)

    def test_two_hop_defaults_to_five_rows(self):
        # from p00 the only partner is hub, and hub leads to the other 11 items
        self.assertEqual(len(self.alg.two_hop_recommendations("p00")), 5)

    def test_recommend_ignores_a_pair_seen_nine_times_but_keeps_one_seen_ten_times(self):
        graph = ItemGraph.from_baskets([["h", "nine"]] * 9 + [["h", "ten"]] * 10)
        rows = GraphAlgorithms(graph).recommend("h")
        self.assertEqual([r["item"] for r in rows], ["ten"])

    def test_two_hop_ignores_links_seen_19_times_but_keeps_those_seen_20_times(self):
        baskets = ([["i", "m20"]] * 20 + [["i", "m19"]] * 19      # first ring: m20 kept, m19 dropped
                   + [["m20", "x"]] * 20 + [["m20", "z"]] * 19    # second ring: x kept, z dropped
                   + [["m19", "y"]] * 20)                          # y only reachable through the dropped m19
        rows = GraphAlgorithms(ItemGraph.from_baskets(baskets)).two_hop_recommendations("i")
        self.assertEqual([r["item"] for r in rows], ["x"])


class TestErrorMessages(unittest.TestCase):
    """The exact words of each error, so a changed message is noticed."""

    def setUp(self):
        self.alg = GraphAlgorithms(ItemGraph.from_baskets(BASKETS))

    def exact(self, message):
        return "^" + re.escape(message) + "$"

    def test_bad_k_message(self):
        message = self.exact("k must be a positive whole number.")
        for call in (lambda k: self.alg.top_pairs(k), lambda k: self.alg.most_connected_items(k),
                     lambda k: self.alg.recommend("tea", k), lambda k: self.alg.two_hop_recommendations("tea", k)):
            for bad in (0, -3, 2.5, "3", None, True):
                with self.assertRaisesRegex(GraphError, message):
                    call(bad)

    def test_top_pairs_bad_by_message(self):
        with self.assertRaisesRegex(GraphError, self.exact("by must be 'together' or 'lift'.")):
            self.alg.top_pairs(3, by="confidence")

    def test_recommend_bad_by_message(self):
        with self.assertRaisesRegex(GraphError, self.exact("by must be 'together', 'lift' or 'confidence'.")):
            self.alg.recommend("tea", by="size")

    def test_unknown_item_message(self):
        message = self.exact("'unicorn meat' is not in the graph.")
        with self.assertRaisesRegex(GraphError, message):
            self.alg.recommend("unicorn meat")
        with self.assertRaisesRegex(GraphError, message):
            self.alg.two_hop_recommendations("unicorn meat")
