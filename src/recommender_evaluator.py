"""
recommender_evaluator.py

RecommenderEvaluator: checks whether the "customers who bought this also bought" idea
actually works, instead of just assuming it does.

The test (called a hold-out test):
    1. Sort all baskets by date. The EARLIEST 80% are the training baskets, the LATEST 20% are
       the test baskets. The graph is built from the training baskets only, so the methods
       never see the baskets they are tested on.
    2. For each test basket with at least two different items, hide ONE item at a time and
       show the rest to each method. The method gives 5 suggestions.
    3. It scores a HIT if the hidden item is among the 5 suggestions.

Methods compared (each suggests items that are not already in the basket):
    random       a seeded random pick. A method must beat this to be worth anything.
    popular      the 5 items bought in the most training baskets. It ignores the basket.
    together     adds up how many baskets each candidate shared with the basket's items.
    confidence   adds up the confidence from each basket item to the candidate.
    lift         adds up the lift, using only pairs seen at least min_together times.

Why this is useful: lift looks clever, but it favours rare items, while shoppers mostly buy
common ones. The test shows which method is actually right more often. Every method uses the
same tie-break (item name) so the result is the same every run.
"""

import random

from src.graph_algorithms import _Ranked, top_k
from src.item_graph import ItemGraph
from src.errors import BasketAtlasError


class EvaluationError(BasketAtlasError):
    """Raised when the test cannot be run (for example, too few baskets)."""


class RecommenderEvaluator:
    METHODS = ("random", "popular", "together", "confidence", "lift")

    def __init__(self, repository, suggestions=5, train_share=0.8, min_together=10, seed=1):
        if suggestions < 1:
            raise EvaluationError("suggestions must be at least 1.")
        if not 0.1 <= train_share <= 0.95:
            raise EvaluationError("train_share must be between 0.1 and 0.95.")
        self.repository = repository
        self.suggestions = suggestions
        self.train_share = train_share
        self.min_together = min_together
        self.seed = seed

    # ------------------------------------------------------------------
    # Scoring one basket
    # ------------------------------------------------------------------
    def _pair_values(self, method, graph, item, cache):
        """What `item` adds to each partner's score, worked out once per item and then reused."""
        key = (method, item)
        if key not in cache:
            values = {}
            for candidate, together in graph.neighbours(item).items():
                if method == "together":
                    values[candidate] = together
                elif method == "confidence":
                    values[candidate] = graph.confidence(item, candidate)
                elif together >= self.min_together:          # lift ignores rarely seen pairs
                    values[candidate] = graph.lift(item, candidate)
            cache[key] = values
        return cache[key]

    def _popular_order(self, graph):
        """All items, most popular first (ties by name). Built once per test."""
        ranked = [_Ranked((graph.item_count(item),), (item,), item) for item in graph.items()]
        return [entry.payload for entry in top_k(ranked, len(ranked))]

    def _suggest(self, method, graph, basket, rng, popular_order, cache):
        """The suggested items for a basket, best first.

        Only items that share a basket with something in the basket can score above zero, so
        those are scored through the graph's neighbour lists. If fewer than k score above zero,
        the rest are filled in A to Z, which is exactly where a full ranking would put them.
        """
        shown = set(basket)
        if method == "random":
            candidates = [item for item in graph.items() if item not in shown]
            return rng.sample(candidates, min(self.suggestions, len(candidates)))
        if method == "popular":
            return [item for item in popular_order if item not in shown][:self.suggestions]

        scores = {}
        for item in basket:
            if not graph.has_item(item):
                continue
            for candidate, value in self._pair_values(method, graph, item, cache).items():
                if candidate not in shown:
                    scores[candidate] = scores.get(candidate, 0.0) + value
        ranked = [_Ranked((score,), (item,), item) for item, score in scores.items() if score > 0]
        found = [entry.payload for entry in top_k(ranked, self.suggestions)]
        if len(found) < self.suggestions:
            for item in graph.items():
                if item not in shown and item not in found:
                    found.append(item)
                    if len(found) == self.suggestions:
                        break
        return found

    @staticmethod
    def _verdict(rows):
        """One plain sentence: do the methods that look at the basket beat 'most popular'?"""
        by_method = {row["method"]: row for row in rows}
        popular = by_method["popular"]
        best = max((by_method[name] for name in ("together", "confidence", "lift")),
                   key=lambda row: row["hits"])
        gap = best["share"] - popular["share"]
        limit = best["margin"] + popular["margin"]
        if gap > limit:
            return (f"Suggestions from the basket ({best['method']}, {best['share']}%) beat the plain "
                    f"most-popular list ({popular['share']}%), so they add real value.")
        if gap < -limit:
            return (f"The plain most-popular list ({popular['share']}%) beat every method that looks "
                    f"at the basket (best: {best['method']}, {best['share']}%), so the basket adds nothing.")
        return (f"The best method that looks at the basket ({best['method']}, {best['share']}%) is no "
                f"better than the plain most-popular list ({popular['share']}%): the difference is "
                f"within the margin of error. Item links add little on this data.")

    # ------------------------------------------------------------------
    # The whole test
    # ------------------------------------------------------------------
    def evaluate(self, start_date=None, end_date=None):
        """Run the hold-out test. Returns a dictionary with the setup and one row per method."""
        baskets = self.repository.search_baskets(start_date=start_date, end_date=end_date)
        if len(baskets) < 20:
            raise EvaluationError("At least 20 baskets are needed to run the test.")
        baskets = sorted(baskets, key=lambda b: (b["purchase_date"], b["transaction_id"]))
        cut = int(len(baskets) * self.train_share)
        train, test = baskets[:cut], baskets[cut:]
        graph = ItemGraph.from_baskets([b["items"] for b in train])

        rng = random.Random(self.seed)
        popular_order = self._popular_order(graph)
        cache = {}
        hits = {method: 0 for method in self.METHODS}
        tested = 0
        for basket in test:
            items = sorted(set(basket["items"]))
            if len(items) < 2:
                continue
            for hidden in items:
                shown = [item for item in items if item != hidden]
                tested += 1
                for method in self.METHODS:
                    if hidden in self._suggest(method, graph, shown, rng, popular_order, cache):
                        hits[method] += 1
        if tested == 0:
            raise EvaluationError("The test baskets have no basket with two or more items.")

        rows = []
        for method in self.METHODS:
            share = hits[method] / tested
            margin = 1.96 * (share * (1 - share) / tested) ** 0.5
            rows.append({"method": method, "hits": hits[method], "tested": tested,
                         "share": round(100 * share, 1), "margin": round(100 * margin, 1)})
        rows.sort(key=lambda row: (-row["hits"], row["method"]))
        return {"verdict": self._verdict(rows), "train_baskets": len(train), "test_baskets": len(test), "tested": tested,
                "suggestions": self.suggestions, "train_until": train[-1]["purchase_date"],
                "test_from": test[0]["purchase_date"], "methods": rows}
