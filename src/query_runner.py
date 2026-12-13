"""
query_runner.py

Lets the user type their own SQL, safely.

Letting people type SQL is risky, so there are FOUR layers of protection:
    1. Only one statement is allowed (no semicolons in the middle), which
       stops "SELECT 1; DROP TABLE items".
    2. It must start with SELECT.
    3. The database connection is switched to read-only (PRAGMA query_only)
       while the query runs, so even something unexpected cannot change data.
    4. A time limit. A query that is still running after TIME_LIMIT seconds is stopped. Without
       it, one heavy query (for example a table joined to itself) would keep the single-threaded
       web server busy for minutes and nobody else could use it.

At most MAX_ROWS rows are returned, so a careless query cannot flood the
screen.
"""

import sqlite3
import time

import pandas as pd


class QueryError(Exception):
    """Raised when a query is refused or fails."""
    pass


class QueryRunner:
    """Runs read-only SQL typed by the user."""

    MAX_ROWS = 200
    TIME_LIMIT = 2.0          # seconds a typed query may run
    CHECK_EVERY = 10000       # SQLite asks "stop now?" after this many internal steps

    # Ready-made queries for the menu: number -> (title, SQL).
    EXAMPLES = {
        "1": ("Ten most frequently bought items",
              "SELECT i.name AS item, COUNT(*) AS baskets "
              "FROM basket_items b JOIN items i ON i.item_id = b.item_id "
              "GROUP BY i.item_id ORDER BY baskets DESC, item LIMIT 10"),
        "2": ("Baskets per month",
              "SELECT substr(purchase_date, 1, 7) AS month, COUNT(*) AS baskets "
              "FROM transactions GROUP BY month ORDER BY month"),
        "3": ("Purchases per category",
              "SELECT c.name AS category, COUNT(*) AS purchases "
              "FROM basket_items b JOIN items i ON i.item_id = b.item_id "
              "JOIN categories c ON c.category_id = i.category_id "
              "GROUP BY c.category_id ORDER BY purchases DESC"),
        "4": ("Ten members with the most baskets",
              "SELECT member_id, COUNT(*) AS baskets FROM transactions "
              "GROUP BY member_id ORDER BY baskets DESC, member_id LIMIT 10"),
        "5": ("Ten largest baskets",
              "SELECT t.transaction_id, t.member_id, t.purchase_date, COUNT(*) AS items "
              "FROM transactions t JOIN basket_items b ON b.transaction_id = t.transaction_id "
              "GROUP BY t.transaction_id ORDER BY items DESC, t.transaction_id LIMIT 10"),
        "6": ("Baskets containing BOTH whole milk and yogurt",
              "SELECT COUNT(*) AS baskets FROM transactions t WHERE "
              "EXISTS (SELECT 1 FROM basket_items b JOIN items i ON i.item_id = b.item_id "
              "WHERE b.transaction_id = t.transaction_id AND i.name = 'whole milk') AND "
              "EXISTS (SELECT 1 FROM basket_items b JOIN items i ON i.item_id = b.item_id "
              "WHERE b.transaction_id = t.transaction_id AND i.name = 'yogurt')"),
    }

    def __init__(self, database, time_limit=None):
        self.database = database
        self.time_limit = self.TIME_LIMIT if time_limit is None else time_limit

    def schema(self):
        """The tables and their columns, as [{"table", "columns": [{"name", "type"}]}].
        Read from SQLite itself, so it can never disagree with the real database."""
        connection = self.database.connection
        if connection is None:
            raise QueryError("The database is not open.")
        names = [row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return [{"table": name,
                 "columns": [{"name": c[0], "type": c[1]} for c in connection.execute(
                     "SELECT name, type FROM pragma_table_info(?)", (name,))]}
                for name in names]

    def check(self, sql):
        """Return the cleaned SQL text, or raise QueryError if it is not allowed."""
        text = str(sql).strip()
        while text.endswith(";"):
            text = text[:-1].strip()
        if text == "":
            raise QueryError("The query is empty.")
        if ";" in text:
            raise QueryError("Only one statement is allowed.")
        if not text.lower().startswith("select"):
            raise QueryError("Only SELECT queries are allowed here.")
        return text

    def run(self, sql):
        """Run a query. Returns (table, was_cut_short)."""
        text = self.check(sql)
        connection = self.database.connection
        if connection is None:
            raise QueryError("The database is not open.")

        deadline = time.monotonic() + self.time_limit
        timed_out = []

        def too_slow():
            """SQLite calls this every CHECK_EVERY steps. Returning 1 stops the query."""
            if time.monotonic() > deadline:
                timed_out.append(True)
                return 1
            return 0

        try:
            connection.execute("PRAGMA query_only = ON")
            connection.set_progress_handler(too_slow, self.CHECK_EVERY)
            cursor = connection.execute(text)
            rows = cursor.fetchmany(self.MAX_ROWS + 1)
            columns = [column[0] for column in cursor.description]
        except sqlite3.Error as error:
            if timed_out:
                raise QueryError(f"The query ran for more than {self.time_limit:g} seconds and was stopped. "
                                 "Narrow it with WHERE, or add LIMIT.")
            raise QueryError(f"The query failed: {error}")
        finally:
            connection.set_progress_handler(None, 0)
            connection.execute("PRAGMA query_only = OFF")

        was_cut_short = len(rows) > self.MAX_ROWS
        table = pd.DataFrame(rows[:self.MAX_ROWS], columns=columns)
        return table, was_cut_short
