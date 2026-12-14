"""
test_web_frontend.py

Tests for the browser front end. They call WebFrontend.handle() directly, which
needs no network: a path goes in and (status, content type, bytes) comes out.

What is checked:
    - each address returns the right data (matching the analytics classes),
    - bad input gives a clear 400 error, unknown addresses give 404,
    - the SQL address cannot change the database,
    - chart files are only served by name from the allowed list (no path tricks),
    - an unexpected crash does not leak details to the browser,
    - the page file exists and never uses innerHTML (script-injection rule),
    - one real server on this computer answers a real HTTP request.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import json
import os
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request
from datetime import date
from urllib.parse import quote

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager
from src.item_graph import ItemGraph
from src.member_masker import MemberMasker
from src.query_runner import QueryRunner
from src.visualisation_service import VisualisationService
from src.web_frontend import WebFrontend


def rec(member, day, item):
    return {"Member_number": member, "Date": day, "itemDescription": item, "Quantity": 1}


RECORDS = []
for member in range(1, 21):                       # tea+coffee always together; milk on its own
    RECORDS += [rec(member, date(2015, 1, member), "tea"), rec(member, date(2015, 1, member), "coffee")]
    RECORDS += [rec(member, date(2015, 2, member), "whole milk")]


class FrontendTestCase(unittest.TestCase):

    def setUp(self):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema("sql/schema.sql")
        self.db.load_records(RECORDS, CategoryMapper())
        self.repo = BasketRepository(self.db)
        self.analytics = BasketAnalytics(self.db)
        self.folder = tempfile.TemporaryDirectory()
        self.visualiser = VisualisationService(
            self.analytics, os.path.join(self.folder.name, "charts"))
        self.web = WebFrontend(self.analytics, self.repo, QueryRunner(self.db), self.visualiser,
                               self.graph)

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def graph(self):
        return ItemGraph.from_baskets([b["items"] for b in self.repo.search_baskets()])

    def get(self, url):
        status, content_type, body = self.web.handle(url)
        return status, content_type, body

    def get_json(self, url):
        status, content_type, body = self.web.handle(url)
        self.assertIn("application/json", content_type)
        return status, json.loads(body)


class TestData(FrontendTestCase):

    def test_overview_matches_the_analytics_class(self):
        status, data = self.get_json("/api/overview")
        self.assertEqual(status, 200)
        self.assertEqual(data["overview"]["baskets"], self.analytics.overview()["baskets"])
        self.assertEqual(data["overview"]["members"], 20)

    def test_top_items_respects_n(self):
        status, data = self.get_json("/api/top_items?n=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["top"]), 2)
        self.assertEqual(data["top"][0]["baskets"], 20)

    def test_item_names_for_the_autocomplete(self):
        _, names = self.get_json("/api/items")
        self.assertEqual(sorted(names), ["coffee", "tea", "whole milk"])

    def test_monthly_and_basket_sizes_and_members(self):
        for url in ("/api/monthly", "/api/basket_sizes", "/api/members?n=3"):
            status, data = self.get_json(url)
            self.assertEqual(status, 200, url)
            self.assertIsInstance(data, list)
            self.assertGreater(len(data), 0)

    def test_pairs_by_lift(self):
        status, data = self.get_json("/api/pairs?n=5&by=lift&min_together=1")
        self.assertEqual(status, 200)
        self.assertEqual({data[0]["item_a"], data[0]["item_b"]}, {"coffee", "tea"})

    def test_recommend_gives_direct_partner(self):
        status, data = self.get_json("/api/recommend?item=tea&k=3&by=lift")
        self.assertEqual(status, 200)
        self.assertEqual(data["direct"][0]["item"], "coffee")   # default min_together is 10; 20 baskets

    def test_recommend_ranks_by_confidence_unless_told_otherwise(self):
        _, default = self.get_json("/api/recommend?item=tea&min_together=1")
        _, confidence = self.get_json("/api/recommend?item=tea&min_together=1&by=confidence")
        self.assertEqual(default["direct"], confidence["direct"])

    def test_recommend_and_network_accept_all_three_rankings_and_refuse_others(self):
        for path in ("/api/recommend?item=tea&min_together=1", "/api/network?item=tea&min_together=1"):
            for by in ("confidence", "together", "lift"):
                status, _ = self.get_json(f"{path}&by={by}")
                self.assertEqual(status, 200, f"{path} by={by}")
            status, data = self.get_json(f"{path}&by=cheese")
            self.assertEqual(status, 400, path)
            self.assertIn("by must be", data["error"])

    def test_network_ranks_by_confidence_unless_told_otherwise(self):
        _, default = self.get_json("/api/network?item=tea&min_together=1")
        _, confidence = self.get_json("/api/network?item=tea&min_together=1&by=confidence")
        self.assertEqual(default, confidence)

    def test_an_item_can_be_looked_at_for_a_date_range(self):
        _, whole = self.get_json("/api/item?name=tea")
        _, january = self.get_json("/api/item?name=tea&start=2015-01-01&end=2015-01-10")
        self.assertEqual(whole["baskets"], 20)
        self.assertEqual(january["baskets"], 10)                     # tea was bought by members 1 to 10 in that period
        self.assertEqual(january["baskets_in_range"], 10)
        self.assertEqual(sum(m["baskets"] for m in january["monthly"]), 10)

    def test_partners_come_from_the_baskets_in_the_range(self):
        _, data = self.get_json("/api/recommend?item=tea&min_together=1&start=2015-01-01&end=2015-01-10")
        self.assertEqual(data["direct"][0]["item"], "coffee")
        self.assertEqual(data["direct"][0]["together"], 10)          # not 20: only the first ten days count
        _, graph = self.get_json("/api/network?item=tea&min_together=1&start=2015-01-01&end=2015-01-10")
        self.assertEqual(next(e for e in graph["edges"])["together"], 10)

    def test_an_item_not_bought_in_the_range_gets_a_clear_message(self):
        for url in ("/api/item?name=tea&start=2015-02-01&end=2015-02-28",
                    "/api/recommend?item=tea&start=2015-02-01&end=2015-02-28",
                    "/api/network?item=tea&start=2015-02-01&end=2015-02-28"):
            status, data = self.get_json(url)
            self.assertEqual(status, 400, url)
            self.assertIn("not bought in this date range", data["error"])

    def test_a_bad_date_is_refused_by_the_explore_endpoints(self):
        for url in ("/api/item?name=tea&start=yesterday", "/api/recommend?item=tea&end=2015-13-45",
                    "/api/network?item=tea&start=nope"):
            self.assertEqual(self.get_json(url)[0], 400, url)

    def test_item_names_are_trimmed_and_case_insensitive(self):
        status, data = self.get_json("/api/recommend?item=%20TEA%20")
        self.assertEqual(status, 200)

    def test_search(self):
        status, data = self.get_json("/api/search?member=3&item=tea")
        self.assertEqual(status, 200)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["member_id"], 3)

    def test_suggestion_test_returns_every_method_and_a_verdict(self):
        status, data = self.get_json("/api/suggestion_test?start=2015-01-01&end=2015-01-31")
        self.assertEqual(status, 200)
        self.assertEqual({m["method"] for m in data["methods"]},
                         {"random", "popular", "together", "confidence", "lift"})
        self.assertIn("most-popular list", data["verdict"])
        self.assertGreater(data["tested"], 0)

    def test_suggestion_test_with_too_few_baskets_is_a_clear_400(self):
        status, data = self.get_json("/api/suggestion_test?start=2015-01-01&end=2015-01-03")
        self.assertEqual(status, 400)
        self.assertIn("20 baskets", data["error"])

    def test_search_limit_is_applied(self):
        _, data = self.get_json("/api/search?limit=5")
        self.assertEqual(len(data), 5)

    def test_search_can_return_more_than_a_screenful_for_a_csv_download(self):
        status, data = self.get_json("/api/search?limit=50000")
        self.assertEqual(status, 200)
        status, _ = self.get_json("/api/search?limit=50001")
        self.assertEqual(status, 400)

    def test_charts_list_comes_from_the_visualiser(self):
        _, data = self.get_json("/api/charts")
        self.assertEqual([c["name"] for c in data], [m for _, m in VisualisationService.CHARTS])


class TestChat(FrontendTestCase):

    def test_chat_answers_a_question(self):
        status, data = self.get_json("/api/chat?q=" + quote("what goes with tea?"))
        self.assertEqual(status, 200)
        self.assertEqual(data["intent"], "partners")
        self.assertEqual(data["table"]["rows"][0][0], "coffee")

    def test_chat_remembers_the_last_item_only_when_the_page_sends_it(self):
        status, data = self.get_json("/api/chat?q=" + quote("what goes with it?") + "&last_item=tea")
        self.assertEqual(data["item"], "tea")
        status, data = self.get_json("/api/chat?q=" + quote("what goes with it?"))
        self.assertEqual(data["intent"], "unknown")

    def test_chat_with_no_question_gives_examples(self):
        status, data = self.get_json("/api/chat")
        self.assertEqual(status, 200)
        self.assertTrue(data["suggestions"])

    def test_chat_cannot_be_used_to_change_anything(self):
        before = self.analytics.overview()
        self.get_json("/api/chat?q=" + quote("delete basket 1"))
        self.assertEqual(self.analytics.overview(), before)
        self.assertEqual(self.web.handle("/api/chat", method="POST", body=b"{}")[0], 404)


class TestInsightEndpoints(FrontendTestCase):
    """The five analysis addresses. The calculations are tested in test_insight_models.py;
    here we check the addresses pass settings in, give JSON out and refuse bad input."""

    def test_forecast_refuses_when_there_is_too_little_history(self):
        status, data = self.get_json("/api/forecast")
        self.assertEqual(status, 400)
        self.assertIn("months", data["error"])
        self.assertEqual(self.get_json("/api/forecast_items")[0], 400)

    def test_segments_give_compact_points(self):
        status, data = self.get_json("/api/segments?k=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["points"]), 20)
        self.assertEqual(len(data["points"][0]), 4)
        self.assertNotIn("member_segments", data)
        status, one = self.get_json("/api/segment_member?member=1&k=2")
        self.assertIn("name", one["segment"])

    def test_churn(self):
        status, data = self.get_json("/api/churn?as_of=2015-02-28&min_visits=2&n=5")
        self.assertEqual(status, 200)
        self.assertEqual(set(data["counts"]), {"Active", "Slipping", "At risk"})
        self.assertLessEqual(len(data["rows"]), 5)

    def test_bad_settings_are_refused(self):
        for url in ("/api/forecast?months=99", "/api/forecast_items?top=0", "/api/forecast_items?top=abc", "/api/segments?k=1", "/api/segments?k=nine",
                    "/api/segment_member?member=9999", "/api/churn?as_of=yesterday", "/api/churn?n=0",
                    "/api/churn_check?horizon=1"):
            self.assertEqual(self.get(url)[0], 400, url)

    def test_these_addresses_only_read(self):
        before = self.analytics.overview()
        for url in ("/api/forecast_items", "/api/segments", "/api/churn"):
            self.get(url)
        self.assertEqual(self.analytics.overview(), before)
        self.assertEqual(self.web.handle("/api/segments", method="POST", body=b"{}")[0], 404)


class TestBadInput(FrontendTestCase):

    def assert_400(self, url, fragment):
        status, data = self.get_json(url)
        self.assertEqual(status, 400, url)
        self.assertIn(fragment, data["error"])

    def test_unknown_item(self):
        self.assert_400("/api/recommend?item=unicorn", "unicorn")

    def test_empty_item(self):
        self.assert_400("/api/recommend?item=", "")

    def test_n_must_be_a_whole_number_in_range(self):
        self.assert_400("/api/top_items?n=abc", "whole number")
        self.assert_400("/api/top_items?n=0", "between")
        self.assert_400("/api/top_items?n=100000", "between")

    def test_member_must_be_a_number(self):
        self.assert_400("/api/search?member=abc", "")

    def test_bad_ranking_choice(self):
        self.assert_400("/api/pairs?by=cheese", "by must be")
        self.assert_400("/api/recommend?item=tea&by=cheese", "")

    def test_unknown_address_is_404(self):
        status, data = self.get_json("/api/nothing")
        self.assertEqual(status, 404)

    def test_a_bug_does_not_leak_details(self):
        def broken(params):
            raise RuntimeError("secret internal detail C:\\private\\path")
        self.web.routes["/api/overview"] = broken
        status, data = self.get_json("/api/overview")
        self.assertEqual(status, 500)
        self.assertNotIn("secret", json.dumps(data))


class TestSql(FrontendTestCase):

    def test_select_works(self):
        status, data = self.get_json("/api/sql?q=" + quote("SELECT COUNT(*) AS n FROM transactions"))
        self.assertEqual(status, 200)
        self.assertEqual(data["columns"], ["n"])
        self.assertEqual(data["rows"][0]["n"], 40)

    def test_changes_are_refused_and_nothing_is_changed(self):
        for sql in ("DELETE FROM transactions", "DROP TABLE items",
                    "SELECT 1; DELETE FROM transactions", "UPDATE items SET name = 'x'"):
            status, data = self.get_json("/api/sql?q=" + quote(sql))
            self.assertEqual(status, 400, sql)
        self.assertEqual(self.db.count_rows("transactions"), 40)

    def test_examples_are_listed(self):
        _, data = self.get_json("/api/sql_examples")
        self.assertEqual(len(data), len(QueryRunner.EXAMPLES))

    def test_the_schema_is_listed(self):
        status, data = self.get_json("/api/sql_schema")
        self.assertEqual(status, 200)
        self.assertIn("transactions", [t["table"] for t in data])


class TestFilesAndCharts(FrontendTestCase):

    def test_the_page_is_served(self):
        status, content_type, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn(b"Basket Atlas", body)

    def web_files(self):
        return sorted(name for name in os.listdir("web") if name != "index.html")

    def test_the_page_files_are_served_with_the_right_types(self):
        for name in self.web_files():
            status, content_type, body = self.get("/static/" + name)
            self.assertEqual(status, 200, name)
            self.assertIn("css" if name.endswith(".css") else "javascript", content_type, name)
            self.assertGreater(len(body), 500, name)

    def test_every_file_in_web_is_served_and_nothing_else_is(self):
        """The allow-list and the folder must match: no file forgotten, no stray file exposed."""
        from src.web_frontend import STATIC_FILES
        self.assertEqual(sorted(path.rsplit("/", 1)[1] for path in STATIC_FILES), self.web_files())
        for name in ("secret.txt", "app.js.map", "core.JS", "..", "index.html"):
            self.assertEqual(self.get("/static/" + name)[0], 404, name)

    def test_page_code_never_builds_html_from_text(self):
        """The script-injection rule: text goes in with textContent, never as HTML."""
        banned = ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"]
        for name in ["index.html"] + self.web_files():
            with open(os.path.join("web", name), encoding="utf-8") as file:
                code = file.read()
            for word in banned:
                self.assertNotIn(word, code, f"{word} found in web/{name}")

    def test_the_page_loads_no_outside_code(self):
        """No libraries or fonts from the internet: everything comes from this computer."""
        for name in ["index.html"] + self.web_files():
            with open(os.path.join("web", name), encoding="utf-8") as file:
                code = file.read()
            self.assertNotIn("http://", code.replace("http://www.w3.org/2000/svg", ""), name)   # an XML name, not a download
            self.assertNotIn("https://", code, name)
            self.assertNotIn("@import", code, name)

    def test_a_chart_is_served_as_a_png(self):
        status, content_type, body = self.get("/chart?name=chart_top_items")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "image/png")
        self.assertEqual(body[:8], b"\x89PNG\r\n\x1a\n")

    def test_only_listed_charts_can_be_requested(self):
        for name in ("", "../../config.json", "chart_top_items.png", "__init__", "draw_all", "_save"):
            status, _, _ = self.get("/chart?name=" + quote(name))
            self.assertEqual(status, 404, name)

    def test_no_file_paths_are_served(self):
        for url in ("/config.json", "/../config.json", "/src/web_frontend.py", "/data/raw/x.csv",
                    "/static/../config.json", "/static/web_frontend.py", "/static/", "/static/app.js/..",
                    "/static/..%2fconfig.json", "/web/app.js"):
            status, _, _ = self.get(url)
            self.assertEqual(status, 404, url)


class TestDashboardData(FrontendTestCase):
    """The date range, categories, calendar and the other dashboard answers."""

    def test_date_range_narrows_every_dashboard_answer(self):
        _, whole = self.get_json("/api/overview")
        _, january = self.get_json("/api/overview?start=2015-01-01&end=2015-01-31")
        self.assertEqual(whole["overview"]["baskets"], 40)
        self.assertEqual(january["overview"]["baskets"], 20)
        _, months = self.get_json("/api/monthly?start=2015-02-01&end=2015-02-28")
        self.assertEqual([m["month"] for m in months], ["2015-02"])
        _, top = self.get_json("/api/top_items?start=2015-02-01&end=2015-02-28")
        self.assertEqual(top["top"][0]["item"], "whole milk")

    def test_a_range_with_no_baskets_is_empty_not_an_error(self):
        status, data = self.get_json("/api/overview?start=2020-01-01&end=2020-12-31")
        self.assertEqual(status, 200)
        self.assertEqual(data["overview"]["baskets"], 0)

    def test_a_bad_date_is_a_clear_error(self):
        status, data = self.get_json("/api/overview?start=not-a-date")
        self.assertEqual(status, 400)

    def test_categories_and_daily_and_category_lift(self):
        status, cats = self.get_json("/api/categories")
        self.assertEqual(status, 200)
        self.assertEqual(sum(c["purchases"] for c in cats), 60)
        _, days = self.get_json("/api/daily?start=2015-01-01&end=2015-01-05")
        self.assertEqual(len(days), 5)
        status, pairs = self.get_json("/api/category_lift")
        self.assertEqual(status, 200)
        self.assertIsInstance(pairs, list)

    def test_repeat_items_uses_the_range_not_min_buyers(self):
        """Regression: the date range once landed in the min_buyers argument."""
        status, data = self.get_json("/api/repeat_items?n=3&min_buyers=1&start=2015-01-01&end=2015-12-31")
        self.assertEqual(status, 200)
        status, _ = self.get_json("/api/repeat_items?min_buyers=0")
        self.assertEqual(status, 400)

    def test_no_server_answer_contains_nan(self):
        """NaN is not valid JSON and would break the page."""
        for url in ("/api/overview", "/api/monthly", "/api/members", "/api/pairs?min_together=1",
                    "/api/categories", "/api/category_lift", "/api/repeat_items?min_buyers=1"):
            status, _, body = self.get(url)
            self.assertEqual(status, 200, url)
            self.assertNotIn(b"NaN", body, url)


class TestNetworkControls(FrontendTestCase):

    def test_network_around_an_item(self):
        status, data = self.get_json("/api/network?item=tea&k=5&min_together=1&by=lift")
        self.assertEqual(status, 200)
        ids = [n["id"] for n in data["nodes"]]
        self.assertEqual(ids[0], "tea")
        self.assertTrue(data["nodes"][0]["centre"])
        self.assertIn("coffee", ids)
        edge = next(e for e in data["edges"] if {e["a"], e["b"]} == {"tea", "coffee"})
        self.assertEqual(edge["together"], 20)
        self.assertEqual(self.get_json("/api/network?item=tea&min_together=1")[1]["nodes"][0]["baskets"], 20)

    def test_network_for_a_list_of_items_has_no_centre(self):
        status, data = self.get_json("/api/network?items=tea|coffee|whole%20milk&min_together=1")
        self.assertEqual(status, 200)
        self.assertEqual({n["id"] for n in data["nodes"]}, {"tea", "coffee", "whole milk"})
        self.assertFalse(any(n["centre"] for n in data["nodes"]))

    def test_the_lift_filter_removes_weak_edges(self):
        _, loose = self.get_json("/api/network?items=tea|coffee&min_together=1&min_lift=0")
        _, strict = self.get_json("/api/network?items=tea|coffee&min_together=1&min_lift=3")
        self.assertEqual(len(loose["edges"]), 1)
        self.assertEqual(strict["edges"], [])

    def test_network_input_is_checked(self):
        for url in ("/api/network?item=unicorn", "/api/network?item=tea&k=0", "/api/network?item=tea&k=999",
                    "/api/network?item=tea&by=cheese", "/api/network?items=tea|unicorn",
                    "/api/network?items=" + "|".join(["tea"] * 41), "/api/network?items=tea&min_lift=abc",
                    "/api/network?items=tea&min_lift=nan", "/api/network?items=tea&min_lift=-1"):
            status, data = self.get_json(url)
            self.assertEqual(status, 400, url)

    def test_recommend_obeys_the_shared_baskets_slider(self):
        _, loose = self.get_json("/api/recommend?item=tea&min_together=1")
        _, strict = self.get_json("/api/recommend?item=tea&min_together=21")   # tea+coffee only 20 together
        self.assertEqual(loose["direct"][0]["item"], "coffee")
        self.assertEqual(strict["direct"], [])


class WriteTestCase(FrontendTestCase):

    def setUp(self):
        super().setUp()
        self.log_path = os.path.join(self.folder.name, "web.log")
        from src.activity_logger import ActivityLogger
        self.web = WebFrontend(self.analytics, self.repo, QueryRunner(self.db), self.visualiser, self.graph,
                               logger=ActivityLogger(self.log_path))

    def post(self, path, data, headers=None, raw=None):
        body = raw if raw is not None else json.dumps(data).encode()
        status, content_type, payload = self.web.handle(path, "POST", body, headers)
        return status, json.loads(payload)

    def browser(self, **extra):
        """Headers a genuine page from this server would send."""
        headers = {"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000",
                   "Content-Type": "application/json", "X-CSRF-Token": self.web.token}
        headers.update(extra)
        return headers

    def log_text(self):
        with open(self.log_path, encoding="utf-8") as file:
            return file.read()


class TestWrites(WriteTestCase):

    def test_add_a_basket(self):
        status, data = self.post("/api/basket/add", {"member_id": 77, "date": "2015-06-01",
                                 "items": [{"name": "Tea", "quantity": 3}, {"name": "coffee"}]})
        self.assertEqual(status, 200)
        basket = data["basket"]
        self.assertEqual(basket["member_id"], 77)
        self.assertEqual(sorted(basket["items"]), ["coffee", "tea"])
        self.assertEqual(basket["units"], 4)
        self.assertEqual(self.get_json(f"/api/basket?id={basket['transaction_id']}")[1]["member_id"], 77)
        self.assertEqual(self.get_json("/api/overview")[1]["overview"]["baskets"], 41)

    def test_edit_a_basket(self):
        tid = self.repo.search_baskets(member_id=1, start_date="2015-01-01", end_date="2015-01-01")[0]["transaction_id"]
        self.assertEqual(self.post("/api/basket/date", {"transaction_id": tid, "date": "2015-03-03"})[1]["basket"]["purchase_date"], "2015-03-03")
        self.assertEqual(self.post("/api/basket/item/quantity", {"transaction_id": tid, "item": "tea", "quantity": 5})[1]["basket"]["units"], 6)
        self.assertIn("whole milk", self.post("/api/basket/item/add", {"transaction_id": tid, "item": "whole milk"})[1]["basket"]["items"])
        self.post("/api/basket/item/remove", {"transaction_id": tid, "item": "coffee"})
        replaced = self.post("/api/basket/item/replace", {"transaction_id": tid, "old_item": "whole milk", "new_item": "coffee"})[1]
        self.assertIn("coffee", replaced["basket"]["items"])
        self.assertNotIn("whole milk", replaced["basket"]["items"])

    def test_removing_the_last_item_deletes_the_basket(self):
        added = self.post("/api/basket/add", {"member_id": 88, "date": "2015-07-01", "items": [{"name": "tea"}]})[1]["basket"]
        status, data = self.post("/api/basket/item/remove", {"transaction_id": added["transaction_id"], "item": "tea"})
        self.assertEqual(status, 200)
        self.assertTrue(data["basket_deleted"])
        self.assertIsNone(data["basket"])
        self.assertEqual(self.get_json(f"/api/basket?id={added['transaction_id']}")[0], 400)

    def test_delete_a_basket(self):
        tid = self.repo.search_baskets(member_id=2, start_date="2015-02-02", end_date="2015-02-02")[0]["transaction_id"]
        self.assertEqual(self.post("/api/basket/delete", {"transaction_id": tid})[0], 200)
        self.assertIsNone(self.repo.get_basket(tid))
        self.assertEqual(self.post("/api/basket/delete", {"transaction_id": tid})[0], 400)   # already gone

    def test_repository_rules_still_apply_through_the_web(self):
        bad = [("/api/basket/add", {"member_id": 5, "date": "2015-13-45", "items": [{"name": "tea"}]}),
               ("/api/basket/add", {"member_id": 5, "date": "2015-06-01", "items": [{"name": "unicorn"}]}),
               ("/api/basket/add", {"member_id": 5, "date": "2015-06-01", "items": [{"name": "tea", "quantity": 0}]}),
               ("/api/basket/add", {"member_id": 1, "date": "2015-01-01", "items": [{"name": "tea"}]}),   # member 1 already has that day
               ("/api/basket/add", {"member_id": "abc", "date": "2015-06-01", "items": [{"name": "tea"}]}),
               ("/api/basket/add", {"member_id": True, "date": "2015-06-01", "items": [{"name": "tea"}]}),
               ("/api/basket/add", {"member_id": 5, "date": "2015-06-01", "items": []}),
               ("/api/basket/add", {"member_id": 5, "date": "2015-06-01", "items": "tea"}),
               ("/api/basket/add", {"member_id": 5, "date": "2015-06-01", "items": ["tea"]}),
               ("/api/basket/delete", {"transaction_id": 999999}),
               ("/api/basket/item/add", {"transaction_id": 1, "item": "tea"}),                              # already in basket 1
               ("/api/basket/item/quantity", {"transaction_id": 1, "item": "tea", "quantity": -3}),
               ("/api/basket/date", {"transaction_id": 1})]
        before = self.db.count_rows("basket_items")
        for path, data in bad:
            status, answer = self.post(path, data)
            self.assertEqual(status, 400, (path, data))
            self.assertIn("error", answer)
        self.assertEqual(self.db.count_rows("basket_items"), before)

    def test_injection_text_is_stored_as_text_or_refused(self):
        status, _ = self.post("/api/basket/add", {"member_id": 5, "date": "2015-06-01",
                              "items": [{"name": "tea'); DROP TABLE items;--"}]})
        self.assertEqual(status, 400)
        self.assertEqual(self.db.count_rows("items"), 3)

    def test_range_graphs_are_dropped_when_the_data_changes(self):
        self.get_json("/api/recommend?item=tea&min_together=1&start=2015-01-01&end=2015-01-10")
        self.assertEqual(len(self.web._range_graphs), 1)
        self.post("/api/basket/add", {"member_id": 99, "date": "2015-01-05", "items": [{"name": "tea"}, {"name": "whole milk"}]})
        self.assertEqual(self.web._range_graphs, {})

    def test_the_suggestion_test_is_run_again_after_the_data_changes(self):
        self.get_json("/api/suggestion_test?start=2015-01-01&end=2015-01-31")
        self.assertEqual(len(self.web._suggestion_tests), 1)
        self.post("/api/basket/add", {"member_id": 99, "date": "2015-08-01", "items": [{"name": "tea"}, {"name": "whole milk"}]})
        self.assertEqual(self.web._suggestion_tests, {})

    def test_changes_refresh_the_cached_graph(self):
        self.assertEqual(self.get_json("/api/network?item=tea&min_together=1")[1]["nodes"][0]["baskets"], 20)
        self.post("/api/basket/add", {"member_id": 99, "date": "2015-08-01", "items": [{"name": "tea"}, {"name": "whole milk"}]})
        self.assertEqual(self.get_json("/api/network?item=tea&min_together=1")[1]["nodes"][0]["baskets"], 21)

    def test_every_change_is_logged_and_failures_are_not(self):
        self.post("/api/basket/add", {"member_id": 99, "date": "2015-08-01", "items": [{"name": "tea"}]})
        self.post("/api/basket/delete", {"transaction_id": 999999})                       # fails
        text = self.log_text()
        self.assertIn("ADD_BASKET", text)
        self.assertIn("(web)", text)
        self.assertNotIn("DELETE_BASKET", text)

    def test_bad_bodies(self):
        self.assertEqual(self.post("/api/basket/add", None, raw=b"{not json")[0], 400)
        self.assertEqual(self.post("/api/basket/add", None, raw=b"[1, 2]")[0], 400)
        self.assertEqual(self.post("/api/basket/add", None, raw=b"\xff\xfe")[0], 400)
        self.assertEqual(self.post("/api/basket/add", None, raw=b"x" * 70000)[0], 413)
        self.assertEqual(self.post("/api/nothing", {})[0], 404)

    def test_other_methods_are_refused(self):
        for method in ("PUT", "DELETE", "OPTIONS", "PATCH"):
            self.assertEqual(self.web.handle("/api/overview", method, b"", None)[0], 405, method)


class TestWriteProtections(WriteTestCase):
    """The checks that apply to requests coming from a real browser."""

    GOOD = {"member_id": 77, "date": "2015-06-01", "items": [{"name": "tea"}]}

    def test_a_genuine_page_request_works(self):
        self.assertEqual(self.post("/api/basket/add", self.GOOD, self.browser())[0], 200)

    def test_a_missing_or_wrong_token_is_refused(self):
        for token in ("", "wrong", self.web.token[:-1], self.web.token + "x"):
            status, data = self.post("/api/basket/add", self.GOOD, self.browser(**{"X-CSRF-Token": token}))
            self.assertEqual(status, 403, token)
        headers = self.browser(); del headers["X-CSRF-Token"]
        self.assertEqual(self.post("/api/basket/add", self.GOOD, headers)[0], 403)
        self.assertEqual(self.db.count_rows("transactions"), 40)

    def test_the_token_is_random_per_server(self):
        other = WebFrontend(self.analytics, self.repo, QueryRunner(self.db), self.visualiser, self.graph)
        self.assertNotEqual(self.web.token, other.token)
        self.assertEqual(len(self.web.token), 32)

    def test_a_form_style_content_type_is_refused(self):
        """Browsers can send form posts across sites without permission; JSON they cannot."""
        for content_type in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data", ""):
            status, _ = self.post("/api/basket/add", self.GOOD, self.browser(**{"Content-Type": content_type}))
            self.assertEqual(status, 415, content_type)

    def test_another_website_is_refused(self):
        for origin in ("http://evil.example", "https://127.0.0.1.evil.example", "null"):
            status, _ = self.post("/api/basket/add", self.GOOD, self.browser(Origin=origin))
            self.assertEqual(status, 403, origin)

    def test_dns_rebinding_is_refused(self):
        """The attacker's own name pointing at 127.0.0.1 must not be answered."""
        for host in ("evil.example:8000", "127.0.0.1.evil.example", "attacker.test"):
            self.assertEqual(self.web.handle("/api/overview", "GET", b"", {"Host": host})[0], 403, host)
            self.assertEqual(self.post("/api/basket/add", self.GOOD, self.browser(Host=host))[0], 403, host)

    def test_local_names_are_accepted(self):
        for host in ("127.0.0.1:8000", "localhost:8000", "localhost", "[::1]:8000"):
            self.assertEqual(self.web.handle("/api/overview", "GET", b"", {"Host": host})[0], 200, host)

    def test_session_gives_the_token_only_when_editing_is_allowed(self):
        data = self.get_json("/api/session")[1]
        self.assertTrue(data["editable"])
        self.assertEqual(data["token"], self.web.token)
        locked = WebFrontend(self.analytics, self.repo, QueryRunner(self.db), self.visualiser, self.graph, editable=False)
        data = json.loads(locked.handle("/api/session")[2])
        self.assertFalse(data["editable"])
        self.assertEqual(data["token"], "")


class TestItemAndLog(WriteTestCase):

    def test_item_detail(self):
        status, data = self.get_json("/api/item?name=%20Tea%20")
        self.assertEqual(status, 200)
        self.assertEqual((data["item"], data["baskets"], data["rank"], data["of"]), ("tea", 20, 1, 3))
        self.assertEqual(data["percent_of_baskets"], 50.0)
        self.assertEqual([m["month"] for m in data["monthly"]], ["2015-01", "2015-02"])
        self.assertEqual([m["baskets"] for m in data["monthly"]], [20, 0])      # tea was only bought in January
        self.assertEqual(self.get_json("/api/item?name=whole%20milk")[1]["monthly"][1]["baskets"], 20)

    def test_item_detail_rejects_unknown_items(self):
        self.assertEqual(self.get_json("/api/item?name=unicorn")[0], 400)
        self.assertEqual(self.get_json("/api/item")[0], 400)

    def test_basket_includes_quantities(self):
        tid = self.repo.search_baskets(member_id=1, start_date="2015-01-01", end_date="2015-01-01")[0]["transaction_id"]
        self.repo.update_item_quantity(tid, "tea", 3)
        status, data = self.get_json(f"/api/basket?id={tid}")
        self.assertEqual(data["quantities"], {"coffee": 1, "tea": 3})
        added = self.post("/api/basket/add", {"member_id": 9, "date": "2015-09-09", "items": [{"name": "tea", "quantity": 2}]})[1]["basket"]
        self.assertEqual(added["quantities"], {"tea": 2})

    def test_log_shows_recent_changes(self):
        self.assertEqual(self.get_json("/api/log")[1], [])
        self.post("/api/basket/add", {"member_id": 9, "date": "2015-09-09", "items": [{"name": "tea"}]})
        lines = self.get_json("/api/log?n=5")[1]
        self.assertEqual(len(lines), 1)
        self.assertIn("ADD_BASKET", lines[0])
        self.assertEqual(self.get_json("/api/log?n=0")[0], 400)

    def test_log_without_a_logger_is_empty(self):
        web = WebFrontend(self.analytics, self.repo, QueryRunner(self.db), self.visualiser, self.graph)
        self.assertEqual(json.loads(web.handle("/api/log")[2]), [])


class TestReadOnlyMode(FrontendTestCase):

    def test_every_write_is_refused_and_nothing_changes(self):
        web = WebFrontend(self.analytics, self.repo, QueryRunner(self.db), self.visualiser, self.graph, editable=False)
        for path in web.writes:
            status, _, body = web.handle(path, "POST", b'{"transaction_id": 1}', None)
            self.assertEqual(status, 403, path)
            self.assertIn("read-only", json.loads(body)["error"])
        self.assertEqual(self.db.count_rows("transactions"), 40)
        self.assertEqual(web.handle("/api/overview")[0], 200)      # reading still works


class TestMemberNumbersInReadOnlyMode(FrontendTestCase):
    """Read-only mode shows only the last three digits of a member number, and admin mode shows all."""

    def setUp(self):
        super().setUp()
        self.repo.add_basket(1808, "2015-03-01", ["tea"])             # a member number with four digits
        self.repo.add_basket(1808, "2015-03-02", ["tea", "coffee"])
        self.repo.add_basket(1808, "2015-03-03", ["tea"])
        self.masker = MemberMasker(hidden=True)
        self.locked = WebFrontend(self.analytics, self.repo, QueryRunner(self.db, hide_members=True),
                                  self.visualiser, self.graph, editable=False, masker=self.masker)

    def locked_json(self, url):
        status, content_type, body = self.locked.handle(url)
        return status, json.loads(body)

    def test_the_session_says_member_numbers_are_hidden(self):
        self.assertTrue(self.locked_json("/api/session")[1]["members_hidden"])
        self.assertFalse(self.get_json("/api/session")[1]["members_hidden"])

    def test_most_active_members_shows_only_the_last_three_digits(self):
        _, rows = self.locked_json("/api/members?n=1")
        self.assertEqual(rows[0]["member"], "***808")
        self.assertEqual(rows[0]["baskets"], 3)
        self.assertEqual(self.get_json("/api/members?n=1")[1][0]["member"], 1808)         # admin mode: in full

    def test_baskets_show_a_masked_member_number(self):
        _, rows = self.locked_json("/api/search?item=coffee&start=2015-03-01")
        self.assertEqual([r["member_id"] for r in rows], ["***808"])
        tid = rows[0]["transaction_id"]
        self.assertEqual(self.locked_json(f"/api/basket?id={tid}")[1]["member_id"], "***808")
        self.assertEqual(self.get_json(f"/api/basket?id={tid}")[1]["member_id"], 1808)

    def test_the_member_number_never_appears_in_the_text_of_an_answer(self):
        for url in ("/api/members?n=5", "/api/search?limit=100", "/api/basket?id=41"):
            self.assertNotIn(b"1808", self.locked.handle(url)[2], url)

    def test_searching_by_member_is_refused_but_admin_mode_allows_it(self):
        status, data = self.locked_json("/api/search?member=1808")
        self.assertEqual(status, 400)
        self.assertIn("read-only", data["error"])
        self.assertEqual(len(self.get_json("/api/search?member=1808")[1]), 3)

    def test_looking_up_one_members_segment_is_refused(self):
        status, data = self.locked_json("/api/segment_member?member=1808")
        self.assertEqual(status, 400)
        self.assertIn("read-only", data["error"])

    def test_the_chat_assistant_masks_the_top_member(self):
        _, reply = self.locked_json("/api/chat?q=" + quote("who are the top members?"))
        self.assertEqual(reply["table"]["rows"][0][0], "***808")
        self.assertNotIn("1808", reply["answer"])
        self.assertIn("***808", reply["answer"])

    def test_the_activity_log_is_masked(self):
        from src.activity_logger import ActivityLogger
        path = os.path.join(self.folder.name, "log.txt")
        logger = ActivityLogger(path)
        logger.log("ADD_BASKET", "id=9 member=1808 date=2015-05-05")
        web = WebFrontend(self.analytics, self.repo, QueryRunner(self.db), self.visualiser, self.graph,
                          logger=logger, editable=False, masker=self.masker)
        lines = json.loads(web.handle("/api/log")[2])
        self.assertIn("member=***808", lines[0])
        self.assertNotIn("1808", lines[0])

    def test_the_most_active_members_chart_has_masked_labels(self):
        visualiser = VisualisationService(self.analytics, os.path.join(self.folder.name, "masked"), self.masker)
        with unittest.mock.patch.object(visualiser, "_ranked_bars", return_value="x.png") as bars:
            visualiser.chart_top_members()
        self.assertEqual(bars.call_args[0][0][0], "member ***808")
        plain = VisualisationService(self.analytics, os.path.join(self.folder.name, "plain"))
        with unittest.mock.patch.object(plain, "_ranked_bars", return_value="x.png") as bars:
            plain.chart_top_members()
        self.assertEqual(bars.call_args[0][0][0], "member 1808")

    # ---- the SQL tab: the member column cannot be read at all, however the query is written
    def test_a_query_cannot_read_the_member_number(self):
        for sql in ("SELECT member_id FROM transactions",
                    "SELECT member_id AS who FROM transactions",
                    "SELECT t.member_id FROM transactions t",
                    "SELECT * FROM transactions",
                    "SELECT * FROM members",
                    "SELECT COUNT(DISTINCT member_id) FROM transactions",
                    "SELECT purchase_date FROM transactions ORDER BY member_id",
                    "SELECT transaction_id FROM transactions WHERE member_id = 1808",
                    "SELECT (SELECT member_id FROM members LIMIT 1)"):
            status, data = self.locked_json("/api/sql?q=" + quote(sql))
            self.assertEqual(status, 400, sql)
            self.assertIn("read-only mode", data["error"], sql)

    def test_a_query_that_does_not_read_the_member_number_still_works(self):
        status, data = self.locked_json("/api/sql?q=" + quote("SELECT COUNT(*) AS n FROM transactions"))
        self.assertEqual(status, 200)
        self.assertEqual(data["rows"][0]["n"], 43)
        status, data = self.locked_json("/api/sql?q=" + quote("SELECT transaction_id, purchase_date FROM transactions LIMIT 2"))
        self.assertEqual(status, 200)

    def test_admin_mode_can_still_read_the_member_number(self):
        status, data = self.get_json("/api/sql?q=" + quote("SELECT member_id FROM transactions WHERE member_id = 1808 LIMIT 1"))
        self.assertEqual(data["rows"][0]["member_id"], 1808)

    def test_the_connection_is_not_left_restricted_after_a_refused_query(self):
        self.locked.handle("/api/sql?q=" + quote("SELECT member_id FROM transactions"))
        self.assertEqual(self.repo.search_baskets(member_id=1808)[0]["member_id"], 1808)     # the app itself still reads it

    def test_the_table_list_leaves_the_member_column_out(self):
        tables = {t["table"]: [c["name"] for c in t["columns"]] for t in self.locked_json("/api/sql_schema")[1]}
        self.assertNotIn("members", tables)                             # its only column is the member number
        self.assertNotIn("member_id", tables["transactions"])
        self.assertIn("purchase_date", tables["transactions"])
        full = {t["table"]: [c["name"] for c in t["columns"]] for t in self.get_json("/api/sql_schema")[1]}
        self.assertIn("member_id", full["transactions"])

    def test_the_ready_made_queries_are_the_ones_that_do_not_need_member_numbers(self):
        locked = [e["sql"] for e in self.locked_json("/api/sql_examples")[1]]
        self.assertEqual(len(locked), 4)
        for sql in locked:
            self.assertEqual(self.locked.handle("/api/sql?q=" + quote(sql))[0], 200, sql)
        self.assertEqual(len(self.get_json("/api/sql_examples")[1]), 6)


class TestRealServer(FrontendTestCase):
    """Start the real server on this computer and make real HTTP requests to it."""

    def fetch_from_real_server(self, path, count=1):
        server = self.web.make_server(0)             # port 0 = any free port
        results = []

        def client():                                 # the "browser", on another thread
            for _ in range(count):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}", timeout=10) as r:
                        results.append((r.status, dict(r.headers), r.read()))
                except urllib.error.HTTPError as error:
                    results.append((error.code, dict(error.headers), error.read()))

        thread = threading.Thread(target=client)
        thread.start()
        for _ in range(count):
            server.handle_request()                   # the server stays on THIS thread (SQLite rule)
        thread.join(10)
        server.server_close()
        return results

    def test_a_real_request_is_answered_with_safety_headers(self):
        (status, headers, body), = self.fetch_from_real_server("/api/overview")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["overview"]["members"], 20)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def post_to_real_server(self, path, data, headers):
        server = self.web.make_server(0)
        result = []

        def client():
            request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", json.dumps(data).encode(),
                                             headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=10) as r:
                    result.append((r.status, json.loads(r.read())))
            except urllib.error.HTTPError as error:
                result.append((error.code, json.loads(error.read())))

        thread = threading.Thread(target=client)
        thread.start()
        server.handle_request()
        thread.join(10)
        server.server_close()
        return result[0]

    def test_security_headers_and_content_policy(self):
        (status, headers, body), = self.fetch_from_real_server("/")
        policy = headers["Content-Security-Policy"]
        for part in ("default-src 'self'", "script-src 'self'", "connect-src 'self'", "frame-ancestors 'none'"):
            self.assertIn(part, policy)
        self.assertNotIn("http", policy.replace("http", "", 0))        # no outside address is allowed
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")

    def test_a_real_write_needs_the_token(self):
        good = {"member_id": 77, "date": "2015-06-01", "items": [{"name": "tea"}]}
        headers = {"Content-Type": "application/json"}
        self.assertEqual(self.post_to_real_server("/api/basket/add", good, headers)[0], 403)
        self.assertEqual(self.post_to_real_server("/api/basket/add", good, {**headers, "X-CSRF-Token": self.web.token})[0], 200)
        self.assertEqual(self.post_to_real_server("/api/basket/add", good, {**headers, "X-CSRF-Token": self.web.token,
                                                                        "Origin": "http://evil.example"})[0], 403)

    def test_many_requests_at_once_are_all_answered(self):
        """Regression: the page sends ~7 requests at once; the default queue of 5 refused some."""
        server = self.web.make_server(0)
        results = []

        def client():
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/overview", timeout=20) as r:
                    results.append(r.status)
            except Exception as error:                      # a refused connection would land here
                results.append(repr(error))

        threads = [threading.Thread(target=client) for _ in range(30)]
        for thread in threads:
            thread.start()
        for _ in threads:
            server.handle_request()
        for thread in threads:
            thread.join(20)
        server.server_close()
        self.assertEqual(results, [200] * 30)

    def test_the_server_only_listens_on_this_computer(self):
        server = self.web.make_server(0)
        try:
            self.assertEqual(server.server_address[0], "127.0.0.1")
        finally:
            server.server_close()

    def test_an_error_is_returned_as_an_http_error(self):
        (status, _, body), = self.fetch_from_real_server("/api/recommend?item=unicorn")
        self.assertEqual(status, 400)
        self.assertIn("unicorn", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
