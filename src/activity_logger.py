"""
activity_logger.py

Keeps a log of what the user did: one line per action, with the time.

    2026-12-10 14:03:22 | SEARCH | member=1808
    2026-12-10 14:04:10 | ADD_BASKET | id=14964 member=7 date=2015-05-05

A log helps with accountability (who changed what, and when) and with
debugging. Two design rules:
    * Logging must NEVER crash the program. If the log file cannot be
      written (disk full, no permission), we note the failure and carry on.
    * Text from the user is cleaned before it is written. A user could type
      a line break to try to forge a fake log entry, so line breaks are
      replaced with spaces.
"""

import os
from datetime import datetime


class ActivityLogger:
    """Appends one line per action to a log file."""

    def __init__(self, log_path):
        self.log_path = log_path
        self.failed = False   # becomes True if a line could not be written

    def _clean(self, text):
        """Remove line breaks so one action is always exactly one line."""
        return str(text).replace("\r", " ").replace("\n", " ").strip()

    def log(self, action, details=""):
        """Write one line to the log."""
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"{stamp} | {self._clean(action)} | {self._clean(details)}\n"
        try:
            folder = os.path.dirname(self.log_path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as file:
                file.write(line)
        except OSError:
            self.failed = True

    def read_last(self, how_many=10):
        """Return the last few log lines (newest last). Empty if there is no log."""
        try:
            with open(self.log_path, "r", encoding="utf-8") as file:
                lines = file.read().splitlines()
        except OSError:
            return []
        return lines[-how_many:]
