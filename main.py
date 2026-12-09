"""
main.py

The starting point of the program. For now it runs two steps:
    1. load the dataset
    2. clean it and save the cleaned copy
"""

from src.data_loader import DataLoader, DataLoadError
from src.data_cleaner import DataCleaner, DataCleanError

DATA_FILE = "data/raw/Supermarket_dataset_PAI.csv"
CLEAN_FILE = "data/processed/cleaned_supermarket.csv"


def main():
    # Step 1: load
    loader = DataLoader(DATA_FILE)

    try:
        records = loader.load()
    except DataLoadError as error:
        print(f"Error: {error}")
        return

    print(f"Loaded {loader.row_count()} rows from {DATA_FILE}")
    print(f"Skipped {len(loader.skipped_rows)} rows that could not be read")
    print()

    # Step 2: clean and save
    cleaner = DataCleaner(records)
    cleaner.clean()

    try:
        cleaner.save(CLEAN_FILE)
    except DataCleanError as error:
        print(f"Error: {error}")
        return

    summary = cleaner.summary()
    print("Cleaning summary:")
    print(f"  Rows in:            {summary['rows_in']}")
    print(f"  Invalid rows:       {summary['invalid_rows']}")
    print(f"  Names changed:      {summary['names_changed']}")
    print(f"  Duplicates removed: {summary['duplicates_removed']}")
    print(f"  Rows out:           {summary['rows_out']}")
    print(f"Saved cleaned data to {CLEAN_FILE}")


if __name__ == "__main__":
    main()
