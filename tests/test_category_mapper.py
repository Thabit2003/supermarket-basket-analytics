"""
test_category_mapper.py

Tests for the CategoryMapper class.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import csv
import os
import unittest

from src.category_mapper import CategoryMapper

CLEANED_FILE = os.path.join("data", "processed", "cleaned_supermarket.csv")


class TestCategoryMapper(unittest.TestCase):

    def setUp(self):
        self.mapper = CategoryMapper()

    def test_known_items_get_the_right_category(self):
        self.assertEqual(self.mapper.get_category("whole milk"), "dairy and eggs")
        self.assertEqual(self.mapper.get_category("rolls/buns"), "bakery")
        self.assertEqual(self.mapper.get_category("whisky"), "alcohol")

    def test_unknown_item_falls_back_to_other(self):
        self.assertEqual(self.mapper.get_category("flying saucer"), "other")

    def test_category_names_lists_every_category(self):
        names = self.mapper.category_names()
        self.assertEqual(len(names), 15)
        self.assertIn("cheese", names)

    def test_no_item_is_in_two_categories(self):
        all_items = []
        for items in CategoryMapper.CATEGORIES.values():
            all_items.extend(items)
        self.assertEqual(len(all_items), len(set(all_items)))

    def test_unmapped_items_finds_the_missing_ones(self):
        missing = self.mapper.unmapped_items(["whole milk", "mystery item"])
        self.assertEqual(missing, ["mystery item"])

    def test_unmapped_items_is_empty_when_all_known(self):
        self.assertEqual(self.mapper.unmapped_items(["tea", "coffee"]), [])

    @unittest.skipUnless(os.path.exists(CLEANED_FILE), "cleaned CSV has not been created yet")
    def test_every_item_in_the_cleaned_data_has_a_category(self):
        # Run main.py first so the cleaned file exists.
        items = set()
        with open(CLEANED_FILE, encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                items.add(row["itemDescription"])
        self.assertEqual(self.mapper.unmapped_items(items), [])


if __name__ == "__main__":
    unittest.main()
