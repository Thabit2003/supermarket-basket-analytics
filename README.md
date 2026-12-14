# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for AI, individual coursework.

A Python application that loads, cleans, stores, queries, analyses and visualises supermarket
basket data (`Member_number`, `Date`, `itemDescription`). It has a terminal menu and a browser
version ("Basket Atlas"), both working on the same SQLite database.

![The Basket Atlas dashboard](screenshots/dashboard.png)

## What it does

| Area | What you can do |
|------|-----------------|
| Data | Load the CSV, clean it (names, duplicates, dates), rebuild the database at any time. A rebuild asks first and is all or nothing: if it fails, the old database is kept |
| Database | Five linked SQLite tables; search baskets by member, item, date range or size; add, change and delete baskets |
| Analytics | Top and least bought items, categories, members, monthly and daily activity, basket sizes, repeat customers |
| Graph | Items bought together as a graph: top pairs and recommendations (heap), "two steps away" items (breadth-first search), and a hold-out test that checks whether the suggestions beat a plain most-popular list |
| SQL | A read-only SQL console with the table list and ready-made example queries |
| Charts | Seven report-quality charts drawn with matplotlib, saved as PNG files |
| AI-ready data | Writes a 0/1 basket-by-item matrix, a feature table for each member and a data dictionary as CSV files for machine learning. Member numbers become pseudonyms unless you choose to keep them |
| Extras | Export to CSV, activity log, settings file, input checking, 577 Python unit tests plus 16 for the browser code, ask-the-data chat assistant, demand forecast (time series and linear regression), customer segments and churn alerts |

## Install

You need Python 3.10 or newer (developed on 3.12).

```
pip install -r requirements.txt
```

## Run it

From the project folder (on Windows `py` works in place of `python`):

| Command | What happens |
|---------|--------------|
| `python main.py` | Starts the terminal menu. The first run builds the database from the CSV. |
| `python main.py --rebuild` | Rebuilds the database from the CSV file, then starts the menu. It asks first, because it replaces every change made since the last build (`--yes` skips the question) |
| `python main.py --web` | Starts the browser version in **admin mode** (can add, change and delete baskets). Open http://127.0.0.1:8000 |
| `python main.py --web --read-only` | The browser version in **read-only mode**: it can look at everything and change nothing, and member numbers are masked (see Privacy) |

Press Ctrl+C in the terminal to stop the web server.

### The terminal menu

Choose a number and press Enter. `0` goes back. The main menu has: dataset overview, item
popularity, members and activity over time, basket sizes and repeat purchases, search and filter
baskets, add / change / delete a basket, item relationships (pairs, recommendations, hidden links,
most connected items, a test of the suggestions), an SQL query, charts, export data for machine learning, refresh data and the recent activity log.

### The browser version

| Section | Page | Question it answers |
|---------|------|---------------------|
| Analyse | Dashboard | How is the shop doing over a date range? Find baskets by filters, or with your own SQL, and download the result as a CSV file |
| Analyse | Ask the data | Plain-English questions, answered from the database (no outside AI service) |
| Analyse | Explore an item | What is this item bought with, and do such suggestions actually work? |
| Analyse | Categories | Where do the purchases go? |
| Predict | Demand forecast | What are the next months of baskets likely to be? |
| Predict | Customers | Which kinds of shopper are there, and who has gone quiet? |
| Admin | Edit baskets | Add, change and delete baskets (admin mode only; hidden in read-only mode) |
| Export | Report charts | The print-quality charts drawn by Python |

Press Ctrl+K to jump to any page, an item or a basket number.

**Safety:** the server only listens on this computer (127.0.0.1). Every change needs a secret
token and a matching origin, edits are blocked in read-only mode, and the SQL tab accepts one
`SELECT` only, on a read-only connection, with at most 200 rows and a 2-second limit. There is no login: the mode is
chosen by how you start the program.

**Privacy:** a member number is a customer ID, so it counts as personal data even without a name. In admin mode the
numbers are shown in full, because editing a basket needs them. In read-only mode every number leaves the server as
`***808` (only the last three digits), in the tables, baskets, chat answers, charts, CSV download and activity log. The
member filter and the single-member lookup are switched off, and the SQL tab refuses any query that reads the
`member_id` column, however it is written. The analysis still uses the real numbers, so no result changes. This is a
display control, not access control: whoever starts the program chooses the mode. A shared deployment would tie the
mode to a signed-in person's role, and would also pseudonymise the IDs when the data is loaded.

## Project layout

```
supermarket-basket-analytics/
├── main.py              Starts the program and wires the classes together
├── config.json          File paths and settings
├── requirements.txt     The libraries to install
├── src/                 The classes, one file per job (see below)
├── web/                 The browser front end (HTML, CSS, JavaScript)
├── sql/                 The database design (schema.sql) and the SQL examples (see below)
├── benchmarks/          Timing tests for the heap, graph storage and indexes
├── analysis/            Test of whether the item links are stronger than chance, and a check that the tests catch planted bugs
├── data/
│   ├── raw/             The original dataset (never edited)
│   └── processed/       The cleaned CSV and the database the program builds
├── outputs/             Charts, exported CSV files and the activity log
└── tests/               Unit tests
```

### The classes in `src/`

| File | Class | Job |
|------|-------|-----|
| `data_loader.py` | DataLoader | Reads the raw CSV |
| `data_cleaner.py` | DataCleaner | Fixes names, merges repeated rows into quantities, converts dates |
| `category_mapper.py` | CategoryMapper | Groups the 165 items into 15 categories |
| `database_manager.py` | DatabaseManager | Creates the tables and loads the cleaned data |
| `basket_repository.py` | BasketRepository | Searches baskets and adds, changes and deletes them (all checked) |
| `basket_analytics.py` | BasketAnalytics | Read-only questions about the data, answered as tables |
| `query_runner.py` | QueryRunner | Runs a user's SELECT query safely and lists the tables |
| `member_masker.py` | MemberMasker | Shows only the last three digits of a member number in read-only mode |
| `errors.py` | BasketAtlasError | The one parent of every error the program raises on purpose, so one `except` can catch them all |
| `item_graph.py` | ItemGraph | The graph of items bought together |
| `graph_algorithms.py` | GraphAlgorithms | Heap ranking and breadth-first search on the graph |
| `recommender_evaluator.py` | RecommenderEvaluator | Hold-out test of the suggestions against random and most-popular baselines |
| `demand_forecaster.py` | DemandForecaster | Time series and linear regression forecast |
| `customer_segmenter.py` | CustomerSegmenter | Groups members who shop alike (k-means) |
| `churn_monitor.py` | ChurnMonitor | Finds members who are overdue, and checks the warning against history |
| `chat_assistant.py` | ChatAssistant | Answers plain-English questions from the database |
| `visualisation_service.py` | VisualisationService | Draws the report charts |
| `report_exporter.py` | ReportExporter | Saves tables as CSV |
| `dataset_exporter.py` | DatasetExporter | Writes the basket matrix, member features and data dictionary for machine learning |
| `activity_logger.py` | ActivityLogger | Writes a timestamped line for every action |
| `config.py` | AppConfig | Reads `config.json` |
| `user_interface.py` | UserInterface | The terminal menu |
| `web_frontend.py` | WebFrontend | The local web server behind the browser version |

The data flows like this: CSV, DataLoader, DataCleaner, cleaned CSV, DatabaseManager, SQLite.
BasketRepository, BasketAnalytics and QueryRunner then read the database, and the terminal menu
and the web server use them.

## The database

Five tables (see `sql/schema.sql`):

```
categories (category_id, name)
items (item_id, name, category_id -> categories)
members (member_id)
transactions (transaction_id, member_id -> members, purchase_date)   one row per basket
basket_items (transaction_id -> transactions, item_id -> items, quantity)
```

A basket is one member's purchases on one day, so `(member_id, purchase_date)` is unique.
Deleting a basket deletes its items (`ON DELETE CASCADE`). Every value that comes from a user
goes into SQL as a `?` placeholder, never into the SQL text.

### SQL examples

`sql/example_queries.sql` has 11 read queries (joins, grouping, subqueries, a self-join, search
filters) and `sql/crud_examples.sql` shows inserting, updating and deleting a basket, plus four
rules the database refuses to break. `sql/example_outputs.md` holds every query with its real
output, and an `EXPLAIN QUERY PLAN` comparison with and without the indexes. To regenerate it:

```
python sql/run_examples.py > sql/example_outputs.md
```

The queries that change data run on an in-memory copy, so the real database is never touched.

### Benchmarks

`benchmarks/run_benchmarks.py` measures the efficiency claims: heap against sorting for the best k
items, the dictionary-based graph against a list scan, and indexes against none. The results are in
`benchmarks/results.md`. To rerun them (about a minute):

```
python benchmarks/run_benchmarks.py > benchmarks/results.md
```

### Are the item links real?

`analysis/pair_significance.py` asks whether any "bought together" link is stronger than chance, with a
shuffle test and a significance test for every pair. Results: `analysis/pair_significance_results.md`.
To rerun it (about two minutes): `python analysis/pair_significance.py`.

`analysis/robustness_checks.py` repeats the suggestion hold-out test inside 2014 and inside 2015 on their own,
and tests pair significance with a Benjamini-Hochberg false-discovery-rate correction as well as
Bonferroni, including pairs bought together LESS often than chance. To rerun it:
`python analysis/robustness_checks.py`.

`analysis/popularity_depth.py` asks why no item link beats the plain popularity list in the hold-out test. It
repeats the same split and adds a member-history method, results by basket size, and how strong the
pairs really are. To rerun it: `python analysis/popularity_depth.py`.

### Do the tests catch bugs?

High coverage only shows that code ran, not that its results were checked.
`analysis/mutation_check.py` plants one deliberate bug at a time in a temporary copy of the project
(38 bugs across 17 source files, for example a date filter that drops the first day, a missing security
token check, or read-only mode showing a full member number), runs the whole test suite, and
reports whether any test failed. The real project is never changed. It does not use mutmut, which
needs Unix. Result: all 38 were caught (37 by failing tests; one, the 2-second query limit, by the
tests running for ever and being stopped after two minutes). Earlier runs missed 5, which showed
tests that were missing; they were added. To rerun it (about ten minutes): `python analysis/mutation_check.py`.

## The dataset

`data/raw/Supermarket_dataset_PAI.csv`: 38,765 rows, one row per item bought.

| Column | Meaning | Example |
|--------|---------|---------|
| Member_number | The customer's member ID | 1808 |
| Date | Purchase date, dd-mm-yyyy | 21-07-2015 |
| itemDescription | The item bought | tropical fruit |

After cleaning: 836 item names tidied, 759 repeated rows merged into quantities, giving 38,006
basket lines in 14,963 baskets from 3,898 members and 165 items, from 2014-01-01 to 2015-12-30.
The categories are our own grouping, because the dataset has none.

## Tests

```
python -m unittest discover -s tests
```

577 tests, all passing. To see how much code they run (about 97%):

```
pip install coverage
coverage run --source=src -m unittest discover -s tests
coverage report
```

The browser code in `web/` has its own tests for the parts that do not need a real page (number
formatting, building request URLs, reading the server's answer, axis maths). They use Node's built-in
test runner, so nothing needs installing beyond Node 20.19 or newer:

```
node --test "tests/js/*.test.mjs"
```

## Notes on the analysis

- The forecast compares five methods by predicting the last six months one month at a time, and
  it says plainly when nothing beats "same as last month". On this data the shop's baskets per
  month fall at a statistically significant rate, but that is mostly one drop at the start of
  2015, so a straight line is only a rough guide.
- Customer segments and churn alerts are estimates from two years of history, not certainties.
  The churn page shows how often the warning was right when checked against what happened.

## AI use

The author designed the structure of the program, how the classes fit together and the features,
and wrote the back end (`src/`) with the help of AI. The browser front end in `web/` was generated
with AI and tested by the author. The reflective report explains where and how AI was used and how
the output was checked.
