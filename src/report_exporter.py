"""
report_exporter.py

Saves results to CSV files so they can be opened in Excel or shared.

Files are written into one export folder only. The file name the user
chooses is cleaned first (letters, numbers, - and _ only) so that a name
like "../../secret" cannot make the program write outside that folder. This
kind of attack is called "path traversal".
"""

import os
import re
from datetime import datetime

import pandas as pd

from src.errors import BasketAtlasError


class ExportError(BasketAtlasError):
    """Raised when a file cannot be exported."""
    pass


class ReportExporter:
    """Writes tables to CSV files in the export folder."""

    def __init__(self, folder):
        self.folder = folder

    def _make_path(self, name):
        """Build a safe file path: cleaned name + time stamp + .csv."""
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", str(name))[:60].strip("_")
        if safe == "":
            safe = "export"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return os.path.join(self.folder, f"{safe}_{stamp}.csv")

    def export_table(self, table, name):
        """Save a pandas table as a CSV file. Returns the path of the new file."""
        if table is None or len(table) == 0:
            raise ExportError("There is nothing to export.")
        path = self._make_path(name)
        try:
            os.makedirs(self.folder, exist_ok=True)
            table.to_csv(path, index=False, encoding="utf-8")
        except OSError as error:
            raise ExportError(f"Could not write '{path}': {error}")
        return path

    def export_baskets(self, baskets, name):
        """Save a list of baskets (from BasketRepository.search_baskets) as a CSV file."""
        if not baskets:
            raise ExportError("There is nothing to export.")
        rows = []
        for basket in baskets:
            row = dict(basket)
            row["items"] = "; ".join(basket["items"])   # a list does not fit in one CSV cell
            rows.append(row)
        return self.export_table(pd.DataFrame(rows), name)
