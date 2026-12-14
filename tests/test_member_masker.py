"""
test_member_masker.py

Tests for MemberMasker: in read-only mode a member number is shown as "***" and its last three
digits; in admin mode nothing changes.

Run all tests from the project root with:
    py -m unittest discover -v
"""

import unittest

import numpy as np

from src.member_masker import MemberMasker


class TestShow(unittest.TestCase):

    def test_only_the_last_three_digits_are_kept(self):
        self.assertEqual(MemberMasker(hidden=True).show(1808), "***808")
        self.assertEqual(MemberMasker(hidden=True).show(4999), "***999")
        self.assertEqual(MemberMasker(hidden=True).show("1808"), "***808")      # a number written as text

    def test_a_short_number_does_not_show_itself_in_full(self):
        self.assertEqual(MemberMasker(hidden=True).show(123), "***3")
        self.assertEqual(MemberMasker(hidden=True).show(7), "***7")

    def test_nothing_is_hidden_in_admin_mode(self):
        self.assertEqual(MemberMasker(hidden=False).show(1808), 1808)
        self.assertEqual(MemberMasker().show(1808), 1808)                      # admin mode is the default

    def test_a_numpy_number_is_masked_too(self):
        self.assertEqual(MemberMasker(hidden=True).show(np.int64(1808)), "***808")


class TestHideIn(unittest.TestCase):

    def setUp(self):
        self.masker = MemberMasker(hidden=True)

    def test_member_keys_are_masked_wherever_they_sit(self):
        data = {"rows": [{"member": 1808, "baskets": 41}, {"member_id": 2552, "basket_size": 3}],
                "nested": {"deeper": [{"member": 3000}]}}
        self.assertEqual(self.masker.hide_in(data), {
            "rows": [{"member": "***808", "baskets": 41}, {"member_id": "***552", "basket_size": 3}],
            "nested": {"deeper": [{"member": "***000"}]}})

    def test_other_numbers_are_left_alone(self):
        data = {"baskets": 14963, "members": 3898, "transaction_id": 1808, "items": ["tea"]}
        self.assertEqual(self.masker.hide_in(data), data)

    def test_text_and_true_false_under_a_member_key_are_left_alone(self):
        data = {"member": "***808", "member_id": None, "flag": {"member": True}}
        self.assertEqual(self.masker.hide_in(data), data)

    def test_the_original_answer_is_not_changed(self):
        data = {"member": 1808}
        self.masker.hide_in(data)
        self.assertEqual(data, {"member": 1808})

    def test_admin_mode_returns_the_answer_unchanged(self):
        data = {"member": 1808}
        self.assertIs(MemberMasker(hidden=False).hide_in(data), data)


class TestHideInText(unittest.TestCase):

    def setUp(self):
        self.masker = MemberMasker(hidden=True)

    def test_log_lines_are_masked_in_both_styles(self):
        self.assertEqual(self.masker.hide_in_text("2026-12-10 14:04:10 | ADD_BASKET | id=14964 member=1808 date=2015-05-05"),
                         "2026-12-10 14:04:10 | ADD_BASKET | id=14964 member=***808 date=2015-05-05")
        self.assertEqual(self.masker.hide_in_text('{"date": "2015-05-05", "member_id": 1808}'),
                         '{"date": "2015-05-05", "member_id": ***808}')
        self.assertEqual(self.masker.hide_in_text('{"member_id": "1808"}'), '{"member_id": "***808"}')

    def test_other_numbers_in_a_line_are_left_alone(self):
        line = "2026-12-10 14:04:10 | DELETE_BASKET | transaction_id=1808"
        self.assertEqual(self.masker.hide_in_text(line), line)

    def test_admin_mode_changes_no_text(self):
        line = "ADD_BASKET | member=1808"
        self.assertEqual(MemberMasker(hidden=False).hide_in_text(line), line)


if __name__ == "__main__":
    unittest.main()
