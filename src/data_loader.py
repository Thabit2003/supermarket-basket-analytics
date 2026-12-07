"""
data_loader.py

Step 1 of the system: read the supermarket CSV file into Python.

This file only LOADS the data. It does not clean it (that is the job of
the DataCleaner class in the next step). Keeping these two jobs apart
follows the Single Responsibility Principle: one class, one job.
"""

import csv


class DataLoadError(Exception):
    """Our own exception type, raised when the dataset cannot be loaded.

    Using a custom exception means the rest of the program can catch
    "something went wrong while loading" with a single except block.
    """
    pass


class DataLoader:
    """Reads the supermarket basket CSV file into a list of dictionaries."""

    # The three columns the coursework says the file must have.
    REQUIRED_COLUMNS = ["Member_number", "Date", "itemDescription"]

    def __init__(self, file_path):
        self.file_path = file_path
        self.records = []        # good rows, each one a dictionary
        self.skipped_rows = []   # (line number, row) pairs we could not read

    def load(self):
        """Open the CSV file, check its columns and read every row.

        Returns the list of records. Raises DataLoadError if the file is
        missing, unreadable, empty, or is missing a required column.
        """
        # Start fresh, so calling load() twice does not double the data.
        self.records = []
        self.skipped_rows = []

        try:
            with open(self.file_path, "r", encoding="utf-8-sig", newline="") as file:
                reader = csv.reader(file)

                # The first line of the file is the header (column names).
                header = next(reader, None)
                if header is None:
                    raise DataLoadError(f"The file '{self.file_path}' is empty.")
                header = self._check_header(header)

                # Line 1 was the header, so data starts on line 2.
                line_number = 2
                for row in reader:
                    self._read_row(row, header, line_number)
                    line_number += 1

        except FileNotFoundError:
            raise DataLoadError(f"Could not find the file '{self.file_path}'.")
        except PermissionError:
            raise DataLoadError(f"No permission to open '{self.file_path}'.")
        except UnicodeDecodeError:
            raise DataLoadError(f"'{self.file_path}' is not a readable text file.")

        return self.records

    def _check_header(self, header):
        """Make sure every required column is in the header.

        Returns the header with any spaces around the names removed.
        """
        cleaned_header = []
        for name in header:
            cleaned_header.append(name.strip())

        missing = []
        for column in self.REQUIRED_COLUMNS:
            if column not in cleaned_header:
                missing.append(column)

        if len(missing) > 0:
            raise DataLoadError(f"Missing required column(s): {', '.join(missing)}")

        return cleaned_header

    def _read_row(self, row, header, line_number):
        """Turn one CSV row (a list) into a dictionary and store it.

        Rows that are blank, or have the wrong number of values, are kept
        in skipped_rows so we can report them instead of crashing.
        """
        if len(row) == 0:
            return  # a completely blank line: nothing to read

        if len(row) != len(header):
            self.skipped_rows.append((line_number, row))
            return

        record = {}
        for index in range(len(header)):
            record[header[index]] = row[index]
        self.records.append(record)

    def row_count(self):
        """How many rows were loaded successfully."""
        return len(self.records)

    def preview(self, number_of_rows=5):
        """Return the first few records, to look at the data quickly."""
        return self.records[:number_of_rows]
