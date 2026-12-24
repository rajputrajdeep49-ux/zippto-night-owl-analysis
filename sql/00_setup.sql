
-- =====================================================================
-- 00_setup.sql : cleaning + cost model.  Every question query reads from
-- the tables built here.  Assumptions are commented inline.
-- =====================================================================

-- 1. Load everything as TEXT so nothing is silently coerced.
CREATE OR REPLACE TABLE raw_orders AS
SELECT *, row_number() OVER () AS raw_row_id
FROM read_csv('data/orders.csv', all_varchar = true, header = true);

-- 2. Normalise: trim text, map city aliases, parse numbers, detect UTC rows,
--    convert every timestamp to IST.
--    A row is UTC if source_system = 'legacy_pos' OR the timestamp text ends in
--    Z / +00:00 / +0000.  UTC rows get +05:30; all other rows are already IST.
CREATE OR REPLACE TABLE orders_norm AS
SELECT
    raw_row_id, order_id, customer_id, store_id, city_raw, city, status,
    source_system, gmv, discount, delivery_fee, promised_min, delivered_min,
    is_test, is_legacy_pos, utc_marker,
    (is_legacy_pos OR utc_marker) AS is_utc,
    ts_text_stripped + to_minutes(CASE WHEN (is_legacy_pos OR utc_marker)
                                       THEN 330 ELSE 0 END) AS order_ts_ist
FROM (
    SELECT
        raw_row_id,
        trim(order_id)                                AS order_id,
        NULLIF(trim(customer_id), '')                 AS customer_id,
        NULLIF(trim(store_id), '')                    AS store_id,
        city                                          AS city_raw,
        (CASE regexp_replace(lower(trim(city)), '[^a-z]', '', 'g') WHEN 'mumbai' THEN 'Mumbai' WHEN 'bombay' THEN 'Mumbai' WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru' WHEN 'gurugram' THEN 'Gurugram' WHEN 'gurgaon' THEN 'Gurugram' WHEN 'ggn' THEN 'Gurugram' WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd' THEN 'Hyderabad' END)                           AS city,
        lower(trim(status))                           AS status,
        lower(trim(source_system))                    AS source_system,
        TRY_CAST(NULLIF(trim(gmv), '') AS DOUBLE)           AS gmv,
        coalesce(TRY_CAST(NULLIF(trim(discount), '') AS DOUBLE), 0)     AS discount,
        coalesce(TRY_CAST(NULLIF(trim(delivery_fee), '') AS DOUBLE), 0) AS delivery_fee,
        TRY_CAST(NULLIF(trim(promised_minutes), '') AS DOUBLE)    AS promised_min,
        TRY_CAST(NULLIF(trim(delivered_minutes), '') AS DOUBLE)   AS delivered_min,
        coalesce(lower(trim(is_test)), '') IN ('true','1','yes','y','t')         AS is_test,
        coalesce(lower(trim(source_system)), '') = 'legacy_pos'   AS is_legacy_pos,
        coalesce(regexp_matches(trim(created_at), '(Z|\+00:00|\+0000)$'), false) AS utc_marker,
        TRY_CAST(regexp_replace(trim(created_at), '(Z|\+00:00|\+0000)$', '') AS TIMESTAMP)
                                                                  AS ts_text_stripped
    FROM raw_orders
);

-- 3. De-duplicate on order_id (keep the earliest IST timestamp).
CREATE OR REPLACE TABLE orders_dedup AS
SELECT * FROM orders_norm
QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY order_ts_ist, raw_row_id) = 1;

-- 4. Drop test orders.
CREATE OR REPLACE TABLE orders_clean AS
SELECT * FROM orders_dedup WHERE NOT is_test;

-- 5. Refunds are separate rows whose order_id ends in '-R' (or status 'refunded').
--    Link them back to the original order and sum partial refunds.
CREATE OR REPLACE TABLE refunds AS
SELECT regexp_replace(order_id, '-R$', '') AS order_id,
       SUM(abs(gmv))                       AS refund_amount
FROM orders_clean
WHERE regexp_matches(order_id, '-R$') OR status = 'refunded'
GROUP BY 1;

-- 6. Cost inputs.
CREATE OR REPLACE TABLE rider_cost AS
SELECT TRY_CAST(trim("hour") AS INTEGER)             AS hr,
       TRY_CAST(trim(rider_cost_per_order) AS DOUBLE) AS rider_cost
FROM read_csv('data/cost_rider_by_hour.csv', all_varchar = true, header = true);

-- 7. Delivered orders, all 16 weeks (Q1).  Night = IST hour 0..3.
CREATE OR REPLACE TABLE delivered_all AS
SELECT
    o.order_id, o.customer_id, o.store_id, o.city, o.order_ts_ist,
    CAST(extract(hour FROM o.order_ts_ist) AS INTEGER)               AS hour_ist,
    CASE WHEN extract(hour FROM o.order_ts_ist) < 4
         THEN 'night' ELSE 'day' END                                  AS period,
    coalesce(o.gmv, 0)                                                AS gmv,
    o.discount, o.delivery_fee,
    coalesce(r.refund_amount, 0)                                      AS refund_amount,
    CAST(o.delivered_min <= o.promised_min AS INTEGER)                AS on_time,
    o.delivered_min, o.promised_min
FROM orders_clean o
LEFT JOIN refunds r ON r.order_id = o.order_id
WHERE o.status = 'delivered' AND NOT regexp_matches(o.order_id, '-R$');

-- 8. Since-launch orders with the full cost stack.
--    net_revenue = gross_margin * (GMV - discount) + delivery_fee
--    discount is deducted before applying the goods gross-margin rate.
--    variable_cm = net_revenue - rider_cost(hour) - packaging
CREATE OR REPLACE TABLE delivered_launch AS
SELECT
    d.*,
    rc.rider_cost,
    CAST(7.0 AS DOUBLE) AS packaging_cost,
        (CAST(0.22 AS DOUBLE) * (d.gmv - d.discount) + d.delivery_fee) AS net_revenue,
    (CAST(0.22 AS DOUBLE) * (d.gmv - d.discount) + d.delivery_fee) - rc.rider_cost - CAST(7.0 AS DOUBLE) AS variable_cm
FROM delivered_all d
LEFT JOIN rider_cost rc ON rc.hr = d.hour_ist
WHERE d.order_ts_ist >= TIMESTAMP '2026-09-28 00:00:00';

-- 9. Night store cost: every night-enabled store x every night since launch,
--    whether or not it received an order.
CREATE OR REPLACE TABLE night_stores AS
SELECT trim(store_id) AS store_id, (CASE regexp_replace(lower(trim(city)), '[^a-z]', '', 'g') WHEN 'mumbai' THEN 'Mumbai' WHEN 'bombay' THEN 'Mumbai' WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru' WHEN 'gurugram' THEN 'Gurugram' WHEN 'gurgaon' THEN 'Gurugram' WHEN 'ggn' THEN 'Gurugram' WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd' THEN 'Hyderabad' END) AS city
FROM read_csv('data/stores.csv', all_varchar = true, header = true)
WHERE coalesce(lower(trim(night_enabled)), '') IN ('true','1','yes','y','t')
QUALIFY row_number() OVER (PARTITION BY trim(store_id) ORDER BY trim(store_id)) = 1;

CREATE OR REPLACE TABLE night_dates AS
SELECT CAST(d AS DATE) AS night_date
FROM generate_series(DATE '2026-09-28',
                     (SELECT max(CAST(order_ts_ist AS DATE)) FROM orders_clean),
                     INTERVAL 1 DAY) AS t(d);

CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, n.night_date, CAST(2300.0 AS DOUBLE) AS cost
FROM night_stores s CROSS JOIN night_dates n;

-- 10. Experiment: one row per customer; group labels normalised.
CREATE OR REPLACE TABLE exp_raw AS
SELECT trim(customer_id) AS customer_id,
       lower(trim(experiment_group)) AS grp_raw,
       CASE WHEN lower(trim(experiment_group)) LIKE '%free%'    THEN 'free_delivery'
            WHEN lower(trim(experiment_group)) LIKE '%control%' THEN 'control' END AS grp,
       TRY_CAST(replace(replace(trim(assigned_at), 'T', ' '), 'Z', '') AS TIMESTAMP) AS assigned_at
FROM read_csv('data/experiment_assignment.csv', all_varchar = true, header = true);

CREATE OR REPLACE TABLE exp_users AS
SELECT * FROM exp_raw
QUALIFY row_number() OVER (PARTITION BY customer_id ORDER BY assigned_at NULLS LAST, grp) = 1;

-- Per assigned user: orders since launch (users with zero orders stay in, as zeros).
CREATE OR REPLACE TABLE exp_user_metrics AS
SELECT e.customer_id, e.grp,
       COUNT(d.order_id) FILTER (WHERE d.period = 'night')              AS night_orders,
       COUNT(d.order_id) FILTER (WHERE d.period = 'day')                AS day_orders,
       coalesce(SUM(d.variable_cm) FILTER (WHERE d.period = 'night'), 0) AS night_var_cm
FROM exp_users e
LEFT JOIN delivered_launch d
    ON d.customer_id = e.customer_id
   AND d.order_ts_ist >= e.assigned_at
GROUP BY e.customer_id, e.grp;
