"""
item_graph.py

Step 5a: the advanced data structure, an ITEM CO-OCCURRENCE GRAPH.

What a graph is: a set of "nodes" joined by "edges".
    * Each NODE is an item (tea, whole milk, ...).
    * Each EDGE joins two items that were bought in the same basket.
    * Each edge has a WEIGHT: the number of baskets that contained both.

How it is stored: an "adjacency dictionary", which is a dictionary of
dictionaries. For example:

    adjacency["tea"]["coffee"] = 2     # tea and coffee were in 2 baskets together
    adjacency["coffee"]["tea"] = 2     # the same fact, stored from coffee's side

Storing each edge twice (once from each end) means "who is linked to tea?"
is a single dictionary lookup, which is fast. The cost is a little extra
memory. This graph has no direction: if tea goes with coffee, coffee goes
with tea.

This class only HOLDS and answers questions about the graph. The algorithms
that search it (top pairs, recommendations, shopping missions) live in
graph_algorithms.py, so each file has one job.
"""


class GraphError(Exception):
    """Raised when a graph request is not valid (for example an unknown item)."""
    pass


class ItemGraph:
    """A weighted, undirected graph of items bought together."""

    def __init__(self):
        self.adjacency = {}      # item -> {neighbouring item: baskets together}
        self.item_counts = {}    # item -> number of baskets containing it
        self.total_baskets = 0

    # ------------------------------------------------------------------
    # Building the graph
    # ------------------------------------------------------------------
    @classmethod
    def from_baskets(cls, baskets):
        """Build a graph from a list of baskets (each basket is a list of item names)."""
        graph = cls()
        for items in baskets:
            graph.add_basket(items)
        return graph

    def add_basket(self, items):
        """Add one basket. Every pair of items in it gets +1 on its edge.

        A basket with n items has n*(n-1)/2 pairs. Baskets here are small
        (at most 10 items), so this stays quick.
        """
        unique = sorted(set(items))   # the same item twice in a basket counts once
        if len(unique) == 0:
            return

        self.total_baskets += 1
        for item in unique:
            self.item_counts[item] = self.item_counts.get(item, 0) + 1
            if item not in self.adjacency:
                self.adjacency[item] = {}

        # Pair up the items: first with second, third...; second with third...
        for i in range(len(unique)):
            for j in range(i + 1, len(unique)):
                a = unique[i]
                b = unique[j]
                self.adjacency[a][b] = self.adjacency[a].get(b, 0) + 1
                self.adjacency[b][a] = self.adjacency[b].get(a, 0) + 1

    # ------------------------------------------------------------------
    # Asking questions about the graph
    # ------------------------------------------------------------------
    def items(self):
        """All the items (nodes), A to Z."""
        return sorted(self.adjacency)

    def has_item(self, item):
        return item in self.adjacency

    def require_item(self, item):
        """Raise an error if the item is not in the graph."""
        if item not in self.adjacency:
            raise GraphError(f"'{item}' is not in the graph.")

    def neighbours(self, item):
        """Dictionary of the items bought with this one, and how often."""
        self.require_item(item)
        return self.adjacency[item]

    def degree(self, item):
        """How many different items this item has been bought with."""
        self.require_item(item)
        return len(self.adjacency[item])

    def item_count(self, item):
        """How many baskets contain this item."""
        self.require_item(item)
        return self.item_counts[item]

    def weight(self, a, b):
        """How many baskets contain BOTH items (0 if they never met)."""
        self.require_item(a)
        self.require_item(b)
        return self.adjacency[a].get(b, 0)

    def edges(self):
        """Every edge once, as a list of (item_a, item_b, weight) with item_a < item_b."""
        found = []
        for a in sorted(self.adjacency):
            for b, weight in self.adjacency[a].items():
                if a < b:   # each edge is stored twice, so keep only one copy
                    found.append((a, b, weight))
        return found

    def node_count(self):
        return len(self.adjacency)

    def edge_count(self):
        """Number of different pairs that were ever bought together."""
        total = 0
        for neighbours in self.adjacency.values():
            total += len(neighbours)
        return total // 2   # every edge was counted from both ends

    def density(self):
        """Share of all possible pairs that were actually bought together (0 to 1)."""
        n = self.node_count()
        if n < 2:
            return 0.0
        return self.edge_count() / (n * (n - 1) / 2)

    # ------------------------------------------------------------------
    # Measures for a pair of items
    # ------------------------------------------------------------------
    def support(self, a, b):
        """Share of all baskets that contain both items."""
        if self.total_baskets == 0:
            return 0.0
        return self.weight(a, b) / self.total_baskets

    def confidence(self, a, b):
        """Of the baskets with item a, the share that also contain item b."""
        count_a = self.item_count(a)
        return self.weight(a, b) / count_a

    def lift(self, a, b):
        """How much more often the pair is bought together than chance predicts.

        1.0 = exactly what chance predicts, above 1 = linked, below 1 = they
        are bought together LESS than chance.
        """
        together = self.weight(a, b)
        if together == 0:
            return 0.0
        return together * self.total_baskets / (self.item_count(a) * self.item_count(b))
