"""
test_basket_repository.py

Tests for the BasketRepository class (CRUD and search).

Every test starts with the same small in-memory database (see setUp), so we
know exactly what is in it and can check each answer by hand:

    basket 1: member 1, 2015-01-01: tea, coffee
    basket 2: member 1, 2015-02-01: tea
    basket 3: member 2, 2015-01-01: whole milk, tea, butter
    basket 4: member 2, 2015-03-15: coffee

Run all tests from the project root with:
    py -m unittest discover -v
"""

import unittest
from datetime import date

from src.basket_repository import BasketRepository, RepositoryError
from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager

SCHEMA_FILE = "sql/schema.sql"


def make_record(member, day, item):
    return {"Member_number": member, "Date": day, "itemDescription": item}


SAMPLE = [
    make_record(1, date(2015, 1, 1), "tea"),
    make_record(1, date(2015, 1, 1), "coffee"),
    make_record(1, date(2015, 2, 1), "tea"),
    make_record(2, date(2015, 1, 1), "whole milk"),
    make_record(2, date(2015, 1, 1), "tea"),
    make_record(2, date(2015, 1, 1), "butter"),
    make_record(2, date(2015, 3, 15), "coffee"),
]


class RepositoryTestCase(unittest.TestCase):

    def setUp(self):
        self.db = DatabaseManager(":memory:")
        self.db.connect()
        self.db.create_schema(SCHEMA_FILE)
        self.db.load_records(SAMPLE, CategoryMapper())
        self.repo = BasketRepository(self.db)

    def tearDown(self):
        self.db.close()

    def basket_id(self, member, day):
        """Look up a basket's id by member and date."""
        found = self.repo.search_baskets(member_id=member, start_date=day, end_date=day)
        return found[0]["transaction_id"]

    def counts(self):
        """Row counts straight from the database, to check that a change did (or did not) happen."""
        ask = lambda sql: self.db.connection.execute(sql).fetchone()[0]
        return {"records": ask("SELECT COUNT(*) FROM basket_items"), "members": ask("SELECT COUNT(*) FROM members"),
                "items": ask("SELECT COUNT(*) FROM items"), "baskets": ask("SELECT COUNT(*) FROM transactions")}


class TestRead(RepositoryTestCase):

    def test_search_with_no_filters_returns_every_basket(self):
        self.assertEqual(len(self.repo.search_baskets()), 4)

    def test_search_by_member(self):
        baskets = self.repo.search_baskets(member_id=2)
        self.assertEqual(len(baskets), 2)
        for basket in baskets:
            self.assertEqual(basket["member_id"], 2)

    def test_search_by_item_keeps_baskets_with_that_item(self):
        baskets = self.repo.search_baskets(item_name="tea")
        self.assertEqual(len(baskets), 3)

    def test_search_by_item_still_lists_all_items_in_each_basket(self):
        baskets = self.repo.search_baskets(item_name="butter")
        self.assertEqual(len(baskets), 1)
        self.assertEqual(baskets[0]["items"], ["butter", "tea", "whole milk"])

    def test_search_by_item_ignores_capitals_and_spaces(self):
        self.assertEqual(len(self.repo.search_baskets(item_name="  TEA ")), 3)

    def test_search_by_single_date(self):
        baskets = self.repo.search_baskets(start_date="2015-01-01", end_date="2015-01-01")
        self.assertEqual(len(baskets), 2)

    def test_search_by_date_range_is_inclusive(self):
        baskets = self.repo.search_baskets(start_date="2015-02-01", end_date="2015-03-15")
        self.assertEqual([b["purchase_date"] for b in baskets], ["2015-02-01", "2015-03-15"])

    def test_search_with_only_a_start_date(self):
        self.assertEqual(len(self.repo.search_baskets(start_date="2015-02-01")), 2)

    def test_search_by_basket_size(self):
        self.assertEqual(len(self.repo.search_baskets(min_size=2)), 2)
        self.assertEqual(len(self.repo.search_baskets(max_size=1)), 2)
        self.assertEqual(len(self.repo.search_baskets(min_size=3, max_size=3)), 1)

    def test_filters_combine_with_and(self):
        baskets = self.repo.search_baskets(member_id=2, item_name="coffee")
        self.assertEqual(len(baskets), 1)
        self.assertEqual(baskets[0]["purchase_date"], "2015-03-15")

    def test_no_match_returns_empty_list(self):
        self.assertEqual(self.repo.search_baskets(member_id=99), [])

    def test_results_are_sorted_by_date(self):
        dates = [b["purchase_date"] for b in self.repo.search_baskets()]
        self.assertEqual(dates, sorted(dates))

    def test_limit(self):
        self.assertEqual(len(self.repo.search_baskets(limit=2)), 2)

    def test_basket_size_matches_items(self):
        for basket in self.repo.search_baskets():
            self.assertEqual(basket["basket_size"], len(basket["items"]))

    def test_get_basket(self):
        basket = self.repo.get_basket(self.basket_id(1, "2015-01-01"))
        self.assertEqual(basket["items"], ["coffee", "tea"])
        self.assertIsNone(self.repo.get_basket(9999))

    def test_item_quantities(self):
        tid = self.basket_id(1, "2015-01-01")
        self.assertEqual(self.repo.item_quantities(tid), {"coffee": 1, "tea": 1})
        self.repo.update_item_quantity(tid, "tea", 4)
        self.assertEqual(self.repo.item_quantities(tid), {"coffee": 1, "tea": 4})
        with self.assertRaises(RepositoryError):
            self.repo.item_quantities(9999)

    def test_units_are_reported_for_each_basket(self):
        basket = self.repo.get_basket(self.basket_id(2, "2015-01-01"))   # 3 items, quantity 1 each
        self.assertEqual(basket["basket_size"], 3)
        self.assertEqual(basket["units"], 3)

    def test_invalid_date_in_search_raises_error(self):
        with self.assertRaises(RepositoryError):
            self.repo.search_baskets(start_date="31-12-2015")


class TestCreate(RepositoryTestCase):

    def test_add_basket(self):
        new_id = self.repo.add_basket(3, "2015-05-05", ["tea", "butter"])
        basket = self.repo.get_basket(new_id)
        self.assertEqual(basket["member_id"], 3)
        self.assertEqual(basket["items"], ["butter", "tea"])

    def test_add_basket_creates_a_new_member(self):
        self.repo.add_basket(77, "2015-05-05", ["tea"])
        self.assertEqual(self.counts()["members"], 3)

    def test_add_basket_accepts_a_date_object(self):
        new_id = self.repo.add_basket(3, date(2015, 5, 5), ["tea"])
        self.assertEqual(self.repo.get_basket(new_id)["purchase_date"], "2015-05-05")

    def test_same_item_twice_is_stored_once(self):
        new_id = self.repo.add_basket(3, "2015-05-05", ["tea", "Tea "])
        self.assertEqual(self.repo.get_basket(new_id)["basket_size"], 1)

    def test_second_basket_on_same_day_is_refused(self):
        with self.assertRaises(RepositoryError):
            self.repo.add_basket(1, "2015-01-01", ["butter"])

    def test_unknown_item_is_refused_and_nothing_is_saved(self):
        with self.assertRaises(RepositoryError):
            self.repo.add_basket(55, "2015-05-05", ["tea", "unicorn meat"])
        # The new member 55 must not have been left behind.
        self.assertEqual(self.counts()["members"], 2)
        self.assertEqual(self.counts()["baskets"], 4)

    def test_empty_basket_is_refused(self):
        with self.assertRaises(RepositoryError):
            self.repo.add_basket(3, "2015-05-05", [])

    def test_bad_member_number_is_refused(self):
        for bad in (0, -5, "abc", None, 1.5, True):
            with self.assertRaises(RepositoryError):
                self.repo.add_basket(bad, "2015-05-05", ["tea"])

    def test_bad_date_is_refused(self):
        for bad in ("2015-13-01", "yesterday", "", None):
            with self.assertRaises(RepositoryError):
                self.repo.add_basket(3, bad, ["tea"])

    def test_add_basket_with_quantities(self):
        new_id = self.repo.add_basket(3, "2015-05-05", ["tea", "butter"], quantities={"tea": 3})
        basket = self.repo.get_basket(new_id)
        self.assertEqual(basket["basket_size"], 2)   # two DIFFERENT items
        self.assertEqual(basket["units"], 4)         # 3 tea + 1 butter

    def test_quantity_defaults_to_one(self):
        new_id = self.repo.add_basket(3, "2015-05-05", ["tea", "butter"])
        self.assertEqual(self.repo.get_basket(new_id)["units"], 2)

    def test_bad_quantities_are_refused(self):
        for bad in (0, -1, 1.5, "2", None, True):
            with self.assertRaises(RepositoryError):
                self.repo.add_basket(3, "2015-05-05", ["tea"], quantities={"tea": bad})
        self.assertEqual(self.counts()["baskets"], 4)   # nothing was saved

    def test_quantity_for_an_item_not_in_the_basket_is_refused(self):
        with self.assertRaises(RepositoryError):
            self.repo.add_basket(3, "2015-05-05", ["tea"], quantities={"butter": 2})

    def test_add_item_to_basket_with_a_quantity(self):
        basket_id = self.basket_id(1, "2015-02-01")   # tea only
        self.repo.add_item_to_basket(basket_id, "butter", quantity=2)
        self.assertEqual(self.repo.get_basket(basket_id)["units"], 3)

    def test_add_item_to_basket(self):
        basket_id = self.basket_id(1, "2015-02-01")
        self.repo.add_item_to_basket(basket_id, "butter")
        self.assertEqual(self.repo.get_basket(basket_id)["items"], ["butter", "tea"])

    def test_adding_an_item_already_in_the_basket_is_refused(self):
        basket_id = self.basket_id(1, "2015-02-01")
        with self.assertRaises(RepositoryError):
            self.repo.add_item_to_basket(basket_id, "tea")


class TestUpdate(RepositoryTestCase):

    def test_update_basket_date(self):
        basket_id = self.basket_id(1, "2015-02-01")
        self.repo.update_basket_date(basket_id, "2015-02-10")
        self.assertEqual(self.repo.get_basket(basket_id)["purchase_date"], "2015-02-10")

    def test_moving_a_basket_onto_a_taken_date_is_refused(self):
        basket_id = self.basket_id(1, "2015-02-01")
        with self.assertRaises(RepositoryError):
            self.repo.update_basket_date(basket_id, "2015-01-01")  # member 1 already has it

    def test_update_missing_basket_raises_error(self):
        with self.assertRaises(RepositoryError):
            self.repo.update_basket_date(9999, "2015-02-10")

    def test_update_item_quantity(self):
        basket_id = self.basket_id(1, "2015-02-01")
        self.repo.update_item_quantity(basket_id, "tea", 5)
        basket = self.repo.get_basket(basket_id)
        self.assertEqual(basket["units"], 5)
        self.assertEqual(basket["basket_size"], 1)    # still one different item

    def test_update_quantity_errors(self):
        basket_id = self.basket_id(1, "2015-02-01")
        with self.assertRaises(RepositoryError):
            self.repo.update_item_quantity(basket_id, "tea", 0)
        with self.assertRaises(RepositoryError):
            self.repo.update_item_quantity(basket_id, "butter", 2)    # not in the basket
        with self.assertRaises(RepositoryError):
            self.repo.update_item_quantity(9999, "tea", 2)

    def test_a_quantity_below_one_is_refused_by_the_repository_with_a_clear_message(self):
        # the database has its own rule too, but the repository must say it first, in plain words
        basket_id = self.basket_id(1, "2015-02-01")
        for bad in (0, -3):
            with self.assertRaises(RepositoryError) as caught:
                self.repo.update_item_quantity(basket_id, "tea", bad)
            self.assertIn("whole number of 1 or more", str(caught.exception))
            with self.assertRaises(RepositoryError) as caught:
                self.repo.add_item_to_basket(basket_id, "butter", quantity=bad)
            self.assertIn("whole number of 1 or more", str(caught.exception))

    def test_replacing_an_item_keeps_its_quantity(self):
        basket_id = self.basket_id(1, "2015-02-01")
        self.repo.update_item_quantity(basket_id, "tea", 4)
        self.repo.replace_item_in_basket(basket_id, "tea", "butter")
        self.assertEqual(self.repo.get_basket(basket_id)["units"], 4)

    def test_replace_item(self):
        basket_id = self.basket_id(1, "2015-02-01")
        self.repo.replace_item_in_basket(basket_id, "tea", "butter")
        self.assertEqual(self.repo.get_basket(basket_id)["items"], ["butter"])

    def test_replacing_an_item_that_is_not_there_is_refused(self):
        basket_id = self.basket_id(1, "2015-02-01")
        with self.assertRaises(RepositoryError):
            self.repo.replace_item_in_basket(basket_id, "butter", "tea")

    def test_replacing_with_an_item_already_there_is_refused(self):
        basket_id = self.basket_id(1, "2015-01-01")  # tea, coffee
        with self.assertRaises(RepositoryError):
            self.repo.replace_item_in_basket(basket_id, "tea", "coffee")
        # and the basket is unchanged
        self.assertEqual(self.repo.get_basket(basket_id)["items"], ["coffee", "tea"])


class TestDelete(RepositoryTestCase):

    def test_delete_basket_removes_it_and_its_items(self):
        basket_id = self.basket_id(2, "2015-01-01")
        self.repo.delete_basket(basket_id)
        self.assertIsNone(self.repo.get_basket(basket_id))
        self.assertEqual(self.counts()["baskets"], 3)
        self.assertEqual(self.counts()["records"], 4)  # 7 - 3 items

    def test_delete_missing_basket_raises_error(self):
        with self.assertRaises(RepositoryError):
            self.repo.delete_basket(9999)

    def test_remove_item_from_basket(self):
        basket_id = self.basket_id(2, "2015-01-01")
        was_deleted = self.repo.remove_item_from_basket(basket_id, "butter")
        self.assertFalse(was_deleted)
        self.assertEqual(self.repo.get_basket(basket_id)["items"], ["tea", "whole milk"])

    def test_removing_the_last_item_deletes_the_basket(self):
        basket_id = self.basket_id(1, "2015-02-01")  # only tea
        was_deleted = self.repo.remove_item_from_basket(basket_id, "tea")
        self.assertTrue(was_deleted)
        self.assertIsNone(self.repo.get_basket(basket_id))
        self.assertEqual(self.counts()["baskets"], 3)
        self.assertEqual(self.counts()["records"], 6)  # no orphan item left

    def test_other_baskets_are_untouched_when_one_is_emptied(self):
        basket_id = self.basket_id(1, "2015-02-01")
        self.repo.remove_item_from_basket(basket_id, "tea")
        self.assertEqual(len(self.repo.search_baskets(item_name="tea")), 2)

    def test_removing_an_item_that_is_not_there_is_refused(self):
        basket_id = self.basket_id(1, "2015-02-01")
        with self.assertRaises(RepositoryError):
            self.repo.remove_item_from_basket(basket_id, "butter")


class TestSecurity(RepositoryTestCase):
    """SQL injection: malicious text must be treated as plain data."""

    def test_malicious_item_name_in_search_changes_nothing(self):
        evil = "tea'; DROP TABLE items; --"
        self.assertEqual(self.repo.search_baskets(item_name=evil), [])
        # the table is still there and still full
        self.assertEqual(self.counts()["items"], 4)

    def test_or_one_equals_one_does_not_return_everything(self):
        evil = "x' OR '1'='1"
        self.assertEqual(self.repo.search_baskets(item_name=evil), [])

    def test_malicious_date_is_refused(self):
        with self.assertRaises(RepositoryError):
            self.repo.search_baskets(start_date="2015-01-01'; DELETE FROM transactions; --")
        self.assertEqual(self.counts()["baskets"], 4)

    def test_malicious_member_is_refused(self):
        with self.assertRaises(RepositoryError):
            self.repo.search_baskets(member_id="1 OR 1=1")


class TestNotConnected(unittest.TestCase):

    def test_using_a_closed_database_raises_error(self):
        repo = BasketRepository(DatabaseManager(":memory:"))
        with self.assertRaises(RepositoryError):
            repo.search_baskets()


if __name__ == "__main__":
    unittest.main()
