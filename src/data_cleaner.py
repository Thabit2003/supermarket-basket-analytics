"""
data_cleaner.py

Step 2 of the system: clean the data.

The cleaner does four jobs, in this order:
    1. Fix item names i.e. spaces, capitals, near-duplicate names.
    2. Turn the Date text into a real date.
    3. Drop duplicate rows.
    4. Save the cleaned data to a new CSV file.

The original file in data/raw is never changed. We only ever write a
new file into data/processed.
"""

import csv
from datetime import datetime


class DataCleanError(Exception):
    """Raised when the data cannot be cleaned or the result cannot be saved."""
    pass


class DataCleaner:
    """Cleans a list of record dictionaries (from DataLoader)."""

    # The date format used in the raw file, e.g. 21-07-2015 (day-month-year).
    RAW_DATE_FORMAT = "%d-%m-%Y"

    # Names that mean the same product. The left side is replaced by the
    # right side. This is a dictionary lookup: old name -> standard name.
    # The names here are already lower case with no extra spaces.
    NAME_FIXES = {
        "bags": "shopping bags",
        "liqueur": "liquor",
    }

    def __init__(self, records):
        self.records = records       # the raw records we were given
        self.cleaned = []            # the cleaned records (filled by clean())
        self.invalid_rows = []       # rows we had to drop because they were bad
        self.duplicates_removed = 0  # how many duplicate rows were dropped
        self.names_changed = 0       # how many item names were altered

    def clean(self):
        """Run every cleaning step and return the cleaned records.

        Each cleaned record is a dictionary with:
            Member_number : int
            Date          : datetime.date
            itemDescription : str (standard name)
        """
        # Start fresh, so calling clean() twice gives the same answer.
        self.cleaned = []
        self.invalid_rows = []
        self.duplicates_removed = 0
        self.names_changed = 0

        seen = set()  # (member, date, item) combinations we have already kept

        for record in self.records:
            fixed = self._fix_record(record)
            if fixed is None:
                self.invalid_rows.append(record)
                continue

            # A tuple can go in a set, so it is a handy "fingerprint" of a row.
            fingerprint = (fixed["Member_number"], fixed["Date"], fixed["itemDescription"])
            if fingerprint in seen:
                self.duplicates_removed += 1
                continue

            seen.add(fingerprint)
            self.cleaned.append(fixed)

        return self.cleaned

    def _fix_record(self, record):
        """Clean one record. Returns None if the record is unusable."""
        try:
            member = int(record["Member_number"].strip())
            date = datetime.strptime(record["Date"].strip(), self.RAW_DATE_FORMAT).date()
        except (ValueError, KeyError):
            return None  # member is not a number, or the date is not valid

        item = self._fix_item_name(record.get("itemDescription", ""))
        if item == "":
            return None  # an item with no name is no use to us

        if item != record["itemDescription"]:
            self.names_changed += 1

        return {"Member_number": member, "Date": date, "itemDescription": item}

    def _fix_item_name(self, name):
        """Standardise one item name: no edge spaces, lower case, merged names."""
        name = name.strip().lower()
        if name in self.NAME_FIXES:
            name = self.NAME_FIXES[name]
        return name

    def save(self, output_path):
        """Write the cleaned records to a CSV file.

        Dates are written as year-month-day (2015-07-21). This format sorts
        correctly as plain text and is the format SQLite expects.
        """
        if len(self.cleaned) == 0:
            raise DataCleanError("There is no cleaned data to save. Run clean() first.")

        try:
            with open(output_path, "w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["Member_number", "Date", "itemDescription"])
                for record in self.cleaned:
                    writer.writerow([
                        record["Member_number"],
                        record["Date"].isoformat(),
                        record["itemDescription"],
                    ])
        except OSError as error:
            raise DataCleanError(f"Could not save '{output_path}': {error}")

    def summary(self):
        """Return a dictionary of counts, ready to print."""
        return {
            "rows_in": len(self.records),
            "rows_out": len(self.cleaned),
            "invalid_rows": len(self.invalid_rows),
            "duplicates_removed": self.duplicates_removed,
            "names_changed": self.names_changed,
        }
