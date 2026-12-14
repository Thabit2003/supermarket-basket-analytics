"""
member_masker.py

Hides member numbers when the program runs in read-only mode.

A member number is a customer ID. Together with dates and items it describes one person's
shopping habits, so it is personal data even though it carries no name. The people who need the
full number are the ones who edit baskets (admin mode). Someone who only looks at the analysis
does not, so in read-only mode every number leaves the server as "***808": only the last three
digits. This is "data minimisation": show each person only what the job needs.

The analysis itself always uses the real numbers. Only what is SENT OUT is masked, so no result
changes. The hiding happens on the server, not in the web page, so a user cannot undo it by
changing the page.

This is a display control, not a login. Who gets which mode is decided by whoever starts the
program (the --read-only flag). A real deployment would tie the mode to a signed-in user's role.
"""

import numbers
import re

KEPT_DIGITS = 3
MASK = "***"
MEMBER_KEYS = ("member", "member_id")           # the names under which a member number is sent
# a member number inside log text: member=7, "member_id": 7 or "member_id": "7"
_IN_TEXT = re.compile(r'(member(?:_id)?"?\s*[=:]\s*"?)(\d+)')


class MemberMasker:
    """Shows a member number in full, or only its last three digits."""

    def __init__(self, hidden=False):
        self.hidden = hidden                    # True = read-only mode: numbers are masked

    def show(self, member):
        """One member number as it may be displayed: 1808 -> '***808' when hidden, else unchanged."""
        if not self.hidden:
            return member
        digits = str(int(member))
        kept = digits[-KEPT_DIGITS:] if len(digits) > KEPT_DIGITS else digits[-1:]
        return MASK + kept

    def hide_in(self, data):
        """A copy of a JSON-ready answer with every member number masked (nothing when not hidden).

        Walks dictionaries and lists. Only whole numbers stored under a member key are changed, so
        an already masked text is left alone and other numbers (baskets, items) are never touched.
        """
        if not self.hidden:
            return data
        if isinstance(data, dict):
            return {key: (self.show(value) if key in MEMBER_KEYS and self._is_number(value)
                          else self.hide_in(value))
                    for key, value in data.items()}
        if isinstance(data, list):
            return [self.hide_in(item) for item in data]
        return data

    def hide_in_text(self, text):
        """The same for one line of text, such as an activity-log line."""
        if not self.hidden:
            return text
        return _IN_TEXT.sub(lambda found: found.group(1) + self.show(found.group(2)), text)

    @staticmethod
    def _is_number(value):
        return isinstance(value, numbers.Integral) and not isinstance(value, bool)
