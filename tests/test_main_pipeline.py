"""
test_main_pipeline.py

Tests for the start-up code in main.py: building the database from a CSV file, and the
question that --rebuild asks before it deletes the current database.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import contextlib
import io
import os
import tempfile
import unittest

from main import build_database, should_rebuild
from src.database_manager import DatabaseManager

CSV = ("Member_number,Date,itemDescription\n"
       "1808,21-07-2015,tropical fruit\n"
       "1808,21-07-2015,whole milk\n"
       "2552,05-01-2015,whole milk\n")


class FakeConfig:
    """Stands in for AppConfig: .get(name) returns the setting."""

    def __init__(self, settings):
        self.settings = settings

    def get(self, name):
        return self.settings[name]


class TestBuildDatabase(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        raw = os.path.join(self.folder.name, "raw.csv")
        with open(raw, "w", encoding="utf-8") as file:
            file.write(CSV)
        self.config = FakeConfig({"raw_csv": raw, "clean_csv": os.path.join(self.folder.name, "clean.csv"),
                                  "schema": "sql/schema.sql", "database": ":memory:"})
        self.db = DatabaseManager(":memory:")

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def test_the_pipeline_fills_every_table(self):
        lines = build_database(self.config, self.db)
        self.assertEqual(self.db.count_rows("transactions"), 2)
        self.assertEqual(self.db.count_rows("basket_items"), 3)
        self.assertEqual(self.db.count_rows("members"), 2)
        self.assertTrue(os.path.exists(self.config.get("clean_csv")))
        self.assertIn("Database built", lines[-1])

    def test_building_twice_gives_the_same_database(self):
        build_database(self.config, self.db)
        build_database(self.config, self.db)
        self.assertEqual(self.db.count_rows("basket_items"), 3)

    def test_a_rebuild_replaces_edits_made_since_the_last_build(self):
        build_database(self.config, self.db)
        self.db.connection.execute("DELETE FROM transactions WHERE member_id = 2552")
        self.db.connection.commit()
        build_database(self.config, self.db)
        self.assertEqual(self.db.count_rows("transactions"), 2)


class TestShouldRebuild(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        raw = os.path.join(self.folder.name, "raw.csv")
        with open(raw, "w", encoding="utf-8") as file:
            file.write(CSV)
        self.db = DatabaseManager(":memory:")
        build_database(FakeConfig({"raw_csv": raw, "clean_csv": os.path.join(self.folder.name, "clean.csv"),
                                   "schema": "sql/schema.sql", "database": ":memory:"}), self.db)

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def decide(self, arguments, answer=None, ask=None):
        asked = []

        def fake_ask(prompt):
            asked.append(prompt)
            if answer is None:
                raise EOFError
            return answer
        with contextlib.redirect_stdout(io.StringIO()):
            result = should_rebuild(self.db, arguments, ask or fake_ask)
        return result, asked

    def test_an_existing_database_is_left_alone_without_the_flag(self):
        self.assertEqual(self.decide([]), (False, []))

    def test_an_empty_database_is_always_built_and_never_asks(self):
        empty = DatabaseManager(":memory:")
        empty.connect()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(should_rebuild(empty, ["--rebuild"], lambda p: self.fail("asked for nothing")))
        empty.close()

    def test_rebuild_asks_first_and_yes_goes_ahead(self):
        for answer in ("y", "Y", "yes", " YES "):
            result, asked = self.decide(["--rebuild"], answer)
            self.assertTrue(result, answer)
            self.assertEqual(len(asked), 1)

    def test_any_other_answer_means_no(self):
        for answer in ("", "n", "no", "maybe", "yep"):
            self.assertFalse(self.decide(["--rebuild"], answer)[0], answer)

    def test_no_answer_at_all_means_no(self):
        self.assertFalse(self.decide(["--rebuild"], None)[0])      # input closed: EOFError

    def test_yes_flag_skips_the_question(self):
        result, asked = self.decide(["--rebuild", "--yes"])
        self.assertTrue(result)
        self.assertEqual(asked, [])

    def test_yes_flag_alone_does_not_rebuild(self):
        self.assertFalse(self.decide(["--yes"])[0])


if __name__ == "__main__":
    unittest.main()
