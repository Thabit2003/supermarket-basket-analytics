-- schema.sql
--
-- The database design for the supermarket basket system (SQLite).
--
-- How the tables relate:
--
--   categories 1 ---- many items
--   members    1 ---- many transactions   (a transaction = one basket)
--   transactions 1 -- many basket_items -- many 1 items
--
-- A "basket" (transaction) is every item one member bought on one date.
-- basket_items is the link table that says which items are in which basket.
-- It is needed because a basket holds many items and an item appears in
-- many baskets (a many-to-many relationship).

-- ---------------------------------------------------------------------
-- categories: the groups of items, e.g. "dairy and eggs"
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categories (
    category_id   INTEGER PRIMARY KEY,
    name          TEXT    NOT NULL UNIQUE
);

-- ---------------------------------------------------------------------
-- items: every product that can be bought
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS items (
    item_id       INTEGER PRIMARY KEY,
    name          TEXT    NOT NULL UNIQUE,
    category_id   INTEGER NOT NULL,
    FOREIGN KEY (category_id) REFERENCES categories (category_id)
);

-- ---------------------------------------------------------------------
-- members: the registered supermarket members
-- The member number from the dataset is used directly as the key.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS members (
    member_id     INTEGER PRIMARY KEY
);

-- ---------------------------------------------------------------------
-- transactions: one row per basket (one member on one date)
-- UNIQUE (member_id, purchase_date) means a member cannot have two
-- baskets on the same day. That is how we define a basket.
-- Dates are stored as text in the form 2015-07-21, which sorts correctly.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id      INTEGER NOT NULL,
    purchase_date  TEXT    NOT NULL
                   CHECK (purchase_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    UNIQUE (member_id, purchase_date),
    FOREIGN KEY (member_id) REFERENCES members (member_id)
);

-- ---------------------------------------------------------------------
-- basket_items: which items are in which basket
-- The primary key is the PAIR (transaction_id, item_id), so the same item
-- is listed only once in a basket.
-- The raw file has no quantity column, but some member-date-item rows
-- repeat. We cannot be sure a repeat is a second unit and not a mistake, so
-- instead of discarding them we count them in "quantity" (1 if the row
-- appeared once). Analysis that asks "was the item in the basket?" ignores
-- quantity; analysis of units bought uses it.
-- If a basket is deleted, its rows here are deleted too (ON DELETE CASCADE).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS basket_items (
    transaction_id INTEGER NOT NULL,
    item_id        INTEGER NOT NULL,
    quantity       INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    PRIMARY KEY (transaction_id, item_id),
    FOREIGN KEY (transaction_id) REFERENCES transactions (transaction_id)
        ON DELETE CASCADE,
    FOREIGN KEY (item_id) REFERENCES items (item_id)
);

-- ---------------------------------------------------------------------
-- Indexes: make searches by member, date, item and category fast.
-- Without an index SQLite reads every row; with one it jumps straight
-- to the matching rows.
--
-- There is no separate index on transactions (member_id). The UNIQUE
-- (member_id, purchase_date) rule above already creates an index that
-- starts with member_id, and SQLite uses it for searches by member. A
-- second index would only slow down inserts.
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_transactions_date   ON transactions (purchase_date);
CREATE INDEX IF NOT EXISTS idx_basket_items_item   ON basket_items (item_id);
CREATE INDEX IF NOT EXISTS idx_items_category      ON items (category_id);
