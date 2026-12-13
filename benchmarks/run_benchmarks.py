"""
run_benchmarks.py

Measures the efficiency claims made in the report, on the real data and on bigger made-up data:

    1. Heap against full sort for "the best k candidates"      (graph_algorithms.top_k)
    2. A dictionary of dictionaries against a list scan         (ItemGraph weight lookup)
    3. Database indexes against none                            (SQLite, on a copy in memory)
    4. How long the real graph takes to build and search

Use it from the project folder; it prints Markdown:

    py benchmarks/run_benchmarks.py > benchmarks/results.md

Every number is the MEDIAN of several runs, because one run can be slowed by whatever else the
computer is doing. The real database is opened read-only and is never changed.
"""

import os
import platform
import random
import sqlite3
import statistics
import sys
import time

sys.path.insert(0, os.getcwd())          # so "src" can be imported when run as py benchmarks/run_benchmarks.py

from src.graph_algorithms import GraphAlgorithms, _Ranked, top_k     # noqa: E402
from src.item_graph import ItemGraph                                  # noqa: E402

DATABASE = os.path.join("data", "processed", "supermarket.db")


def median_time(function, runs=7):
    """Run a function several times and return the median time in seconds."""
    function()                                   # one warm-up run, not counted
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        function()
        times.append(time.perf_counter() - start)
    return statistics.median(times)


def ms(seconds):
    return f"{seconds * 1000:,.2f} ms" if seconds >= 0.0001 else f"{seconds * 1e6:,.1f} µs"


def table(columns, rows):
    out = ["| " + " | ".join(columns) + " |", "|" + "|".join("---" for _ in columns) + "|"]
    out += ["| " + " | ".join(str(v) for v in row) + " |" for row in rows]
    return "\n".join(out)


def load_baskets():
    connection = sqlite3.connect("file:" + DATABASE.replace("\\", "/") + "?mode=ro", uri=True)
    rows = connection.execute(
        "SELECT t.transaction_id, i.name FROM basket_items b "
        "JOIN transactions t ON t.transaction_id = b.transaction_id "
        "JOIN items i ON i.item_id = b.item_id ORDER BY t.transaction_id").fetchall()
    baskets = {}
    for transaction_id, name in rows:
        baskets.setdefault(transaction_id, []).append(name)
    return connection, list(baskets.values())


# ----------------------------------------------------------------------------------------
# 1. Heap against sorting
# ----------------------------------------------------------------------------------------
def benchmark_heap(graph):
    print("## 1. Best k candidates: heap against sorting everything\n")
    print("Task: find the 10 best of n candidates. The heap (`top_k`) keeps only the best 10 seen so far, "
          "so it costs O(n log k). Sorting all n and taking the first 10 costs O(n log n). Both use the same "
          "comparison (`_Ranked`), so the difference is the algorithm and not the ranking rule. "
          "The two methods are checked to return exactly the same 10.\n")

    def sort_top(candidates, k):
        return sorted(candidates, reverse=True)[:k]

    real = [_Ranked((graph.lift(a, b), w), (a, b), (a, b, w)) for a, b, w in graph.edges()]
    rng = random.Random(1)

    def made_up(n):
        return [_Ranked((rng.random(), rng.randint(1, 100)), (str(i),), i) for i in range(n)]

    sets = [("real item pairs", real)] + [(f"made-up, n = {n:,}", made_up(n)) for n in (10_000, 100_000, 1_000_000)]
    rows = []
    for label, candidates in sets:
        heap_result = top_k(candidates, 10)
        sort_result = sort_top(candidates, 10)
        assert [c.payload for c in heap_result] == [c.payload for c in sort_result]
        runs = 7 if len(candidates) < 500_000 else 3
        t_heap = median_time(lambda: top_k(candidates, 10), runs)
        t_sort = median_time(lambda: sort_top(candidates, 10), runs)
        rows.append((label, f"{len(candidates):,}", ms(t_heap), ms(t_sort), f"{t_sort / t_heap:.1f}x"))
    print(table(["Candidates", "n", "Heap, k = 10", "Sort everything", "Heap is faster by"], rows))

    print("\nHow the heap changes as k grows (n = 100,000 made-up candidates):\n")
    candidates = made_up(100_000)
    rows = []
    for k in (10, 100, 1_000, 10_000):
        rows.append((f"{k:,}", ms(median_time(lambda: top_k(candidates, k), 5)),
                     ms(median_time(lambda: sort_top(candidates, k), 5))))
    print(table(["k", "Heap", "Sort everything"], rows))
    print("\nSorting costs the same whatever k is, but the heap gets slower as k grows (O(n log k)), so its "
          "advantage shrinks. The program asks for small k (5 to 25), which is where the heap wins most.\n")


# ----------------------------------------------------------------------------------------
# 2. Dictionary of dictionaries against a list
# ----------------------------------------------------------------------------------------
def benchmark_lookup(graph):
    print("## 2. Graph storage: looking up how often two items were bought together\n")
    print("The graph is a dictionary of dictionaries, so `weight(a, b)` is two lookups, O(1). "
          "The alternative is a plain list of edges that must be scanned, O(E).\n")
    edges = graph.edges()
    rng = random.Random(2)
    pairs = [rng.choice(edges)[:2] for _ in range(300)]

    def by_dictionary():
        for a, b in pairs:
            graph.adjacency[a].get(b, 0)

    def by_list_scan():
        for a, b in pairs:
            for x, y, w in edges:
                if x == a and y == b:
                    break

    t_dict, t_list = median_time(by_dictionary), median_time(by_list_scan, 3)
    print(table(["Method", f"300 lookups in a graph of {graph.edge_count():,} edges", "One lookup"],
                [("dictionary of dictionaries (used)", ms(t_dict), ms(t_dict / 300)),
                 ("scan a list of edges", ms(t_list), ms(t_list / 300))]))
    print(f"\nThe dictionary is about {t_list / t_dict:,.0f}x faster, and the gap grows with the number of edges.\n")


# ----------------------------------------------------------------------------------------
# 3. Indexes
# ----------------------------------------------------------------------------------------
def scaled_copy(real, copies):
    """An in-memory copy of the database with every basket repeated `copies` times (new member ids)."""
    memory = sqlite3.connect(":memory:", cached_statements=0)
    real.backup(memory)
    memory.execute("PRAGMA foreign_keys = OFF")
    base = memory.execute("SELECT MAX(transaction_id) FROM transactions").fetchone()[0]
    members = memory.execute("SELECT MAX(member_id) FROM members").fetchone()[0]
    for c in range(1, copies):
        offset_t, offset_m = c * base, c * members
        memory.execute("INSERT INTO members SELECT member_id + ? FROM members WHERE member_id <= ?", (offset_m, members))
        memory.execute("INSERT INTO transactions (transaction_id, member_id, purchase_date) "
                       "SELECT transaction_id + ?, member_id + ?, purchase_date FROM transactions "
                       "WHERE transaction_id <= ?", (offset_t, offset_m, base))
        memory.execute("INSERT INTO basket_items SELECT transaction_id + ?, item_id, quantity FROM basket_items "
                       "WHERE transaction_id <= ?", (offset_t, base))
    memory.commit()
    return memory


def benchmark_indexes(real):
    print("## 3. Database indexes\n")
    print("Two queries the program runs all the time, each timed with its index (as built by `sql/schema.sql`) "
          "and again after dropping that index. Run first on the real data, then on the same data repeated "
          "20 times, to show how the cost grows with the size of the table. `EXPLAIN QUERY PLAN` for both "
          "is in `sql/example_outputs.md`.\n")
    queries = [
        ("Baskets in June 2015", "idx_transactions_date",
         "SELECT COUNT(*) FROM transactions WHERE purchase_date BETWEEN '2015-06-01' AND '2015-06-30'"),
        ("Baskets containing yogurt", "idx_basket_items_item",
         "SELECT COUNT(*) FROM basket_items WHERE item_id = (SELECT item_id FROM items WHERE name = 'yogurt')"),
    ]
    rows = []
    for label, copies in (("real data", 1), ("real data x 20", 20)):
        database = scaled_copy(real, copies)
        size = database.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        for name, index, sql in queries:
            with_index = median_time(lambda: database.execute(sql).fetchone(), 15)
            answer = database.execute(sql).fetchone()[0]
            database.execute("DROP INDEX " + index)
            without = median_time(lambda: database.execute(sql).fetchone(), 15)
            assert database.execute(sql).fetchone()[0] == answer          # same answer, only the speed changes
            database.execute("CREATE INDEX " + index + " ON " + ("transactions (purchase_date)" if "date" in index
                                                               else "basket_items (item_id)"))
            rows.append((label, f"{size:,}", name, ms(with_index), ms(without), f"{without / with_index:.1f}x"))
        database.close()
    print(table(["Data", "Baskets", "Query", "With index", "Without index", "Index is faster by"], rows))
    print("\nWithout an index SQLite reads every row, so the time grows with the table: about 20 times more data "
          "gives roughly 20 times longer. With an index it jumps to the matching rows. On the real data a single "
          "unindexed query takes only a millisecond or two, so the index is a nice-to-have there; it is what keeps "
          "the search and dashboard responsive when the table is as large as a real shop's.\n")


# ----------------------------------------------------------------------------------------
# 4. The real graph
# ----------------------------------------------------------------------------------------
def benchmark_graph(baskets, graph):
    print("## 4. The real graph: building it and searching it\n")
    algorithms = GraphAlgorithms(graph)
    rows = [
        ("Build the graph from all baskets", f"{len(baskets):,} baskets", ms(median_time(lambda: ItemGraph.from_baskets(baskets), 5))),
        ("Top 10 pairs by lift (heap)", f"{graph.edge_count():,} edges", ms(median_time(lambda: algorithms.top_pairs(10, 10, "lift")))),
        ("Recommend 5 items for whole milk (heap)", "direct partners only", ms(median_time(lambda: algorithms.recommend("whole milk", 5)))),
        ("Items two steps from yogurt (breadth-first search)", f"{graph.node_count()} nodes, O(V + E)", ms(median_time(lambda: algorithms.two_hop_recommendations("yogurt", 5)))),
        ("Shopping-mission groups (breadth-first search over all items)", f"{graph.node_count()} nodes, O(V + E)", ms(median_time(lambda: algorithms.shopping_missions(10, 1.5, 3)))),
    ]
    print(table(["Task", "Size", "Time"], rows))
    print("\nThe graph is rebuilt from the database each time it is needed so it is never out of date; the "
          "web server keeps it between requests and drops it when a basket changes.\n")


def main():
    if not os.path.exists(DATABASE):
        print(f"Cannot find {DATABASE}. Run `py main.py` once to build it.", file=sys.stderr)
        return 1
    real, baskets = load_baskets()
    print("# Benchmarks\n")
    print(f"Python {platform.python_version()} on {platform.system()} {platform.release()} ({platform.machine()}). "
          "Times are medians of several runs and will differ on another computer; the RATIOS are what "
          "matter. Generated by `benchmarks/run_benchmarks.py`.\n")
    graph = ItemGraph.from_baskets(baskets)
    benchmark_heap(graph)
    benchmark_lookup(graph)
    benchmark_indexes(real)
    benchmark_graph(baskets, graph)
    return 0


if __name__ == "__main__":
    sys.exit(main())
