"""
test_support_classes.py

Tests for the small supporting classes: AppConfig, ActivityLogger,
ReportExporter and QueryRunner.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import json
import os
import tempfile
import time
import unittest
from datetime import date

import pandas as pd

from src.activity_logger import ActivityLogger
from src.category_mapper import CategoryMapper
from src.config import AppConfig, ConfigError
from src.database_manager import DatabaseManager
from src.query_runner import QueryError, QueryRunner
from src.report_exporter import ExportError, ReportExporter


class TempFolderTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.folder.cleanup()

    def path(self, name):
        return os.path.join(self.folder.name, name)

    def write_file(self, name, text):
        with open(self.path(name), "w", encoding="utf-8") as file:
            file.write(text)
        return self.path(name)


class TestAppConfig(TempFolderTestCase):

    def test_defaults_are_used_when_there_is_no_file(self):
        config = AppConfig.load(self.path("missing.json"))
        self.assertEqual(config.get("database"), "data/processed/supermarket.db")
        self.assertEqual(config.get("top_n"), 10)

    def test_file_overrides_defaults(self):
        path = self.write_file("c.json", json.dumps({"top_n": 5, "database": "x.db"}))
        config = AppConfig.load(path)
        self.assertEqual(config.get("top_n"), 5)
        self.assertEqual(config.get("database"), "x.db")
        self.assertEqual(config.get("schema"), "sql/schema.sql")   # not mentioned, so default

    def test_invalid_json_raises_error(self):
        with self.assertRaises(ConfigError):
            AppConfig.load(self.write_file("c.json", "{ not json"))

    def test_json_that_is_not_an_object_raises_error(self):
        with self.assertRaises(ConfigError):
            AppConfig.load(self.write_file("c.json", "[1, 2, 3]"))

    def test_wrong_types_raise_errors(self):
        bad_values = [{"top_n": "ten"}, {"top_n": 0}, {"top_n": 2.5}, {"top_n": True},
                      {"database": 5}, {"database": ""}]
        for bad in bad_values:
            with self.assertRaises(ConfigError, msg=str(bad)):
                AppConfig.load(self.write_file("c.json", json.dumps(bad)))

    def test_unknown_settings_are_ignored(self):
        config = AppConfig.load(self.write_file("c.json", json.dumps({"colour": "blue"})))
        self.assertEqual(config.get("top_n"), 10)

    def test_asking_for_an_unknown_setting_raises_error(self):
        with self.assertRaises(ConfigError):
            AppConfig().get("colour")

    def test_the_real_config_file_is_valid(self):
        config = AppConfig.load("config.json")
        for key in AppConfig.DEFAULTS:
            self.assertEqual(config.get(key), AppConfig.DEFAULTS[key])


class TestActivityLogger(TempFolderTestCase):

    def test_a_line_is_written_with_time_action_and_details(self):
        logger = ActivityLogger(self.path("log.txt"))
        logger.log("SEARCH", "member=5")
        line = logger.read_last(1)[0]
        parts = line.split(" | ")
        self.assertEqual(len(parts), 3)
        self.assertEqual(parts[1:], ["SEARCH", "member=5"])
        self.assertEqual(len(parts[0]), 19)      # 2026-12-10 14:03:22

    def test_lines_are_appended(self):
        logger = ActivityLogger(self.path("log.txt"))
        logger.log("A")
        logger.log("B")
        self.assertEqual(len(logger.read_last(10)), 2)

    def test_line_breaks_cannot_forge_extra_entries(self):
        logger = ActivityLogger(self.path("log.txt"))
        logger.log("SEARCH", "x\n2026-01-01 00:00:00 | FAKE | forged")
        self.assertEqual(len(logger.read_last(10)), 1)

    def test_missing_folder_is_created(self):
        logger = ActivityLogger(self.path("new_folder/log.txt"))
        logger.log("A")
        self.assertTrue(os.path.exists(self.path("new_folder/log.txt")))

    def test_read_last_only_returns_the_last_lines(self):
        logger = ActivityLogger(self.path("log.txt"))
        for number in range(5):
            logger.log("ACTION", str(number))
        last = logger.read_last(2)
        self.assertEqual(len(last), 2)
        self.assertTrue(last[-1].endswith("4"))

    def test_reading_a_missing_log_gives_an_empty_list(self):
        self.assertEqual(ActivityLogger(self.path("nope.txt")).read_last(), [])

    def test_a_failure_to_write_never_crashes(self):
        blocker = self.write_file("blocker", "i am a file")
        logger = ActivityLogger(os.path.join(blocker, "log.txt"))   # a folder cannot be made inside a file
        logger.log("A")                                              # must not raise
        self.assertTrue(logger.failed)


class TestReportExporter(TempFolderTestCase):

    def setUp(self):
        super().setUp()
        self.exporter = ReportExporter(self.path("exports"))
        self.table = pd.DataFrame({"item": ["tea", "coffee"], "baskets": [4, 3]})

    def test_table_is_saved_as_csv(self):
        path = self.exporter.export_table(self.table, "top_items")
        saved = pd.read_csv(path)
        self.assertEqual(list(saved["item"]), ["tea", "coffee"])
        self.assertEqual(list(saved.columns), ["item", "baskets"])    # no index column

    def test_file_is_inside_the_export_folder_and_ends_in_csv(self):
        path = self.exporter.export_table(self.table, "top_items")
        self.assertEqual(os.path.dirname(path), self.path("exports"))
        self.assertTrue(path.endswith(".csv"))

    def test_dangerous_names_cannot_escape_the_folder(self):
        for name in ("../../evil", "..\\..\\evil", "/etc/passwd", "a/b/c", "x:y*z?"):
            path = self.exporter.export_table(self.table, name)
            self.assertEqual(os.path.dirname(os.path.abspath(path)),
                             os.path.abspath(self.path("exports")), msg=name)

    def test_an_empty_name_still_works(self):
        path = self.exporter.export_table(self.table, "///")
        self.assertTrue(os.path.basename(path).startswith("export_"))

    def test_nothing_to_export_raises_error(self):
        with self.assertRaises(ExportError):
            self.exporter.export_table(pd.DataFrame(), "x")
        with self.assertRaises(ExportError):
            self.exporter.export_baskets([], "x")

    def test_baskets_are_exported_with_items_joined(self):
        baskets = [{"transaction_id": 1, "member_id": 5, "purchase_date": "2015-01-01",
                    "basket_size": 2, "items": ["coffee", "tea"], "units": 2}]
        saved = pd.read_csv(self.exporter.export_baskets(baskets, "search"))
        self.assertEqual(saved.loc[0, "items"], "coffee; tea")
        self.assertEqual(saved.loc[0, "member_id"], 5)

    def test_unwritable_folder_raises_error(self):
        blocker = self.write_file("blocker", "i am a file")
        with self.assertRaises(ExportError):
            ReportExporter(os.path.join(blocker, "sub")).export_table(self.table, "x")


def rec(member, day, item):
    return {"Member_number": member, "Date": day, "itemDescription": item}


class TestQueryRunner(unittest.TestCase):

    def setUp(self):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema("sql/schema.sql")
        self.db.load_records([
            rec(1, date(2015, 1, 10), "tea"), rec(1, date(2015, 1, 10), "coffee"),
            rec(2, date(2015, 1, 10), "whole milk"), rec(2, date(2015, 1, 10), "yogurt"),
        ], CategoryMapper())
        self.runner = QueryRunner(self.db)

    def tearDown(self):
        self.db.close()

    def test_a_select_runs(self):
        table, cut = self.runner.run("SELECT COUNT(*) AS n FROM transactions")
        self.assertEqual(table.loc[0, "n"], 2)
        self.assertFalse(cut)

    def test_a_trailing_semicolon_is_fine(self):
        table, _ = self.runner.run("SELECT 1 AS one;")
        self.assertEqual(table.loc[0, "one"], 1)

    def test_the_schema_lists_every_table_with_its_columns(self):
        tables = {t["table"]: [c["name"] for c in t["columns"]] for t in self.runner.schema()}
        self.assertEqual(set(tables), {"basket_items", "categories", "items", "members", "transactions"})
        self.assertIn("purchase_date", tables["transactions"])
        self.assertIn("name", tables["items"])

    HEAVY = ("SELECT COUNT(*) FROM (WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c "
             "WHERE x < 1000000000) SELECT x FROM c)")

    def test_a_query_that_runs_too_long_is_stopped(self):
        runner = QueryRunner(self.db, time_limit=0.2)
        started = time.monotonic()
        with self.assertRaises(QueryError) as caught:
            runner.run(self.HEAVY)
        self.assertLess(time.monotonic() - started, 3)           # stopped, not run to the end
        self.assertIn("more than 0.2 seconds", str(caught.exception))

    def test_the_connection_works_normally_after_a_query_was_stopped(self):
        runner = QueryRunner(self.db, time_limit=0.2)
        with self.assertRaises(QueryError):
            runner.run(self.HEAVY)
        table, _ = runner.run("SELECT COUNT(*) AS n FROM transactions")      # the limit is not left switched on
        self.assertEqual(table.loc[0, "n"], 2)
        self.db.connection.execute("INSERT INTO members VALUES (99)")        # and read-only is switched off again
        self.assertEqual(self.db.count_rows("members"), 3)

    def test_the_default_time_limit_is_two_seconds(self):
        self.assertEqual(QueryRunner(self.db).time_limit, 2.0)

    def test_every_ready_made_query_runs(self):
        for key, (title, sql) in QueryRunner.EXAMPLES.items():
            table, _ = self.runner.run(sql)
            self.assertGreater(len(table.columns), 0, msg=title)

    def test_the_milk_and_yogurt_example_gives_the_right_answer(self):
        table, _ = self.runner.run(QueryRunner.EXAMPLES["6"][1])
        self.assertEqual(table.loc[0, "baskets"], 1)     # only member 2's basket has both

    def test_dangerous_statements_are_refused(self):
        for sql in ("DROP TABLE items", "DELETE FROM transactions", "UPDATE items SET name = 'x'",
                    "INSERT INTO members VALUES (9)", "PRAGMA foreign_keys = OFF",
                    "SELECT 1; DROP TABLE items", "SELECT 1; SELECT 2", "", "   ", ";"):
            with self.assertRaises(QueryError, msg=sql):
                self.runner.run(sql)
        self.assertEqual(self.db.count_rows("items"), 4)    # nothing was harmed

    def test_a_second_statement_is_refused_by_our_own_check_before_sqlite_sees_it(self):
        # sqlite3 also refuses two statements, but with its own wording; ours must come first
        with self.assertRaises(QueryError) as caught:
            self.runner.run("SELECT 1; SELECT 2")
        self.assertIn("Only one statement is allowed", str(caught.exception))

    def test_a_broken_query_gives_a_clear_error(self):
        with self.assertRaises(QueryError):
            self.runner.run("SELECT nothing FROM nowhere")

    def test_the_database_is_writable_again_after_a_query(self):
        self.runner.run("SELECT 1")
        self.db.connection.execute("INSERT INTO members (member_id) VALUES (99)")   # must not raise

    def test_the_database_is_writable_again_after_a_failed_query(self):
        with self.assertRaises(QueryError):
            self.runner.run("SELECT nothing FROM nowhere")
        self.db.connection.execute("INSERT INTO members (member_id) VALUES (98)")

    def test_long_results_are_cut_short(self):
        self.runner.MAX_ROWS = 3
        table, cut = self.runner.run("SELECT * FROM basket_items")      # 4 rows exist
        self.assertEqual(len(table), 3)
        self.assertTrue(cut)

    def test_closed_database_raises_error(self):
        with self.assertRaises(QueryError):
            QueryRunner(DatabaseManager(":memory:")).run("SELECT 1")


if __name__ == "__main__":
    unittest.main()
