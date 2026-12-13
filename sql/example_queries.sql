-- Example SQL queries for the supermarket basket database (schema: sql/schema.sql).
--
-- Each block starts with "-- name:" and ends at the next one. run_examples.py runs every
-- block against the real database and writes the results to example_outputs.md.
--
-- Tables:
--   categories   (category_id, name)
--   items        (item_id, name, category_id)
--   members      (member_id)
--   transactions (transaction_id, member_id, purchase_date)     one row per basket
--   basket_items (transaction_id, item_id, quantity)            one row per item in a basket

-- name: 1. How big is the data? (COUNT on every table)
SELECT 'members' AS table_name, COUNT(*) AS rows_in_table FROM members
UNION ALL SELECT 'categories', COUNT(*) FROM categories
UNION ALL SELECT 'items', COUNT(*) FROM items
UNION ALL SELECT 'transactions (baskets)', COUNT(*) FROM transactions
UNION ALL SELECT 'basket_items (item lines)', COUNT(*) FROM basket_items;

-- name: 2. Ten most frequently bought items (JOIN, GROUP BY, ORDER BY, LIMIT)
SELECT i.name AS item, COUNT(*) AS baskets
FROM basket_items b
JOIN items i ON i.item_id = b.item_id
GROUP BY i.item_id
ORDER BY baskets DESC, item
LIMIT 10;

-- name: 3. Purchases per category (three-table JOIN)
SELECT c.name AS category, COUNT(*) AS purchases, COUNT(DISTINCT i.item_id) AS different_items
FROM basket_items b
JOIN items i ON i.item_id = b.item_id
JOIN categories c ON c.category_id = i.category_id
GROUP BY c.category_id
ORDER BY purchases DESC
LIMIT 8;

-- name: 4. Baskets per month (substr on an ISO date, GROUP BY)
SELECT substr(purchase_date, 1, 7) AS month, COUNT(*) AS baskets
FROM transactions
GROUP BY month
ORDER BY month
LIMIT 12;

-- name: 5. Busiest day of the week (strftime)
SELECT CASE strftime('%w', purchase_date)
         WHEN '0' THEN 'Sunday' WHEN '1' THEN 'Monday' WHEN '2' THEN 'Tuesday'
         WHEN '3' THEN 'Wednesday' WHEN '4' THEN 'Thursday' WHEN '5' THEN 'Friday'
         ELSE 'Saturday' END AS weekday,
       COUNT(*) AS baskets
FROM transactions
GROUP BY strftime('%w', purchase_date)
ORDER BY baskets DESC;

-- name: 6. Members with at least 7 baskets (GROUP BY ... HAVING)
SELECT member_id, COUNT(*) AS baskets
FROM transactions
GROUP BY member_id
HAVING COUNT(*) >= 7
ORDER BY baskets DESC, member_id
LIMIT 10;

-- name: 7. How many different items are in a basket? (a subquery in FROM)
SELECT basket_size, COUNT(*) AS baskets
FROM (SELECT transaction_id, COUNT(*) AS basket_size
      FROM basket_items
      GROUP BY transaction_id)
GROUP BY basket_size
ORDER BY basket_size;

-- name: 8. Share of members who came back (aggregate over a subquery)
SELECT COUNT(*) AS members,
       SUM(visits > 1) AS came_back,
       ROUND(100.0 * SUM(visits > 1) / COUNT(*), 1) AS percent_came_back
FROM (SELECT member_id, COUNT(*) AS visits FROM transactions GROUP BY member_id);

-- name: 9. What is bought together with yogurt? (a self-JOIN on basket_items)
SELECT other.name AS bought_with, COUNT(*) AS baskets_together
FROM basket_items a
JOIN items yogurt ON yogurt.item_id = a.item_id AND yogurt.name = 'yogurt'
JOIN basket_items b ON b.transaction_id = a.transaction_id AND b.item_id <> a.item_id
JOIN items other ON other.item_id = b.item_id
GROUP BY other.item_id
ORDER BY baskets_together DESC, bought_with
LIMIT 10;

-- name: 10. Search: baskets with yogurt between two dates (filters: item and date range)
SELECT t.transaction_id, t.member_id, t.purchase_date,
       COUNT(*) AS items, GROUP_CONCAT(i.name, ', ') AS contents
FROM transactions t
JOIN basket_items b ON b.transaction_id = t.transaction_id
JOIN items i ON i.item_id = b.item_id
WHERE t.purchase_date BETWEEN '2015-06-01' AND '2015-06-30'
  AND t.transaction_id IN (SELECT b2.transaction_id
                           FROM basket_items b2
                           JOIN items i2 ON i2.item_id = b2.item_id
                           WHERE i2.name = 'yogurt')
GROUP BY t.transaction_id
ORDER BY t.purchase_date, t.transaction_id
LIMIT 5;

-- name: 11. Search: large baskets (filter on basket size with HAVING)
SELECT t.transaction_id, t.member_id, t.purchase_date, COUNT(*) AS items
FROM transactions t
JOIN basket_items b ON b.transaction_id = t.transaction_id
GROUP BY t.transaction_id
HAVING COUNT(*) >= 9
ORDER BY items DESC, t.transaction_id
LIMIT 5;
