# Answer table

Night = IST hour 0-3 (00:00 to <04:00). Since launch = on/after 2026-09-28 00:00 IST. All on de-duplicated, non-test, delivered orders.

## Q01. How many delivered orders are there after cleaning (all 16 weeks)?

**Answer:** 316,981

```sql
SELECT COUNT(*) AS delivered_orders_after_cleaning
FROM delivered_all;
```

## Q02. Net GMV (GMV minus refunds) by city since launch, ranked.

**Answer:** 1. Bengaluru INR 32,123,771.74; 2. Mumbai INR 29,164,027.49; 3. Gurugram INR 17,017,372.66; 4. Hyderabad INR 16,815,852.52

```sql
SELECT city,
       ROUND(SUM(gmv - refund_amount), 2) AS net_gmv,
       ROUND(SUM(gmv), 2)                 AS gmv,
       ROUND(SUM(refund_amount), 2)       AS refunds,
       RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS rnk
FROM delivered_launch
GROUP BY city
ORDER BY net_gmv DESC;
```

## Q03. Share of orders since launch that are night orders (%).

**Answer:** 16.89%

```sql
SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE period = 'night') / COUNT(*), 2) AS night_share_pct,
       COUNT(*) FILTER (WHERE period = 'night') AS night_orders,
       COUNT(*) AS total_orders
FROM delivered_launch;
```

## Q04. Average order value (GMV) of night and of day orders since launch.

**Answer:** Night INR 475.08 | Day INR 575.30

```sql
SELECT period, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov
FROM delivered_launch
GROUP BY period
ORDER BY period DESC;
```

## Q05. On-time % (delivered within the promised minutes) for night and day orders since launch.

**Answer:** Night 80.31% | Day 66.58%

```sql
SELECT period, COUNT(*) AS orders,
       ROUND(100.0 * AVG(on_time), 2) AS on_time_pct
FROM delivered_launch
GROUP BY period
ORDER BY period DESC;
```

## Q06. Contribution margin per order, night and day, since launch (night store cost incl. empty store-nights).

**Answer:** Night INR -22.78 | Day INR 97.17

```sql
WITH v AS (
    SELECT period, COUNT(*) AS orders, SUM(variable_cm) AS variable_cm
    FROM delivered_launch GROUP BY period
),
f AS (SELECT 'night' AS period, SUM(cost) AS fixed_cost, COUNT(DISTINCT store_id) AS night_stores,
             COUNT(DISTINCT night_date) AS nights FROM store_nights)
SELECT v.period, v.orders,
       ROUND(v.variable_cm, 2) AS variable_cm,
       coalesce(f.fixed_cost, 0) AS fixed_store_cost,
       ROUND((v.variable_cm - coalesce(f.fixed_cost, 0)) / v.orders, 2) AS cm_per_order
FROM v LEFT JOIN f USING (period)
ORDER BY v.period DESC;
```

## Q07. Which city has the most negative contribution margin per night order?

**Answer:** Hyderabad (INR -53.96 per night order)

```sql
WITH v AS (
    SELECT city, COUNT(*) AS n, SUM(variable_cm) AS vcm
    FROM delivered_launch WHERE period = 'night' GROUP BY city
),
f AS (
    SELECT city, SUM(cost) AS fixed, COUNT(DISTINCT store_id) AS stores
    FROM store_nights GROUP BY city
)
SELECT city, coalesce(v.n, 0) AS night_orders,
       ROUND(coalesce(v.vcm, 0), 2) AS variable_cm,
       coalesce(f.fixed, 0) AS fixed_store_cost, f.stores AS night_stores,
       ROUND((coalesce(v.vcm, 0) - coalesce(f.fixed, 0)) / NULLIF(v.n, 0), 2) AS cm_per_night_order
FROM v FULL OUTER JOIN f USING (city)
ORDER BY cm_per_night_order;
```

## Q08. Night repeat rate: of customers with a night order since launch, what % placed 2 or more?

**Answer:** 85.72% (7,687 of 8,968 night customers)

```sql
WITH u AS (
    SELECT customer_id, COUNT(*) AS n
    FROM delivered_launch
    WHERE period = 'night' AND customer_id IS NOT NULL
    GROUP BY customer_id
)
SELECT COUNT(*) AS night_customers,
       COUNT(*) FILTER (WHERE n >= 2) AS repeaters,
       ROUND(100.0 * COUNT(*) FILTER (WHERE n >= 2) / COUNT(*), 2) AS repeat_rate_pct
FROM u;
```

## Q09. Refund rate (refunded GMV as % of GMV) for night and day orders since launch.

**Answer:** Night 2.72% | Day 1.81%

```sql
SELECT period, ROUND(SUM(gmv), 2) AS gmv, ROUND(SUM(refund_amount), 2) AS refunded_gmv,
       ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
FROM delivered_launch
GROUP BY period
ORDER BY period DESC;
```

## Q10. How many duplicate order rows did you remove?

**Answer:** 3,702

```sql
SELECT (SELECT COUNT(*) FROM orders_norm) - (SELECT COUNT(*) FROM orders_dedup)
       AS duplicate_rows_removed;
```

## Q11. How many raw rows have timestamps in UTC?

**Answer:** 102,224

```sql
SELECT COUNT(*) FILTER (WHERE is_utc) AS raw_rows_in_utc,
       COUNT(*) FILTER (WHERE is_legacy_pos) AS legacy_pos_rows,
       COUNT(*) FILTER (WHERE utc_marker) AS rows_with_z_or_plus0000
FROM orders_norm;
```

## Q12. Experiment: night orders per assigned user (free-delivery vs control) since launch, and % lift.

**Answer:** free_delivery 0.7467 vs control 0.6501 night orders per assigned user; lift +14.85% (95% CI +10.09% to +19.83%, p=1.64e-10)

```sql
WITH a AS (
    SELECT grp, COUNT(*) AS users, SUM(night_orders) AS night_orders,
           AVG(night_orders) AS per_user
    FROM exp_user_metrics GROUP BY grp
)
SELECT t.users AS free_delivery_users, c.users AS control_users,
       ROUND(t.per_user, 4) AS free_delivery_per_user,
       ROUND(c.per_user, 4) AS control_per_user,
       ROUND(100.0 * (t.per_user / c.per_user - 1), 2) AS lift_pct
FROM a t, a c WHERE t.grp = 'free_delivery' AND c.grp = 'control';
```
