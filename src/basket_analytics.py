"""
basket_analytics.py

Step 4 of the system: turn the stored baskets into useful insights.

How the work is shared between SQL and pandas:
    * SQL does the heavy lifting inside the database: joining tables,
      grouping and counting. Databases are built for this.
    * pandas then receives each result as a table (a "DataFrame") and adds
      the extra columns that are easier to calculate in Python, such as
      percentages, confidence and lift.

Every method returns a pandas DataFrame (a table) or a plain dictionary,
so the same results can be printed, charted or exported later.

Most methods accept an optional start_date and end_date, so every report
can be limited to a period. User values always go to SQL through "?"
placeholders, never joined into the SQL text.
"""

import sqlite3
from datetime import date, datetime

import pandas as pd


class AnalyticsError(Exception):
    """Raised when an analysis cannot be run (bad input or database error)."""
    pass


class BasketAnalytics:
    """Runs SQL summaries over the basket database and returns tables."""

    DATE_FORMAT = "%Y-%m-%d"

    def __init__(self, database):
        # database is a DatabaseManager that has already been connected.
        self.database = database

    # ==================================================================
    # Shared helpers
    # ==================================================================
    @property
    def connection(self):
        if self.database.connection is None:
            raise AnalyticsError("The database is not open.")
        return self.database.connection

    def _check_date(self, value):
        """Accept None, a date object or a 'YYYY-MM-DD' string."""
        if value is None:
            return None
        if isinstance(value, date):
            return value.isoformat()
        try:
            return datetime.strptime(str(value).strip(), self.DATE_FORMAT).date().isoformat()
        except ValueError:
            raise AnalyticsError(f"'{value}' is not a valid date. Use YYYY-MM-DD.")

    def _check_positive_int(self, value, name):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise AnalyticsError(f"{name} must be a positive whole number.")
        return value

    def _date_filter(self, start_date, end_date):
        """Build the date part of a WHERE clause for the 'transactions t' table.

        Returns (sql_text, values). The sql_text is only ever made from fixed
        pieces written here; the dates themselves travel separately as values.
        """
        pieces = ["1 = 1"]   # always true, so we can safely join the rest with AND
        values = []
        start = self._check_date(start_date)
        end = self._check_date(end_date)
        if start is not None:
            pieces.append("t.purchase_date >= ?")
            values.append(start)
        if end is not None:
            pieces.append("t.purchase_date <= ?")
            values.append(end)
        return " AND ".join(pieces), values

    def _query(self, sql, values=()):
        """Run a SELECT and return the result as a pandas DataFrame."""
        try:
            return pd.read_sql_query(sql, self.connection, params=list(values))
        except (sqlite3.Error, pd.errors.DatabaseError) as error:
            raise AnalyticsError(f"The query failed: {error}")

    # ==================================================================
    # 1. Overview numbers
    # ==================================================================
    def overview(self, start_date=None, end_date=None):
        """Headline numbers: records, units, members, items, baskets, dates, averages.

        records = distinct member-date-item lines. units = those lines
        counted with their quantity, which equals the rows in the raw file.
        """
        where, values = self._date_filter(start_date, end_date)
        sql = (
            "SELECT COUNT(DISTINCT t.transaction_id) AS baskets, "
            "COUNT(DISTINCT t.member_id) AS members, "
            "COUNT(DISTINCT b.item_id) AS items, "
            "COUNT(*) AS records, "
            "SUM(b.quantity) AS units, "
            "MIN(t.purchase_date) AS first_date, "
            "MAX(t.purchase_date) AS last_date "
            "FROM transactions t "
            "JOIN basket_items b ON b.transaction_id = t.transaction_id "
            "WHERE " + where + " "
        )
        row = self._query(sql, values).iloc[0]

        baskets = int(row["baskets"])
        members = int(row["members"])
        records = int(row["records"])
        return {
            "records": records,
            "units": int(row["units"]) if pd.notna(row["units"]) else 0,
            "members": members,
            "items": int(row["items"]),
            "baskets": baskets,
            "first_date": row["first_date"],
            "last_date": row["last_date"],
            "avg_basket_size": round(records / baskets, 2) if baskets else 0.0,
            "avg_baskets_per_member": round(baskets / members, 2) if members else 0.0,
        }

    # ==================================================================
    # 2. Item popularity
    # ==================================================================
    def item_frequency(self, start_date=None, end_date=None):
        """How many baskets each item appears in, most popular first.

        "baskets" counts the baskets that contain the item. "units" adds up
        the quantities, so it is higher when someone bought two of the same
        thing. Items that were not bought in the chosen period do not appear.
        """
        where, values = self._date_filter(start_date, end_date)
        sql = (
            "SELECT i.name AS item, c.name AS category, COUNT(*) AS baskets, "
            "SUM(b.quantity) AS units "
            "FROM basket_items b "
            "JOIN transactions t ON t.transaction_id = b.transaction_id "
            "JOIN items i ON i.item_id = b.item_id "
            "JOIN categories c ON c.category_id = i.category_id "
            "WHERE " + where + " "
            "GROUP BY i.item_id "
            "ORDER BY baskets DESC, item ASC"
        )
        table = self._query(sql, values)

        total_baskets = self.overview(start_date, end_date)["baskets"]
        if total_baskets > 0:
            table["percent_of_baskets"] = (table["baskets"] / total_baskets * 100).round(2)
        else:
            table["percent_of_baskets"] = 0.0
        return table

    def top_items(self, n=10, start_date=None, end_date=None):
        """The n most frequently bought items."""
        n = self._check_positive_int(n, "n")
        return self.item_frequency(start_date, end_date).head(n).reset_index(drop=True)

    def least_items(self, n=10, start_date=None, end_date=None):
        """The n least frequently bought items (ties are listed A to Z)."""
        n = self._check_positive_int(n, "n")
        table = self.item_frequency(start_date, end_date)
        table = table.sort_values(["baskets", "item"], ascending=[True, True])
        return table.head(n).reset_index(drop=True)

    def category_frequency(self, start_date=None, end_date=None):
        """How many purchases (and different items) each category has."""
        where, values = self._date_filter(start_date, end_date)
        sql = (
            "SELECT c.name AS category, COUNT(*) AS purchases, "
            "COUNT(DISTINCT i.item_id) AS different_items "
            "FROM basket_items b "
            "JOIN transactions t ON t.transaction_id = b.transaction_id "
            "JOIN items i ON i.item_id = b.item_id "
            "JOIN categories c ON c.category_id = i.category_id "
            "WHERE " + where + " "
            "GROUP BY c.category_id "
            "ORDER BY purchases DESC, category ASC"
        )
        table = self._query(sql, values)
        total = table["purchases"].sum()
        table["percent_of_purchases"] = (
            (table["purchases"] / total * 100).round(2) if total > 0 else 0.0
        )
        return table

    # ==================================================================
    # 3. Member activity
    # ==================================================================
    def member_activity(self, start_date=None, end_date=None):
        """Per member: number of baskets (visits), items bought, first/last visit.

        "Most active" means most baskets; ties are broken by items bought,
        then by member number so the order is always the same.
        """
        where, values = self._date_filter(start_date, end_date)
        sql = (
            "SELECT t.member_id AS member, "
            "COUNT(DISTINCT t.transaction_id) AS baskets, "
            "COUNT(*) AS items_bought, "
            "SUM(b.quantity) AS units_bought, "
            "COUNT(DISTINCT b.item_id) AS different_items, "
            "MIN(t.purchase_date) AS first_visit, "
            "MAX(t.purchase_date) AS last_visit "
            "FROM transactions t "
            "JOIN basket_items b ON b.transaction_id = t.transaction_id "
            "WHERE " + where + " "
            "GROUP BY t.member_id "
            "ORDER BY baskets DESC, items_bought DESC, member ASC"
        )
        return self._query(sql, values)

    def top_members(self, n=10, start_date=None, end_date=None):
        """The n most active members."""
        n = self._check_positive_int(n, "n")
        return self.member_activity(start_date, end_date).head(n).reset_index(drop=True)

    # ==================================================================
    # 4. Activity over time
    # ==================================================================
    def monthly_activity(self, start_date=None, end_date=None):
        """Baskets, items and active members for each month (YYYY-MM)."""
        where, values = self._date_filter(start_date, end_date)
        sql = (
            "SELECT substr(t.purchase_date, 1, 7) AS month, "
            "COUNT(DISTINCT t.transaction_id) AS baskets, "
            "COUNT(*) AS items_bought, "
            "COUNT(DISTINCT t.member_id) AS active_members "
            "FROM transactions t "
            "JOIN basket_items b ON b.transaction_id = t.transaction_id "
            "WHERE " + where + " "
            "GROUP BY month ORDER BY month"
        )
        return self._query(sql, values)

    def daily_activity(self, start_date=None, end_date=None):
        """Baskets and items for each single day."""
        where, values = self._date_filter(start_date, end_date)
        sql = (
            "SELECT t.purchase_date AS day, "
            "COUNT(DISTINCT t.transaction_id) AS baskets, "
            "COUNT(*) AS items_bought "
            "FROM transactions t "
            "JOIN basket_items b ON b.transaction_id = t.transaction_id "
            "WHERE " + where + " "
            "GROUP BY day ORDER BY day"
        )
        return self._query(sql, values)

    # ==================================================================
    # 5. Basket size
    # ==================================================================
    def basket_size_distribution(self, start_date=None, end_date=None):
        """How many baskets have 1 item, 2 items, 3 items and so on."""
        where, values = self._date_filter(start_date, end_date)
        sql = (
            "SELECT basket_size, COUNT(*) AS baskets FROM ("
            "  SELECT t.transaction_id, COUNT(*) AS basket_size "
            "  FROM transactions t "
            "  JOIN basket_items b ON b.transaction_id = t.transaction_id "
            "  WHERE " + where + " "
            "  GROUP BY t.transaction_id"
            ") GROUP BY basket_size ORDER BY basket_size"
        )
        table = self._query(sql, values)
        total = table["baskets"].sum()
        table["percent_of_baskets"] = (
            (table["baskets"] / total * 100).round(2) if total > 0 else 0.0
        )
        return table

    def basket_size_stats(self, start_date=None, end_date=None):
        """Mean, median, most common, smallest and largest basket size."""
        table = self.basket_size_distribution(start_date, end_date)
        if table.empty:
            return {"mean": 0.0, "median": 0.0, "most_common": None, "smallest": None, "largest": None}

        # Turn "3 items: 500 baskets" into 500 separate rows holding the number 3,
        # so pandas can work out the mean and median of the individual baskets.
        sizes = table["basket_size"].repeat(table["baskets"])
        most_common = table.sort_values(["baskets", "basket_size"], ascending=[False, True]).iloc[0]
        return {
            "mean": round(float(sizes.mean()), 2),
            "median": float(sizes.median()),
            "most_common": int(most_common["basket_size"]),
            "smallest": int(sizes.min()),
            "largest": int(sizes.max()),
        }

    # ==================================================================
    # 6. Items bought together
    # ==================================================================
    def top_pairs(self, n=10, min_together=1, start_date=None, end_date=None,
                  sort_by="together"):
        """The pairs of items that most often appear in the same basket.

        sort_by="together" ranks by how many baskets contain the pair (the
        most FREQUENT pairs, which are usually just popular items).
        sort_by="lift" ranks by lift (the most STRONGLY linked pairs). With
        lift, use a min_together of 10 or more: a pair seen once or twice can
        have a huge lift purely by luck.

        Columns:
            together          baskets containing both items
            support           together / all baskets
            confidence_a_to_b of baskets with A, the share that also have B
            confidence_b_to_a the same the other way round
            lift              how much more often they go together than they
                              would by chance. 1 = chance, above 1 = linked.
        """
        n = self._check_positive_int(n, "n")
        min_together = self._check_positive_int(min_together, "min_together")
        if sort_by not in ("together", "lift"):
            raise AnalyticsError("sort_by must be 'together' or 'lift'.")
        where, values = self._date_filter(start_date, end_date)

        # "base" is every (basket, item) pair in the chosen period. Joining it
        # to itself pairs up the items in each basket. a.item_id < b.item_id
        # makes sure each pair is counted once, not twice (tea+milk, milk+tea).
        sql = (
            "WITH base AS ("
            "  SELECT b.transaction_id, b.item_id FROM basket_items b "
            "  JOIN transactions t ON t.transaction_id = b.transaction_id "
            "  WHERE " + where + " "
            ") "
            "SELECT i1.name AS item_a, i2.name AS item_b, COUNT(*) AS together "
            "FROM base a "
            "JOIN base b ON a.transaction_id = b.transaction_id AND a.item_id < b.item_id "
            "JOIN items i1 ON i1.item_id = a.item_id "
            "JOIN items i2 ON i2.item_id = b.item_id "
            "GROUP BY a.item_id, b.item_id "
            "HAVING COUNT(*) >= ? "
            "ORDER BY together DESC, item_a ASC, item_b ASC"
        )
        query_values = values + [min_together]
        if sort_by == "together":
            # The database can stop after n rows. For "lift" we need every
            # pair first, because lift is worked out in pandas below.
            sql += " LIMIT ?"
            query_values.append(n)

        table = self._query(sql, query_values)
        if table.empty:
            return table

        counts = self.item_frequency(start_date, end_date).set_index("item")["baskets"]
        total = self.overview(start_date, end_date)["baskets"]
        count_a = table["item_a"].map(counts)
        count_b = table["item_b"].map(counts)

        table["support"] = (table["together"] / total).round(4)
        table["confidence_a_to_b"] = (table["together"] / count_a).round(4)
        table["confidence_b_to_a"] = (table["together"] / count_b).round(4)
        # Work out lift without rounding first, so ranking by lift is exact.
        # Rounding to 2 places is done last, for display only.
        table["lift"] = table["together"] * total / (count_a * count_b)

        if sort_by == "lift":
            table = table.sort_values(
                ["lift", "together", "item_a", "item_b"], ascending=[False, False, True, True]
            ).head(n).reset_index(drop=True)
        table["lift"] = table["lift"].round(2)
        return table

    def category_pair_lift(self, start_date=None, end_date=None):
        """How strongly each pair of CATEGORIES goes together, by lift.

        A basket counts for a category if it holds at least one item from it.
        Columns: category_a, category_b, together (baskets with both) and
        lift (1 = as often as chance, above 1 = more often, below 1 = less).
        Only pairs that appear together at least once are listed.
        """
        where, values = self._date_filter(start_date, end_date)
        base = (
            "WITH base AS ("
            "  SELECT DISTINCT b.transaction_id, i.category_id FROM basket_items b "
            "  JOIN transactions t ON t.transaction_id = b.transaction_id "
            "  JOIN items i ON i.item_id = b.item_id "
            "  WHERE " + where + " "
            ") "
        )
        pairs = self._query(
            base +
            "SELECT c1.name AS category_a, c2.name AS category_b, COUNT(*) AS together "
            "FROM base a "
            "JOIN base b ON a.transaction_id = b.transaction_id AND a.category_id < b.category_id "
            "JOIN categories c1 ON c1.category_id = a.category_id "
            "JOIN categories c2 ON c2.category_id = b.category_id "
            "GROUP BY a.category_id, b.category_id "
            "ORDER BY together DESC, category_a, category_b",
            values,
        )
        if pairs.empty:
            return pairs

        counts = self._query(
            base +
            "SELECT c.name AS category, COUNT(*) AS baskets FROM base "
            "JOIN categories c ON c.category_id = base.category_id GROUP BY c.category_id",
            values,
        ).set_index("category")["baskets"]
        total = self.overview(start_date, end_date)["baskets"]

        count_a = pairs["category_a"].map(counts)
        count_b = pairs["category_b"].map(counts)
        pairs["lift"] = (pairs["together"] * total / (count_a * count_b)).round(2)
        return pairs

    def also_bought(self, item_name, n=10, start_date=None, end_date=None):
        """'Customers who bought X also bought...' for one item.

        Columns: together (baskets with both), confidence (of baskets with X,
        the share that also have this item) and lift (see top_pairs).
        """
        n = self._check_positive_int(n, "n")
        name = str(item_name).strip().lower()
        if name == "":
            raise AnalyticsError("The item name cannot be empty.")

        exists = self._query("SELECT 1 FROM items WHERE name = ?", [name])
        if exists.empty:
            raise AnalyticsError(f"There is no item called '{name}'.")

        where, values = self._date_filter(start_date, end_date)
        sql = (
            "WITH base AS ("
            "  SELECT b.transaction_id, b.item_id FROM basket_items b "
            "  JOIN transactions t ON t.transaction_id = b.transaction_id "
            "  WHERE " + where + " "
            "), "
            "with_x AS ("
            "  SELECT base.transaction_id FROM base "
            "  JOIN items i ON i.item_id = base.item_id WHERE i.name = ?"
            ") "
            "SELECT i.name AS item, COUNT(*) AS together "
            "FROM base "
            "JOIN items i ON i.item_id = base.item_id "
            "WHERE base.transaction_id IN (SELECT transaction_id FROM with_x) AND i.name != ? "
            "GROUP BY i.item_id "
            "ORDER BY together DESC, item ASC "
            "LIMIT ?"
        )
        table = self._query(sql, values + [name, name, n])
        if table.empty:
            return table

        counts = self.item_frequency(start_date, end_date).set_index("item")["baskets"]
        total = self.overview(start_date, end_date)["baskets"]
        baskets_with_x = counts[name]
        count_y = table["item"].map(counts)

        table["confidence"] = (table["together"] / baskets_with_x).round(4)
        table["lift"] = (table["together"] * total / (baskets_with_x * count_y)).round(2)
        return table

    # ==================================================================
    # 7. Repeat purchases
    # ==================================================================
    def repeat_customer_summary(self, start_date=None, end_date=None):
        """How many members come back, and how long they wait between visits."""
        where, values = self._date_filter(start_date, end_date)

        visits = self._query(
            "SELECT t.member_id, COUNT(*) AS baskets FROM transactions t "
            "WHERE " + where + " GROUP BY t.member_id",
            values,
        )
        members = len(visits)
        repeaters = int((visits["baskets"] >= 2).sum()) if members else 0

        # LAG looks at the previous row for the same member (ordered by date),
        # so date minus the previous date is the gap between two visits.
        gaps = self._query(
            "SELECT AVG(gap) AS avg_gap, MAX(gap) AS max_gap FROM ("
            "  SELECT julianday(t.purchase_date) - julianday("
            "    LAG(t.purchase_date) OVER (PARTITION BY t.member_id ORDER BY t.purchase_date)"
            "  ) AS gap FROM transactions t "
            "  WHERE " + where + " "
            ") WHERE gap IS NOT NULL",
            values,
        ).iloc[0]
        avg_gap = gaps["avg_gap"]
        max_gap = gaps["max_gap"]

        return {
            "members": members,
            "repeat_members": repeaters,
            "repeat_rate_percent": round(repeaters / members * 100, 2) if members else 0.0,
            "avg_days_between_visits": round(float(avg_gap), 1) if pd.notna(avg_gap) else None,
            "longest_gap_days": int(max_gap) if pd.notna(max_gap) else None,
        }

    def repeat_items(self, n=10, min_buyers=30, start_date=None, end_date=None):
        """Items that the same member buys again on a LATER visit.

        buyers         members who bought the item at least once
        repeat_buyers  members who bought it in two or more different baskets
        repeat_rate    repeat_buyers / buyers, as a percentage
        Items with fewer than min_buyers buyers are left out, because a rate
        based on a handful of people is not reliable.
        """
        n = self._check_positive_int(n, "n")
        min_buyers = self._check_positive_int(min_buyers, "min_buyers")
        where, values = self._date_filter(start_date, end_date)

        sql = (
            "SELECT i.name AS item, COUNT(*) AS buyers, "
            "SUM(CASE WHEN x.times >= 2 THEN 1 ELSE 0 END) AS repeat_buyers "
            "FROM ("
            "  SELECT t.member_id, b.item_id, COUNT(*) AS times "
            "  FROM basket_items b "
            "  JOIN transactions t ON t.transaction_id = b.transaction_id "
            "  WHERE " + where + " "
            "  GROUP BY t.member_id, b.item_id"
            ") x JOIN items i ON i.item_id = x.item_id "
            "GROUP BY x.item_id "
            "HAVING COUNT(*) >= ?"
        )
        table = self._query(sql, values + [min_buyers])
        if table.empty:
            return table

        table["repeat_rate"] = (table["repeat_buyers"] / table["buyers"] * 100).round(2)
        table = table.sort_values(["repeat_rate", "buyers", "item"], ascending=[False, False, True])
        return table.head(n).reset_index(drop=True)
