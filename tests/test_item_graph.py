"""
test_item_graph.py

Tests for the ItemGraph data structure.

Most tests use this tiny set of baskets, worked out by hand:

    B1: tea, coffee            B4: tea, coffee
    B2: tea                    B5: coffee
    B3: tea, butter, whole milk    B6: whole milk

    6 baskets. tea is in 4, coffee in 3, whole milk in 2, butter in 1.
    The edges (pairs bought together) and their weights:
        coffee-tea 2,  butter-tea 1,  butter-whole milk 1,  tea-whole milk 1

Run all tests from the project root with:
    py -m unittest discover -v
"""

import unittest

from src.item_graph import ItemGraph, GraphError

BASKETS = [
    ["tea", "coffee"],
    ["tea"],
    ["tea", "butter", "whole milk"],
    ["tea", "coffee"],
    ["coffee"],
    ["whole milk"],
]


class TestBuilding(unittest.TestCase):

    def setUp(self):
        self.graph = ItemGraph.from_baskets(BASKETS)

    def test_counts(self):
        self.assertEqual(self.graph.total_baskets, 6)
        self.assertEqual(self.graph.node_count(), 4)
        self.assertEqual(self.graph.edge_count(), 4)

    def test_item_counts(self):
        self.assertEqual(self.graph.item_count("tea"), 4)
        self.assertEqual(self.graph.item_count("coffee"), 3)
        self.assertEqual(self.graph.item_count("whole milk"), 2)
        self.assertEqual(self.graph.item_count("butter"), 1)

    def test_items_are_sorted(self):
        self.assertEqual(self.graph.items(), ["butter", "coffee", "tea", "whole milk"])

    def test_weights(self):
        self.assertEqual(self.graph.weight("coffee", "tea"), 2)
        self.assertEqual(self.graph.weight("butter", "tea"), 1)
        self.assertEqual(self.graph.weight("coffee", "butter"), 0)   # never together

    def test_the_graph_is_undirected(self):
        # The weight must be the same whichever way round we ask.
        for a, b, weight in self.graph.edges():
            self.assertEqual(self.graph.weight(a, b), weight)
            self.assertEqual(self.graph.weight(b, a), weight)

    def test_edges_are_listed_once_each(self):
        edges = list(self.graph.edges())
        self.assertEqual(len(edges), 4)
        for a, b, weight in edges:
            self.assertLess(a, b)

    def test_neighbours_and_degree(self):
        self.assertEqual(self.graph.neighbours("tea"),
                         {"coffee": 2, "butter": 1, "whole milk": 1})
        self.assertEqual(self.graph.degree("tea"), 3)
        self.assertEqual(self.graph.degree("coffee"), 1)

    def test_density(self):
        # 4 items can form 6 pairs; 4 of them were bought together.
        self.assertAlmostEqual(self.graph.density(), 4 / 6)

    def test_same_item_twice_in_a_basket_counts_once(self):
        graph = ItemGraph.from_baskets([["tea", "tea", "coffee"]])
        self.assertEqual(graph.item_count("tea"), 1)
        self.assertEqual(graph.weight("tea", "coffee"), 1)

    def test_empty_basket_is_ignored(self):
        graph = ItemGraph.from_baskets([[], ["tea"]])
        self.assertEqual(graph.total_baskets, 1)

    def test_single_item_basket_adds_a_node_but_no_edge(self):
        graph = ItemGraph.from_baskets([["tea"]])
        self.assertEqual(graph.node_count(), 1)
        self.assertEqual(graph.edge_count(), 0)

    def test_empty_graph(self):
        graph = ItemGraph()
        self.assertEqual(graph.node_count(), 0)
        self.assertEqual(graph.density(), 0.0)
        self.assertEqual(list(graph.edges()), [])

    def test_order_of_baskets_does_not_matter(self):
        backwards = ItemGraph.from_baskets(list(reversed(BASKETS)))
        self.assertEqual(sorted(backwards.edges()), sorted(self.graph.edges()))


class TestMeasures(unittest.TestCase):

    def setUp(self):
        self.graph = ItemGraph.from_baskets(BASKETS)

    def test_support(self):
        self.assertAlmostEqual(self.graph.support("coffee", "tea"), 2 / 6)

    def test_confidence(self):
        self.assertAlmostEqual(self.graph.confidence("coffee", "tea"), 2 / 3)
        self.assertAlmostEqual(self.graph.confidence("tea", "coffee"), 2 / 4)

    def test_confidence_is_not_symmetrical(self):
        self.assertNotEqual(self.graph.confidence("coffee", "tea"),
                            self.graph.confidence("tea", "coffee"))

    def test_lift(self):
        self.assertAlmostEqual(self.graph.lift("coffee", "tea"), 1.0)           # 2*6 / (3*4)
        self.assertAlmostEqual(self.graph.lift("butter", "whole milk"), 3.0)    # 1*6 / (1*2)
        self.assertAlmostEqual(self.graph.lift("tea", "whole milk"), 0.75)      # 1*6 / (4*2)

    def test_lift_is_symmetrical(self):
        self.assertEqual(self.graph.lift("tea", "butter"), self.graph.lift("butter", "tea"))

    def test_lift_of_a_pair_never_bought_together_is_zero(self):
        self.assertEqual(self.graph.lift("coffee", "butter"), 0.0)


class TestErrors(unittest.TestCase):

    def setUp(self):
        self.graph = ItemGraph.from_baskets(BASKETS)

    def test_unknown_item_raises_error(self):
        with self.assertRaises(GraphError):
            self.graph.neighbours("unicorn meat")
        with self.assertRaises(GraphError):
            self.graph.weight("tea", "unicorn meat")
        with self.assertRaises(GraphError):
            self.graph.lift("unicorn meat", "tea")

    def test_has_item(self):
        self.assertTrue(self.graph.has_item("tea"))
        self.assertFalse(self.graph.has_item("unicorn meat"))


if __name__ == "__main__":
    unittest.main()


class TestTinyGraphs(unittest.TestCase):

    def test_two_items_bought_together_are_fully_connected(self):
        # One possible pair, and it exists, so the density is exactly 1.
        graph = ItemGraph.from_baskets([["tea", "coffee"]])
        self.assertEqual(graph.density(), 1.0)

    def test_support_of_the_pair_in_a_single_basket_is_one(self):
        # One basket in total, and it holds both items.
        graph = ItemGraph.from_baskets([["tea", "coffee"]])
        self.assertEqual(graph.support("tea", "coffee"), 1.0)
