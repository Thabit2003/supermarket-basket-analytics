"""
database_manager.py

Looks after the SQLite database: opens and closes the connection, creates or drops the tables
from sql/schema.sql, and loads the cleaned records into them.

Searching and editing single records is the repository's job (basket_repository.py), so each
class has one reason to change. SQLite keeps everything in one file and ships with Python, so
nothing needs installing.
"""

import sqlite3

from src.errors import BasketAtlasError


class DatabaseError(BasketAtlasError):
    """Raised when something goes wrong with the database."""
    pass


class DatabaseManager:
    """Opens the database, builds the tables and loads the cleaned data."""

    # The tables in the order they must be created. When we drop them we go
    # in reverse, because a table that points at another must go first.
    TABLES = ["categories", "items", "members", "transactions", "basket_items"]

    def __init__(self, db_path):
        self.db_path = db_path
        self.connection = None

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    def connect(self):
        """Open the database file (it is created if it does not exist)."""
        try:
            self.connection = sqlite3.connect(self.db_path)
            # SQLite ignores foreign keys unless we switch them on for
            # every new connection.
            self.connection.execute("PRAGMA foreign_keys = ON")
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not open the database '{self.db_path}': {error}")
        return self.connection

    def close(self):
        """Close the connection if it is open."""
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def _require_connection(self):
        if self.connection is None:
            raise DatabaseError("The database is not open. Call connect() first.")

    # ------------------------------------------------------------------
    # Tables
    # ------------------------------------------------------------------
    def create_schema(self, schema_path):
        """Create all the tables and indexes by running the schema file."""
        self._require_connection()
        try:
            with open(schema_path, "r", encoding="utf-8") as file:
                script = file.read()
            self.connection.executescript(script)
        except OSError as error:
            raise DatabaseError(f"Could not read the schema file '{schema_path}': {error}")
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not create the tables: {error}")

    def drop_tables(self):
        """Delete all the tables, so the database can be rebuilt from scratch."""
        self._require_connection()
        try:
            for table in reversed(self.TABLES):
                self.connection.execute("DROP TABLE IF EXISTS " + table)   # table comes from our fixed TABLES list
            self.connection.commit()
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not drop the tables: {error}")

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def load_records(self, records, category_mapper):
        """Insert the cleaned records into the tables.

        records         : the list of dictionaries from DataCleaner
        category_mapper : a CategoryMapper, used to give each item a category

        Everything is loaded in one transaction: either all of it is saved, or, if anything
        fails, none of it is. That stops a half-filled database.
        """
        self._require_connection()
        try:
            with self.connection:  # commits at the end, rolls back on an error
                self._load(records, category_mapper)
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not load the records: {error}")

    def rebuild(self, schema_path, records, category_mapper):
        """Drop every table, recreate it from the schema file and load the records, all or nothing.

        Dropping and reloading separately would leave an empty database if the reload failed.
        Here the whole rebuild is one transaction (SQLite can undo table changes too), so any
        failure puts the database back exactly as it was.
        """
        self._require_connection()
        try:
            with open(schema_path, "r", encoding="utf-8") as file:
                script = file.read()
        except OSError as error:
            raise DatabaseError(f"Could not read the schema file '{schema_path}': {error}")
        try:
            self.connection.execute("BEGIN")
            for table in reversed(self.TABLES):
                self.connection.execute("DROP TABLE IF EXISTS " + table)   # table comes from our fixed TABLES list
            for statement in self._statements(script):
                self.connection.execute(statement)
            self._load(records, category_mapper)
            self.connection.commit()
        except sqlite3.Error as error:
            self.connection.rollback()
            raise DatabaseError(f"The rebuild failed, so nothing was changed: {error}")
        except Exception:                       # bad input of any other kind: undo, then let it through
            self.connection.rollback()
            raise

    @staticmethod
    def _statements(script):
        """The statements of a SQL script, one at a time.

        executescript() cannot be used inside a transaction (it commits first), so the script is
        split here. sqlite3.complete_statement knows when a semicolon really ends a statement.
        """
        statement = ""
        for line in script.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                if statement.strip().rstrip(";").strip():
                    yield statement
                statement = ""

    def _load(self, records, category_mapper):
        """The inserts shared by load_records and rebuild. The caller owns the transaction."""
        category_ids = self._insert_categories(category_mapper)
        item_ids = self._insert_items(records, category_mapper, category_ids)
        self._insert_members(records)
        basket_ids = self._insert_baskets(records)
        self._insert_basket_items(records, basket_ids, item_ids)

    def _insert_categories(self, category_mapper):
        """Add every category. Returns a dictionary: category name -> id."""
        for name in category_mapper.category_names():
            self.connection.execute(
                "INSERT OR IGNORE INTO categories (name) VALUES (?)", (name,)
            )

        category_ids = {}
        for category_id, name in self.connection.execute(
            "SELECT category_id, name FROM categories"
        ):
            category_ids[name] = category_id
        return category_ids

    def _insert_items(self, records, category_mapper, category_ids):
        """Add every distinct item. Returns a dictionary: item name -> id."""
        names = set()
        for record in records:
            names.add(record["itemDescription"])

        for name in sorted(names):
            category_id = category_ids[category_mapper.get_category(name)]
            self.connection.execute(
                "INSERT OR IGNORE INTO items (name, category_id) VALUES (?, ?)",
                (name, category_id),
            )

        item_ids = {}
        for item_id, name in self.connection.execute("SELECT item_id, name FROM items"):
            item_ids[name] = item_id
        return item_ids

    def _insert_members(self, records):
        """Add every distinct member number."""
        members = set()
        for record in records:
            members.add(record["Member_number"])

        rows = [(member,) for member in sorted(members)]
        self.connection.executemany(
            "INSERT OR IGNORE INTO members (member_id) VALUES (?)", rows
        )

    def _insert_baskets(self, records):
        """Add one transaction per (member, date). Returns (member, date) -> id."""
        baskets = set()
        for record in records:
            baskets.add((record["Member_number"], record["Date"].isoformat()))

        for member, day in sorted(baskets):
            self.connection.execute(
                "INSERT OR IGNORE INTO transactions (member_id, purchase_date) VALUES (?, ?)",
                (member, day),
            )

        basket_ids = {}
        for transaction_id, member, day in self.connection.execute(
            "SELECT transaction_id, member_id, purchase_date FROM transactions"
        ):
            basket_ids[(member, day)] = transaction_id
        return basket_ids

    def _insert_basket_items(self, records, basket_ids, item_ids):
        """Link every item to the basket it was bought in."""
        rows = []
        for record in records:
            key = (record["Member_number"], record["Date"].isoformat())
            quantity = record.get("Quantity", 1)   # records without a Quantity count as 1
            rows.append((basket_ids[key], item_ids[record["itemDescription"]], quantity))

        self.connection.executemany(
            "INSERT OR IGNORE INTO basket_items (transaction_id, item_id, quantity) "
            "VALUES (?, ?, ?)",
            rows,
        )

    # ------------------------------------------------------------------
    # Checking
    # ------------------------------------------------------------------
    def count_rows(self, table):
        """Return how many rows a table has.

        A table name cannot be passed to SQL as a "?" placeholder, so we
        only accept names from our own fixed list. Anything else could be
        an attempt at SQL injection, so it is refused.
        """
        self._require_connection()
        if table not in self.TABLES:
            raise DatabaseError(f"'{table}' is not a table in this database.")
        try:
            row = self.connection.execute("SELECT COUNT(*) FROM " + table).fetchone()   # checked against TABLES above
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not count the rows in '{table}': {error}")
        return row[0]
