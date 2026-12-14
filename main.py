"""
main.py

The starting point of the program. It does three things:
    1. read the settings (config.json),
    2. make sure the database exists and is filled (building it from the CSV
       file if it is not), and
    3. start the menu.

Run it with:
    py main.py             start the menu (builds the database first if needed)
    py main.py --rebuild   rebuild the database from the CSV file, then start (asks first;
                           add --yes to skip the question)
    py main.py --web       start the browser version instead (open http://127.0.0.1:8000)
    py main.py --web --read-only   the browser version, with editing switched off

The pipeline that builds the database is:
    load the CSV  ->  clean it  ->  save the cleaned CSV  ->  build the database
"""

import sys

from src.activity_logger import ActivityLogger
from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.category_mapper import CategoryMapper
from src.config import AppConfig, ConfigError
from src.data_cleaner import DataCleaner
from src.data_loader import DataLoader
from src.database_manager import DatabaseManager, DatabaseError
from src.dataset_exporter import DatasetExporter
from src.errors import BasketAtlasError
from src.query_runner import QueryRunner
from src.report_exporter import ReportExporter
from src.item_graph import ItemGraph
from src.member_masker import MemberMasker
from src.user_interface import UserInterface
from src.web_frontend import WebFrontend
from src.visualisation_service import VisualisationService

CONFIG_FILE = "config.json"


def build_database(config, database):
    """Run the whole pipeline: CSV -> clean -> cleaned CSV -> database.

    Returns a list of text lines describing what happened, for printing.
    Raises a BasketAtlasError (DataLoadError, DataCleanError or DatabaseError) if a step fails.
    """
    lines = []

    # load the CSV
    loader = DataLoader(config.get("raw_csv"))
    records = loader.load()
    lines.append(f"Loaded {loader.row_count()} rows from {config.get('raw_csv')} "
                 f"({len(loader.skipped_rows)} unreadable rows skipped)")

    # clean it and save the result
    cleaner = DataCleaner(records)
    cleaner.clean()
    cleaner.save(config.get("clean_csv"))
    s = cleaner.summary()
    lines.append(f"Cleaned: {s['names_changed']} item names fixed, {s['invalid_rows']} invalid rows, "
                 f"{s['duplicates_removed']} repeated rows merged into quantities")
    lines.append(f"{s['rows_out']} basket lines, {s['units']} units. "
                 f"Saved to {config.get('clean_csv')}")

    # build the database
    if database.connection is None:
        database.connect()
    # start fresh, so running it twice gives the same result; all or nothing, so a failure keeps the old data
    database.rebuild(config.get("schema"), cleaner.cleaned, CategoryMapper())
    counts = ", ".join(f"{table} {database.count_rows(table)}" for table in DatabaseManager.TABLES)
    lines.append(f"Database built at {config.get('database')}: {counts}")
    return lines


def should_rebuild(database, arguments, ask=input):
    """True if the database should be built from the CSV file now.

    An empty or missing database is always built. An existing one is only rebuilt when --rebuild
    is given, and a rebuild deletes every basket added, changed or deleted since the last build,
    so it asks first (--yes skips the question, for scripts). No answer counts as no.
    """
    if not database_is_ready(database):
        return True
    if "--rebuild" not in arguments:
        return False
    if "--yes" in arguments:
        return True
    print("--rebuild deletes the current database, including every basket added, changed or")
    print("deleted since it was last built, and builds it again from the CSV file.")
    try:
        return ask("Continue? (y/N): ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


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
        if should_rebuild(database, sys.argv):
            print("Building the database from the CSV file...")
            for line in build_database(config, database):
                print("  " + line)
        elif "--rebuild" in sys.argv:
            print("Nothing was changed.")
    except BasketAtlasError as error:   # every expected failure: bad CSV, bad data, database problem
        print(f"Error: {error}")
        database.close()
        return 1

    repository = BasketRepository(database)
    analytics = BasketAnalytics(database)
    # the graph is rebuilt from the database each time it is asked for, so it is never out of date
    def graph_provider():
        return ItemGraph.from_baskets([b["items"] for b in repository.search_baskets()])

    read_only = "--web" in sys.argv and "--read-only" in sys.argv
    masker = MemberMasker(hidden=read_only)       # read-only mode shows only the last 3 digits of a member number
    visualiser = VisualisationService(analytics, config.get("chart_folder"), masker)
    if "--web" in sys.argv:
        try:
            print("Read-only mode: the page cannot change any data, and member numbers are masked." if read_only
                  else "The page can add, change and delete baskets. Use --read-only to stop that.")
            WebFrontend(analytics, repository, QueryRunner(database, hide_members=read_only), visualiser, graph_provider,
                        logger=ActivityLogger(config.get("log_file")),
                        editable=not read_only, masker=masker).serve()
        except OSError as error:   # most often: the port is already in use
            print(f"Could not start the web server: {error}")
            return 1
        finally:
            database.close()
        return 0
    interface = UserInterface(
        repository=repository,
        analytics=analytics,
        query_runner=QueryRunner(database),
        exporter=ReportExporter(config.get("export_folder")),
        logger=ActivityLogger(config.get("log_file")),
        config=config,
        refresh_function=lambda: build_database(config, database),
        visualiser=visualiser,
        dataset_exporter=DatasetExporter(repository, CategoryMapper(), config.get("export_folder")),
    )
    try:
        interface.run()
    finally:
        database.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
