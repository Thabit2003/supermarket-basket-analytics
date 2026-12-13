"""
pair_significance.py

Is any "bought together" link in this data stronger than chance would produce?

Why this matters: lift can be high for a pair simply because both items are rare and they met a few
times by luck. A high lift on its own is not evidence of a real link. This script asks the question
two ways, using only the cleaned database:

1. SHUFFLE TEST. Keep every basket's size and every item's total count, but deal the items out to
   the baskets at random (a "null" shop where nothing is linked). Repeat 200 times. Compare the
   strongest lift in the real data with the strongest lift in the shuffled shops, for the same
   minimum number of shared baskets.

2. SIGNIFICANCE TEST FOR EVERY PAIR. If item A is in n_a baskets and item B in n_b baskets out of N,
   chance alone gives the number of shared baskets a hypergeometric distribution. The p-value is the
   chance of seeing at least the observed number of shared baskets. With thousands of pairs tested
   some will look unusual by luck, so each p-value is multiplied by the number of pairs tested
   (the Bonferroni correction). A pair counts as a real link only if the corrected p-value is
   below 0.05.

Run from the project root:   py analysis/pair_significance.py
The results are saved in analysis/pair_significance_results.md.
"""

import math
import os
import random
import sys

sys.path.insert(0, os.getcwd())

from src.basket_repository import BasketRepository
from src.database_manager import DatabaseManager
from src.item_graph import ItemGraph

SHUFFLES = 200
FLOORS = (5, 10, 15, 20)


def log_choose(n, k):
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


def upper_tail(total, n_a, n_b, together):
    """P(X >= together) when X is hypergeometric: n_b baskets drawn from `total`, n_a of them 'marked'."""
    low = max(together, n_a + n_b - total)
    high = min(n_a, n_b)
    log_all = log_choose(total, n_b)
    p = 0.0
    for x in range(low, high + 1):
        p += math.exp(log_choose(n_a, x) + log_choose(total - n_a, n_b - x) - log_all)
    return min(1.0, p)


def shuffled_graph(sizes, pool, rng):
    """Deal the items out to baskets of the same sizes. If an item lands twice in one basket it counts once."""
    rng.shuffle(pool)
    graph, start = ItemGraph(), 0
    for size in sizes:
        graph.add_basket(pool[start:start + size])
        start += size
    return graph


def strongest_lift(graph, floor):
    best = 0.0
    for a, b, together in graph.edges():
        if together >= floor:
            best = max(best, graph.lift(a, b))
    return best


def main():
    db = DatabaseManager("data/processed/supermarket.db")
    db.connect()
    baskets = [b["items"] for b in BasketRepository(db).search_baskets()]
    graph = ItemGraph.from_baskets(baskets)
    total = graph.total_baskets
    edges = graph.edges()
    lines = ["# Are the item links stronger than chance?", "",
             f"{total:,} baskets, {graph.node_count()} items, {len(edges):,} pairs bought together at least once.", ""]

    # ---- 2. significance of every pair
    corrected = []
    for a, b, together in edges:
        p = upper_tail(total, graph.item_count(a), graph.item_count(b), together)
        corrected.append((min(1.0, p * len(edges)), p, a, b, together, graph.lift(a, b)))
    corrected.sort()
    real = [row for row in corrected if row[0] < 0.05]
    lines += ["## Test for every pair (hypergeometric, Bonferroni-corrected)", "",
              f"Pairs tested: {len(edges):,}. Pairs significant at 0.05 after correction: **{len(real)}**.", "",
              "| Pair | Baskets together | Lift | p-value | Corrected p |", "|---|---|---|---|---|"]
    for corr, p, a, b, together, lift in corrected[:5]:
        lines.append(f"| {a} + {b} | {together} | {lift:.2f} | {p:.2g} | {corr:.2g} |")
    lines.append("")
    lines.append("The five pairs with the smallest corrected p-values are shown, whether or not they pass.")

    # ---- 1. shuffle test
    rng = random.Random(1)
    sizes = [len(set(items)) for items in baskets]
    pool = [item for items in baskets for item in sorted(set(items))]
    real_best = {floor: strongest_lift(graph, floor) for floor in FLOORS}
    shuffled = {floor: [] for floor in FLOORS}
    for _ in range(SHUFFLES):
        null = shuffled_graph(sizes, pool, rng)
        for floor in FLOORS:
            shuffled[floor].append(strongest_lift(null, floor))
    lines += ["", "## Shuffle test (strongest lift, real data against 200 shuffled shops)", "",
              "| Minimum shared baskets | Real data | Shuffled shops: median | Shuffled shops: highest | Shuffles at or above the real value |",
              "|---|---|---|---|---|"]
    for floor in FLOORS:
        values = sorted(shuffled[floor])
        median = values[len(values) // 2]
        at_or_above = sum(1 for v in values if v >= real_best[floor])
        lines.append(f"| {floor} | {real_best[floor]:.2f} | {median:.2f} | {values[-1]:.2f} | {at_or_above} of {SHUFFLES} |")
    lines += ["", "If the real strongest lift is no higher than what shuffled shops (where nothing is linked) produce,",
              "then the top lift values are what chance gives, and lift alone should not be read as a real link."]

    text = "\n".join(lines) + "\n"
    print(text)
    with open(os.path.join("analysis", "pair_significance_results.md"), "w", encoding="utf-8") as handle:
        handle.write(text)
    db.close()


if __name__ == "__main__":
    main()
