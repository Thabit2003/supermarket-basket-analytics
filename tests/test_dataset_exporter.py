"""
test_dataset_exporter.py

Tests for DatasetExporter: the basket matrix, the member feature table, the data dictionary and
the pseudonyms that stand in for member numbers.

The small shop below is worked out by hand:

    member 1808   1 Jan  whole milk, yogurt (2 units)     3 baskets, 7 units, 4 different items,
                  11 Jan whole milk                        average basket 2.0, gaps of 10 and 20 days,
                  31 Jan whole milk, tropical fruit,       shopped on the last day of the data
                         rolls/buns                        purchases: dairy 4, fruit 1, bakery 1 of 6
    member 2552   5 Jan  yogurt                            1 basket, last seen 26 days before the end
    member 3000   31 Jan tropical fruit                    1 basket, shopped on the last day

Run all tests from the project root with:
    py -m unittest discover -v
"""

import os
import tempfile
import unittest
from datetime import date

import pandas as pd

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.customer_segmenter import CustomerSegmenter
from src.database_manager import DatabaseManager
from src.dataset_exporter import DatasetError, DatasetExporter


def rec(member, day, item, quantity=1):
    return {"Member_number": member, "Date": day, "itemDescription": item, "Quantity": quantity}


SHOP = [
    rec(1808, date(2015, 1, 1), "whole milk"), rec(1808, date(2015, 1, 1), "yogurt", 2),
    rec(1808, date(2015, 1, 11), "whole milk"),
    rec(1808, date(2015, 1, 31), "whole milk"), rec(1808, date(2015, 1, 31), "tropical fruit"),
    rec(1808, date(2015, 1, 31), "rolls/buns"),
    rec(2552, date(2015, 1, 5), "yogurt"),
    rec(3000, date(2015, 1, 31), "tropical fruit"),
]


class ExporterTestCase(unittest.TestCase):

    def setUp(self):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema("sql/schema.sql")
        self.mapper = CategoryMapper()
        self.db.load_records(SHOP, self.mapper)
        self.repo = BasketRepository(self.db)
        self.folder = tempfile.TemporaryDirectory()
        self.exporter = DatasetExporter(self.repo, self.mapper, self.folder.name)

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()


class TestBasketMatrix(ExporterTestCase):

    def test_one_row_per_basket_and_one_column_per_item(self):
        table = self.exporter.basket_matrix()
        self.assertEqual(len(table), 5)
        self.assertEqual(list(table.columns[:3]), ["basket_id", "member_key", "purchase_date"])
        self.assertEqual(list(table.columns[3:]), ["rolls/buns", "tropical fruit", "whole milk", "yogurt"])

    def test_every_cell_is_zero_or_one(self):
        items = self.exporter.basket_matrix().iloc[:, 3:]
        self.assertTrue(items.isin([0, 1]).all().all())

    def test_a_row_adds_up_to_the_size_of_its_basket(self):
        table = self.exporter.basket_matrix()
        for _, row in table.iterrows():
            basket = self.repo.get_basket(int(row["basket_id"]))
            self.assertEqual(row.iloc[3:].astype(int).sum(), basket["basket_size"])

    def test_a_column_adds_up_to_the_number_of_baskets_holding_that_item(self):
        table = self.exporter.basket_matrix()
        frequency = BasketAnalytics(self.db).item_frequency().set_index("item")["baskets"]
        for name in table.columns[3:]:
            self.assertEqual(int(table[name].sum()), int(frequency[name]), name)

    def test_the_known_baskets_hold_the_right_items(self):
        table = self.exporter.basket_matrix(self.exporter.member_keys({1808, 2552, 3000}, keep_member_numbers=True))
        last = table[(table["member_key"] == 1808) & (table["purchase_date"] == "2015-01-31")].iloc[0]
        self.assertEqual({name: int(last[name]) for name in table.columns[3:]},
                         {"rolls/buns": 1, "tropical fruit": 1, "whole milk": 1, "yogurt": 0})


class TestMemberFeatures(ExporterTestCase):

    def setUp(self):
        super().setUp()
        keys = self.exporter.member_keys({1808, 2552, 3000}, keep_member_numbers=True)
        self.table = self.exporter.member_features(keys).set_index("member_key")

    def test_the_busy_member_matches_the_hand_worked_numbers(self):
        row = self.table.loc[1808]
        self.assertEqual(row["baskets"], 3)
        self.assertEqual(row["units"], 7)
        self.assertEqual(row["different_items"], 4)
        self.assertEqual(row["avg_basket_size"], 2.0)
        self.assertEqual(row["recency_days"], 0)
        self.assertEqual(row["tenure_days"], 30)
        self.assertEqual(row["mean_gap_days"], 15.0)

    def test_category_shares_follow_the_purchases(self):
        row = self.table.loc[1808]
        self.assertAlmostEqual(row["share_dairy_and_eggs"], 4 / 6, places=4)
        self.assertAlmostEqual(row["share_fruit_and_vegetables"], 1 / 6, places=4)
        self.assertAlmostEqual(row["share_bakery"], 1 / 6, places=4)
        self.assertEqual(row["share_meat_and_fish"], 0)

    def test_the_shares_of_every_member_add_up_to_one(self):
        shares = self.table[[c for c in self.table.columns if c.startswith("share_")]]
        for total in shares.sum(axis=1):
            self.assertAlmostEqual(total, 1.0, places=3)

    def test_a_member_with_one_basket_has_no_gap(self):
        row = self.table.loc[2552]
        self.assertTrue(pd.isna(row["mean_gap_days"]))
        self.assertEqual(row["tenure_days"], 0)
        self.assertEqual(row["recency_days"], 26)

    def test_the_numbers_agree_with_the_customer_segmenter(self):
        for row in CustomerSegmenter(self.repo).member_table():
            mine = self.table.loc[row["member"]]
            for name in ("recency_days", "baskets", "avg_basket_size", "different_items"):
                self.assertEqual(mine[name], row[name], f"{row['member']} {name}")


class TestPseudonyms(ExporterTestCase):

    def test_member_numbers_are_replaced_by_default(self):
        matrix = self.exporter.basket_matrix()
        features = self.exporter.member_features()
        for table in (matrix, features):
            keys = set(table["member_key"])
            self.assertTrue(all(isinstance(k, str) and k.startswith("m_") for k in keys))
            self.assertFalse({"1808", "2552", "3000"} & {k[2:] for k in keys})
        self.assertNotIn("1808", features.to_csv())

    def test_one_export_uses_the_same_pseudonym_in_both_tables(self):
        keys = self.exporter.member_keys({1808, 2552, 3000})
        matrix = self.exporter.basket_matrix(keys)
        features = self.exporter.member_features(keys)
        self.assertEqual(set(matrix["member_key"]), set(features["member_key"]))
        self.assertEqual(len(set(keys.values())), 3)                       # nobody shares a pseudonym
        self.assertEqual(int((matrix["member_key"] == keys[1808]).sum()), 3)     # 1808 has three baskets

    def test_two_exports_cannot_be_matched_to_each_other(self):
        first = self.exporter.member_keys({1808, 2552, 3000})
        second = self.exporter.member_keys({1808, 2552, 3000})
        self.assertFalse(set(first.values()) & set(second.values()))

    def test_the_rows_do_not_follow_the_order_of_the_member_numbers(self):
        features = self.exporter.member_features()
        self.assertEqual(list(features["member_key"]), sorted(features["member_key"]))

    def test_real_numbers_are_kept_only_when_asked_for(self):
        keys = self.exporter.member_keys({1808, 2552}, keep_member_numbers=True)
        self.assertEqual(keys, {1808: 1808, 2552: 2552})


class TestDataDictionary(ExporterTestCase):

    def setUp(self):
        super().setUp()
        self.matrix = self.exporter.basket_matrix()
        self.features = self.exporter.member_features()
        self.dictionary = self.exporter.data_dictionary(self.matrix, self.features)

    def test_every_column_of_both_files_is_described_exactly_once(self):
        listed = list(zip(self.dictionary["file"], self.dictionary["column"]))
        expected = ([("basket_matrix.csv", c) for c in self.matrix.columns]
                    + [("member_features.csv", c) for c in self.features.columns])
        self.assertEqual(sorted(listed), sorted(expected))
        self.assertEqual(len(listed), len(set(listed)))

    def test_every_description_is_filled_in(self):
        self.assertFalse(self.dictionary["meaning"].str.strip().eq("").any())
        self.assertFalse(self.dictionary["type"].str.strip().eq("").any())

    def test_an_item_column_names_its_category(self):
        row = self.dictionary[self.dictionary["column"] == "yogurt"].iloc[0]
        self.assertIn("dairy and eggs", row["meaning"])

    def test_the_member_key_row_tells_the_reader_whether_it_is_a_pseudonym(self):
        pseudonym = self.dictionary[self.dictionary["column"] == "member_key"].iloc[0]["meaning"]
        self.assertIn("Pseudonym", pseudonym)
        real = self.exporter.member_keys({1808, 2552, 3000}, keep_member_numbers=True)
        dictionary = self.exporter.data_dictionary(self.exporter.basket_matrix(real), self.exporter.member_features(real))
        self.assertIn("personal data", dictionary[dictionary["column"] == "member_key"].iloc[0]["meaning"])


class TestExportAll(ExporterTestCase):

    def test_three_files_are_written_into_a_new_folder_and_read_back_the_same(self):
        paths = self.exporter.export_all()
        self.assertTrue(paths["folder"].startswith(self.folder.name))
        for name in ("basket_matrix", "member_features", "data_dictionary"):
            self.assertTrue(os.path.exists(paths[name]), name)
        matrix = pd.read_csv(paths["basket_matrix"])
        self.assertEqual(matrix.shape, (5, 7))
        self.assertEqual(len(pd.read_csv(paths["member_features"])), 3)
        # 7 matrix columns + 8 fixed feature columns + one share column per category
        self.assertEqual(len(pd.read_csv(paths["data_dictionary"])), 7 + 8 + len(self.mapper.category_names()))

    def test_the_files_hold_no_member_number_unless_asked(self):
        paths = self.exporter.export_all()
        for name in ("basket_matrix", "member_features"):
            with open(paths[name], encoding="utf-8") as file:
                self.assertNotIn("1808", file.read())
        kept = self.exporter.export_all(keep_member_numbers=True)
        with open(kept["member_features"], encoding="utf-8") as file:
            self.assertIn("1808", file.read())

    def test_an_empty_database_cannot_be_exported(self):
        empty = DatabaseManager(":memory:")
        empty.connect()
        empty.create_schema("sql/schema.sql")
        with self.assertRaises(DatasetError):
            DatasetExporter(BasketRepository(empty), self.mapper, self.folder.name).export_all()
        empty.close()

    def test_an_unwritable_folder_is_reported_not_crashed(self):
        blocker = os.path.join(self.folder.name, "a_file")
        with open(blocker, "w") as file:
            file.write("x")
        with self.assertRaises(DatasetError):
            DatasetExporter(self.repo, self.mapper, blocker).export_all()      # a file where a folder is needed


if __name__ == "__main__":
    unittest.main()
