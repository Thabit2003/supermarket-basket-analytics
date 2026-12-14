"""
mutation_check.py

Do the tests check results, or do they only check that the code runs?

High coverage cannot answer that: a test that calls a function and checks nothing still "covers"
it. So this script plants one deliberate bug at a time in a temporary copy of the project, runs
the whole test suite, and counts how many tests fail. A planted bug that no test catches shows a
gap in the tests. The real project is never changed.

Run from the project folder:   python analysis/mutation_check.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIMEOUT = 120      # seconds. The whole suite takes about 10; a planted bug that makes it hang counts as caught

# (what the bug does, file, correct text, broken text)
BUGS = [
    ("Lift divides by one item count instead of both", "src/item_graph.py",
     "return together * self.total_baskets / (self.item_count(a) * self.item_count(b))",
     "return together * self.total_baskets / self.item_count(a)"),
    ("Heap keeps the worst k instead of the best", "src/graph_algorithms.py",
     "elif heap[0] < candidate:", "elif heap[0] > candidate:"),
    ("Two-step search no longer leaves out direct partners", "src/graph_algorithms.py",
     "if candidate == item or candidate in ring_one:", "if candidate == item:"),
    ("Cleaner stops making item names lower case", "src/data_cleaner.py",
     "name = name.strip().lower()", "name = name.strip()"),
    ("Database allows a quantity of 0", "sql/schema.sql",
     "CHECK (quantity >= 1)", "CHECK (quantity >= 0)"),
    ("Foreign keys left switched off", "src/database_manager.py",
     'self.connection.execute("PRAGMA foreign_keys = ON")',
     'self.connection.execute("PRAGMA foreign_keys = OFF")'),
    ("SQL console accepts any statement, not only SELECT", "src/query_runner.py",
     'if not text.lower().startswith("select"):', "if False:"),
    ("Read-only mode shows the full member number", "src/member_masker.py",
     "return MASK + kept", "return member"),
    ('Start date filter drops the first day', 'src/basket_repository.py',
     'where.append("t.purchase_date >= ?")',
     'where.append("t.purchase_date > ?")'),
    ('End date filter drops the last day', 'src/basket_repository.py',
     'where.append("t.purchase_date <= ?")',
     'where.append("t.purchase_date < ?")'),
    ('Minimum basket size excludes baskets of exactly that size', 'src/basket_repository.py',
     'having.append("COUNT(*) >= ?")',
     'having.append("COUNT(*) > ?")'),
    ('A quantity of 0 is accepted', 'src/basket_repository.py',
     'or quantity < 1:',
     'or quantity < 0:'),
    ('Analytics date range drops the first day', 'src/basket_analytics.py',
     'pieces.append("t.purchase_date >= ?")',
     'pieces.append("t.purchase_date > ?")'),
    ('Repeated rows no longer add to the quantity', 'src/data_cleaner.py',
     'self.cleaned[positions[fingerprint]]["Quantity"] += 1',
     'self.cleaned[positions[fingerprint]]["Quantity"] += 0'),
    ('Loader only checks the first required column', 'src/data_loader.py',
     'for column in self.REQUIRED_COLUMNS:',
     'for column in self.REQUIRED_COLUMNS[:1]:'),
    ('A write without the security token is accepted', 'src/web_frontend.py',
     'if not hmac.compare_digest(given.encode(), self.token.encode()):',
     'if False:'),
    ('Read-only mode no longer refuses writes', 'src/web_frontend.py',
     'if not self.editable:',
     'if False:'),
    ('Requests to any host name are accepted', 'src/web_frontend.py',
     'if self._host_name(host) not in LOCAL_NAMES:',
     'if False:'),
    ('Requests from other websites are accepted', 'src/web_frontend.py',
     'if origin is not None and self._host_name(origin) not in LOCAL_NAMES:',
     'if False:'),
    ('An oversized request body is accepted', 'src/web_frontend.py',
     'if len(body) > MAX_BODY:',
     'if False:'),
    ('Read-only mode shows more than the last three digits', 'src/member_masker.py',
     'KEPT_DIGITS = 3',
     'KEPT_DIGITS = 5'),
    ('Answers are sent without masking member numbers', 'src/web_frontend.py',
     'return self._json(200, self.masker.hide_in(method(argument)))',
     'return self._json(200, method(argument))'),
    ('Searching by member number is allowed in read-only mode', 'src/web_frontend.py',
     'if member and self.masker.hidden:',
     'if False:'),
    ('The SQL console can read the member number in read-only mode', 'src/query_runner.py',
     'return sqlite3.SQLITE_DENY',
     'return sqlite3.SQLITE_OK'),
    ('A second statement after a semicolon is allowed', 'src/query_runner.py',
     'if ";" in text:',
     'if False:'),
    ('The 2-second query limit never stops anything', 'src/query_runner.py',
     'if time.monotonic() > deadline:',
     'if False:'),
    ('An item twice in one basket counts twice in the graph', 'src/item_graph.py',
     'unique = sorted(set(items))',
     'unique = sorted(items)'),
    ('Churn: members exactly on the risk line are not flagged', 'src/churn_monitor.py',
     'if ratio >= self.risk_ratio:',
     'if ratio > self.risk_ratio:'),
    ('Churn: the warning is called useful whatever the result', 'src/churn_monitor.py',
     'predictive = gap is not None and gap >= 0.05',
     'predictive = gap is not None'),
    ('Churn: a zero typical gap is allowed (division by zero)', 'src/churn_monitor.py',
     'typical = max(median(gaps), 1)',
     'typical = max(median(gaps), 0)'),
    ('Clustering gives each member to the farthest centre', 'src/customer_segmenter.py',
     'new_labels = distances.argmin(axis=1)',
     'new_labels = distances.argmax(axis=1)'),
    ('Hold-out test trains on the wrong share of baskets', 'src/recommender_evaluator.py',
     'cut = int(len(baskets) * self.train_share)',
     'cut = int(len(baskets) * (1 - self.train_share))'),
    ('Forecast: the trend is called significant at any t value', 'src/demand_forecaster.py',
     'significant = slope_t is not None and abs(slope_t) > T_LIMIT',
     'significant = slope_t is not None'),
    ('A failed rebuild is not undone', 'src/database_manager.py',
     '            self.connection.rollback()\n            raise DatabaseError(f"The rebuild failed, so nothing was changed: {error}")',
     '            raise DatabaseError(f"The rebuild failed, so nothing was changed: {error}")'),
    ('The rebuild does not run as one transaction', 'src/database_manager.py',
     'self.connection.execute("BEGIN")',
     'self.connection.execute("SELECT 1")'),
    ('The data export always keeps real member numbers', 'src/dataset_exporter.py',
     'if keep_member_numbers:',
     'if True:'),
    ('The data export counts recency from the first visit', 'src/dataset_exporter.py',
     '"recency_days": (last_date - days[-1]).days,',
     '"recency_days": (last_date - days[0]).days,'),
    ('--rebuild no longer asks before deleting the database', 'main.py',
     'if "--yes" in arguments:',
     'if True:'),
]


def run_with_bug(folder, path, correct, broken):
    """Plant one bug in a fresh copy of the project and return (failed tests, tests run)."""
    copy = os.path.join(folder, "project")
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(PROJECT, copy, ignore=shutil.ignore_patterns(".git", "__pycache__", ".coverage"))
    target = os.path.join(copy, path)
    with open(target, encoding="utf-8") as file:
        text = file.read()
    if text.count(correct) != 1:
        raise SystemExit(f"Could not find the line to break in {path}; has the code changed?")
    with open(target, "w", encoding="utf-8") as file:
        file.write(text.replace(correct, broken))
    try:
        result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                                cwd=copy, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, None              # the bug made the tests run for ever: that also shows it
    ran = int(re.search(r"Ran (\d+)", result.stderr).group(1))
    failed = sum(int(n) for n in re.findall(r"(?:failures|errors)=(\d+)", result.stderr))
    return failed, ran


def main():
    caught, missed = 0, []
    with tempfile.TemporaryDirectory() as folder:
        for description, path, correct, broken in BUGS:
            failed, ran = run_with_bug(folder, path, correct, broken)
            if failed is None:
                caught += 1
                print(f"caught  (the tests did not finish in {TIMEOUT} s)  {description}", flush=True)
                continue
            caught += failed > 0
            if not failed:
                missed.append(description)
            print(f"{'caught ' if failed else 'MISSED '} {failed:3d} of {ran} tests fail  {description}", flush=True)
    print(f"\n{caught} of {len(BUGS)} planted bugs were caught.")
    if missed:
        print("Not caught by any test:")
        for description in missed:
            print(f"  - {description}")


if __name__ == "__main__":
    main()
