-- How many duplicate order rows did you remove?
SELECT (SELECT COUNT(*) FROM orders_norm) - (SELECT COUNT(*) FROM orders_dedup)
       AS duplicate_rows_removed;
