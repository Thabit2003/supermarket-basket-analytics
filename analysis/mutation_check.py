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
    result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                            cwd=copy, capture_output=True, text=True)
    ran = int(re.search(r"Ran (\d+)", result.stderr).group(1))
    failed = sum(int(n) for n in re.findall(r"(?:failures|errors)=(\d+)", result.stderr))
    return failed, ran


def main():
    caught = 0
    with tempfile.TemporaryDirectory() as folder:
        for description, path, correct, broken in BUGS:
            failed, ran = run_with_bug(folder, path, correct, broken)
            caught += failed > 0
            print(f"{'caught ' if failed else 'MISSED '} {failed:3d} of {ran} tests fail  {description}")
    print(f"\n{caught} of {len(BUGS)} planted bugs were caught.")


if __name__ == "__main__":
    main()
