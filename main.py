"""
main.py

The starting point of the program. For now it runs three steps:
    1. load the dataset
    2. clean it and save the cleaned copy
    3. build the SQLite database and load the cleaned data into it
"""

from src.data_loader import DataLoader, DataLoadError
from src.data_cleaner import DataCleaner, DataCleanError
from src.category_mapper import CategoryMapper
from src.database_manager import DatabaseManager, DatabaseError

DATA_FILE = "data/raw/Supermarket_dataset_PAI.csv"
CLEAN_FILE = "data/processed/cleaned_supermarket.csv"
DB_FILE = "data/processed/supermarket.db"
SCHEMA_FILE = "sql/schema.sql"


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
    print(f"  Repeats merged:     {summary['duplicates_removed']}")
    print(f"  Rows out:           {summary['rows_out']}")
    print(f"  Units (with qty):   {summary['units']}")
    print(f"Saved cleaned data to {CLEAN_FILE}")
    print()

    # Step 3: build the database and load the cleaned data into it
    database = DatabaseManager(DB_FILE)
    try:
        database.connect()
        database.drop_tables()  # start fresh so running twice gives the same result
        database.create_schema(SCHEMA_FILE)
        database.load_records(cleaner.cleaned, CategoryMapper())

        print(f"Database built at {DB_FILE}:")
        for table in DatabaseManager.TABLES:
            print(f"  {table:14s} {database.count_rows(table)} rows")
    except DatabaseError as error:
        print(f"Error: {error}")
    finally:
        database.close()


if __name__ == "__main__":
    main()
