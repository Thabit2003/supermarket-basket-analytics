"""
test_data_loader.py

Tests for the DataLoader class (step 1).

Each test makes a tiny CSV file in a temporary folder, loads it, and checks
the result. Nothing here touches the real data in data/raw.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import os
import tempfile
import unittest

from src.data_loader import DataLoader, DataLoadError


class TestDataLoader(unittest.TestCase):

    def setUp(self):
        """Runs before every test: make a temporary folder to hold test files."""
        self.folder = tempfile.TemporaryDirectory()

    def tearDown(self):
        """Runs after every test: delete the temporary folder."""
        self.folder.cleanup()

    def make_csv(self, text, name="test.csv"):
        """Write text to a file in the temporary folder and return its path."""
        path = os.path.join(self.folder.name, name)
        with open(path, "w", encoding="utf-8", newline="") as file:
            file.write(text)
        return path

    def test_loads_valid_file(self):
        path = self.make_csv(
            "Member_number,Date,itemDescription\n"
            "1808,21-07-2015,tropical fruit\n"
            "2552,05-01-2015,whole milk\n"
        )
        loader = DataLoader(path)
        records = loader.load()

        self.assertEqual(len(records), 2)
        self.assertEqual(loader.row_count(), 2)
        self.assertEqual(records[0]["Member_number"], "1808")
        self.assertEqual(records[1]["itemDescription"], "whole milk")

    def test_missing_file_raises_error(self):
        loader = DataLoader(os.path.join(self.folder.name, "nope.csv"))
        with self.assertRaises(DataLoadError):
            loader.load()

    def test_empty_file_raises_error(self):
        path = self.make_csv("")
        with self.assertRaises(DataLoadError):
            DataLoader(path).load()

    def test_missing_column_raises_error(self):
        path = self.make_csv("Member_number,Date\n1808,21-07-2015\n")
        with self.assertRaises(DataLoadError):
            DataLoader(path).load()

    def test_header_spaces_are_ignored(self):
        path = self.make_csv(
            " Member_number , Date , itemDescription \n"
            "1808,21-07-2015,tea\n"
        )
        records = DataLoader(path).load()
        self.assertEqual(records[0]["itemDescription"], "tea")

    def test_row_with_wrong_length_is_skipped(self):
        path = self.make_csv(
            "Member_number,Date,itemDescription\n"
            "1808,21-07-2015,tea\n"
            "2552,05-01-2015\n"
        )
        loader = DataLoader(path)
        loader.load()

        self.assertEqual(loader.row_count(), 1)
        self.assertEqual(len(loader.skipped_rows), 1)
        self.assertEqual(loader.skipped_rows[0][0], 3)  # it was on line 3

    def test_blank_lines_are_ignored(self):
        path = self.make_csv(
            "Member_number,Date,itemDescription\n"
            "1808,21-07-2015,tea\n"
            "\n"
            "2552,05-01-2015,coffee\n"
        )
        loader = DataLoader(path)
        loader.load()
        self.assertEqual(loader.row_count(), 2)
        self.assertEqual(len(loader.skipped_rows), 0)

    def test_loading_twice_does_not_double_the_data(self):
        path = self.make_csv(
            "Member_number,Date,itemDescription\n"
            "1808,21-07-2015,tea\n"
        )
        loader = DataLoader(path)
        loader.load()
        loader.load()
        self.assertEqual(loader.row_count(), 1)

    def test_preview_returns_first_rows(self):
        path = self.make_csv(
            "Member_number,Date,itemDescription\n"
            "1,01-01-2015,a\n"
            "2,01-01-2015,b\n"
            "3,01-01-2015,c\n"
        )
        loader = DataLoader(path)
        loader.load()
        self.assertEqual(len(loader.preview(2)), 2)
        self.assertEqual(loader.preview(2)[1]["itemDescription"], "b")


if __name__ == "__main__":
    unittest.main()
