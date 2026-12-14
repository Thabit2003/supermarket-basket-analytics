"""
web_frontend.py

A browser front end for the system (an alternative to the text menu).

HOW IT WORKS (plain language)
    Python starts a tiny web server on YOUR OWN computer (address 127.0.0.1,
    which other computers cannot reach). The browser loads one page
    (web/index.html). The page asks the server for data by visiting addresses
    such as /api/overview or /api/recommend?item=whole milk. The server calls
    the SAME classes the text menu uses (BasketAnalytics, GraphAlgorithms,
    QueryRunner, VisualisationService) and sends back the answer as JSON, a
    plain-text format that JavaScript in the page can read.

    So there is no new logic here: this class only translates between web
    requests and the classes we already built and tested.

DESIGN CHOICES
    - Standard library only (http.server), so nothing extra to install.
    - Reading is open; WRITING is locked down. A page in a browser can be
      attacked in ways a keyboard cannot: another website you have open could try
      to send requests to this server through your browser (CSRF), or trick the
      browser into talking to it under another name (DNS rebinding). So every
      change must (1) be a POST, (2) carry a secret token that only pages loaded
      from THIS server can read, (3) be sent as JSON (which browsers refuse to send
      across sites without permission), and (4) come from a Host/Origin that is
      this computer. Writing can be switched off completely (read-only mode).
    - handle() takes a path and returns (status, content type, bytes) and does
      no network work, so it can be tested without starting a server.
    - Chart files are only ever served by name from the visualiser's own list,
      never by a file path the browser supplies (prevents path traversal).
    - Page text is inserted with textContent, never innerHTML, so item names
      from the data can never be run as code (prevents script injection).

Note for the report: this front end was written with AI assistance and then
read, tested and checked by the author.
"""

import hmac
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np

from src.basket_analytics import AnalyticsError
from src.basket_repository import RepositoryError
from src.chat_assistant import ChatAssistant
from src.churn_monitor import ChurnError, ChurnMonitor
from src.customer_segmenter import CustomerSegmenter, SegmentError
from src.demand_forecaster import DemandForecaster, ForecastError
from src.graph_algorithms import GraphAlgorithms
from src.item_graph import GraphError, ItemGraph
from src.member_masker import MemberMasker
from src.query_runner import QueryError, QueryRunner
from src.recommender_evaluator import EvaluationError, RecommenderEvaluator

HOST = "127.0.0.1"          # this computer only
PAGE = os.path.join("web", "index.html")
# The only other files the browser may ask for. A fixed list, never a path from the browser.
STATIC_FILES = {
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
    **{f"/static/{name}": (name, "text/javascript; charset=utf-8")
       for name in ("app.js", "core.js", "ui.js", "charts.js", "pages.js", "tools.js", "chat.js", "insights.js")},
}
MAX_ROWS = 100
EXPORT_ROWS = 50000          # the most baskets one search may return, so a CSV download can hold every match
MAX_BODY = 65536                       # a basket edit is tiny; anything bigger is refused
LOCAL_NAMES = {"127.0.0.1", "localhost", "[::1]"}


class _LocalServer(HTTPServer):
    """HTTPServer with a longer waiting line.

    The page asks for about seven things at once when it opens. Requests are answered one at a
    time (on purpose, see make_server), and Python's default waiting line holds only five, so
    the extra connections were REFUSED. A longer line lets them wait their turn.
    """
    request_queue_size = 128


class WebFrontend:
    """Turns web addresses into calls on the analytics classes."""

    def __init__(self, analytics, repository, query_runner, visualiser, graph_provider,
                 logger=None, editable=True, masker=None):
        self.analytics = analytics
        self.repository = repository
        self.query_runner = query_runner
        self.visualiser = visualiser
        self.graph_provider = graph_provider
        self.logger = logger         # optional ActivityLogger: every change is written to the log
        self.editable = editable     # False = read-only mode: every write is refused
        # In read-only mode member numbers leave the server masked ("***808"). Admin mode shows them in full.
        self.masker = masker or MemberMasker(hidden=not editable)
        self.token = secrets.token_hex(16)   # the secret a page needs to prove it came from us
        self._graph = None           # built the first time it is needed, then reused
        self._range_graphs = {}      # graphs for a chosen date range, built on first use: (start, end) -> graph
        self._suggestion_tests = {}  # hold-out test results (it takes a few seconds): (start, end) -> result
        self.assistant = ChatAssistant(analytics, repository, self._get_graph, self.masker)
        self.forecaster = DemandForecaster(repository)
        self.segmenter = CustomerSegmenter(repository)
        self.churn = ChurnMonitor(repository)

        # address -> method that answers it
        self.routes = {
            "/api/overview": self.api_overview,
            "/api/items": self.api_items,
            "/api/top_items": self.api_top_items,
            "/api/monthly": self.api_monthly,
            "/api/basket_sizes": self.api_basket_sizes,
            "/api/members": self.api_members,
            "/api/pairs": self.api_pairs,
            "/api/recommend": self.api_recommend,
            "/api/suggestion_test": self.api_suggestion_test,
            "/api/search": self.api_search,
            "/api/sql": self.api_sql,
            "/api/sql_examples": self.api_sql_examples,
            "/api/sql_schema": self.api_sql_schema,
            "/api/charts": self.api_charts,
            "/api/categories": self.api_categories,
            "/api/category_lift": self.api_category_lift,
            "/api/daily": self.api_daily,
            "/api/repeat_items": self.api_repeat_items,
            "/api/network": self.api_network,
            "/api/session": self.api_session,
            "/api/basket": self.api_basket,
            "/api/item": self.api_item,
            "/api/log": self.api_log,
            "/api/chat": self.api_chat,
            "/api/forecast": self.api_forecast,
            "/api/forecast_items": self.api_forecast_items,
            "/api/segments": self.api_segments,
            "/api/segment_member": self.api_segment_member,
            "/api/churn": self.api_churn,
            "/api/churn_check": self.api_churn_check,
        }

        # writes: address -> (method, what the log line says)
        self.writes = {
            "/api/basket/add": (self.write_add_basket, "ADD_BASKET"),
            "/api/basket/delete": (self.write_delete_basket, "DELETE_BASKET"),
            "/api/basket/date": (self.write_date, "UPDATE_DATE"),
            "/api/basket/item/add": (self.write_add_item, "ADD_ITEM"),
            "/api/basket/item/quantity": (self.write_quantity, "UPDATE_QUANTITY"),
            "/api/basket/item/remove": (self.write_remove_item, "REMOVE_ITEM"),
            "/api/basket/item/replace": (self.write_replace_item, "REPLACE_ITEM"),
        }

    # ------------------------------------------------------------------
    # The one entry point: path in, response out
    # ------------------------------------------------------------------
    def handle(self, url, method="GET", body=b"", headers=None):
        """Answer one request. Returns (status code, content type, bytes).

        headers is None when a test calls this directly; the real server always
        passes the browser's headers, and then the Host/Origin checks apply.
        """
        parsed = urlparse(url)
        path = parsed.path
        params = {key: values[0] for key, values in parse_qs(parsed.query).items()}

        if headers is not None:
            headers = {key.lower(): value for key, value in headers.items()}
            refusal = self._check_origin(headers)
            if refusal:
                return refusal
        if method == "POST":
            return self._post(path, body, headers)
        if method != "GET":
            return self._json(405, {"error": "Method not allowed."})

        if path in ("/", "/index.html"):
            return self._file(PAGE, "text/html; charset=utf-8")
        if path in STATIC_FILES:
            name, content_type = STATIC_FILES[path]
            return self._file(os.path.join("web", name), content_type)
        if path == "/chart":
            return self._chart(params.get("name", ""))
        if path in self.routes:
            return self._run(self.routes[path], params)
        return self._json(404, {"error": "Not found."})

    def _run(self, method, argument):
        """Call an answer and turn the usual problems into clear JSON errors."""
        try:
            return self._json(200, self.masker.hide_in(method(argument)))
        except (AnalyticsError, GraphError, QueryError, RepositoryError, ForecastError,
                SegmentError, ChurnError, EvaluationError, ValueError) as error:
            return self._json(400, {"error": str(error)})
        except Exception:                      # a bug: do not leak details to the page
            return self._json(500, {"error": "Something went wrong on the server."})

    # ------------------------------------------------------------------
    # Safety checks for requests that come from a real browser
    # ------------------------------------------------------------------
    @staticmethod
    def _host_name(value):
        """'127.0.0.1:8000' -> '127.0.0.1'; 'http://localhost:8000' -> 'localhost'."""
        value = value.split("://", 1)[-1].split("/", 1)[0]
        return value.rsplit(":", 1)[0] if not value.endswith("]") and ":" in value else value

    def _check_origin(self, headers):
        """Refuse a request that is not addressed to, or sent from, this computer."""
        host = headers.get("host", "")
        if self._host_name(host) not in LOCAL_NAMES:       # DNS-rebinding defence
            return self._json(403, {"error": "Requests must be made to this computer."})
        origin = headers.get("origin")
        if origin is not None and self._host_name(origin) not in LOCAL_NAMES:   # cross-site defence
            return self._json(403, {"error": "Cross-site requests are not allowed."})
        return None

    def _post(self, path, body, headers):
        if path not in self.writes:
            return self._json(404, {"error": "Not found."})
        if not self.editable:
            return self._json(403, {"error": "This server is in read-only mode."})
        if headers is not None:                   # a real browser request: prove it is our own page
            given = headers.get("x-csrf-token", "")
            if not hmac.compare_digest(given.encode(), self.token.encode()):
                return self._json(403, {"error": "Missing or wrong security token. Reload the page."})
            if not headers.get("content-type", "").lower().startswith("application/json"):
                return self._json(415, {"error": "Send JSON."})
        if len(body) > MAX_BODY:
            return self._json(413, {"error": "That request is too large."})
        try:
            data = json.loads(body.decode("utf-8")) if body else {}
        except (ValueError, UnicodeDecodeError):
            return self._json(400, {"error": "The request was not valid JSON."})
        if not isinstance(data, dict):
            return self._json(400, {"error": "The request must be a JSON object."})
        method, action = self.writes[path]
        status, content_type, payload = self._run(method, data)
        if status == 200:
            self._graph = None                    # the data changed, so the cached graphs are out of date
            self._range_graphs = {}
            self._suggestion_tests = {}
            if self.logger:
                self.logger.log(action, json.dumps(data, sort_keys=True)[:300] + " (web)")
        return status, content_type, payload

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _json(status, data):
        def convert(value):                        # numpy numbers are not JSON-ready
            if isinstance(value, np.generic):
                return value.item()
            raise TypeError(f"cannot send {type(value)}")
        text = json.dumps(data, default=convert, allow_nan=False)
        return status, "application/json; charset=utf-8", text.encode("utf-8")

    @staticmethod
    def _file(path, content_type):
        try:
            with open(path, "rb") as file:
                return 200, content_type, file.read()
        except OSError:
            return 404, "application/json", b'{"error": "File not found."}'

    @staticmethod
    def _table(frame):
        """A pandas table as a list of dictionaries, with missing values as null."""
        return frame.astype(object).where(frame.notna(), None).to_dict("records")

    @staticmethod
    def _whole_number(params, name, default, low=1, high=MAX_ROWS):
        text = params.get(name, "")
        if text == "":
            return default
        try:
            value = int(text)
        except ValueError:
            raise ValueError(f"{name} must be a whole number.")
        if not low <= value <= high:
            raise ValueError(f"{name} must be between {low} and {high}.")
        return value

    @staticmethod
    def _decimal(params, name, default, low, high):
        text = params.get(name, "")
        if text == "":
            return default
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f"{name} must be a number.")
        if not low <= value <= high:      # also rejects nan, which fails every comparison
            raise ValueError(f"{name} must be between {low} and {high}.")
        return value

    @staticmethod
    def _field_int(data, name):
        value = data.get(name)
        if isinstance(value, bool) or not (isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit())):
            raise ValueError(f"{name} must be a whole number.")
        return int(value)

    @staticmethod
    def _field_text(data, name):
        value = data.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} is required.")
        return value.strip()

    @staticmethod
    def _date(params, name):
        return params.get(name) or None

    def _get_graph(self):
        if self._graph is None:
            self._graph = self.graph_provider()
        return self._graph

    def _graph_for(self, params):
        """The item graph for the date range in the request (the whole data when there is none).

        A graph is built from the baskets inside the range, so every count, lift and recommendation
        describes that period only. Graphs are kept for next time, and dropped when the data changes.
        """
        start, end = self._range(params)
        if not start and not end:
            return self._get_graph(), False
        key = (start, end)
        if key not in self._range_graphs:
            baskets = self.repository.search_baskets(start_date=start, end_date=end)
            self._range_graphs[key] = ItemGraph.from_baskets([b["items"] for b in baskets])
        return self._range_graphs[key], True

    @staticmethod
    def _bought_in_range(graph, name, ranged):
        """In a date range an item may simply not have been bought: say so, instead of 'not in the graph'."""
        if ranged and not graph.has_item(name):
            raise ValueError(f"'{name}' was not bought in this date range.")

    # ------------------------------------------------------------------
    # Answers
    # ------------------------------------------------------------------
    def _range(self, params):
        """The optional date range (start, end) that every dashboard filter shares."""
        return self._date(params, "start"), self._date(params, "end")

    def api_overview(self, params):
        start, end = self._range(params)
        return {"overview": self.analytics.overview(start, end),
                "basket_sizes": self.analytics.basket_size_stats(start, end),
                "repeat": self.analytics.repeat_customer_summary(start, end)}

    def api_items(self, params):
        table = self.analytics.item_frequency()
        return [str(name) for name in table["item"]]

    def api_top_items(self, params):
        n = self._whole_number(params, "n", 10)
        start, end = self._range(params)
        return {"top": self._table(self.analytics.top_items(n, start, end)),
                "least": self._table(self.analytics.least_items(n, start, end))}

    def api_monthly(self, params):
        return self._table(self.analytics.monthly_activity(*self._range(params)))

    def api_basket_sizes(self, params):
        return self._table(self.analytics.basket_size_distribution(*self._range(params)))

    def api_members(self, params):
        return self._table(self.analytics.top_members(self._whole_number(params, "n", 10),
                                                      *self._range(params)))

    def api_pairs(self, params):
        n = self._whole_number(params, "n", 10)
        by = params.get("by", "together")
        if by not in ("together", "lift"):
            raise ValueError("by must be 'together' or 'lift'.")
        minimum = self._whole_number(params, "min_together", 20, 1, 100000)
        start, end = self._range(params)
        return self._table(self.analytics.top_pairs(n, minimum, start, end, sort_by=by))

    def api_recommend(self, params):
        item = params.get("item", "").strip().lower()
        k = self._whole_number(params, "k", 5, 1, 50)
        by = params.get("by", "lift")
        minimum = self._whole_number(params, "min_together", 10, 1, 100000)
        graph, ranged = self._graph_for(params)
        self._bought_in_range(graph, item, ranged)
        algorithms = GraphAlgorithms(graph)
        return {"direct": algorithms.recommend(item, k, by, minimum),
                "indirect": algorithms.two_hop_recommendations(item, k)}

    def api_suggestion_test(self, params):
        """Hold-out test of the 'bought together' suggestions. Slow, so each period is run once."""
        key = (self._date(params, "start"), self._date(params, "end"))
        if key not in self._suggestion_tests:
            evaluator = RecommenderEvaluator(self.repository, min_together=10)
            self._suggestion_tests[key] = evaluator.evaluate(start_date=key[0], end_date=key[1])
        return self._suggestion_tests[key]

    def api_search(self, params):
        member = params.get("member")
        if member and self.masker.hidden:
            raise ValueError("Searching by member number is switched off in read-only mode.")
        rows = self.repository.search_baskets(
            member_id=int(member) if member else None,
            item_name=params.get("item") or None,
            start_date=self._date(params, "start"),
            end_date=self._date(params, "end"),
            min_size=self._whole_number(params, "min_size", None, 1, 1000),
            limit=self._whole_number(params, "limit", 50, 1, EXPORT_ROWS))
        return rows

    def api_sql(self, params):
        table, cut_short = self.query_runner.run(params.get("q", ""))
        return {"columns": list(table.columns), "rows": self._table(table),
                "cut_short": cut_short, "max_rows": QueryRunner.MAX_ROWS}

    def api_sql_examples(self, params):
        return [{"title": title, "sql": sql} for title, sql in self.query_runner.examples()]

    def api_sql_schema(self, params):
        """The tables and columns, so someone who knows SQL can write a query without our code."""
        return self.query_runner.schema()

    def api_categories(self, params):
        return self._table(self.analytics.category_frequency(*self._range(params)))

    def api_category_lift(self, params):
        return self._table(self.analytics.category_pair_lift(*self._range(params)))

    def api_daily(self, params):
        return self._table(self.analytics.daily_activity(*self._range(params)))

    def api_repeat_items(self, params):
        start, end = self._range(params)
        minimum = self._whole_number(params, "min_buyers", 30, 1, 100000)
        return self._table(self.analytics.repeat_items(self._whole_number(params, "n", 10), minimum, start, end))

    def api_network(self, params):
        """A small graph for the browser to draw.

        Either ?item=tea  -> that item plus its k strongest partners, or
               ?items=a|b|c -> exactly those items.
        Edges are every pair among the chosen items seen together at least
        min_together times. Whole-dataset figures: a date filter would make the
        graph differ from the one the algorithms use.
        """
        graph, ranged = self._graph_for(params)
        minimum = self._whole_number(params, "min_together", 5, 1, 100000)
        min_lift = self._decimal(params, "min_lift", 0, 0, 20)
        if params.get("items"):
            names = [n.strip().lower() for n in params["items"].split("|") if n.strip()]
            if not 1 <= len(names) <= 40:
                raise ValueError("items must hold between 1 and 40 names.")
            centre = None
        else:
            centre = params.get("item", "").strip().lower()
            self._bought_in_range(graph, centre, ranged)
            k = self._whole_number(params, "k", 12, 1, 40)
            by = params.get("by", "lift")
            if by not in ("together", "lift"):
                raise ValueError("by must be 'together' or 'lift'.")
            partners = GraphAlgorithms(graph).recommend(centre, k, by, minimum)
            names = [centre] + [p["item"] for p in partners]
        for name in names:
            graph.require_item(name)

        nodes = [{"id": n, "baskets": graph.item_count(n), "centre": n == centre} for n in names]
        edges = []
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                together = graph.weight(a, b)
                lift = graph.lift(a, b)
                if together >= minimum and lift >= min_lift:
                    edges.append({"a": a, "b": b, "together": together, "lift": round(lift, 2)})
        return {"nodes": nodes, "edges": edges}

    def api_session(self, params):
        """Tells the page whether it may edit, and gives it the secret token for writing."""
        return {"editable": self.editable, "token": self.token if self.editable else "",
                "members_hidden": self.masker.hidden}

    def api_basket(self, params):
        transaction_id = self._whole_number(params, "id", None, 1, 10**9)
        basket = self.repository.get_basket(transaction_id)
        if basket is None:
            raise ValueError("There is no basket with that number.")
        basket["quantities"] = self.repository.item_quantities(transaction_id)
        return basket

    def api_item(self, params):
        """Everything the Explore page shows about one item: size, rank and its month-by-month pattern."""
        name = params.get("name", "").strip().lower()
        start, end = self._range(params)
        if name not in [str(n) for n in self.analytics.item_frequency()["item"]]:
            raise ValueError(f"There is no item called '{name}'.")
        rows = self._table(self.analytics.item_frequency(start, end))        # ranked within the chosen period
        match = next((row for row in rows if row["item"] == name), None)
        if match is None:
            raise ValueError(f"'{name}' was not bought in this date range.")
        per_month = {}
        for basket in self.repository.search_baskets(item_name=name, start_date=start, end_date=end):
            month = basket["purchase_date"][:7]
            per_month[month] = per_month.get(month, 0) + 1
        months = [row["month"] for row in self._table(self.analytics.monthly_activity(start, end))]
        match["baskets_in_range"] = self.analytics.overview(start, end)["baskets"]
        match["rank"] = 1 + sum(1 for row in rows if row["baskets"] > match["baskets"])
        match["of"] = len(rows)
        match["monthly"] = [{"month": m, "baskets": per_month.get(m, 0)} for m in months]
        return match

    def api_chat(self, params):
        """Answer a plain-English question. It only reads data, so it is a GET like the other readers."""
        return self.assistant.ask(params.get("q", ""), params.get("last_item") or None)

    # ------------------------------------------------------------------
    # Analysis pages added after the first version
    # ------------------------------------------------------------------
    def api_forecast(self, params):
        item = params.get("item", "").strip().lower() or None
        return self.forecaster.forecast(item, self._whole_number(params, "months", 3, 1, 12),
                                        self._whole_number(params, "holdout", 6, 2, 12))

    def api_forecast_items(self, params):
        return self.forecaster.forecast_items(self._whole_number(params, "top", 20, 1, 200))

    def api_segments(self, params):
        k = self._whole_number(params, "k", 4, 2, 8)
        result = self.segmenter.segment(k)
        # the scatter plot only needs three numbers per member; leave the rest out to keep the answer small
        result["points"] = [[m["recency_days"], m["baskets"], m["avg_basket_size"], m["segment"]]
                            for m in result.pop("member_segments")]
        result["elbow"] = self.segmenter.elbow_curve()
        return result

    def api_segment_member(self, params):
        if self.masker.hidden:
            raise ValueError("Looking up one member is switched off in read-only mode.")
        return self.segmenter.segment_of(self._whole_number(params, "member", 0, 1, 10**9),
                                         self._whole_number(params, "k", 4, 2, 8))

    def api_churn(self, params):
        result = self.churn.assess(self._date(params, "as_of"), self._whole_number(params, "min_visits", 3, 2, 50))
        status = params.get("status", "")
        n = self._whole_number(params, "n", 25, 1, MAX_ROWS)
        rows = [r for r in result["rows"] if not status or r["status"] == status]
        return {"as_of": result["as_of"], "members_assessed": result["members_assessed"],
                "counts": result["counts"], "matching": len(rows), "rows": rows[:n]}

    def api_churn_check(self, params):
        return self.churn.evaluate(self._date(params, "as_of") or "2015-06-30",
                                   self._whole_number(params, "horizon", 180, 7, 720),
                                   self._whole_number(params, "min_visits", 3, 2, 50))

    def api_log(self, params):
        count = self._whole_number(params, "n", 15, 1, 200)
        lines = self.logger.read_last(count) if self.logger else []
        return [self.masker.hide_in_text(line) for line in lines]

    # ------------------------------------------------------------------
    # Writes (all go through BasketRepository, which validates everything again)
    # ------------------------------------------------------------------
    def _basket_after(self, transaction_id):
        basket = self.repository.get_basket(transaction_id)
        if basket is not None:
            basket["quantities"] = self.repository.item_quantities(transaction_id)
        return {"ok": True, "basket": basket}

    def write_add_basket(self, data):
        items = data.get("items")
        if not isinstance(items, list) or not items or len(items) > 50:
            raise ValueError("items must be a list of 1 to 50 items.")
        names, quantities = [], {}
        for entry in items:
            if not isinstance(entry, dict):
                raise ValueError("Each item needs a name and a quantity.")
            name = self._field_text(entry, "name").lower()
            names.append(name)
            quantities[name] = self._field_int(entry, "quantity") if "quantity" in entry else 1
        new_id = self.repository.add_basket(self._field_int(data, "member_id"),
                                            self._field_text(data, "date"), names, quantities)
        return self._basket_after(new_id)

    def write_delete_basket(self, data):
        self.repository.delete_basket(self._field_int(data, "transaction_id"))
        return {"ok": True, "basket": None}

    def write_date(self, data):
        tid = self._field_int(data, "transaction_id")
        self.repository.update_basket_date(tid, self._field_text(data, "date"))
        return self._basket_after(tid)

    def write_add_item(self, data):
        tid = self._field_int(data, "transaction_id")
        quantity = self._field_int(data, "quantity") if "quantity" in data else 1
        self.repository.add_item_to_basket(tid, self._field_text(data, "item"), quantity)
        return self._basket_after(tid)

    def write_quantity(self, data):
        tid = self._field_int(data, "transaction_id")
        self.repository.update_item_quantity(tid, self._field_text(data, "item"), self._field_int(data, "quantity"))
        return self._basket_after(tid)

    def write_remove_item(self, data):
        tid = self._field_int(data, "transaction_id")
        deleted = self.repository.remove_item_from_basket(tid, self._field_text(data, "item"))
        return {"ok": True, "basket_deleted": bool(deleted), "basket": None if deleted else self._basket_after(tid)["basket"]}

    def write_replace_item(self, data):
        tid = self._field_int(data, "transaction_id")
        self.repository.replace_item_in_basket(tid, self._field_text(data, "old_item"), self._field_text(data, "new_item"))
        return self._basket_after(tid)

    def api_charts(self, params):
        return [{"label": label, "name": method} for label, method in self.visualiser.CHARTS]

    def _chart(self, name):
        allowed = [method for _, method in self.visualiser.CHARTS]
        if name not in allowed:                    # only names from our own list, never a path
            return self._json(404, {"error": "No such chart."})
        try:
            path = getattr(self.visualiser, name)()
        except Exception:
            return self._json(500, {"error": "The chart could not be drawn."})
        return self._file(path, "image/png")

    # ------------------------------------------------------------------
    # The server
    # ------------------------------------------------------------------
    def make_server(self, port=8000):
        """Create (but do not start) the web server. Port 0 means "any free port"."""
        frontend = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, method):
                length = self.headers.get("Content-Length", "0")
                size = int(length) if length.isdigit() else 0
                body = self.rfile.read(size) if 0 < size <= MAX_BODY else b""
                if size > MAX_BODY:                        # do not even read a huge body
                    status, content_type, payload = frontend._json(413, {"error": "That request is too large."})
                else:
                    status, content_type, payload = frontend.handle(self.path, method, body, dict(self.headers))
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                # The page may only load its own files and talk to this server: nothing from the internet.
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                                 "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self):
                self._answer("GET")

            def do_POST(self):
                self._answer("POST")

            def do_PUT(self):
                self._answer("PUT")

            def do_DELETE(self):
                self._answer("DELETE")

            def do_OPTIONS(self):          # no CORS: other sites get no permission to do anything
                self._answer("OPTIONS")

            def log_message(self, format, *args):      # keep the terminal quiet
                pass

        # A plain HTTPServer answers one request at a time on THIS thread. That is
        # deliberate: an SQLite connection may only be used by the thread that made it.
        return _LocalServer((HOST, port), Handler)

    def serve(self, port=8000, output_function=print):
        """Run until the user presses Ctrl+C."""
        server = self.make_server(port)
        output_function(f"Open http://{HOST}:{port} in your browser. Press Ctrl+C to stop.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            output_function("Stopped.")
        finally:
            server.server_close()
