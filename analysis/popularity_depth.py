"""Why does no item link beat the popularity list? Re-runs the RecommenderEvaluator hold-out
(same split, same protocol) and adds diagnostics plus a member-history method.
Run from the repository folder: python analysis/popularity_depth.py"""
import sys, os, random, math
from collections import Counter, defaultdict
sys.path.insert(0, os.getcwd())
from src.database_manager import DatabaseManager
from src.basket_repository import BasketRepository
from src.recommender_evaluator import RecommenderEvaluator
from src.item_graph import ItemGraph

db = DatabaseManager("data/processed/supermarket.db"); db.connect()
repo = BasketRepository(db)
ev = RecommenderEvaluator(repo)
baskets = sorted(repo.search_baskets(), key=lambda b: (b["purchase_date"], b["transaction_id"]))
cut = int(len(baskets) * 0.8); train, test = baskets[:cut], baskets[cut:]
graph = ItemGraph.from_baskets([b["items"] for b in train])
popular = ev._popular_order(graph)
rng = random.Random(1); cache = {}
hist = defaultdict(Counter)
for b in train:
    for it in set(b["items"]): hist[b["member_id"]][it] += 1
pop_rank = {it: i for i, it in enumerate(popular)}
def history(member, shown, k=5):
    own = sorted((it for it in hist[member] if it not in shown), key=lambda it: (-hist[member][it], pop_rank.get(it, 999), it))
    out = own[:k]
    for it in popular:
        if len(out) == k: break
        if it not in shown and it not in out: out.append(it)
    return out
methods = ["random", "popular", "together", "confidence", "lift", "history"]
hits = Counter(); by_size = defaultdict(Counter); n_size = Counter()
tested = 0; in_top5 = 0; bought_before = 0; has_hist = 0; ratio = []
total = graph.total_baskets if hasattr(graph, "total_baskets") else len(train)
for b in test:
    items = sorted(set(b["items"]))
    if len(items) < 2: continue
    size = len(items) if len(items) < 4 else 4
    for hidden in items:
        shown = [i for i in items if i != hidden]
        tested += 1; n_size[size] += 1
        if hidden in popular[:5]: in_top5 += 1
        if hist[b["member_id"]]: has_hist += 1
        if hist[b["member_id"]][hidden] > 0: bought_before += 1
        rare = hidden not in popular[:10]
        if rare: n_size['rare'] += 1
        for m in methods:
            s = history(b["member_id"], set(shown)) if m == "history" else ev._suggest(m, graph, shown, rng, popular, cache)
            if hidden in s:
                hits[m] += 1; by_size[size][m] += 1
                if rare: by_size['rare'][m] += 1
        # how much more likely is the hidden item given ONE shown item, than in general?
        if graph.has_item(hidden):
            for s_it in shown:
                if graph.has_item(s_it): ratio.append(graph.lift(s_it, hidden))
def pct(a, n): return f"{100*a/n:.1f}%"
def moe(a, n): p = a/n; return f"±{100*1.96*math.sqrt(p*(1-p)/n):.1f}"
print("train", len(train), "test", len(test), "tested", tested)
for m in methods: print(f"{m:10s} {pct(hits[m], tested)} {moe(hits[m], tested)}")
print("hidden item is a top-5 popular item:", pct(in_top5, tested))
print("member has training history:", pct(has_hist, tested))
print("member bought hidden item in training period:", pct(bought_before, tested))
print("test cases by basket size:", dict(n_size))
for k in [2, 3, 4, 'rare']:
    print(" size", k, "(4 = 4+)", {m: pct(by_size[k][m], n_size[k]) for m in methods})
ratio.sort(); nr = len(ratio)
print("lift of (shown, hidden) pairs: median", round(ratio[nr//2], 2), "share within 0.8-1.25:", pct(sum(0.8 <= r <= 1.25 for r in ratio), nr), "share >= 2:", pct(sum(r >= 2 for r in ratio), nr), "n", nr)
# pair evidence: how many baskets support a typical pair
w = [graph.neighbours(a)[c] for a in graph.items() for c in graph.neighbours(a) if a < c]
w.sort(); print("pairs", len(w), "median baskets per pair", w[len(w)//2], "pairs with >=10 baskets", sum(x >= 10 for x in w))
sizes = Counter(len(set(b["items"])) for b in baskets); nb = len(baskets)
print("basket sizes:", {k: pct(v, nb) for k, v in sorted(sizes.items())[:6]})
