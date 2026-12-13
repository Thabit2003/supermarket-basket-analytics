-- Examples of changing the data (create, update, delete) and of the rules the database enforces.
--
-- run_examples.py runs these on an in-memory COPY of the database, so the real data is never
-- touched. Foreign keys are switched on, as they are in the program itself.
-- A block is a list of statements; a SELECT shows its rows, anything else shows how many rows it changed.

-- name: 12. INSERT a new basket (a member, a basket, and two item lines)
INSERT OR IGNORE INTO members (member_id) VALUES (9999);
INSERT INTO transactions (member_id, purchase_date) VALUES (9999, '2016-01-05');
INSERT INTO basket_items (transaction_id, item_id, quantity)
  SELECT t.transaction_id, i.item_id, 1
  FROM transactions t, items i
  WHERE t.member_id = 9999 AND i.name IN ('tea', 'coffee');
SELECT t.transaction_id, t.member_id, t.purchase_date, i.name AS item, b.quantity
FROM transactions t
JOIN basket_items b ON b.transaction_id = t.transaction_id
JOIN items i ON i.item_id = b.item_id
WHERE t.member_id = 9999
ORDER BY i.name;

-- name: 13. UPDATE the quantity of one item in that basket
UPDATE basket_items SET quantity = 3
WHERE transaction_id = (SELECT transaction_id FROM transactions WHERE member_id = 9999)
  AND item_id = (SELECT item_id FROM items WHERE name = 'tea');
SELECT i.name AS item, b.quantity
FROM basket_items b
JOIN items i ON i.item_id = b.item_id
WHERE b.transaction_id = (SELECT transaction_id FROM transactions WHERE member_id = 9999)
ORDER BY i.name;

-- name: 14. DELETE the basket (ON DELETE CASCADE removes its item lines too)
DELETE FROM transactions WHERE member_id = 9999;
SELECT COUNT(*) AS item_lines_left_without_a_basket
FROM basket_items b
WHERE NOT EXISTS (SELECT 1 FROM transactions t WHERE t.transaction_id = b.transaction_id);

-- name: 15. The database refuses a date in the wrong format (CHECK constraint)
INSERT INTO transactions (member_id, purchase_date) VALUES (1808, '05/01/2016');

-- name: 16. The database refuses a second basket for the same member on the same day (UNIQUE)
INSERT INTO transactions (member_id, purchase_date)
  SELECT member_id, purchase_date FROM transactions LIMIT 1;

-- name: 17. The database refuses a basket for a member who does not exist (FOREIGN KEY)
INSERT INTO transactions (member_id, purchase_date) VALUES (123456789, '2016-01-05');

-- name: 18. The database refuses a quantity below 1 (CHECK constraint)
UPDATE basket_items SET quantity = 0
WHERE transaction_id = (SELECT MIN(transaction_id) FROM basket_items);
