"""
test_visualisation_service.py

Tests for the chart maker.

A test cannot "look" at a chart, so these tests check what a computer CAN check:
    - every chart method creates a real PNG file in the folder it was given,
    - the file starts with the PNG signature bytes (so it is not empty or corrupt),
    - the menu list (CHARTS) matches the methods that exist,
    - the data behind a chart is the right data (checked on the analytics side),
    - the headline of a chart follows the data instead of being a fixed sentence,
    - an empty database does not crash the charts.
The layout itself (label collisions and so on) was checked by eye.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import os
import tempfile
import unittest
from datetime import date

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager
from src.item_graph import ItemGraph
from src.visualisation_service import VisualisationService

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def rec(member, day, item, quantity=1):
    return {"Member_number": member, "Date": day, "itemDescription": item, "Quantity": quantity}


def sample_records():
    """Enough baskets over several months for every chart to have something to draw."""
    records = []
    items = ["whole milk", "tea", "coffee", "butter", "yogurt", "sausage", "bottled water"]
    for member in range(1, 13):
        for month in (1, 2, 3, 4):
            day = date(2015, month, member)
            for item in items[(member + month) % 3:(member + month) % 3 + 2 + member % 2]:
                records.append(rec(member, day, item))
    return records


class ChartTestCase(unittest.TestCase):

    def make_service(self, records):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema("sql/schema.sql")
        self.db.load_records(records, CategoryMapper())
        analytics = BasketAnalytics(self.db)

        repository = BasketRepository(self.db)

        def graph():
            return ItemGraph.from_baskets([b["items"] for b in repository.search_baskets()])

        self.folder = tempfile.TemporaryDirectory()
        return VisualisationService(analytics, graph, os.path.join(self.folder.name, "charts"),
                                    mission_settings=(2, 1.0, 2))

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def assert_is_png(self, path):
        self.assertTrue(os.path.isfile(path), f"{path} was not created")
        with open(path, "rb") as file:
            self.assertEqual(file.read(8), PNG_SIGNATURE)
        self.assertGreater(os.path.getsize(path), 5000)


class TestCharts(ChartTestCase):

    def setUp(self):
        self.service = self.make_service(sample_records())

    def test_the_menu_list_matches_real_methods(self):
        self.assertGreaterEqual(len(VisualisationService.CHARTS), 3)   # the brief asks for 3 or more
        for label, method in VisualisationService.CHARTS:
            self.assertTrue(label)
            self.assertTrue(callable(getattr(VisualisationService, method)), method)

    def test_every_chart_makes_a_png(self):
        for label, method in VisualisationService.CHARTS:
            with self.subTest(chart=label):
                self.assert_is_png(getattr(self.service, method)())

    def test_the_folder_is_created_when_missing(self):
        self.assertFalse(os.path.exists(self.service.folder))
        self.service.chart_top_items()
        self.assertTrue(os.path.isdir(self.service.folder))

    def test_draw_all_returns_one_distinct_path_per_chart(self):
        paths = self.service.draw_all()
        self.assertEqual(len(paths), len(VisualisationService.CHARTS))
        self.assertEqual(len(set(paths)), len(paths))
        for path in paths:
            self.assert_is_png(path)

    def test_files_are_numbered_in_menu_order(self):
        names = [os.path.basename(path) for path in self.service.draw_all()]
        self.assertEqual(names, sorted(names))
        self.assertTrue(names[0].startswith("01_"))

    def test_drawing_twice_overwrites_instead_of_piling_up(self):
        self.service.draw_all()
        self.service.draw_all()
        self.assertEqual(len(os.listdir(self.service.folder)), len(VisualisationService.CHARTS))


class TestHeadlines(ChartTestCase):
    """The chart title must be worked out from the data, not written in advance."""

    def trend_title(self, first_half, second_half):
        """Build baskets per month: 'first_half' baskets in Jan-Jun, 'second_half' in Jul-Dec."""
        records = []
        member = 0
        for month in range(1, 13):
            for _ in range(first_half if month <= 6 else second_half):
                member += 1
                records.append(rec(member, date(2015, month, 5), "tea"))
        service = self.make_service(records)
        captured = {}
        original = service._titles
        service._titles = lambda figure, title, subtitle: (captured.update(title=title),
                                                            original(figure, title, subtitle))
        service.chart_monthly_baskets()
        return captured["title"]

    def test_flat_traffic_is_called_steady(self):
        self.assertIn("steady", self.trend_title(10, 10))

    def test_falling_traffic_is_called_falling(self):
        self.assertIn("falling", self.trend_title(20, 10))

    def test_rising_traffic_is_called_rising(self):
        self.assertIn("rising", self.trend_title(10, 20))


class TestEmptyDatabase(ChartTestCase):

    def test_charts_do_not_crash_without_data(self):
        service = self.make_service([])
        for label, method in VisualisationService.CHARTS:
            with self.subTest(chart=label):
                self.assert_is_png(getattr(service, method)())


if __name__ == "__main__":
    unittest.main()
