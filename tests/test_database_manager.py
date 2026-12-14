"""
test_database_manager.py

Tests for the DatabaseManager class and the schema in sql/schema.sql.

Every test uses ":memory:", a temporary database that lives only in RAM
and vanishes when the connection closes. No files are created.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import sqlite3
import unittest
from datetime import date

from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager, DatabaseError

SCHEMA_FILE = "sql/schema.sql"


def make_record(member=1, day=date(2015, 7, 21), item="tea"):
    """Build one CLEANED record (member is a number, date is a real date)."""
    return {"Member_number": member, "Date": day, "itemDescription": item}


class DatabaseTestCase(unittest.TestCase):
    """Base class: opens an in-memory database with the tables created."""

    def setUp(self):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema(SCHEMA_FILE)

    def tearDown(self):
        self.db.close()


class TestSchema(DatabaseTestCase):

    def test_all_tables_are_created(self):
        rows = self.db.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
        names = {row[0] for row in rows}
        for table in DatabaseManager.TABLES:
            self.assertIn(table, names)

    def test_indexes_are_created(self):
        rows = self.db.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'"
        ).fetchall()
        names = {row[0] for row in rows}
        self.assertIn("idx_transactions_date", names)
        self.assertIn("idx_basket_items_item", names)
        self.assertIn("idx_items_category", names)

    def test_member_search_uses_the_unique_constraint_index(self):
        # We have no separate member index, because the UNIQUE
        # (member_id, purchase_date) index already starts with member_id.
        plan = self.db.connection.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM transactions WHERE member_id = 1"
        ).fetchall()
        self.assertIn("USING COVERING INDEX", plan[0][3])
        self.assertIn("member_id=?", plan[0][3])
        names = {row[0] for row in self.db.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'"
        )}
        self.assertNotIn("idx_transactions_member", names)

    def test_creating_the_schema_twice_is_safe(self):
        self.db.create_schema(SCHEMA_FILE)  # should not raise

    def test_foreign_key_is_enforced(self):
        # A basket for a member that does not exist must be refused.
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.connection.execute(
                "INSERT INTO transactions (member_id, purchase_date) VALUES (999, '2015-01-01')"
            )

    def test_bad_date_format_is_refused(self):
        self.db.connection.execute("INSERT INTO members (member_id) VALUES (1)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.connection.execute(
                "INSERT INTO transactions (member_id, purchase_date) VALUES (1, '21-07-2015')"
            )

    def test_one_basket_per_member_per_day(self):
        self.db.connection.execute("INSERT INTO members (member_id) VALUES (1)")
        sql = "INSERT INTO transactions (member_id, purchase_date) VALUES (1, '2015-01-01')"
        self.db.connection.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.connection.execute(sql)

    def test_deleting_a_basket_deletes_its_items(self):
        self.db.load_records([make_record()], CategoryMapper())
        self.db.connection.execute("DELETE FROM transactions")
        self.assertEqual(self.db.count_rows("basket_items"), 0)


class TestLoading(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.mapper = CategoryMapper()

    def test_rows_end_up_in_the_right_tables(self):
        records = [
            make_record(member=1, day=date(2015, 1, 1), item="tea"),
            make_record(member=1, day=date(2015, 1, 1), item="coffee"),   # same basket
            make_record(member=1, day=date(2015, 1, 2), item="tea"),      # new basket
            make_record(member=2, day=date(2015, 1, 1), item="whole milk"),
        ]
        self.db.load_records(records, self.mapper)

        self.assertEqual(self.db.count_rows("members"), 2)
        self.assertEqual(self.db.count_rows("items"), 3)
        self.assertEqual(self.db.count_rows("transactions"), 3)
        self.assertEqual(self.db.count_rows("basket_items"), 4)
        self.assertEqual(self.db.count_rows("categories"), 15)

    def test_items_get_their_category(self):
        self.db.load_records([make_record(item="whole milk")], self.mapper)
        row = self.db.connection.execute(
            "SELECT c.name FROM items i JOIN categories c ON c.category_id = i.category_id "
            "WHERE i.name = 'whole milk'"
        ).fetchone()
        self.assertEqual(row[0], "dairy and eggs")

    def test_quantity_is_stored(self):
        record = make_record(item="whole milk")
        record["Quantity"] = 3
        self.db.load_records([record], self.mapper)
        row = self.db.connection.execute("SELECT quantity FROM basket_items").fetchone()
        self.assertEqual(row[0], 3)

    def test_a_record_without_a_quantity_counts_as_one(self):
        self.db.load_records([make_record()], self.mapper)
        row = self.db.connection.execute("SELECT quantity FROM basket_items").fetchone()
        self.assertEqual(row[0], 1)

    def test_a_quantity_below_one_is_refused_by_the_database(self):
        self.db.load_records([make_record()], self.mapper)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.connection.execute("UPDATE basket_items SET quantity = 0")

    def test_dates_are_stored_as_text(self):
        self.db.load_records([make_record(day=date(2015, 7, 21))], self.mapper)
        row = self.db.connection.execute("SELECT purchase_date FROM transactions").fetchone()
        self.assertEqual(row[0], "2015-07-21")

    def test_join_rebuilds_the_original_rows(self):
        self.db.load_records([make_record(member=7, item="tea")], self.mapper)
        row = self.db.connection.execute(
            "SELECT t.member_id, t.purchase_date, i.name "
            "FROM basket_items b "
            "JOIN transactions t ON t.transaction_id = b.transaction_id "
            "JOIN items i ON i.item_id = b.item_id"
        ).fetchone()
        self.assertEqual(row, (7, "2015-07-21", "tea"))

    def test_failed_load_saves_nothing(self):
        # The second record has a date that is not a date, so the load fails
        # part way through. The whole load must be undone.
        records = [make_record(), make_record(day="not a date")]
        with self.assertRaises(Exception):
            self.db.load_records(records, self.mapper)
        self.assertEqual(self.db.count_rows("basket_items"), 0)
        self.assertEqual(self.db.count_rows("members"), 0)


class TestRebuild(DatabaseTestCase):
    """rebuild() replaces everything in one go, or changes nothing."""

    def setUp(self):
        super().setUp()
        self.mapper = CategoryMapper()
        self.db.load_records([make_record(member=7, item="tea"), make_record(member=8, item="coffee")], self.mapper)

    def counts(self):
        return {table: self.db.count_rows(table) for table in DatabaseManager.TABLES}

    def test_rebuild_replaces_the_old_data_with_the_new(self):
        self.db.rebuild(SCHEMA_FILE, [make_record(member=1, item="whole milk")], self.mapper)
        self.assertEqual(self.db.count_rows("transactions"), 1)
        row = self.db.connection.execute("SELECT member_id FROM transactions").fetchone()
        self.assertEqual(row[0], 1)

    def test_rebuild_works_on_a_database_with_no_tables_yet(self):
        fresh = DatabaseManager(":memory:")
        fresh.connect()
        fresh.rebuild(SCHEMA_FILE, [make_record()], self.mapper)
        self.assertEqual(fresh.count_rows("basket_items"), 1)
        fresh.close()

    def test_a_failing_rebuild_keeps_the_old_database_exactly(self):
        before = self.counts()
        bad = [make_record(member=1), make_record(member=2, day="not a date")]
        with self.assertRaises(Exception):
            self.db.rebuild(SCHEMA_FILE, bad, self.mapper)
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.db.connection.execute("SELECT member_id FROM members ORDER BY member_id").fetchall(),
                         [(7,), (8,)])

    def test_an_error_raised_by_sqlite_part_way_also_keeps_the_old_data(self):
        before = self.counts()
        bad = [make_record(member="abc")]       # a text member number: SQLite refuses it, after the tables were dropped
        with self.assertRaises(DatabaseError) as caught:
            self.db.rebuild(SCHEMA_FILE, bad, self.mapper)
        self.assertIn("nothing was changed", str(caught.exception))
        self.assertEqual(self.counts(), before)

    def test_a_record_with_a_missing_field_keeps_the_old_data_and_the_connection_works(self):
        before = self.counts()
        with self.assertRaises(KeyError):
            self.db.rebuild(SCHEMA_FILE, [{"Member_number": 1}], self.mapper)
        self.assertEqual(self.counts(), before)
        self.db.rebuild(SCHEMA_FILE, [make_record(member=3)], self.mapper)          # a later rebuild still works
        self.assertEqual(self.db.count_rows("members"), 1)

    def test_a_missing_schema_file_changes_nothing(self):
        before = self.counts()
        with self.assertRaises(DatabaseError):
            self.db.rebuild("no_such_schema.sql", [make_record()], self.mapper)
        self.assertEqual(self.counts(), before)

    def test_a_schema_with_a_semicolon_inside_a_comment_or_text_is_split_correctly(self):
        script = "-- one; two\nCREATE TABLE a (x TEXT DEFAULT 'a;b');\n\n-- end\nCREATE TABLE b (y);\n"
        statements = list(DatabaseManager._statements(script))
        self.assertEqual(len(statements), 2)
        self.assertIn("'a;b'", statements[0])


class TestManagerBehaviour(unittest.TestCase):

    def test_using_database_before_connect_raises_error(self):
        db = DatabaseManager(":memory:")
        with self.assertRaises(DatabaseError):
            db.count_rows("items")

    def test_missing_schema_file_raises_error(self):
        db = DatabaseManager(":memory:")
        db.connect()
        with self.assertRaises(DatabaseError):
            db.create_schema("sql/no_such_file.sql")
        db.close()

    def test_count_rows_refuses_unknown_table(self):
        db = DatabaseManager(":memory:")
        db.connect()
        db.create_schema(SCHEMA_FILE)
        with self.assertRaises(DatabaseError):
            db.count_rows("items; DROP TABLE items")
        db.close()

    def test_drop_tables_removes_everything(self):
        db = DatabaseManager(":memory:")
        db.connect()
        db.create_schema(SCHEMA_FILE)
        db.drop_tables()
        rows = db.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        self.assertEqual(rows, [])
        db.close()


if __name__ == "__main__":
    unittest.main()
