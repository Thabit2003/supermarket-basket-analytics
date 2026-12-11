"""
test_chat_assistant.py

Tests for ChatAssistant, the question-answering helper.

The dataset is tiny so every expected answer can be checked by hand:
    members 1-20 each buy  tea + coffee  on 2015-01-<member>  (20 baskets, always together)
    members 1-20 each buy  whole milk    on 2015-02-<member>  (20 baskets, never with tea)
    members 1-5 also buy   yogurt        on 2015-03-<member>  (5 baskets)
    so: 45 baskets, tea in 20, coffee in 20, whole milk in 20, yogurt in 5.

The most important tests are the ones for the assistant's HONESTY: a question it cannot
answer must get "I did not understand", never an invented number.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import json
import os
import unittest
from datetime import date

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.chat_assistant import ChatAssistant, EXAMPLE_QUESTIONS
from src.database_manager import DatabaseManager
from src.item_graph import ItemGraph


def rec(member, day, item):
    return {"Member_number": member, "Date": day, "itemDescription": item, "Quantity": 1}


RECORDS = []
for member in range(1, 21):
    RECORDS += [rec(member, date(2015, 1, member), "tea"), rec(member, date(2015, 1, member), "coffee"),
                rec(member, date(2015, 2, member), "whole milk")]
for member in range(1, 6):
    RECORDS.append(rec(member, date(2015, 3, member), "yogurt"))


class ChatTestCase(unittest.TestCase):

    def setUp(self):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema("sql/schema.sql")
        self.db.load_records(RECORDS, CategoryMapper())
        self.repo = BasketRepository(self.db)
        self.analytics = BasketAnalytics(self.db)
        self.chat = ChatAssistant(self.analytics, self.repo, self.graph, (2, 1.0, 2))

    def tearDown(self):
        self.db.close()

    def graph(self):
        return ItemGraph.from_baskets([b["items"] for b in self.repo.search_baskets()])


class TestAnswers(ChatTestCase):

    def test_overview_numbers_come_from_the_database(self):
        reply = self.chat.ask("How many baskets are there?")
        self.assertEqual(reply["intent"], "overview")
        self.assertIn("45 baskets", reply["answer"])
        self.assertEqual(self.analytics.overview()["baskets"], 45)

    def test_a_year_in_the_question_filters_the_answer(self):
        self.assertIn("45 baskets", self.chat.ask("how many baskets in 2015")["answer"])

    def test_a_year_with_no_data_does_not_crash(self):
        reply = self.chat.ask("how many baskets in 2014")
        self.assertIsInstance(reply["answer"], str)

    def test_top_items_respects_the_number_asked_for(self):
        reply = self.chat.ask("top 2 items")
        self.assertEqual(reply["intent"], "top_items")
        self.assertEqual(len(reply["table"]["rows"]), 2)

    def test_least_items(self):
        reply = self.chat.ask("least popular items")
        self.assertEqual(reply["intent"], "least_items")
        self.assertEqual(reply["table"]["rows"][0][0], "yogurt")

    def test_partners_of_an_item(self):
        reply = self.chat.ask("what goes with tea?")
        self.assertEqual(reply["intent"], "partners")
        self.assertEqual(reply["item"], "tea")
        self.assertEqual(reply["table"]["rows"][0][0], "coffee")
        self.assertEqual(reply["table"]["rows"][0][1], 20)

    def test_two_items_bought_together(self):
        reply = self.chat.ask("are tea and coffee bought together?")
        self.assertEqual(reply["intent"], "pair")
        self.assertIn("20 baskets", reply["answer"])

    def test_two_items_that_never_meet(self):
        reply = self.chat.ask("are tea and whole milk bought together?")
        self.assertIn("never been bought in the same basket", reply["answer"])

    def test_compare_two_items(self):
        reply = self.chat.ask("compare tea and yogurt")
        self.assertEqual(reply["intent"], "compare")
        self.assertIn("Tea is the more popular", reply["answer"])

    def test_item_profile(self):
        reply = self.chat.ask("tell me about yogurt")
        self.assertEqual(reply["intent"], "item_profile")
        self.assertIn("5 baskets", reply["answer"])

    def test_when_is_an_item_bought(self):
        reply = self.chat.ask("when is tea bought most?")
        self.assertEqual(reply["intent"], "item_time")
        self.assertEqual(reply["table"]["rows"][0][0], "2015-01")

    def test_busiest_month(self):
        reply = self.chat.ask("which month is the busiest?")
        self.assertEqual(reply["intent"], "busiest")
        self.assertEqual(reply["table"]["rows"][0][0], "2015-01")     # 20 baskets, the joint highest, earliest first

    def test_topic_questions(self):
        for question, intent in (("what are the shopping missions", "missions"),
                                 ("who are the top members", "members"),
                                 ("show the categories", "categories"),
                                 ("what is the average basket size", "basket_size"),
                                 ("what does lift mean", "lift_meaning"),
                                 ("do customers come back", "repeat"),
                                 ("most common pairs", "top_pairs"),
                                 ("how are customers grouped into segments", "segments"),
                                 ("hello", "greeting"), ("help", "help")):
            self.assertEqual(self.chat.ask(question)["intent"], intent, question)

    def test_every_answer_says_where_it_came_from(self):
        for question in ("how many baskets", "top items", "what goes with tea", "busiest month", "average basket"):
            self.assertTrue(self.chat.ask(question)["source"], question)


class TestInsightAnswers(unittest.TestCase):
    """Forecast and churn need a long history, so these run on the real data (or are skipped)."""

    @unittest.skipUnless(os.path.exists(os.path.join("data", "processed", "supermarket.db")), "no real database")
    def test_forecast_segments_and_churn_questions(self):
        db = DatabaseManager(os.path.join("data", "processed", "supermarket.db"))
        db.connect()
        repo = BasketRepository(db)
        chat = ChatAssistant(BasketAnalytics(db), repo,
                             lambda: ItemGraph.from_baskets([b["items"] for b in repo.search_baskets()]))
        shop = chat.ask("forecast the next months")
        item = chat.ask("forecast yogurt for next month")
        movers = chat.ask("Which items are rising?")
        segments = chat.ask("what customer segments are there")
        churn = chat.ask("which customers are at risk of churn")
        db.close()
        self.assertEqual((shop["intent"], item["intent"], segments["intent"], churn["intent"]),
                         ("forecast", "forecast", "segments", "churn"))
        self.assertEqual(item["item"], "yogurt")
        self.assertEqual(movers["intent"], "forecast")
        self.assertIn("by chance", movers["answer"])                 # the multiple-testing warning is stated
        self.assertEqual(movers["table"]["columns"][:3], ["Item", "Trend", "Slope per month"])
        self.assertIn("straight line", shop["answer"])               # the regression is explained in words
        self.assertEqual(len(shop["table"]["rows"]), 3)
        self.assertIn("backtest", churn["answer"])

    def test_forecast_with_too_little_history_is_a_clear_error_not_a_guess(self):
        from src.demand_forecaster import ForecastError
        tiny = ChatTestCase()
        tiny.setUp()
        try:
            with self.assertRaises(ForecastError):
                tiny.chat.ask("forecast the next months")
        finally:
            tiny.tearDown()


class TestUnderstanding(ChatTestCase):

    def test_a_misspelled_item_is_corrected_and_the_user_is_told(self):
        reply = self.chat.ask("what goes with cofee?")
        self.assertEqual(reply["item"], "coffee")
        self.assertIn("Did you mean", reply["answer"])

    def test_a_single_word_that_fits_several_items_is_a_stated_guess(self):
        """'milk' fits whole milk (20 baskets) and condensed milk (1): take the popular one, and say so."""
        self.db.load_records([rec(99, date(2015, 4, 1), "condensed milk")], CategoryMapper())
        reply = self.chat.ask("tell me about milk")
        self.assertEqual(reply["item"], "whole milk")
        self.assertIn("I took 'milk' to mean whole milk", reply["answer"])

    def test_plural_item_names(self):
        self.assertEqual(self.chat.ask("tell me about yogurts")["item"], "yogurt")

    def test_it_refers_to_the_previous_item(self):
        first = self.chat.ask("tell me about tea")
        reply = self.chat.ask("what goes with it?", last_item=first["item"])
        self.assertEqual(reply["intent"], "partners")
        self.assertEqual(reply["item"], "tea")

    def test_it_with_no_previous_item_is_not_guessed(self):
        reply = self.chat.ask("what goes with it?")
        self.assertEqual(reply["intent"], "unknown")

    def test_a_guessed_word_never_beats_a_topic(self):
        """'shopping missions' must stay a missions question even if some item contains 'shopping'."""
        self.assertEqual(self.chat.ask("shopping missions")["intent"], "missions")


class TestHonesty(ChatTestCase):

    def test_an_unanswerable_question_is_refused_not_invented(self):
        for question in ("what is the weather", "who won the football", "asdfgh", "quantum physics"):
            reply = self.chat.ask(question)
            self.assertEqual(reply["intent"], "unknown", question)
            self.assertIsNone(reply["table"], question)
            self.assertIn("did not understand", reply["answer"])
            self.assertTrue(reply["suggestions"])

    def test_an_item_that_does_not_exist_is_not_made_up(self):
        reply = self.chat.ask("tell me about caviar")
        self.assertEqual(reply["intent"], "unknown")

    def test_empty_and_too_long_questions(self):
        self.assertEqual(self.chat.ask("   ")["intent"], "empty")
        self.assertEqual(self.chat.ask("a" * 301)["intent"], "too_long")
        self.assertEqual(self.chat.ask(None)["intent"], "empty")

    def test_markup_in_a_question_is_not_echoed_back(self):
        reply = self.chat.ask("<script>alert(1)</script> tea")
        self.assertNotIn("<script>", json.dumps(reply))

    def test_suggestions_are_questions_the_assistant_understands(self):
        """A suggestion that led to 'I did not understand' would look broken."""
        pool = []
        for question in ("how many baskets", "top items", "tell me about tea", "what goes with tea"):
            pool += self.chat.ask(question)["suggestions"]
        for question in pool:
            self.assertNotEqual(self.chat.ask(question)["intent"], "unknown", question)

    def test_the_assistant_never_changes_the_data(self):
        before = self.analytics.overview()
        for question in ("delete every basket", "drop table items", "remove tea"):
            self.chat.ask(question)
        self.assertEqual(self.analytics.overview(), before)


REAL_DB = os.path.join("data", "processed", "supermarket.db")


@unittest.skipUnless(os.path.exists(REAL_DB), "the real database has not been built")
class TestOnRealData(unittest.TestCase):
    """The shipped example questions must all work on the real data, and numbers must match the database."""

    def setUp(self):
        self.db = DatabaseManager(REAL_DB)
        self.db.connect()
        self.repo = BasketRepository(self.db)
        self.analytics = BasketAnalytics(self.db)
        self.chat = ChatAssistant(
            self.analytics, self.repo,
            lambda: ItemGraph.from_baskets([b["items"] for b in self.repo.search_baskets()]))

    def tearDown(self):
        self.db.close()

    def test_every_example_question_is_understood(self):
        for question in EXAMPLE_QUESTIONS:
            self.assertNotEqual(self.chat.ask(question)["intent"], "unknown", question)

    def test_the_overview_matches_the_brief(self):
        self.assertIn("14,963 baskets", self.chat.ask("how many baskets are there")["answer"])

    def test_whole_milk_is_the_top_item(self):
        reply = self.chat.ask("what is the most popular item")
        self.assertEqual(reply["table"]["rows"][0][0], "whole milk")
