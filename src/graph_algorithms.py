"""
graph_algorithms.py

Step 5b: the ALGORITHMS that work on the ItemGraph.

    1. top_pairs ................ ranks the best pairs using a HEAP
    2. most_connected_items ..... ranks items by how many partners they have
    3. recommend ................ "customers who bought X also bought..."
    4. two_hop_recommendations .. BREADTH-FIRST SEARCH for indirect links
    5. shopping_missions ........ finds GROUPS of items that belong together
                                  (connected components, found by BFS)

About the heap: the brief lists "priority queue or heap" as an option. It was learned separately
(Python's heapq module). The alternative would be to sort every candidate and keep the first k. The heap
does the same job in O(n log k) instead of O(n log n).
Breadth-first search and the queue (deque) are the standard graph-traversal tools.

Notation for the efficiency notes (Big-O):
    V = number of items (nodes)   E = number of item pairs (edges)
    k = how many results we ask for
"""

import heapq
from collections import deque

from src.item_graph import GraphError


class _Ranked:
    """One candidate in a ranking, used inside the heap.

    A heap keeps the SMALLEST value at the front. We make "smallest" mean
    "WORST candidate", so the front of the heap is always the first one to
    throw away. That lets us keep only the best k candidates at any time.

    scores : numbers where bigger is better, e.g. (lift, together)
    names  : names used to break ties, where the earlier name (A before B)
             is better. Breaking ties the same way every time makes the
             results repeatable.
    """

    def __init__(self, scores, names, payload):
        self.scores = scores
        self.names = names
        self.payload = payload

    def __lt__(self, other):
        """True if this candidate is WORSE than the other one."""
        if self.scores != other.scores:
            return self.scores < other.scores
        return self.names > other.names   # a later name is the worse one


def top_k(candidates, k):
    """Return the best k candidates, best first, using a heap.

    Idea: keep a small heap holding the best k seen so far. For each new
    candidate, if it beats the worst one in the heap, swap them. At the end
    the heap holds the best k.

    Efficiency: each of the n candidates costs at most O(log k), so the whole
    thing is O(n log k). Sorting all n candidates first would cost O(n log n),
    and we would throw most of that work away. When k is small (like 10) the
    heap is clearly better.
    """
    heap = []
    for candidate in candidates:
        if len(heap) < k:
            heapq.heappush(heap, candidate)
        elif heap[0] < candidate:          # the worst kept one is worse than the new one
            heapq.heapreplace(heap, candidate)
    return sorted(heap, reverse=True)      # best first


class GraphAlgorithms:
    """Algorithms that read an ItemGraph (they never change it)."""

    def __init__(self, graph):
        self.graph = graph

    def _check_k(self, k):
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise GraphError("k must be a positive whole number.")

    # ------------------------------------------------------------------
    # 1. Top pairs (heap)
    # ------------------------------------------------------------------
    def top_pairs(self, k=10, min_together=1, by="together"):
        """The k best pairs of items, ranked with a heap.

        by="together" : most baskets containing the pair
        by="lift"     : strongest link compared with chance. Use a
                        min_together of 10 or more here, because a pair seen
                        once or twice can have a huge lift just by luck.

        Efficiency: O(E log k).
        """
        self._check_k(k)
        if by not in ("together", "lift"):
            raise GraphError("by must be 'together' or 'lift'.")

        graph = self.graph

        # Rank using only the cheap numbers. The full record (support,
        # confidence, lift) is built afterwards for the k winners only,
        # instead of for all E pairs.
        candidates = []
        for a, b, together in graph.edges():
            if together < min_together:
                continue
            if by == "lift":
                scores = (graph.lift(a, b), together)
            else:
                scores = (together,)   # equal counts are then ordered by name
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

    # ------------------------------------------------------------------
    # 2. Most connected items (heap)
    # ------------------------------------------------------------------
    def most_connected_items(self, k=10):
        """The k items that have been bought with the most DIFFERENT other items.

        These are the "hubs" of the graph. Efficiency: O(V log k).
        """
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

    # ------------------------------------------------------------------
    # 3. Direct recommendations
    # ------------------------------------------------------------------
    def recommend(self, item, k=5, by="lift", min_together=10):
        """'Customers who bought this also bought...' ranked with a heap.

        Looks only at the item's direct partners, so it costs
        O(d log k) where d is the number of partners.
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

    # ------------------------------------------------------------------
    # 4. Indirect recommendations (breadth-first search)
    # ------------------------------------------------------------------
    def two_hop_recommendations(self, item, k=5, min_together=20):
        """Items that are NOT strongly bought with this one, but are bought
        with the items that are. "Friends of friends."

        Breadth-first search (BFS) explores a graph in rings: first the
        item itself, then its direct partners (ring 1), then THEIR partners
        (ring 2). We stop at ring 2. An item in ring 2 is a candidate if it
        was not already in ring 1. It scores higher the more ring-1 items
        lead to it.

        Only "strong" links (at least min_together baskets) are followed, so
        one-off pairs do not create false links.

        Efficiency: BFS visits each node and edge at most once, O(V + E).
        """
        self._check_k(k)
        graph = self.graph
        graph.require_item(item)

        # Ring 1: the strong direct partners.
        ring_one = {}
        queue = deque()
        for partner, together in graph.neighbours(item).items():
            if together >= min_together:
                ring_one[partner] = together
                queue.append(partner)

        # Ring 2: for each ring-1 item, look at its strong partners.
        found = {}   # candidate -> list of ring-1 items that lead to it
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

    # ------------------------------------------------------------------
    # 5. Shopping missions (connected components)
    # ------------------------------------------------------------------
    def shopping_missions(self, min_together=10, min_lift=1.5, min_size=3):
        """Find groups of items that tend to be bought together: "missions".

        Step 1: keep only the STRONG edges: bought together at least
                min_together times AND with a lift of at least min_lift.
                (Lift stops the very popular items from linking everything.)
        Step 2: find the "connected components" of what is left. A component
                is a group in which you can get from any item to any other by
                following strong edges. We find them with a breadth-first
                search from each item not yet placed in a group.
        Step 3: keep the groups with at least min_size items.

        Returns a list of missions, biggest first. Each mission is a
        dictionary with its items, number of strong links and average lift.

        The thresholds matter a great deal. On the real data, loose settings
        (for example 10 baskets and lift 1.2) chain almost everything into
        one giant group of 71 items, which is not a useful "mission". This
        is a known weakness of connected components: one weak link can join
        two groups. Strict defaults (10 baskets, lift 1.5) give small groups.
        Better methods exist (community detection), see the report.

        Efficiency: O(V + E), because each node and edge is visited once.
        """
        graph = self.graph

        # Step 1: the graph of strong links only.
        strong = {}   # item -> {partner: lift}
        for a, b, together in graph.edges():
            if together < min_together:
                continue
            lift = graph.lift(a, b)
            if lift < min_lift:
                continue
            strong.setdefault(a, {})[b] = lift
            strong.setdefault(b, {})[a] = lift

        # Step 2: breadth-first search from every item not yet visited.
        visited = set()
        missions = []
        for start in sorted(strong):
            if start in visited:
                continue

            group = []
            queue = deque([start])
            visited.add(start)
            while queue:
                current = queue.popleft()
                group.append(current)
                for partner in strong[current]:
                    if partner not in visited:
                        visited.add(partner)
                        queue.append(partner)

            # Step 3: keep the group if it is big enough.
            if len(group) < min_size:
                continue
            lifts = []
            for a in group:
                for b, lift in strong[a].items():
                    if a < b:
                        lifts.append(lift)
            missions.append({
                "items": sorted(group),
                "size": len(group),
                "strong_links": len(lifts),
                "average_lift": round(sum(lifts) / len(lifts), 2),
            })

        missions.sort(key=lambda mission: (-mission["size"], mission["items"][0]))
        return missions
