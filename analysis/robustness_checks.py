"""
robustness_checks.py
 
Do the main findings survive stricter checks?
    1. The suggestion hold-out test run inside 2014 only and inside 2015 only.
    2. Pair significance with a false-discovery-rate correction (Benjamini-Hochberg) as well as
       Bonferroni, for both years together and for each year.
    3. The opposite question: pairs bought together LESS often than chance would give.
 
Run from the project folder after building the database:  python analysis/robustness_checks.py
"""
import math
import os
import sys
 
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "analysis"))
 
from pair_significance import log_choose, upper_tail          # noqa: E402
from src.basket_repository import BasketRepository            # noqa: E402
from src.database_manager import DatabaseManager              # noqa: E402
from src.item_graph import ItemGraph                          # noqa: E402
from src.recommender_evaluator import RecommenderEvaluator    # noqa: E402
 
YEARS = [("both years", None, None), ("2014", "2014-01-01", "2014-12-31"), ("2015", "2015-01-01", "2015-12-31")]
 
 
def lower_tail(total, n_a, n_b, together):
    """P(X <= together) for the same hypergeometric model as upper_tail."""
    low = max(0, n_a + n_b - total)
    log_all = log_choose(total, n_b)
    p = sum(math.exp(log_choose(n_a, x) + log_choose(total - n_a, n_b - x) - log_all)
            for x in range(low, together + 1))
    return min(1.0, p)
 
 
def benjamini_hochberg(p_values, q):
    """How many tests pass a false-discovery-rate of q (the step-up rule)."""
    m, passed = len(p_values), 0
    for rank, p in enumerate(sorted(p_values), start=1):
        if p <= q * rank / m:
            passed = rank
    return passed
 
 
def main():
    db = DatabaseManager("data/processed/supermarket.db")
    db.connect()
    repo = BasketRepository(db)
 
    print("## 1. Suggestion hold-out test inside each year\n")
    evaluator = RecommenderEvaluator(repo)
    for label, start, end in YEARS[1:]:
        result = evaluator.evaluate(start, end)
        rows = ", ".join(f"{r['method']} {r['share']}% (±{r['margin']})" for r in result["methods"])
        print(f"{label}: {result['tested']:,} tests. {rows}")
        print(f"   {result['verdict']}")
 
    print("\n## 2 and 3. Pair significance, Bonferroni and Benjamini-Hochberg\n")
    for label, start, end in YEARS:
        graph = ItemGraph.from_baskets([b["items"] for b in repo.search_baskets(start_date=start, end_date=end)])
        total = graph.total_baskets
        upper = [upper_tail(total, graph.item_count(a), graph.item_count(b), w) for a, b, w in graph.edges()]
        items = sorted(graph.items())
        lower = []
        for i, a in enumerate(items):
            partners = graph.neighbours(a)
            for b in items[i + 1:]:
                together = partners.get(b, 0)
                expected = graph.item_count(a) * graph.item_count(b) / total
                lower.append((lower_tail(total, graph.item_count(a), graph.item_count(b), together),
                              f"{a} + {b}", together, expected))
        lower.sort()
        low_p = [row[0] for row in lower]
        print(f"{label}: {total:,} baskets.")
        print(f"   MORE than chance ({len(upper):,} pairs seen together): Bonferroni "
              f"{sum(p * len(upper) < 0.05 for p in upper)}, BH q=0.05 {benjamini_hochberg(upper, 0.05)}, "
              f"BH q=0.10 {benjamini_hochberg(upper, 0.10)}")
        passed = benjamini_hochberg(low_p, 0.05)
        print(f"   LESS than chance ({len(lower):,} possible pairs): Bonferroni "
              f"{sum(p * len(lower) < 0.05 for p in low_p)}, BH q=0.05 {passed}")
        for p, name, together, expected in lower[:passed]:
            print(f"      {name}: {together} baskets together, {expected:.1f} expected by chance (p = {p:.1e})")
 
 
if __name__ == "__main__":
    main()
