"""
user_interface.py

The command-line menu, and the only class that talks to the person at the keyboard.

It does no calculating of its own. For each choice it asks for what it needs and checks it, calls
the class that does the work, then prints the result and writes a line to the activity log.

Every other class refuses bad input with its own kind of error, so the menu catches those,
prints a plain message and carries on: a bad value cannot crash the program.

The input and output functions are passed in. Normally they are input() and print(), but a test
can pass in a script of answers.
"""

from datetime import datetime

import pandas as pd

from src.basket_analytics import AnalyticsError
from src.basket_repository import RepositoryError
from src.database_manager import DatabaseError
from src.dataset_exporter import DatasetError
from src.graph_algorithms import GraphAlgorithms
from src.item_graph import GraphError, ItemGraph
from src.query_runner import QueryError
from src.recommender_evaluator import EvaluationError, RecommenderEvaluator
from src.report_exporter import ExportError

# Every kind of error the menu knows how to report politely.
KNOWN_ERRORS = (RepositoryError, AnalyticsError, GraphError, DatabaseError,
                QueryError, ExportError, EvaluationError, DatasetError)


class UserInterface:
    """A text menu for the whole system."""

    def __init__(self, repository, analytics, query_runner, exporter, logger,
                 config, refresh_function, input_function=input,
                 output_function=print, visualiser=None, dataset_exporter=None):
        self.repository = repository
        self.analytics = analytics
        self.query_runner = query_runner
        self.exporter = exporter
        self.logger = logger
        self.config = config
        self.refresh_function = refresh_function   # rebuilds the database from the CSV
        self.visualiser = visualiser               # draws the charts (optional)
        self.dataset_exporter = dataset_exporter   # writes the machine-learning files (optional)
        self.read = input_function
        self.write = output_function
        self._graph = None   # the item graph is built the first time it is needed

    # ==================================================================
    # Small input helpers (every question goes through these)
    # ==================================================================
    def _ask(self, prompt):
        """Ask a question and return the answer without surrounding spaces."""
        return self.read(prompt).strip()

    def _ask_int(self, prompt, default=None, minimum=1, optional=False):
        """Ask for a whole number, repeating until the answer is valid.

        default  : used if the user just presses Enter
        optional : if True, pressing Enter gives None
        """
        while True:
            text = self._ask(prompt)
            if text == "":
                if default is not None:
                    return default
                if optional:
                    return None
            try:
                number = int(text)
            except ValueError:
                self.write("Please type a whole number.")
                continue
            if number < minimum:
                self.write(f"The number must be {minimum} or more.")
                continue
            return number

    def _ask_date(self, prompt, optional=True):
        """Ask for a date as YYYY-MM-DD. Enter skips it when optional."""
        while True:
            text = self._ask(prompt)
            if text == "" and optional:
                return None
            try:
                return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
            except ValueError:
                self.write("Please type a date like 2015-07-21.")

    def _ask_period(self):
        """Ask for an optional date range. Returns (start, end), either may be None."""
        self.write("Limit to a period? Press Enter to skip either date.")
        start = self._ask_date("  From (YYYY-MM-DD): ")
        end = self._ask_date("  To   (YYYY-MM-DD): ")
        if start is not None and end is not None and start > end:
            self.write("The start date is after the end date, so the dates were swapped.")
            start, end = end, start
        return start, end

    def _confirm(self, prompt):
        """Ask a yes/no question. Anything except y or yes means no."""
        return self._ask(prompt + " (y/N): ").lower() in ("y", "yes")

    # ==================================================================
    # Showing results
    # ==================================================================
    def _show_table(self, table, export_name, note=""):
        """Print a table, then offer to save it as a CSV file."""
        if table.empty:
            self.write("No results.")
            return
        self.write(table.to_string(index=False))
        if note:
            self.write(note)
        if self._confirm("Export this table to a CSV file?"):
            path = self.exporter.export_table(table, export_name)
            self.write(f"Saved to {path}")
            self.logger.log("EXPORT", path)

    def _show_basket(self, basket):
        """Print one basket on one line."""
        items = ", ".join(basket["items"])
        self.write(f"  #{basket['transaction_id']:<6} member {basket['member_id']:<5} "
                   f"{basket['purchase_date']}  {basket['basket_size']} item(s), "
                   f"{basket['units']} unit(s): {items}")

    def _filter_text(self, **filters):
        """Turn filters into text for the log, leaving out the unused ones."""
        parts = [f"{key}={value}" for key, value in filters.items() if value is not None]
        return " ".join(parts) if parts else "no filters"

    # ==================================================================
    # The menus
    # ==================================================================
    def _run_menu(self, title, options, zero_label="Back", log_choices=False):
        """Show a menu and run the chosen option, until the user picks 0.

        options is a list of (label, handler) pairs, numbered from 1.
        Option 0 leaves the menu (it says "Back", or "Exit" on the main menu).
        """
        while True:
            self.write("")
            self.write(f"=== {title} ===")
            for number, (label, _) in enumerate(options, start=1):
                self.write(f"{number:>2}. {label}")
            self.write(f" 0. {zero_label}")
            choice = self._ask("Choose an option: ")

            if choice == "0":
                return
            if not choice.isdigit() or not 1 <= int(choice) <= len(options):
                self.write("That is not one of the options. Please try again.")
                continue

            label, handler = options[int(choice) - 1]
            if log_choices:
                self.logger.log("MENU", label)
            self._run_action(label, handler)

    def _run_action(self, label, handler):
        """Run one menu action. Known errors are shown, never allowed to crash."""
        try:
            handler()
        except KNOWN_ERRORS as error:
            self.write(f"Error: {error}")
            self.logger.log("ERROR", f"{label}: {error}")

    def run(self):
        """The main loop. Returns when the user chooses Exit."""
        self.logger.log("START", "program started")
        self.write("Supermarket Basket Data Management and AI-Ready Analytics System")
        options = [
            ("Dataset overview", self.show_overview),
            ("Item popularity", self.item_menu),
            ("Members and activity over time", self.member_menu),
            ("Basket sizes and repeat purchases", self.basket_menu),
            ("Search and filter baskets", self.search_baskets),
            ("Add, change or delete a basket", self.manage_menu),
            ("Item relationships (pairs, recommendations, hidden links)", self.graph_menu),
            ("Run an SQL query", self.sql_menu),
            ("Refresh data (reload the CSV, clean it, rebuild the database)", self.refresh),
            ("Recent activity log", self.show_log),
        ]
        if self.visualiser is not None:
            options.insert(8, ("Charts", self.chart_menu))
        if self.dataset_exporter is not None:
            refresh_at = next(i for i, (label, _) in enumerate(options) if label.startswith("Refresh data"))
            options.insert(refresh_at, ("Export data for machine learning", self.export_dataset))

        try:
            self._run_menu("MAIN MENU", options, zero_label="Exit", log_choices=True)
        except (EOFError, KeyboardInterrupt):
            self.write("")   # input ended (Ctrl+D / Ctrl+C): leave quietly
        self.logger.log("EXIT", "program closed")
        self.write("Goodbye.")

    # ==================================================================
    # Overview
    # ==================================================================
    def show_overview(self):
        start, end = self._ask_period()
        o = self.analytics.overview(start, end)
        self.write("")
        self.write(f"  Baskets (transactions):   {o['baskets']}")
        self.write(f"  Members:                  {o['members']}")
        self.write(f"  Different items:          {o['items']}")
        self.write(f"  Basket lines (records):   {o['records']}")
        self.write(f"  Units (with quantities):  {o['units']}")
        self.write(f"  First / last date:        {o['first_date']} / {o['last_date']}")
        self.write(f"  Average basket size:      {o['avg_basket_size']} items")
        self.write(f"  Average baskets/member:   {o['avg_baskets_per_member']}")
        self.logger.log("OVERVIEW", self._filter_text(start=start, end=end))

    # ==================================================================
    # Items
    # ==================================================================
    def item_menu(self):
        self._run_menu("ITEM POPULARITY", [
            ("Most frequently bought items", self.top_items),
            ("Least frequently bought items", self.least_items),
            ("Purchases by category", self.categories),
        ])

    def _ask_top_n(self):
        default = self.config.get("top_n")
        return self._ask_int(f"How many? [{default}]: ", default=default)

    def top_items(self):
        n = self._ask_top_n()
        start, end = self._ask_period()
        table = self.analytics.top_items(n, start, end)
        self._show_table(table, "top_items")
        self.logger.log("TOP_ITEMS", self._filter_text(n=n, start=start, end=end))

    def least_items(self):
        n = self._ask_top_n()
        start, end = self._ask_period()
        table = self.analytics.least_items(n, start, end)
        self._show_table(table, "least_items")
        self.logger.log("LEAST_ITEMS", self._filter_text(n=n, start=start, end=end))

    def categories(self):
        start, end = self._ask_period()
        table = self.analytics.category_frequency(start, end)
        self._show_table(table, "categories")
        self.logger.log("CATEGORIES", self._filter_text(start=start, end=end))

    # ==================================================================
    # Members and time
    # ==================================================================
    def member_menu(self):
        self._run_menu("MEMBERS AND ACTIVITY OVER TIME", [
            ("Most active members", self.top_members),
            ("Activity by month", self.monthly),
        ])

    def top_members(self):
        n = self._ask_top_n()
        start, end = self._ask_period()
        table = self.analytics.top_members(n, start, end)
        self._show_table(table, "top_members")
        self.logger.log("TOP_MEMBERS", self._filter_text(n=n, start=start, end=end))

    def monthly(self):
        start, end = self._ask_period()
        table = self.analytics.monthly_activity(start, end)
        self._show_table(table, "monthly_activity")
        self.logger.log("MONTHLY", self._filter_text(start=start, end=end))

    # ==================================================================
    # Basket sizes and repeat purchases
    # ==================================================================
    def basket_menu(self):
        self._run_menu("BASKET SIZES AND REPEAT PURCHASES", [
            ("Basket size distribution", self.basket_sizes),
            ("Repeat customers (how many come back, and how often)", self.repeat_customers),
            ("Items that members buy again", self.repeat_items),
        ])

    def basket_sizes(self):
        start, end = self._ask_period()
        table = self.analytics.basket_size_distribution(start, end)
        stats = self.analytics.basket_size_stats(start, end)
        note = (f"Mean {stats['mean']}, median {stats['median']}, most common "
                f"{stats['most_common']}, smallest {stats['smallest']}, largest {stats['largest']}")
        self._show_table(table, "basket_sizes", note)
        self.logger.log("BASKET_SIZES", self._filter_text(start=start, end=end))

    def repeat_customers(self):
        start, end = self._ask_period()
        s = self.analytics.repeat_customer_summary(start, end)
        self.write("")
        self.write(f"  Members:                     {s['members']}")
        self.write(f"  Members who came back:       {s['repeat_members']} ({s['repeat_rate_percent']}%)")
        self.write(f"  Average days between visits: {s['avg_days_between_visits']}")
        self.write(f"  Longest gap (days):          {s['longest_gap_days']}")
        self.logger.log("REPEAT_CUSTOMERS", self._filter_text(start=start, end=end))

    def repeat_items(self):
        n = self._ask_top_n()
        start, end = self._ask_period()
        table = self.analytics.repeat_items(n, start_date=start, end_date=end)
        self._show_table(table, "repeat_items",
                         "Only items with at least 30 buyers are listed.")
        self.logger.log("REPEAT_ITEMS", self._filter_text(n=n, start=start, end=end))

    # ==================================================================
    # Search and filter
    # ==================================================================
    def search_baskets(self):
        self.write("Leave a filter empty (press Enter) to ignore it.")
        member = self._ask_int("Member number: ", optional=True)
        item = self._ask("Item name (for example whole milk): ") or None
        start = self._ask_date("From date (YYYY-MM-DD): ")
        end = self._ask_date("To date   (YYYY-MM-DD): ")
        min_size = self._ask_int("Smallest basket size: ", optional=True)
        max_size = self._ask_int("Largest basket size: ", optional=True)
        limit = self._ask_int("How many baskets to show? [20]: ", default=20)

        baskets = self.repository.search_baskets(
            member_id=member, item_name=item, start_date=start, end_date=end,
            min_size=min_size, max_size=max_size, limit=limit)

        self.logger.log("SEARCH", self._filter_text(
            member=member, item=item, start=start, end=end,
            min_size=min_size, max_size=max_size, limit=limit))

        if not baskets:
            self.write("No baskets match those filters.")
            return
        self.write(f"{len(baskets)} basket(s):")
        for basket in baskets:
            self._show_basket(basket)
        if self._confirm("Export these baskets to a CSV file?"):
            path = self.exporter.export_baskets(baskets, "search_results")
            self.write(f"Saved to {path}")
            self.logger.log("EXPORT", path)

    # ==================================================================
    # Add, change, delete
    # ==================================================================
    def manage_menu(self):
        self._run_menu("ADD, CHANGE OR DELETE A BASKET", [
            ("View one basket", self.view_basket),
            ("Add a new basket", self.add_basket),
            ("Change a basket's date", self.change_date),
            ("Change an item's quantity", self.change_quantity),
            ("Add an item to a basket", self.add_item),
            ("Replace an item in a basket", self.replace_item),
            ("Remove an item from a basket", self.remove_item),
            ("Delete a whole basket", self.delete_basket),
        ])

    def _ask_basket(self):
        """Ask for a basket number and return the basket (or raise an error)."""
        basket_id = self._ask_int("Basket number: ")
        basket = self.repository.get_basket(basket_id)
        if basket is None:
            raise RepositoryError(f"There is no basket with number {basket_id}.")
        self._show_basket(basket)
        return basket

    def _data_changed(self):
        """Forget the item graph, because it no longer matches the database."""
        self._graph = None

    def view_basket(self):
        self._ask_basket()

    def add_basket(self):
        member = self._ask_int("Member number: ")
        day = self._ask_date("Date (YYYY-MM-DD): ", optional=False)
        self.write("Type the items separated by commas. Add :number for a quantity,")
        self.write("for example   whole milk:2, tea, butter")
        text = self._ask("Items: ")

        names = []
        quantities = {}
        for part in text.split(","):
            part = part.strip()
            if part == "":
                continue
            name, _, amount = part.partition(":")
            name = name.strip()
            names.append(name)
            if amount.strip() != "":
                try:
                    quantities[name] = int(amount.strip())
                except ValueError:
                    raise RepositoryError(f"'{amount.strip()}' is not a whole number.")

        basket_id = self.repository.add_basket(member, day, names, quantities)
        self._data_changed()
        self.write(f"Basket #{basket_id} added.")
        self._show_basket(self.repository.get_basket(basket_id))
        self.logger.log("ADD_BASKET", f"id={basket_id} member={member} date={day}")

    def change_date(self):
        basket = self._ask_basket()
        day = self._ask_date("New date (YYYY-MM-DD): ", optional=False)
        self.repository.update_basket_date(basket["transaction_id"], day)
        self._data_changed()
        self.write("Date changed.")
        self.logger.log("CHANGE_DATE", f"id={basket['transaction_id']} new_date={day}")

    def change_quantity(self):
        basket = self._ask_basket()
        item = self._ask("Item: ")
        quantity = self._ask_int("New quantity: ")
        self.repository.update_item_quantity(basket["transaction_id"], item, quantity)
        self._data_changed()
        self.write("Quantity changed.")
        self.logger.log("CHANGE_QUANTITY",
                        f"id={basket['transaction_id']} item={item} quantity={quantity}")

    def add_item(self):
        basket = self._ask_basket()
        item = self._ask("Item to add: ")
        quantity = self._ask_int("Quantity [1]: ", default=1)
        self.repository.add_item_to_basket(basket["transaction_id"], item, quantity)
        self._data_changed()
        self.write("Item added.")
        self.logger.log("ADD_ITEM", f"id={basket['transaction_id']} item={item}")

    def replace_item(self):
        basket = self._ask_basket()
        old = self._ask("Item to replace: ")
        new = self._ask("Replace it with: ")
        self.repository.replace_item_in_basket(basket["transaction_id"], old, new)
        self._data_changed()
        self.write("Item replaced.")
        self.logger.log("REPLACE_ITEM", f"id={basket['transaction_id']} {old} -> {new}")

    def remove_item(self):
        basket = self._ask_basket()
        item = self._ask("Item to remove: ")
        if basket["basket_size"] == 1:
            self.write("That is the only item, so removing it deletes the whole basket.")
            if not self._confirm("Continue?"):
                self.write("Nothing was changed.")
                return
        basket_deleted = self.repository.remove_item_from_basket(basket["transaction_id"], item)
        self._data_changed()
        if basket_deleted:
            self.write("That was the last item, so the basket was deleted.")
        else:
            self.write("Item removed.")
        self.logger.log("REMOVE_ITEM", f"id={basket['transaction_id']} item={item} "
                                       f"basket_deleted={basket_deleted}")

    def delete_basket(self):
        basket = self._ask_basket()
        if not self._confirm("Delete this basket for good?"):
            self.write("Nothing was changed.")
            return
        self.repository.delete_basket(basket["transaction_id"])
        self._data_changed()
        self.write("Basket deleted.")
        self.logger.log("DELETE_BASKET", f"id={basket['transaction_id']}")

    # ==================================================================
    # Item relationships (the graph)
    # ==================================================================
    def _get_algorithms(self):
        """Build the item graph the first time it is needed, then reuse it."""
        if self._graph is None:
            baskets = [b["items"] for b in self.repository.search_baskets()]
            self._graph = ItemGraph.from_baskets(baskets)
        return GraphAlgorithms(self._graph)

    def graph_menu(self):
        self._run_menu("ITEM RELATIONSHIPS", [
            ("Pairs of items bought together", self.top_pairs),
            ("Customers who bought X also bought... (recommendations)", self.recommend),
            ("Hidden links: items linked through other items (breadth-first search)", self.hidden_links),
            ("Most connected items", self.connected_items),
            ("About the graph (size and density)", self.graph_summary),
            ("Test how good the suggestions are (hold-out test)", self.test_suggestions),
        ])

    def _rows_to_table(self, rows):
        """Turn a list of result dictionaries into a table, with tidy decimals."""
        table = pd.DataFrame(rows)
        for column in table.columns:
            if column == "lift":
                table[column] = table[column].round(2)
            elif column in ("support", "confidence", "confidence_a_to_b", "confidence_b_to_a"):
                table[column] = table[column].round(4)
        return table

    def top_pairs(self):
        algorithms = self._get_algorithms()
        self.write("Rank pairs by:  1 = how often bought together   2 = strength of link (lift)")
        by = "lift" if self._ask("Choose 1 or 2 [1]: ") == "2" else "together"
        n = self._ask_top_n()
        default = self.config.get("min_together") if by == "lift" else 1
        minimum = self._ask_int(f"Smallest number of shared baskets [{default}]: ", default=default)
        rows = algorithms.top_pairs(n, min_together=minimum, by=by)
        note = ("Lift above 1 means bought together MORE than chance; below 1 means LESS "
                "than chance. Popular items often have a lift below 1.")
        self._show_table(self._rows_to_table(rows), "top_pairs", note)
        self.logger.log("TOP_PAIRS", f"by={by} n={n} min_together={minimum}")

    def recommend(self):
        algorithms = self._get_algorithms()
        item = self._ask("Item (for example yogurt): ").lower()
        self.write("Rank the partners by:  1 = most likely to be bought with it (confidence)")
        self.write("                       2 = most often bought together   3 = strongest link (lift)")
        by = {"2": "together", "3": "lift"}.get(self._ask("Choose 1, 2 or 3 [1]: "), "confidence")
        n = self._ask_top_n()
        minimum = self._ask_int(f"Smallest number of shared baskets [{self.config.get('min_together') // 2}]: ",
                                default=self.config.get("min_together") // 2)
        rows = algorithms.recommend(item, k=n, by=by, min_together=minimum)
        order = {"confidence": "most likely partners first", "lift": "strongest links first",
                 "together": "most common partners first"}[by]
        self.write(f"Customers who bought '{item}' also bought ({order}):")
        self._show_table(self._rows_to_table(rows), "recommend_" + item,
                         "Popular items are common partners of everything. Lift shows which "
                         "partners are linked MORE than their popularity explains.")
        self.logger.log("RECOMMEND", f"item={item} by={by} n={n} min_together={minimum}")

    def hidden_links(self):
        algorithms = self._get_algorithms()
        item = self._ask("Item (for example yogurt): ").lower()
        n = self._ask_top_n()
        default = self.config.get("min_together")
        minimum = self._ask_int(f"Smallest number of shared baskets for a link [{default}]: ", default=default)
        rows = algorithms.two_hop_recommendations(item, k=n, min_together=minimum)
        self.write(f"Items linked to '{item}' only through other items:")
        table = pd.DataFrame(rows)
        if not table.empty:
            table["via"] = table["via"].apply(lambda names: ", ".join(names))
        self._show_table(table, "hidden_links_" + item,
                         "'via' shows some of the items that connect them.")
        self.logger.log("HIDDEN_LINKS", f"item={item} n={n} min_together={minimum}")

    def connected_items(self):
        algorithms = self._get_algorithms()
        n = self._ask_top_n()
        table = pd.DataFrame(algorithms.most_connected_items(n))
        self._show_table(table, "most_connected_items",
                         "different_partners = how many other items it was bought with.")
        self.logger.log("CONNECTED_ITEMS", f"n={n}")

    def graph_summary(self):
        self._get_algorithms()
        graph = self._graph
        self.write(f"  Items (nodes):           {graph.node_count()}")
        self.write(f"  Pairs bought together:   {graph.edge_count()}")
        self.write(f"  Density:                 {graph.density():.3f} "
                   "(share of all possible pairs that were bought together)")
        self.write(f"  Baskets in the graph:    {graph.total_baskets}")
        self.logger.log("GRAPH_SUMMARY", f"nodes={graph.node_count()} edges={graph.edge_count()}")

    def test_suggestions(self):
        self.write("Hides one item from each recent basket and checks whether each method suggests it.")
        self.write("The earliest 80% of baskets build the graph; the latest 20% are the test. This takes a few seconds...")
        result = RecommenderEvaluator(self.repository,
                                      min_together=self.config.get("min_together") // 2).evaluate()
        self.write(f"Trained on {result['train_baskets']} baskets up to {result['train_until']}; "
                   f"{result['tested']} tests on {result['test_baskets']} later baskets.")
        table = pd.DataFrame(result["methods"])[["method", "hits", "tested", "share", "margin"]]
        table = table.rename(columns={"share": "found_%", "margin": "plus_minus_%"})
        self._show_table(table, "suggestion_test", result["verdict"])
        self.logger.log("TEST_SUGGESTIONS", f"tested={result['tested']}")

    # ==================================================================
    # SQL
    # ==================================================================
    def sql_menu(self):
        self.write("")
        self.write("Ready-made queries:")
        for key, (title, _) in self.query_runner.EXAMPLES.items():
            self.write(f"  {key}. {title}")
        self.write("Or type your own SELECT query. (Only SELECT is allowed; the data is read-only here.)")
        text = self._ask("Number or SQL: ")
        if text in self.query_runner.EXAMPLES:
            title, sql = self.query_runner.EXAMPLES[text]
            self.write(f"SQL: {sql}")
        else:
            title, sql = "custom_query", text

        self.logger.log("SQL", sql)
        table, was_cut_short = self.query_runner.run(sql)
        note = f"Only the first {self.query_runner.MAX_ROWS} rows are shown." if was_cut_short else ""
        self._show_table(table, title, note)

    # ==================================================================
    # Charts (needs the visualiser)
    # ==================================================================
    def chart_menu(self):
        options = [
            (label, (lambda method=method: self._draw_chart(method)))
            for label, method in self.visualiser.CHARTS
        ]
        options.append(("Draw all charts", self._draw_all_charts))
        self._run_menu("CHARTS", options)

    def _draw_all_charts(self):
        paths = self.visualiser.draw_all()
        for path in paths:
            self.write(f"Chart saved to {path}")
        self.logger.log("CHART", f"all {len(paths)} charts")

    def _draw_chart(self, method_name):
        path = getattr(self.visualiser, method_name)()
        self.write(f"Chart saved to {path}")
        self.logger.log("CHART", path)

    # ==================================================================
    # Data for machine learning
    # ==================================================================
    def export_dataset(self):
        self.write("This writes three CSV files for machine learning: a basket-by-item matrix of 0s and 1s,")
        self.write("a table of features for each member, and a data dictionary that describes every column.")
        self.write("Member numbers are personal data, so by default they are replaced by pseudonyms that cannot be reversed.")
        keep = self._confirm("Keep the real member numbers instead?")
        paths = self.dataset_exporter.export_all(keep_member_numbers=keep)
        for name in ("basket_matrix", "member_features", "data_dictionary"):
            self.write(f"Saved {paths[name]}")
        if keep:
            self.write("These files contain real member numbers. Do not share them outside the people who need them.")
        self.logger.log("EXPORT_DATASET", paths["folder"] + (" (real member numbers)" if keep else " (pseudonymised)"))

    # ==================================================================
    # Refresh and log
    # ==================================================================
    def refresh(self):
        self.write("This reloads the CSV file, cleans it and REBUILDS the database.")
        self.write("Any baskets you added, changed or deleted here will be lost.")
        if not self._confirm("Continue?"):
            self.write("Nothing was changed.")
            return
        for line in self.refresh_function():
            self.write(line)
        self._data_changed()
        self.logger.log("REFRESH", "database rebuilt from the CSV file")

    def show_log(self):
        lines = self.logger.read_last(15)
        if not lines:
            self.write("The log is empty.")
        for line in lines:
            self.write(line)
