"""
main.py

The starting point of the program. For now it only runs step 1:
load the dataset and print a short summary.
"""

from src.data_loader import DataLoader, DataLoadError

DATA_FILE = "data/raw/Supermarket_dataset_PAI.csv"


def main():
    loader = DataLoader(DATA_FILE)

    try:
        records = loader.load()
    except DataLoadError as error:
        print(f"Error: {error}")
        return

    print(f"Loaded {loader.row_count()} rows from {DATA_FILE}")
    print(f"Skipped {len(loader.skipped_rows)} rows that could not be read")
    print()
    print("First 5 rows:")
    for record in loader.preview(5):
        print(record)


if __name__ == "__main__":
    main()
