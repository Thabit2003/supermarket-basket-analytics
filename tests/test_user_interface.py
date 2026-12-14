"""
test_user_interface.py

Tests for the command-line menu.

A real person types answers at a keyboard. In these tests a "Script" object
plays the person: it hands out a prepared list of answers one at a time and
records everything the menu prints. If the menu asks for more answers than
the script holds, the script raises EOFError, exactly like a closed
keyboard, and the menu leaves cleanly.

Main menu numbers (no charts):
    1 Overview   2 Items   3 Members   4 Basket sizes   5 Search
    6 Manage     7 Relationships   8 SQL   9 Refresh   10 Log

Run all tests from the project root with:
    py -m unittest discover -v
"""

import os
import tempfile
import unittest
from datetime import date

from src.activity_logger import ActivityLogger
from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.config import AppConfig
from src.database_manager import DatabaseManager
from src.dataset_exporter import DatasetExporter
from src.query_runner import QueryRunner
from src.report_exporter import ReportExporter
from src.user_interface import UserInterface


def rec(member, day, item, quantity=1):
    return {"Member_number": member, "Date": day, "itemDescription": item, "Quantity": quantity}


SAMPLE = [
    rec(1, date(2015, 1, 10), "tea"), rec(1, date(2015, 1, 10), "coffee"),
    rec(1, date(2015, 1, 20), "tea", 3),
    rec(1, date(2015, 2, 10), "tea"), rec(1, date(2015, 2, 10), "butter"),
    rec(1, date(2015, 2, 10), "whole milk"),
    rec(2, date(2015, 1, 10), "tea"), rec(2, date(2015, 1, 10), "coffee"),
    rec(2, date(2015, 2, 15), "coffee"),
    rec(3, date(2015, 3, 5), "whole milk"),
]


class Script:
    """Plays the part of the person at the keyboard."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.lines = []

    def read(self, prompt):
        self.lines.append(prompt)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    def write(self, text):
        self.lines.append(str(text))

    @property
    def text(self):
        return "\n".join(self.lines)


class FakeVisualiser:
    CHARTS = [("A test chart", "draw_test")]

    def draw_test(self):
        return "outputs/charts/test.png"

    def draw_all(self):
        return ["outputs/charts/one.png", "outputs/charts/two.png"]


class InterfaceTestCase(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema("sql/schema.sql")
        self.db.load_records(SAMPLE, CategoryMapper())
        self.repo = BasketRepository(self.db)
        self.refreshed = 0

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def refresh(self):
        self.refreshed += 1
        return ["(pretend the database was rebuilt)"]

    def play(self, answers, visualiser=None, dataset_exporter=None):
        """Run the menu with these answers. Returns the Script (for its output)."""
        script = Script(answers)
        UserInterface(
            repository=self.repo,
            analytics=BasketAnalytics(self.db),
            query_runner=QueryRunner(self.db),
            exporter=ReportExporter(os.path.join(self.folder.name, "exports")),
            logger=ActivityLogger(os.path.join(self.folder.name, "log.txt")),
            config=AppConfig(),
            refresh_function=self.refresh,
            input_function=script.read,
            output_function=script.write,
            visualiser=visualiser,
            dataset_exporter=dataset_exporter,
        ).run()
        self.last_script = script
        return script

    def log_text(self):
        with open(os.path.join(self.folder.name, "log.txt"), encoding="utf-8") as file:
            return file.read()

    def basket_id(self, member, day):
        return self.repo.search_baskets(member_id=member, start_date=day, end_date=day)[0]["transaction_id"]


class TestMenuBasics(InterfaceTestCase):

    def test_exit_straight_away(self):
        self.assertIn("Goodbye", self.play(["0"]).text)

    def test_a_bad_choice_is_rejected_and_the_menu_carries_on(self):
        script = self.play(["x", "99", "-1", "", "0"])
        self.assertEqual(script.text.count("not one of the options"), 4)
        self.assertIn("Goodbye", script.text)

    def test_running_out_of_input_leaves_cleanly(self):
        self.assertIn("Goodbye", self.play([]).text)

    def test_a_submenu_goes_back_to_the_main_menu(self):
        script = self.play(["2", "0", "0"])
        self.assertIn("ITEM POPULARITY", script.text)
        self.assertEqual(script.text.count("=== MAIN MENU ==="), 2)

    def test_charts_only_appear_when_there_is_a_visualiser(self):
        self.assertNotIn("Charts", self.play(["0"]).text)
        script = self.play(["9", "1", "0", "0"], visualiser=FakeVisualiser())
        self.assertIn("Chart saved to outputs/charts/test.png", script.text)

    def test_draw_all_charts_option(self):
        script = self.play(["9", "2", "0", "0"], visualiser=FakeVisualiser())
        self.assertIn("Chart saved to outputs/charts/one.png", script.text)
        self.assertIn("Chart saved to outputs/charts/two.png", script.text)
        self.assertIn("all 2 charts", self.log_text())

    def test_start_and_exit_are_logged(self):
        self.play(["0"])
        self.assertIn("START", self.log_text())
        self.assertIn("EXIT", self.log_text())


class TestReports(InterfaceTestCase):

    def test_overview(self):
        script = self.play(["1", "", "", "0"])
        self.assertIn("Baskets (transactions):   6", script.text)
        self.assertIn("Units (with quantities):  12", script.text)

    def test_overview_for_a_period(self):
        script = self.play(["1", "2015-02-01", "", "0"])
        self.assertIn("Baskets (transactions):   3", script.text)

    def test_dates_typed_the_wrong_way_round_are_swapped(self):
        script = self.play(["1", "2015-03-01", "2015-02-01", "0"])
        self.assertIn("swapped", script.text)

    def test_top_items(self):
        script = self.play(["2", "1", "", "", "", "n", "0", "0"])
        self.assertIn("tea", script.text)
        self.assertIn("whole milk", script.text)

    def test_top_items_asks_again_after_a_bad_number(self):
        script = self.play(["2", "1", "abc", "0", "2", "", "", "n", "0", "0"])
        self.assertIn("Please type a whole number.", script.text)
        self.assertIn("The number must be 1 or more.", script.text)

    def test_a_bad_date_asks_again(self):
        script = self.play(["1", "tomorrow", "", "", "0"])
        self.assertIn("Please type a date like 2015-07-21.", script.text)

    def test_members_and_months(self):
        script = self.play(["3", "2", "", "", "n", "0", "0"])
        self.assertIn("2015-01", script.text)

    def test_basket_sizes_show_the_statistics(self):
        script = self.play(["4", "1", "", "", "n", "0", "0"])
        self.assertIn("Mean 1.67", script.text)

    def test_repeat_customers(self):
        script = self.play(["4", "2", "", "", "0", "0"])
        self.assertIn("Members who came back:       2 (66.67%)", script.text)

    def test_no_results_is_said_plainly(self):
        script = self.play(["2", "1", "", "2020-01-01", "", "0", "0"])
        self.assertIn("No results.", script.text)

    def test_exporting_a_table_creates_a_file(self):
        script = self.play(["2", "1", "", "", "", "y", "0", "0"])
        folder = os.path.join(self.folder.name, "exports")
        files = os.listdir(folder)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].startswith("top_items_"))
        self.assertIn("Saved to", script.text)
        self.assertIn("EXPORT", self.log_text())


class TestSearch(InterfaceTestCase):

    def test_search_by_member(self):
        script = self.play(["5", "1", "", "", "", "", "", "", "n", "0"])
        self.assertIn("3 basket(s):", script.text)
        self.assertIn("member 1", script.text)
        self.assertIn("SEARCH", self.log_text())

    def test_search_by_item_and_dates(self):
        script = self.play(["5", "", "tea", "2015-02-01", "2015-02-28", "", "", "", "n", "0"])
        self.assertIn("1 basket(s):", script.text)
        self.assertIn("butter, tea, whole milk", script.text)

    def test_search_with_no_match(self):
        script = self.play(["5", "99", "", "", "", "", "", "", "0"])
        self.assertIn("No baskets match those filters.", script.text)

    def test_a_typed_word_where_a_number_is_needed_asks_again(self):
        script = self.play(["5", "abc", "1", "", "", "", "", "", "", "n", "0"])
        self.assertIn("Please type a whole number.", script.text)
        self.assertIn("3 basket(s):", script.text)

    def test_exporting_search_results(self):
        self.play(["5", "1", "", "", "", "", "", "", "y", "0"])
        files = os.listdir(os.path.join(self.folder.name, "exports"))
        self.assertTrue(files[0].startswith("search_results_"))

    def test_an_unknown_item_just_finds_nothing(self):
        script = self.play(["5", "", "unicorn meat", "", "", "", "", "", "0"])
        self.assertIn("No baskets match those filters.", script.text)


class TestManagingBaskets(InterfaceTestCase):

    def test_add_a_basket(self):
        script = self.play(["6", "2", "7", "2015-05-05", "whole milk:2, tea", "0", "0"])
        self.assertIn("added", script.text)
        basket = self.repo.search_baskets(member_id=7)[0]
        self.assertEqual(basket["items"], ["tea", "whole milk"])
        self.assertEqual(basket["units"], 3)
        self.assertIn("ADD_BASKET", self.log_text())

    def test_adding_an_unknown_item_shows_an_error_and_saves_nothing(self):
        script = self.play(["6", "2", "7", "2015-05-05", "tea, unicorn meat", "0", "0"])
        self.assertIn("Error: There is no item called 'unicorn meat'.", script.text)
        self.assertEqual(self.repo.search_baskets(member_id=7), [])
        self.assertIn("Goodbye", script.text)       # the menu is still alive

    def test_a_bad_quantity_shows_an_error(self):
        script = self.play(["6", "2", "7", "2015-05-05", "tea:lots", "0", "0"])
        self.assertIn("Error:", script.text)
        self.assertEqual(self.repo.search_baskets(member_id=7), [])

    def test_a_second_basket_on_the_same_day_is_refused(self):
        script = self.play(["6", "2", "1", "2015-01-10", "butter", "0", "0"])
        self.assertIn("already has a basket on 2015-01-10", script.text)

    def test_change_a_date(self):
        basket_id = self.basket_id(2, "2015-02-15")
        self.play(["6", "3", str(basket_id), "2015-02-20", "0", "0"])
        self.assertEqual(self.repo.get_basket(basket_id)["purchase_date"], "2015-02-20")

    def test_change_a_quantity(self):
        basket_id = self.basket_id(2, "2015-02-15")
        self.play(["6", "4", str(basket_id), "coffee", "5", "0", "0"])
        self.assertEqual(self.repo.get_basket(basket_id)["units"], 5)

    def test_add_an_item(self):
        basket_id = self.basket_id(3, "2015-03-05")
        self.play(["6", "5", str(basket_id), "tea", "", "0", "0"])
        self.assertEqual(self.repo.get_basket(basket_id)["items"], ["tea", "whole milk"])

    def test_replace_an_item(self):
        basket_id = self.basket_id(3, "2015-03-05")
        self.play(["6", "6", str(basket_id), "whole milk", "butter", "0", "0"])
        self.assertEqual(self.repo.get_basket(basket_id)["items"], ["butter"])

    def test_remove_an_item(self):
        basket_id = self.basket_id(1, "2015-02-10")
        self.play(["6", "7", str(basket_id), "butter", "0", "0"])
        self.assertEqual(self.repo.get_basket(basket_id)["items"], ["tea", "whole milk"])

    def test_removing_the_last_item_asks_first_and_then_deletes_the_basket(self):
        basket_id = self.basket_id(3, "2015-03-05")
        script = self.play(["6", "7", str(basket_id), "whole milk", "y", "0", "0"])
        self.assertIn("deletes the whole basket", script.text)
        self.assertIn("the basket was deleted", script.text)
        self.assertIsNone(self.repo.get_basket(basket_id))

    def test_declining_the_last_item_warning_changes_nothing(self):
        basket_id = self.basket_id(3, "2015-03-05")
        script = self.play(["6", "7", str(basket_id), "whole milk", "n", "0", "0"])
        self.assertIn("Nothing was changed.", script.text)
        self.assertIsNotNone(self.repo.get_basket(basket_id))

    def test_delete_a_basket(self):
        basket_id = self.basket_id(3, "2015-03-05")
        self.play(["6", "8", str(basket_id), "y", "0", "0"])
        self.assertIsNone(self.repo.get_basket(basket_id))
        self.assertIn("DELETE_BASKET", self.log_text())

    def test_declining_a_delete_keeps_the_basket(self):
        basket_id = self.basket_id(3, "2015-03-05")
        self.play(["6", "8", str(basket_id), "n", "0", "0"])
        self.assertIsNotNone(self.repo.get_basket(basket_id))

    def test_anything_but_yes_means_no(self):
        basket_id = self.basket_id(3, "2015-03-05")
        for answer in ("", "no", "maybe", "yep"):
            self.play(["6", "8", str(basket_id), answer, "0", "0"])
        self.assertIsNotNone(self.repo.get_basket(basket_id))

    def test_a_missing_basket_number_shows_an_error(self):
        script = self.play(["6", "1", "9999", "0", "0"])
        self.assertIn("There is no basket with number 9999.", script.text)


class TestRelationships(InterfaceTestCase):

    def test_top_pairs(self):
        script = self.play(["7", "1", "", "", "1", "n", "0", "0"])
        self.assertIn("coffee", script.text)
        self.assertIn("lift", script.text)

    def test_top_pairs_by_lift(self):
        script = self.play(["7", "1", "2", "", "1", "n", "0", "0"])
        self.assertIn("butter", script.text)

    def test_recommendations_are_ranked_by_confidence_unless_another_choice_is_made(self):
        script = self.play(["7", "2", "tea", "", "", "1", "n", "0", "0"])
        self.assertIn("Customers who bought 'tea' also bought (most likely partners first)", script.text)
        self.assertIn("coffee", script.text)

    def test_recommendations_ranked_by_lift(self):
        script = self.play(["7", "2", "tea", "3", "", "1", "n", "0", "0"])
        self.assertIn("Customers who bought 'tea' also bought (strongest links first)", script.text)
        self.assertIn("coffee", script.text)

    def test_recommendations_ranked_by_how_often_bought_together(self):
        script = self.play(["7", "2", "tea", "2", "", "1", "n", "0", "0"])
        self.assertIn("most common partners first", script.text)
        self.assertIn("coffee", script.text)

    def test_recommendations_for_an_unknown_item_show_an_error(self):
        script = self.play(["7", "2", "unicorn meat", "", "", "", "0", "0"])
        self.assertIn("Error: 'unicorn meat' is not in the graph.", script.text)

    def test_hidden_links_and_connected_items_and_summary(self):
        script = self.play(["7", "3", "tea", "", "1", "n", "4", "", "n", "5", "0", "0"])
        self.assertIn("Items linked to 'tea'", script.text)
        self.assertIn("different_partners", script.text)
        self.assertIn("Items (nodes):           4", script.text)

    def test_suggestion_test_needs_enough_baskets(self):
        script = self.play(["7", "6", "0", "0"])
        self.assertIn("Error: At least 20 baskets are needed to run the test.", script.text)

    def test_suggestion_test_prints_every_method_and_a_verdict(self):
        for number in range(30):
            self.repo.add_basket(100 + number, f"2015-07-{number % 28 + 1:02d}", ["tea", "coffee"])
        script = self.play(["7", "6", "n", "0", "0"])
        for method in ("random", "popular", "together", "confidence", "lift"):
            self.assertIn(method, script.text)
        self.assertIn("found_%", script.text)
        self.assertIn("most-popular list", script.text)

    def test_the_graph_is_rebuilt_after_the_data_changes(self):
        # Add a basket that links butter and coffee, which were never together before.
        self.play(["7", "5", "0", "6", "2", "9", "2015-06-06", "butter, coffee", "0",
                   "7", "2", "butter", "", "", "1", "n", "0", "0"])
        self.assertIn("coffee", self.last_script.text.split("Customers who bought 'butter'")[1])


class TestSql(InterfaceTestCase):

    def test_a_ready_made_query(self):
        script = self.play(["8", "1", "n", "0"])
        self.assertIn("SQL: SELECT", script.text)
        self.assertIn("tea", script.text)

    def test_a_custom_query(self):
        script = self.play(["8", "SELECT COUNT(*) AS n FROM transactions", "n", "0"])
        self.assertIn("6", script.text)

    def test_dangerous_sql_is_refused_and_the_data_survives(self):
        for sql in ("DROP TABLE items", "SELECT 1; DROP TABLE items", "DELETE FROM transactions"):
            script = self.play(["8", sql, "0"])
            self.assertIn("Error:", script.text, msg=sql)
        self.assertEqual(self.db.count_rows("items"), 4)
        self.assertEqual(self.db.count_rows("transactions"), 6)

    def test_sql_is_logged(self):
        self.play(["8", "SELECT 1", "n", "0"])
        self.assertIn("SQL | SELECT 1", self.log_text())


class TestDatasetExport(InterfaceTestCase):
    """Menu option 9 (without charts) writes the three machine-learning files."""

    def exporter(self, folder=None):
        return DatasetExporter(self.repo, CategoryMapper(), folder or os.path.join(self.folder.name, "ml"))

    def test_the_option_is_missing_when_no_exporter_is_given(self):
        script = self.play(["0"])
        self.assertNotIn("Export data for machine learning", script.text)

    def test_the_default_answer_writes_pseudonymised_files(self):
        script = self.play(["9", "n", "0"], dataset_exporter=self.exporter())
        self.assertIn("Export data for machine learning", script.text)
        saved = [line for line in script.lines if line.startswith("Saved ")]
        self.assertEqual(len(saved), 3)
        for line in saved:
            self.assertTrue(os.path.exists(line[len("Saved "):]), line)
        features = [l for l in saved if "member_features" in l][0][len("Saved "):]
        with open(features, encoding="utf-8") as file:
            self.assertIn("m_", file.read())
        self.assertIn("EXPORT_DATASET", self.log_text())
        self.assertIn("pseudonymised", self.log_text())
        self.assertNotIn("These files contain real member numbers", script.text)

    def test_keeping_member_numbers_warns_and_is_logged(self):
        script = self.play(["9", "y", "0"], dataset_exporter=self.exporter())
        self.assertIn("These files contain real member numbers", script.text)
        self.assertIn("(real member numbers)", self.log_text())

    def test_an_error_is_shown_not_raised(self):
        blocker = os.path.join(self.folder.name, "a_file")
        with open(blocker, "w") as file:
            file.write("x")
        script = self.play(["9", "n", "0"], dataset_exporter=self.exporter(blocker))
        self.assertIn("Error: Could not write the dataset files", script.text)


class TestRefreshAndLog(InterfaceTestCase):

    def test_refresh_runs_when_confirmed(self):
        script = self.play(["9", "y", "0"])
        self.assertEqual(self.refreshed, 1)
        self.assertIn("pretend the database was rebuilt", script.text)

    def test_refresh_does_nothing_when_declined(self):
        self.play(["9", "n", "0"])
        self.assertEqual(self.refreshed, 0)

    def test_the_log_can_be_viewed(self):
        script = self.play(["1", "", "", "10", "0"])
        self.assertIn("OVERVIEW", script.text)

    def test_errors_are_logged(self):
        self.play(["6", "1", "9999", "0", "0"])
        self.assertIn("ERROR", self.log_text())


if __name__ == "__main__":
    unittest.main()
