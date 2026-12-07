# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for AI, individual coursework.

A Python application that loads, cleans, stores, queries, analyses and visualises
supermarket basket data (`Member_number`, `Date`, `itemDescription`).

## Project status

| Step | Feature | Status |
|------|---------|--------|
| 1 | Load the CSV dataset | Done |
| 2 | Clean and validate the data | To do |
| 3 | Store in an SQLite database (CRUD) | To do |
| 4 | Basket analytics and filters | To do |
| 5 | Advanced data structure and algorithm | To do |
| 6 | User interface and charts | To do |
| 7 | Extensions (export, logging, tests) | To do |

## Folder structure

```
supermarket-basket-analytics/
├── main.py              # Starts the program
├── src/                 # All the classes, one file per job
│   └── data_loader.py   # DataLoader: reads the CSV file
├── data/
│   ├── raw/             # The original dataset (never edited)
│   └── processed/       # Cleaned data the program creates
├── outputs/             # Charts and exported reports
└── tests/               # Unit tests
```

## Requirements

- Python 3.10 or newer
- No extra libraries needed yet (more will be listed here as they are added)

## How to run

From the project folder:

```
python main.py
```

## Dataset

`data/raw/Supermarket_dataset_PAI.csv`: 38,765 rows, one row per item bought.

| Column | Meaning | Example |
|--------|---------|---------|
| Member_number | The customer's member ID | 1808 |
| Date | Purchase date, dd-mm-yyyy | 21-07-2015 |
| itemDescription | The item bought | tropical fruit |
