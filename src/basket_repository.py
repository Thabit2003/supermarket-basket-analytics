"""
basket_repository.py

Step 3b of the system: Create, Read, Update and Delete (CRUD) baskets.

A "repository" is a class that hides the SQL. The rest of the program says
"find the baskets for member 1808" and the repository works out the SQL.
This keeps the SQL in one place, which makes it easier to test and change.

SECURITY NOTE: every value a user supplies (member number, item name, date)
is passed to SQL through a "?" placeholder, never joined into the SQL text.
That makes SQL injection impossible, because SQLite treats the value as
plain data and never as SQL code.
"""

import sqlite3
from datetime import date, datetime


class RepositoryError(Exception):
    """Raised when a request cannot be carried out (bad input or database error)."""
    pass


class BasketRepository:
    """Reads and changes baskets in the database."""

    DATE_FORMAT = "%Y-%m-%d"

    def __init__(self, database):
        # database is a DatabaseManager that has already been connected.
        self.database = database

    @property
    def connection(self):
        """The open sqlite3 connection (raises an error if it is not open)."""
        if self.database.connection is None:
            raise RepositoryError("The database is not open.")
        return self.database.connection

    # ==================================================================
    # Input checking (shared by the methods below)
    # ==================================================================
    def _check_member(self, member_id):
        """Make sure the member number is a positive whole number."""
        if isinstance(member_id, bool) or not isinstance(member_id, int) or member_id <= 0:
            raise RepositoryError("The member number must be a positive whole number.")
        return member_id

    def _check_date(self, value):
        """Accept a date object or a 'YYYY-MM-DD' string. Return the string."""
        if isinstance(value, date):
            return value.isoformat()
        try:
            return datetime.strptime(str(value).strip(), self.DATE_FORMAT).date().isoformat()
        except ValueError:
            raise RepositoryError(f"'{value}' is not a valid date. Use YYYY-MM-DD.")

    def _check_item_name(self, name):
        """Tidy an item name the same way the cleaner does (strip, lower case)."""
        name = str(name).strip().lower()
        if name == "":
            raise RepositoryError("An item name cannot be empty.")
        return name

    def _check_quantity(self, quantity):
        """A quantity must be a whole number of 1 or more."""
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise RepositoryError("The quantity must be a whole number of 1 or more.")
        return quantity

    def _get_item_id(self, name):
        """Find the id of an existing item, or raise an error if it is unknown."""
        row = self.connection.execute(
            "SELECT item_id FROM items WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            raise RepositoryError(f"There is no item called '{name}'.")
        return row[0]

    # ==================================================================
    # CREATE
    # ==================================================================
    def add_basket(self, member_id, purchase_date, item_names, quantities=None):
        """Add a new basket (one member, one date, one or more items).

        quantities is an optional dictionary such as {"whole milk": 2}. Any
        item not listed has a quantity of 1.

        Returns the new basket's transaction_id. The member is created if
        they do not exist yet. All items must already exist.
        Everything happens in one transaction: if any part fails, nothing
        is saved.
        """
        member_id = self._check_member(member_id)
        day = self._check_date(purchase_date)

        names = []
        for name in item_names:
            tidy = self._check_item_name(name)
            if tidy not in names:  # the same item twice in a basket is one item
                names.append(tidy)
        if len(names) == 0:
            raise RepositoryError("A basket needs at least one item.")

        amounts = {name: 1 for name in names}
        for name, quantity in (quantities or {}).items():
            tidy = self._check_item_name(name)
            if tidy not in amounts:
                raise RepositoryError(f"A quantity was given for '{tidy}', which is not in the basket.")
            amounts[tidy] = self._check_quantity(quantity)

        try:
            with self.connection:  # commit if all is well, roll back on an error
                item_ids = [self._get_item_id(name) for name in names]

                self.connection.execute(
                    "INSERT OR IGNORE INTO members (member_id) VALUES (?)", (member_id,)
                )
                cursor = self.connection.execute(
                    "INSERT INTO transactions (member_id, purchase_date) VALUES (?, ?)",
                    (member_id, day),
                )
                transaction_id = cursor.lastrowid

                self.connection.executemany(
                    "INSERT INTO basket_items (transaction_id, item_id, quantity) VALUES (?, ?, ?)",
                    [(transaction_id, item_id, amounts[name])
                     for name, item_id in zip(names, item_ids)],
                )
        except sqlite3.IntegrityError:
            raise RepositoryError(f"Member {member_id} already has a basket on {day}.")
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not add the basket: {error}")

        return transaction_id

    def add_item_to_basket(self, transaction_id, item_name, quantity=1):
        """Put one more item into an existing basket."""
        name = self._check_item_name(item_name)
        quantity = self._check_quantity(quantity)
        self._require_basket(transaction_id)
        try:
            with self.connection:
                item_id = self._get_item_id(name)
                self.connection.execute(
                    "INSERT INTO basket_items (transaction_id, item_id, quantity) "
                    "VALUES (?, ?, ?)",
                    (transaction_id, item_id, quantity),
                )
        except sqlite3.IntegrityError:
            raise RepositoryError(f"Basket {transaction_id} already contains '{name}'.")
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not add the item: {error}")

    # ==================================================================
    # READ
    # ==================================================================
    def get_basket(self, transaction_id):
        """Return one basket as a dictionary, or None if it does not exist."""
        rows = self.search_baskets(transaction_id=transaction_id)
        if len(rows) == 0:
            return None
        return rows[0]

    def item_quantities(self, transaction_id):
        """How many units of each item a basket holds, as {"tea": 3, "coffee": 1}.

        get_basket() only lists the item names; an editor needs the quantities too.
        Raises RepositoryError if there is no such basket.
        """
        self._require_basket(transaction_id)
        try:
            rows = self.connection.execute(
                "SELECT i.name, b.quantity FROM basket_items b "
                "JOIN items i ON i.item_id = b.item_id "
                "WHERE b.transaction_id = ? ORDER BY i.name", (transaction_id,)).fetchall()
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not read the quantities: {error}")
        return {name: quantity for name, quantity in rows}

    def search_baskets(self, transaction_id=None, member_id=None, item_name=None,
                       start_date=None, end_date=None, min_size=None,
                       max_size=None, limit=None):
        """Find baskets that match ALL the filters given. Leave a filter as
        None to ignore it.

        Filters: transaction id, member, item (baskets that contain it), date
        range (start_date and/or end_date, inclusive), and basket size.

        Returns a list of dictionaries:
            {"transaction_id", "member_id", "purchase_date", "basket_size",
             "items", "units"}
        sorted by date, then by basket id. basket_size is the number of
        DIFFERENT items; units adds up their quantities.

        How the SQL is built: we add a fixed piece of SQL text for each
        filter that was given, and keep the values in a separate list that
        is passed to SQLite as placeholders. The user's values never become
        part of the SQL text.
        """
        where = []    # pieces like "t.member_id = ?"
        values = []   # the values for those "?" placeholders, in order
        having = []   # filters on the basket size (applied after grouping)
        having_values = []

        if transaction_id is not None:
            where.append("t.transaction_id = ?")
            values.append(transaction_id)
        if member_id is not None:
            where.append("t.member_id = ?")
            values.append(self._check_member(member_id))
        if start_date is not None:
            where.append("t.purchase_date >= ?")
            values.append(self._check_date(start_date))
        if end_date is not None:
            where.append("t.purchase_date <= ?")
            values.append(self._check_date(end_date))
        if item_name is not None:
            # Keep only baskets that contain this item. We still show ALL
            # the items in each basket, which is why this is a subquery.
            where.append(
                "t.transaction_id IN (SELECT b2.transaction_id FROM basket_items b2 "
                "JOIN items i2 ON i2.item_id = b2.item_id WHERE i2.name = ?)"
            )
            values.append(self._check_item_name(item_name))
        if min_size is not None:
            having.append("COUNT(*) >= ?")
            having_values.append(min_size)
        if max_size is not None:
            having.append("COUNT(*) <= ?")
            having_values.append(max_size)

        sql = (
            "SELECT t.transaction_id, t.member_id, t.purchase_date, "
            "COUNT(*) AS basket_size, GROUP_CONCAT(i.name, '|') AS items, "
            "SUM(b.quantity) AS units "
            "FROM transactions t "
            "JOIN basket_items b ON b.transaction_id = t.transaction_id "
            "JOIN items i ON i.item_id = b.item_id "
        )
        if where:
            sql += "WHERE " + " AND ".join(where) + " "
        sql += "GROUP BY t.transaction_id "
        if having:
            sql += "HAVING " + " AND ".join(having) + " "
        sql += "ORDER BY t.purchase_date, t.transaction_id"

        all_values = values + having_values
        if limit is not None:
            sql += " LIMIT ?"
            all_values.append(limit)

        try:
            rows = self.connection.execute(sql, all_values).fetchall()
        except sqlite3.Error as error:
            raise RepositoryError(f"The search failed: {error}")

        baskets = []
        for row in rows:
            baskets.append({
                "transaction_id": row[0],
                "member_id": row[1],
                "purchase_date": row[2],
                "basket_size": row[3],
                "items": sorted(row[4].split("|")),
                "units": row[5],
            })
        return baskets

    def summary_counts(self):
        """Return the headline numbers for the dataset as a dictionary."""
        queries = {
            "records": "SELECT COUNT(*) FROM basket_items",
            "units": "SELECT COALESCE(SUM(quantity), 0) FROM basket_items",
            "members": "SELECT COUNT(*) FROM members",
            "items": "SELECT COUNT(*) FROM items",
            "baskets": "SELECT COUNT(*) FROM transactions",
        }
        try:
            return {name: self.connection.execute(sql).fetchone()[0]
                    for name, sql in queries.items()}
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not get the summary: {error}")

    # ==================================================================
    # UPDATE
    # ==================================================================
    def update_basket_date(self, transaction_id, new_date):
        """Move a basket to a different date."""
        day = self._check_date(new_date)
        self._require_basket(transaction_id)
        try:
            with self.connection:
                self.connection.execute(
                    "UPDATE transactions SET purchase_date = ? WHERE transaction_id = ?",
                    (day, transaction_id),
                )
        except sqlite3.IntegrityError:
            raise RepositoryError("That member already has a basket on that date.")
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not update the basket: {error}")

    def update_item_quantity(self, transaction_id, item_name, quantity):
        """Change how many units of an item are in a basket."""
        name = self._check_item_name(item_name)
        quantity = self._check_quantity(quantity)
        basket = self._require_basket(transaction_id)
        if name not in basket["items"]:
            raise RepositoryError(f"Basket {transaction_id} does not contain '{name}'.")
        try:
            with self.connection:
                item_id = self._get_item_id(name)
                self.connection.execute(
                    "UPDATE basket_items SET quantity = ? "
                    "WHERE transaction_id = ? AND item_id = ?",
                    (quantity, transaction_id, item_id),
                )
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not update the quantity: {error}")

    def replace_item_in_basket(self, transaction_id, old_item, new_item):
        """Swap one item in a basket for another."""
        old_name = self._check_item_name(old_item)
        new_name = self._check_item_name(new_item)
        self._require_basket(transaction_id)
        try:
            with self.connection:
                old_id = self._get_item_id(old_name)
                new_id = self._get_item_id(new_name)
                cursor = self.connection.execute(
                    "UPDATE basket_items SET item_id = ? "
                    "WHERE transaction_id = ? AND item_id = ?",
                    (new_id, transaction_id, old_id),
                )
                if cursor.rowcount == 0:
                    raise RepositoryError(
                        f"Basket {transaction_id} does not contain '{old_name}'."
                    )
        except sqlite3.IntegrityError:
            raise RepositoryError(f"Basket {transaction_id} already contains '{new_name}'.")
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not update the basket: {error}")

    # ==================================================================
    # DELETE
    # ==================================================================
    def delete_basket(self, transaction_id):
        """Delete a whole basket. Its items are removed with it (ON DELETE CASCADE)."""
        self._require_basket(transaction_id)
        try:
            with self.connection:
                self.connection.execute(
                    "DELETE FROM transactions WHERE transaction_id = ?", (transaction_id,)
                )
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not delete the basket: {error}")

    def remove_item_from_basket(self, transaction_id, item_name):
        """Take one item out of a basket.

        A basket cannot exist with no items. So if this was the LAST item,
        the whole basket is deleted too.

        Returns True if the basket was deleted, False if it still exists.
        The caller (the menu) can use this to tell the user what happened.
        """
        name = self._check_item_name(item_name)
        basket = self._require_basket(transaction_id)
        if name not in basket["items"]:
            raise RepositoryError(f"Basket {transaction_id} does not contain '{name}'.")

        basket_is_now_empty = basket["basket_size"] == 1
        try:
            with self.connection:
                if basket_is_now_empty:
                    # Deleting the basket also deletes its one item (cascade).
                    self.connection.execute(
                        "DELETE FROM transactions WHERE transaction_id = ?", (transaction_id,)
                    )
                else:
                    item_id = self._get_item_id(name)
                    self.connection.execute(
                        "DELETE FROM basket_items WHERE transaction_id = ? AND item_id = ?",
                        (transaction_id, item_id),
                    )
        except sqlite3.Error as error:
            raise RepositoryError(f"Could not remove the item: {error}")

        return basket_is_now_empty

    # ==================================================================
    # Helper
    # ==================================================================
    def _require_basket(self, transaction_id):
        """Return the basket, or raise an error if there is no such basket."""
        basket = self.get_basket(transaction_id)
        if basket is None:
            raise RepositoryError(f"There is no basket with id {transaction_id}.")
        return basket
