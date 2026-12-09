"""
test_data_cleaner.py

Tests for the DataCleaner class (step 2).

The cleaner works on a list of dictionaries, so most tests simply build a
small list by hand. No real files are needed except for the save() tests,
which write into a temporary folder.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import csv
import os
import tempfile
import unittest
from datetime import date

from src.data_cleaner import DataCleaner, DataCleanError


def make_record(member="1808", day="21-07-2015", item="tea"):
    """Build one raw record, the way DataLoader would give it (all text)."""
    return {"Member_number": member, "Date": day, "itemDescription": item}


class TestCleaningItemNames(unittest.TestCase):

    def clean_one(self, item):
        """Clean a single record and return the cleaned item name."""
        cleaner = DataCleaner([make_record(item=item)])
        return cleaner.clean()[0]["itemDescription"]

    def test_trailing_space_removed(self):
        self.assertEqual(self.clean_one("cream cheese "), "cream cheese")

    def test_capitals_made_lower_case(self):
        self.assertEqual(self.clean_one("UHT-milk"), "uht-milk")
        self.assertEqual(self.clean_one("Instant food products"), "instant food products")

    def test_bags_merged_into_shopping_bags(self):
        self.assertEqual(self.clean_one("bags"), "shopping bags")

    def test_liqueur_merged_into_liquor(self):
        self.assertEqual(self.clean_one("liqueur"), "liquor")

    def test_normal_name_unchanged(self):
        self.assertEqual(self.clean_one("whole milk"), "whole milk")

    def test_names_changed_is_counted(self):
        records = [
            make_record(item="whole milk"),      # already fine
            make_record(item="cream cheese "),   # changed
            make_record(item="UHT-milk"),        # changed
        ]
        cleaner = DataCleaner(records)
        cleaner.clean()
        self.assertEqual(cleaner.names_changed, 2)


class TestCleaningDatesAndMembers(unittest.TestCase):

    def test_date_becomes_a_real_date(self):
        cleaner = DataCleaner([make_record(day="21-07-2015")])
        self.assertEqual(cleaner.clean()[0]["Date"], date(2015, 7, 21))

    def test_member_becomes_a_number(self):
        cleaner = DataCleaner([make_record(member="1808")])
        self.assertEqual(cleaner.clean()[0]["Member_number"], 1808)

    def test_day_comes_before_month(self):
        # 05-01-2015 is 5 January, not 1 May.
        cleaner = DataCleaner([make_record(day="05-01-2015")])
        self.assertEqual(cleaner.clean()[0]["Date"], date(2015, 1, 5))

    def test_invalid_date_is_set_aside(self):
        cleaner = DataCleaner([make_record(day="31-02-2015")])
        self.assertEqual(cleaner.clean(), [])
        self.assertEqual(len(cleaner.invalid_rows), 1)

    def test_member_that_is_not_a_number_is_set_aside(self):
        cleaner = DataCleaner([make_record(member="abc")])
        self.assertEqual(cleaner.clean(), [])
        self.assertEqual(len(cleaner.invalid_rows), 1)

    def test_empty_item_name_is_set_aside(self):
        cleaner = DataCleaner([make_record(item="   ")])
        self.assertEqual(cleaner.clean(), [])
        self.assertEqual(len(cleaner.invalid_rows), 1)


class TestRemovingDuplicates(unittest.TestCase):

    def test_exact_duplicate_removed(self):
        records = [make_record(), make_record()]
        cleaner = DataCleaner(records)
        self.assertEqual(len(cleaner.clean()), 1)
        self.assertEqual(cleaner.duplicates_removed, 1)

    def test_repeated_rows_become_a_quantity(self):
        cleaner = DataCleaner([make_record(), make_record(), make_record()])
        result = cleaner.clean()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["Quantity"], 3)
        self.assertEqual(cleaner.duplicates_removed, 2)    # two extra rows merged

    def test_a_row_that_appears_once_has_quantity_one(self):
        self.assertEqual(DataCleaner([make_record()]).clean()[0]["Quantity"], 1)

    def test_quantities_are_counted_per_member_date_and_item(self):
        records = [make_record(item="tea"), make_record(item="tea"),
                   make_record(item="coffee"),
                   make_record(member="2", item="tea")]
        result = DataCleaner(records).clean()
        quantities = {(r["Member_number"], r["itemDescription"]): r["Quantity"] for r in result}
        self.assertEqual(quantities, {(1808, "tea"): 2, (1808, "coffee"): 1, (2, "tea"): 1})

    def test_merged_names_add_up_their_quantities(self):
        # "bags" and "shopping bags" are the same item, so these are 2 units.
        result = DataCleaner([make_record(item="bags"), make_record(item="shopping bags")]).clean()
        self.assertEqual(result[0]["Quantity"], 2)

    def test_units_in_the_summary_match_the_valid_input_rows(self):
        records = [make_record(), make_record(), make_record(item="coffee"),
                   make_record(day="not a date")]
        cleaner = DataCleaner(records)
        cleaner.clean()
        summary = cleaner.summary()
        self.assertEqual(summary["units"], 3)    # 4 rows in, 1 invalid
        self.assertEqual(summary["rows_out"] + summary["duplicates_removed"], summary["units"])

    def test_same_member_same_day_different_items_kept(self):
        records = [make_record(item="tea"), make_record(item="coffee")]
        self.assertEqual(len(DataCleaner(records).clean()), 2)

    def test_same_item_on_different_days_kept(self):
        records = [make_record(day="01-01-2015"), make_record(day="02-01-2015")]
        self.assertEqual(len(DataCleaner(records).clean()), 2)

    def test_same_item_for_different_members_kept(self):
        records = [make_record(member="1"), make_record(member="2")]
        self.assertEqual(len(DataCleaner(records).clean()), 2)

    def test_duplicates_found_after_names_are_fixed(self):
        # "tea " and "tea" look different as text but are the same product.
        records = [make_record(item="tea "), make_record(item="tea")]
        cleaner = DataCleaner(records)
        self.assertEqual(len(cleaner.clean()), 1)
        self.assertEqual(cleaner.duplicates_removed, 1)

    def test_merged_names_create_a_duplicate(self):
        # Buying "bags" and "shopping bags" on the same day is one item.
        records = [make_record(item="bags"), make_record(item="shopping bags")]
        self.assertEqual(len(DataCleaner(records).clean()), 1)


class TestCleanBehaviour(unittest.TestCase):

    def test_clean_twice_gives_same_result(self):
        cleaner = DataCleaner([make_record(), make_record()])
        cleaner.clean()
        cleaner.clean()
        self.assertEqual(len(cleaner.cleaned), 1)
        self.assertEqual(cleaner.duplicates_removed, 1)

    def test_original_records_are_not_changed(self):
        records = [make_record(item="UHT-milk")]
        DataCleaner(records).clean()
        self.assertEqual(records[0]["itemDescription"], "UHT-milk")

    def test_summary_counts_add_up(self):
        records = [
            make_record(item="tea"),
            make_record(item="tea"),            # duplicate
            make_record(day="not a date"),      # invalid
            make_record(item="coffee"),
        ]
        cleaner = DataCleaner(records)
        cleaner.clean()
        summary = cleaner.summary()

        self.assertEqual(summary["rows_in"], 4)
        self.assertEqual(summary["rows_out"], 2)
        self.assertEqual(summary["invalid_rows"], 1)
        self.assertEqual(summary["duplicates_removed"], 1)
        self.assertEqual(
            summary["rows_in"],
            summary["rows_out"] + summary["invalid_rows"] + summary["duplicates_removed"],
        )


class TestSaving(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.folder.cleanup()

    def test_saved_file_has_header_and_iso_dates(self):
        path = os.path.join(self.folder.name, "out.csv")
        cleaner = DataCleaner([make_record(day="21-07-2015", item="UHT-milk")])
        cleaner.clean()
        cleaner.save(path)

        with open(path, encoding="utf-8", newline="") as file:
            rows = list(csv.reader(file))

        self.assertEqual(rows[0], ["Member_number", "Date", "itemDescription", "Quantity"])
        self.assertEqual(rows[1], ["1808", "2015-07-21", "uht-milk", "1"])

    def test_saved_file_keeps_the_quantity(self):
        path = os.path.join(self.folder.name, "out.csv")
        cleaner = DataCleaner([make_record(), make_record(), make_record()])
        cleaner.clean()
        cleaner.save(path)
        with open(path, encoding="utf-8", newline="") as file:
            rows = list(csv.reader(file))
        self.assertEqual(rows[1][3], "3")

    def test_save_before_clean_raises_error(self):
        path = os.path.join(self.folder.name, "out.csv")
        cleaner = DataCleaner([make_record()])
        with self.assertRaises(DataCleanError):
            cleaner.save(path)

    def test_save_to_missing_folder_raises_error(self):
        path = os.path.join(self.folder.name, "no_such_folder", "out.csv")
        cleaner = DataCleaner([make_record()])
        cleaner.clean()
        with self.assertRaises(DataCleanError):
            cleaner.save(path)


if __name__ == "__main__":
    unittest.main()
