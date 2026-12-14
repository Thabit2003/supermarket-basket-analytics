"""
graph_algorithms.py

Ranking and search on the item graph (see item_graph.py). Nothing here changes the graph.

    top_pairs                 the k strongest pairs of items
    most_connected_items      the items bought with the most different partners
    recommend                 "bought X, also bought ...": the direct partners of one item
    two_hop_recommendations   items linked to X only through its partners (breadth-first search)

Every ranking asks for the best k of many candidates, with k small. A heap of size k does that in
O(n log k); sorting all n candidates first costs O(n log n) and throws most of the order away.
benchmarks/results.md measures the difference.
"""

import heapq
from collections import deque

from src.item_graph import GraphError


class _Ranked:
    """One candidate in a ranking.

    heapq keeps the smallest value at the front, so "smaller" is defined as "worse": the front
    of the heap is then the candidate to drop when a better one arrives.

    scores : numbers where bigger is better, e.g. (lift, together)
    names  : tie-break, where the alphabetically earlier name wins, so equal scores always come
             out in the same order and results are repeatable
    """

    def __init__(self, scores, names, payload):
        self.scores = scores
        self.names = names
        self.payload = payload

    def __lt__(self, other):
        """True if this candidate ranks below the other one."""
        if self.scores != other.scores:
            return self.scores < other.scores
        return self.names > other.names   # a later name is the worse one


def top_k(candidates, k):
    """The best k candidates, best first.

    The heap holds the best k seen so far. A new candidate replaces the worst of them if it
    ranks higher, so each of the n candidates costs at most O(log k).
    """
    heap = []
    for candidate in candidates:
        if len(heap) < k:
            heapq.heappush(heap, candidate)
        elif heap[0] < candidate:          # the worst one kept ranks below the new one
            heapq.heapreplace(heap, candidate)
    return sorted(heap, reverse=True)      # best first


class GraphAlgorithms:
    """Algorithms that read an ItemGraph (they never change it)."""

    def __init__(self, graph):
        self.graph = graph

    def _check_k(self, k):
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise GraphError("k must be a positive whole number.")

    def top_pairs(self, k=10, min_together=1, by="together"):
        """The k best pairs of items.

        by="together" : most baskets containing the pair
        by="lift"     : strongest link compared with chance. Use min_together of 10 or more
                        here: a pair seen once or twice can have a huge lift by luck.
        """
        self._check_k(k)
        if by not in ("together", "lift"):
            raise GraphError("by must be 'together' or 'lift'.")

        graph = self.graph

        # Rank on the cheap numbers only; the full record (support, confidence, lift)
        # is built afterwards for the k winners, not for every pair.
        candidates = []
        for a, b, together in graph.edges():
            if together < min_together:
                continue
            if by == "lift":
                scores = (graph.lift(a, b), together)
            else:
                scores = (together,)   # equal counts fall back to the name tie-break
            candidates.append(_Ranked(scores, (a, b), (a, b, together)))

        results = []
        for entry in top_k(candidates, k):
            a, b, together = entry.payload
            results.append({
                "item_a": a,
                "item_b": b,
                "together": together,
                "support": graph.support(a, b),
                "confidence_a_to_b": graph.confidence(a, b),
                "confidence_b_to_a": graph.confidence(b, a),
                "lift": graph.lift(a, b),
            })
        return results

    def most_connected_items(self, k=10):
        """The k items bought with the most different other items (the hubs of the graph)."""
        self._check_k(k)
        candidates = []
        for item in self.graph.items():
            degree = self.graph.degree(item)
            record = {
                "item": item,
                "different_partners": degree,
                "baskets": self.graph.item_count(item),
            }
            candidates.append(_Ranked((degree, record["baskets"]), (item,), record))
        return [entry.payload for entry in top_k(candidates, k)]

    def recommend(self, item, k=5, by="confidence", min_together=10):
        """'Customers who bought this also bought ...': the item's direct partners, best k.

        Only the item's own partners are looked at, not every pair in the graph.

        The default is confidence (the share of this item's baskets that also hold the partner)
        because the hold-out test (RecommenderEvaluator) found it suggests the hidden item far more
        often than lift does. Lift is still available for spotting unusually strong links.
        """
        self._check_k(k)
        if by not in ("together", "lift", "confidence"):
            raise GraphError("by must be 'together', 'lift' or 'confidence'.")
        graph = self.graph
        graph.require_item(item)

        candidates = []
        for partner, together in graph.neighbours(item).items():
            if together < min_together:
                continue
            lift = graph.lift(item, partner)
            confidence = graph.confidence(item, partner)
            if by == "lift":
                scores = (lift, together)
            elif by == "confidence":
                scores = (confidence, together)
            else:
                scores = (together,)
            record = {"item": partner, "together": together,
                      "confidence": confidence, "lift": lift}
            candidates.append(_Ranked(scores, (partner,), record))
        return [entry.payload for entry in top_k(candidates, k)]

    def two_hop_recommendations(self, item, k=5, min_together=20):
        """Items not strongly bought with this one, but bought with the items that are.

        Breadth-first search in two rings: the item's strong partners (ring 1), then their
        strong partners (ring 2). An item in ring 2 that is not also in ring 1 is a candidate,
        and it ranks higher the more ring-1 items lead to it. Only links seen in at least
        min_together baskets are followed, so one-off pairs do not create false routes.
        """
        self._check_k(k)
        graph = self.graph
        graph.require_item(item)

        # ring 1: the strong direct partners
        ring_one = {}
        queue = deque()
        for partner, together in graph.neighbours(item).items():
            if together >= min_together:
                ring_one[partner] = together
                queue.append(partner)

        # ring 2: the strong partners of each ring-1 item
        found = {}   # candidate -> the ring-1 items that lead to it
        while queue:
            middle = queue.popleft()
            for candidate, together in graph.neighbours(middle).items():
                if together < min_together:
                    continue
                if candidate == item or candidate in ring_one:
                    continue   # the item itself, or already a direct partner
                found.setdefault(candidate, []).append(middle)

        candidates = []
        for candidate, middles in found.items():
            record = {
                "item": candidate,
                "shared_partners": len(middles),
                "via": sorted(middles)[:3],
            }
            candidates.append(_Ranked((len(middles),), (candidate,), record))
        return [entry.payload for entry in top_k(candidates, k)]
