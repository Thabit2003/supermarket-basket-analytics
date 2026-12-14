"""
dataset_exporter.py

Writes the data as plain tables that a machine-learning library can read without any of this
project's code:

    basket_matrix.csv    one row per basket, one 0/1 column per item (1 = the basket holds it)
    member_features.csv  one row per member: how often, how much and how recently they shop,
                         and what share of their purchases falls in each category
    data_dictionary.csv  every column of both files: its type and what it means

Member numbers are personal data, so by default they are replaced by a pseudonym: a keyed hash
(HMAC) whose key is random for each export and thrown away. The same member gets the same
pseudonym in both files, so the tables can still be joined and a train/test split can keep a
member's baskets together, but nobody holding the files can recover the real number, and two
exports cannot be matched to each other. Pass keep_member_numbers=True when the real numbers are
needed, for example to act on a prediction.
"""

import hashlib
import hmac
import os
import re
import secrets
from datetime import date, datetime

import numpy as np
import pandas as pd

from src.errors import BasketAtlasError

PSEUDONYM_LENGTH = 12        # hex characters kept: 48 bits, so a clash among thousands of members is very unlikely


class DatasetError(BasketAtlasError):
    """Raised when the dataset files cannot be made."""
    pass


class DatasetExporter:
    """Builds the basket matrix, the member feature table and the data dictionary."""

    def __init__(self, repository, category_mapper, folder):
        self.repository = repository
        self.category_mapper = category_mapper
        self.folder = folder

    # ------------------------------------------------------------------
    # Building the tables
    # ------------------------------------------------------------------
    def _baskets(self):
        baskets = self.repository.search_baskets()
        if not baskets:
            raise DatasetError("There are no baskets to export.")
        return sorted(baskets, key=lambda b: b["transaction_id"])

    @staticmethod
    def member_keys(members, keep_member_numbers=False):
        """member number -> the value written to the files (the number itself, or a pseudonym)."""
        if keep_member_numbers:
            return {member: member for member in members}
        secret = secrets.token_bytes(32)           # used for this export only, then forgotten
        keys = {member: "m_" + hmac.new(secret, str(member).encode(), hashlib.sha256).hexdigest()[:PSEUDONYM_LENGTH]
                for member in members}
        if len(set(keys.values())) != len(keys):
            raise DatasetError("Two members received the same pseudonym. Run the export again.")
        return keys

    def basket_matrix(self, keys=None):
        """A table with basket_id, member_key, purchase_date and one 0/1 column per item."""
        baskets = self._baskets()
        keys = keys or self.member_keys({b["member_id"] for b in baskets})
        items = sorted({name for b in baskets for name in b["items"]})
        column = {name: index for index, name in enumerate(items)}
        matrix = np.zeros((len(baskets), len(items)), dtype=np.int8)
        for row, basket in enumerate(baskets):
            for name in basket["items"]:
                matrix[row, column[name]] = 1
        table = pd.DataFrame(matrix, columns=items)
        table.insert(0, "purchase_date", [b["purchase_date"] for b in baskets])
        table.insert(0, "member_key", [keys[b["member_id"]] for b in baskets])
        table.insert(0, "basket_id", [b["transaction_id"] for b in baskets])
        return table

    @staticmethod
    def share_column(category):
        """The column name for a category's share, e.g. 'dairy and eggs' -> 'share_dairy_and_eggs'."""
        return "share_" + re.sub(r"[^a-z0-9]+", "_", category.lower()).strip("_")

    def member_features(self, keys=None):
        """A table with one row per member. Recency is counted from the last date in the data."""
        baskets = self._baskets()
        keys = keys or self.member_keys({b["member_id"] for b in baskets})
        last_date = date.fromisoformat(max(b["purchase_date"] for b in baskets))
        categories = self.category_mapper.category_names()

        people = {}
        for basket in baskets:
            person = people.setdefault(basket["member_id"], {"days": set(), "sizes": [], "units": 0,
                                                             "items": set(), "bought": dict.fromkeys(categories, 0)})
            person["days"].add(date.fromisoformat(basket["purchase_date"]))
            person["sizes"].append(basket["basket_size"])
            person["units"] += basket["units"]
            person["items"].update(basket["items"])
            for name in basket["items"]:
                person["bought"][self.category_mapper.get_category(name)] += 1

        rows = []
        for member, person in people.items():
            days = sorted(person["days"])
            gaps = [(later - earlier).days for earlier, later in zip(days, days[1:])]
            total = sum(person["bought"].values())
            row = {"member_key": keys[member],
                   "baskets": len(person["sizes"]),
                   "units": person["units"],
                   "different_items": len(person["items"]),
                   "avg_basket_size": round(sum(person["sizes"]) / len(person["sizes"]), 2),
                   "recency_days": (last_date - days[-1]).days,
                   "tenure_days": (days[-1] - days[0]).days,
                   "mean_gap_days": round(sum(gaps) / len(gaps), 2) if gaps else None}
            for category in categories:
                row[self.share_column(category)] = round(person["bought"][category] / total, 4)
            rows.append(row)
        return pd.DataFrame(rows).sort_values("member_key", kind="stable").reset_index(drop=True)

    def data_dictionary(self, matrix, features):
        """A table that describes every column of the two files above."""
        member_text = ("Pseudonym of the member: a keyed hash that is different in every export and cannot be "
                       "reversed. The same member has the same value in basket_matrix.csv and member_features.csv.")
        if pd.api.types.is_integer_dtype(features["member_key"]):
            member_text = ("The member number from the dataset. This is personal data: do not share the file "
                           "outside the people who need it.")
        rows = [
            ("basket_matrix.csv", "basket_id", "integer", "Number of the basket (one member's shopping on one day)."),
            ("basket_matrix.csv", "member_key", "text or integer", member_text),
            ("basket_matrix.csv", "purchase_date", "date (YYYY-MM-DD)", "The day of the purchase."),
        ]
        for name in matrix.columns[3:]:
            rows.append(("basket_matrix.csv", name, "integer, 0 or 1",
                         f"1 if the basket contains '{name}' (category: {self.category_mapper.get_category(name)}), "
                         "otherwise 0. Quantities are not kept: a basket either holds the item or not."))
        rows += [
            ("member_features.csv", "member_key", "text or integer", member_text),
            ("member_features.csv", "baskets", "integer", "Number of baskets (shopping days) of the member."),
            ("member_features.csv", "units", "integer", "Total number of units bought, counting quantities."),
            ("member_features.csv", "different_items", "integer", "How many different items the member has ever bought."),
            ("member_features.csv", "avg_basket_size", "number", "Average number of different items per basket."),
            ("member_features.csv", "recency_days", "integer",
             "Days between the member's last basket and the last date in the data (0 = shopped on the final day)."),
            ("member_features.csv", "tenure_days", "integer",
             "Days between the member's first and last basket (0 = a single shopping day)."),
            ("member_features.csv", "mean_gap_days", "number",
             "Average days between the member's shopping days. Empty for a member with only one basket."),
        ]
        for category in self.category_mapper.category_names():
            rows.append(("member_features.csv", self.share_column(category), "number between 0 and 1",
                         f"Share of the member's item purchases that were in the category '{category}'. "
                         "The shares of one member add up to 1."))
        described = {(file, column) for file, column, _, _ in rows}
        present = ({("basket_matrix.csv", column) for column in matrix.columns}
                   | {("member_features.csv", column) for column in features.columns})
        if described != present:                  # the dictionary must never disagree with the files
            raise DatasetError(f"The dictionary and the tables differ in: {sorted(described ^ present)}")
        return pd.DataFrame(rows, columns=["file", "column", "type", "meaning"])

    # ------------------------------------------------------------------
    # Writing the files
    # ------------------------------------------------------------------
    def export_all(self, keep_member_numbers=False):
        """Write the three files into a new folder. Returns {"folder": ..., "basket_matrix": path, ...}."""
        baskets = self._baskets()
        keys = self.member_keys({b["member_id"] for b in baskets}, keep_member_numbers)
        matrix = self.basket_matrix(keys)
        features = self.member_features(keys)
        dictionary = self.data_dictionary(matrix, features)

        folder = os.path.join(self.folder, "ai_dataset_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
        paths = {"folder": folder}
        try:
            os.makedirs(folder, exist_ok=True)
            for name, table in (("basket_matrix", matrix), ("member_features", features),
                                ("data_dictionary", dictionary)):
                paths[name] = os.path.join(folder, name + ".csv")
                table.to_csv(paths[name], index=False, encoding="utf-8")
        except OSError as error:
            raise DatasetError(f"Could not write the dataset files: {error}")
        return paths
