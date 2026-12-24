-- How many raw rows have timestamps in UTC?
SELECT COUNT(*) FILTER (WHERE is_utc) AS raw_rows_in_utc,
       COUNT(*) FILTER (WHERE is_legacy_pos) AS legacy_pos_rows,
       COUNT(*) FILTER (WHERE utc_marker) AS rows_with_z_or_plus0000
FROM orders_norm;
