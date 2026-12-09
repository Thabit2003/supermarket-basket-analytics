"""
main.py

The starting point of the program. It does three things:
    1. read the settings (config.json),
    2. make sure the database exists and is filled (building it from the CSV
       file if it is not), and
    3. start the menu.

Run it with:
    py main.py             start the menu (builds the database first if needed)
    py main.py --rebuild   rebuild the database from the CSV file, then start

The pipeline that builds the database is:
    load the CSV  ->  clean it  ->  save the cleaned CSV  ->  build the database
"""

import sys

from src.activity_logger import ActivityLogger
from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.config import AppConfig, ConfigError
from src.data_cleaner import DataCleaner, DataCleanError
from src.data_loader import DataLoader, DataLoadError
from src.database_manager import DatabaseManager, DatabaseError
from src.query_runner import QueryRunner
from src.report_exporter import ReportExporter
from src.item_graph import ItemGraph
from src.user_interface import UserInterface
from src.visualisation_service import VisualisationService

CONFIG_FILE = "config.json"


def build_database(config, database):
    """Run the whole pipeline: CSV -> clean -> cleaned CSV -> database.

    Returns a list of text lines describing what happened, for printing.
    Raises DataLoadError, DataCleanError or DatabaseError if a step fails.
    """
    lines = []

    # Step 1: load
    loader = DataLoader(config.get("raw_csv"))
    records = loader.load()
    lines.append(f"Loaded {loader.row_count()} rows from {config.get('raw_csv')} "
                 f"({len(loader.skipped_rows)} unreadable rows skipped)")

    # Step 2: clean and save
    cleaner = DataCleaner(records)
    cleaner.clean()
    cleaner.save(config.get("clean_csv"))
    s = cleaner.summary()
    lines.append(f"Cleaned: {s['names_changed']} item names fixed, {s['invalid_rows']} invalid rows, "
                 f"{s['duplicates_removed']} repeated rows merged into quantities")
    lines.append(f"{s['rows_out']} basket lines, {s['units']} units. "
                 f"Saved to {config.get('clean_csv')}")

    # Step 3: database
    if database.connection is None:
        database.connect()
    database.drop_tables()   # start fresh, so running it twice gives the same result
    database.create_schema(config.get("schema"))
    database.load_records(cleaner.cleaned, CategoryMapper())
    counts = ", ".join(f"{table} {database.count_rows(table)}" for table in DatabaseManager.TABLES)
    lines.append(f"Database built at {config.get('database')}: {counts}")
    return lines


def database_is_ready(database):
    """True if the database already has baskets in it."""
    try:
        return database.count_rows("basket_items") > 0
    except DatabaseError:
        return False   # the tables do not exist yet


def main():
    try:
        config = AppConfig.load(CONFIG_FILE)
    except ConfigError as error:
        print(f"Settings error: {error}")
        return 1

    database = DatabaseManager(config.get("database"))
    try:
        database.connect()
        if "--rebuild" in sys.argv or not database_is_ready(database):
            print("Building the database from the CSV file...")
            for line in build_database(config, database):
                print("  " + line)
    except (DataLoadError, DataCleanError, DatabaseError) as error:
        print(f"Error: {error}")
        database.close()
        return 1

    repository = BasketRepository(database)
    analytics = BasketAnalytics(database)
    visualiser = VisualisationService(
        analytics,
        # the graph is rebuilt from the database each time it is needed, so it is never out of date
        graph_provider=lambda: ItemGraph.from_baskets([b["items"] for b in repository.search_baskets()]),
        folder=config.get("chart_folder"),
        mission_settings=(config.get("mission_min_together"), config.get("mission_min_lift"),
                          config.get("mission_min_size")),
    )
    interface = UserInterface(
        repository=repository,
        analytics=analytics,
        query_runner=QueryRunner(database),
        exporter=ReportExporter(config.get("export_folder")),
        logger=ActivityLogger(config.get("log_file")),
        config=config,
        refresh_function=lambda: build_database(config, database),
        visualiser=visualiser,
    )
    try:
        interface.run()
    finally:
        database.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
