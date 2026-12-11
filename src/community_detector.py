"""
community_detector.py

CommunityDetector: finds groups of items that belong together, better than "connected components".

The problem it fixes: GraphAlgorithms.shopping_missions() joins items with a breadth-first search,
so ONE weak link can glue two real groups into one (with loose settings it chains 71 items into
one giant, meaningless "mission"). Here the groups are chosen to maximise MODULARITY instead.

Modularity (Q) scores a split of the graph: it is high when items inside a group are linked more
strongly than they would be by chance, given how many links each item has. 0 means no better
than chance; above about 0.3 means a clear group structure.

Method: the "local moving" phase of the Louvain algorithm.
    1. Start with every item alone in its own group.
    2. Visit the items in A-to-Z order. For each, look at the groups of its neighbours and move it to
       the group that raises modularity the most (if any move helps).
    3. Repeat until a whole pass moves nothing. Each move raises Q and Q cannot pass 1, so it stops.
Items are visited in a fixed order and ties go to the smaller group name, so the answer is the same
every run (a random order would give slightly different groups each time).

Edges used: item pairs bought together at least min_together times with lift at least min_lift.
The edge weight is the lift, so stronger links count for more.
"""


class CommunityDetector:

    def __init__(self, graph_getter):
        self.graph_getter = graph_getter

    # ------------------------------------------------------------------
    @staticmethod
    def _modularity(partition, weights, degree, total):
        """Q = sum over groups of (inside weight / total) - (group degree / (2 * total))^2."""
        if total == 0:
            return 0.0
        inside, group_degree = {}, {}
        for node, group in partition.items():
            group_degree[group] = group_degree.get(group, 0.0) + degree[node]
            for other, weight in weights[node].items():
                if partition[other] == group and node < other:
                    inside[group] = inside.get(group, 0.0) + weight
        return sum(inside.get(g, 0.0) / total - (group_degree[g] / (2 * total)) ** 2 for g in group_degree)

    def detect(self, min_together=10, min_lift=1.2, min_size=3):
        """Group the items. Returns the groups, the modularity, and a comparison with components."""
        graph = self.graph_getter()
        weights = {}                                 # item -> {neighbour: lift}
        for a, b, together in graph.edges():
            if together < min_together:
                continue
            lift = graph.lift(a, b)
            if lift < min_lift:
                continue
            weights.setdefault(a, {})[b] = lift
            weights.setdefault(b, {})[a] = lift
        if not weights:
            return {"communities": [], "modularity": 0.0, "settings": self._settings(min_together, min_lift, min_size),
                    "components": {"count": 0, "largest": 0, "modularity": 0.0}, "linked_items": 0}

        degree = {n: sum(w.values()) for n, w in weights.items()}
        total = sum(degree.values()) / 2             # total edge weight m
        nodes = sorted(weights)

        # --- Louvain local moving
        partition = {n: n for n in nodes}
        group_degree = dict(degree)                  # group -> sum of the degrees of its members
        moved = True
        passes = 0
        while moved and passes < 100:
            moved, passes = False, passes + 1
            for node in nodes:
                current = partition[node]
                to_group = {}                        # weight from this node into each neighbouring group
                for other, weight in weights[node].items():
                    to_group[partition[other]] = to_group.get(partition[other], 0.0) + weight
                group_degree[current] -= degree[node]          # take the node out first
                best, best_gain = current, to_group.get(current, 0.0) - group_degree[current] * degree[node] / (2 * total)
                for group in sorted(to_group):
                    gain = to_group[group] - group_degree[group] * degree[node] / (2 * total)
                    if gain > best_gain + 1e-12:
                        best, best_gain = group, gain
                group_degree[best] += degree[node]
                if best != current:
                    partition[node] = best
                    moved = True

        groups = {}
        for node, group in partition.items():
            groups.setdefault(group, []).append(node)
        communities = []
        for members in groups.values():
            if len(members) < min_size:
                continue
            inside = [weights[a][b] for a in members for b in weights[a] if b in members and a < b]
            communities.append({"items": sorted(members), "size": len(members), "internal_links": len(inside),
                                "average_lift": round(sum(inside) / len(inside), 2) if inside else 0.0})
        communities.sort(key=lambda c: (-c["size"], c["items"]))

        # --- the older method on the same edges, for comparison
        seen, components = set(), []
        for start in nodes:
            if start in seen:
                continue
            stack, part = [start], []
            seen.add(start)
            while stack:
                current = stack.pop()
                part.append(current)
                for other in weights[current]:
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
            components.append(part)
        component_of = {n: i for i, part in enumerate(components) for n in part}
        return {
            "communities": communities,
            "modularity": round(self._modularity(partition, weights, degree, total), 3),
            "components": {"count": len(components), "largest": max(len(c) for c in components),
                           "modularity": round(self._modularity(component_of, weights, degree, total), 3)},
            "linked_items": len(nodes),
            "settings": self._settings(min_together, min_lift, min_size),
        }

    @staticmethod
    def _settings(min_together, min_lift, min_size):
        return {"min_together": min_together, "min_lift": min_lift, "min_size": min_size}
