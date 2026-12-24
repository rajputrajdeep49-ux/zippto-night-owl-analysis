#!/usr/bin/env python3
"""
Zippto Night Owl - single-file analysis pipeline (DuckDB).

    python zippto_analysis.py --data-dir data --out-dir outputs --sql-dir sql

Inputs  (in --data-dir): orders.csv, stores.csv, experiment_assignment.csv,
                         cost_rider_by_hour.csv, cost_sheet.json
Outputs:
  sql/00_setup.sql, sql/qNN_*.sql      the exact SQL that produced each answer
  outputs/answer_table.csv / .md       answer + query for all 12 questions
  outputs/qNN_*.csv                    full result tables (feed these to the dashboard)
  outputs/extra_cm_sensitivity.csv          CM under alternative net-revenue definitions
  outputs/extra_experiment_stats.csv                experiment lift, 95% CI, p-value, SRM check
  outputs/extra_experiment_arm_economics.csv       does the fee waiver pay for itself?
  outputs/diagnostics.txt              data-quality log. READ THIS BEFORE TRUSTING ANY NUMBER.

Everything is computed inside DuckDB (no pandas round trip); pandas is only used
to print and save results.  The script stops with a clear message if a column is
missing, a timestamp / number / city cannot be parsed, or a cost is unmatched,
instead of silently turning bad values into zeros.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import duckdb
import pandas as pd

# --------------------------------------------------------------------------
# Business constants (from the brief)
# --------------------------------------------------------------------------
LAUNCH_TS = "2026-09-28 00:00:00"   # IST, inclusive
NIGHT_END_HOUR = 4                  # night = [00:00, 04:00) IST
IST_OFFSET_MIN = 330                # UTC+05:30

CITY_ALIASES = {
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "gurugram": "Gurugram", "gurgaon": "Gurugram", "ggn": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}

REQUIRED_COLUMNS = {
    "orders.csv": ["order_id", "created_at", "source_system", "city", "store_id",
                   "customer_id", "status", "gmv", "discount", "delivery_fee",
                   "promised_minutes", "delivered_minutes", "is_test"],
    "stores.csv": ["store_id", "city", "night_enabled"],
    "experiment_assignment.csv": ["customer_id", "experiment_group", "assigned_at"],
    "cost_rider_by_hour.csv": ["hour", "rider_cost_per_order"],
}
REQUIRED_COST_KEYS = ["gross_margin_on_goods", "packaging_cost_per_order",
                      "night_store_cost_per_store_per_night_inr"]

TRUE_LIST = "('true','1','yes','y','t')"
UTC_SUFFIX = r"(Z|\+00:00|\+0000)$"


def city_case(col: str) -> str:
    key = f"regexp_replace(lower(trim({col})), '[^a-z]', '', 'g')"
    whens = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in CITY_ALIASES.items())
    return f"(CASE {key} {whens} END)"


# --------------------------------------------------------------------------
# SQL: setup (cleaning + cost model).  Written to sql/00_setup.sql as-is.
# --------------------------------------------------------------------------
def setup_sql(p: dict, gm: float, pack: float, store_cost: float) -> str:
    return rf"""
-- =====================================================================
-- 00_setup.sql : cleaning + cost model.  Every question query reads from
-- the tables built here.  Assumptions are commented inline.
-- =====================================================================

-- 1. Load everything as TEXT so nothing is silently coerced.
CREATE OR REPLACE TABLE raw_orders AS
SELECT *, row_number() OVER () AS raw_row_id
FROM read_csv('{p["orders"]}', all_varchar = true, header = true);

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
                                       THEN {IST_OFFSET_MIN} ELSE 0 END) AS order_ts_ist
FROM (
    SELECT
        raw_row_id,
        trim(order_id)                                AS order_id,
        NULLIF(trim(customer_id), '')                 AS customer_id,
        NULLIF(trim(store_id), '')                    AS store_id,
        city                                          AS city_raw,
        {city_case('city')}                           AS city,
        lower(trim(status))                           AS status,
        lower(trim(source_system))                    AS source_system,
        TRY_CAST(NULLIF(trim(gmv), '') AS DOUBLE)           AS gmv,
        coalesce(TRY_CAST(NULLIF(trim(discount), '') AS DOUBLE), 0)     AS discount,
        coalesce(TRY_CAST(NULLIF(trim(delivery_fee), '') AS DOUBLE), 0) AS delivery_fee,
        TRY_CAST(NULLIF(trim(promised_minutes), '') AS DOUBLE)    AS promised_min,
        TRY_CAST(NULLIF(trim(delivered_minutes), '') AS DOUBLE)   AS delivered_min,
        coalesce(lower(trim(is_test)), '') IN {TRUE_LIST}         AS is_test,
        coalesce(lower(trim(source_system)), '') = 'legacy_pos'   AS is_legacy_pos,
        coalesce(regexp_matches(trim(created_at), '{UTC_SUFFIX}'), false) AS utc_marker,
        TRY_CAST(regexp_replace(trim(created_at), '{UTC_SUFFIX}', '') AS TIMESTAMP)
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
FROM read_csv('{p["rider"]}', all_varchar = true, header = true);

-- 7. Delivered orders, all 16 weeks (Q1).  Night = IST hour 0..3.
CREATE OR REPLACE TABLE delivered_all AS
SELECT
    o.order_id, o.customer_id, o.store_id, o.city, o.order_ts_ist,
    CAST(extract(hour FROM o.order_ts_ist) AS INTEGER)               AS hour_ist,
    CASE WHEN extract(hour FROM o.order_ts_ist) < {NIGHT_END_HOUR}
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
    CAST({pack!r} AS DOUBLE) AS packaging_cost,
        (CAST({gm!r} AS DOUBLE) * (d.gmv - d.discount) + d.delivery_fee) AS net_revenue,
    (CAST({gm!r} AS DOUBLE) * (d.gmv - d.discount) + d.delivery_fee) - rc.rider_cost - CAST({pack!r} AS DOUBLE) AS variable_cm
FROM delivered_all d
LEFT JOIN rider_cost rc ON rc.hr = d.hour_ist
WHERE d.order_ts_ist >= TIMESTAMP '{LAUNCH_TS}';

-- 9. Night store cost: every night-enabled store x every night since launch,
--    whether or not it received an order.
CREATE OR REPLACE TABLE night_stores AS
SELECT trim(store_id) AS store_id, {city_case('city')} AS city
FROM read_csv('{p["stores"]}', all_varchar = true, header = true)
WHERE coalesce(lower(trim(night_enabled)), '') IN {TRUE_LIST}
QUALIFY row_number() OVER (PARTITION BY trim(store_id) ORDER BY trim(store_id)) = 1;

CREATE OR REPLACE TABLE night_dates AS
SELECT CAST(d AS DATE) AS night_date
FROM generate_series(DATE '{LAUNCH_TS[:10]}',
                     (SELECT max(CAST(order_ts_ist AS DATE)) FROM orders_clean),
                     INTERVAL 1 DAY) AS t(d);

CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, n.night_date, CAST({store_cost!r} AS DOUBLE) AS cost
FROM night_stores s CROSS JOIN night_dates n;

-- 10. Experiment: one row per customer; group labels normalised.
CREATE OR REPLACE TABLE exp_raw AS
SELECT trim(customer_id) AS customer_id,
       lower(trim(experiment_group)) AS grp_raw,
       CASE WHEN lower(trim(experiment_group)) LIKE '%free%'    THEN 'free_delivery'
            WHEN lower(trim(experiment_group)) LIKE '%control%' THEN 'control' END AS grp,
       TRY_CAST(replace(replace(trim(assigned_at), 'T', ' '), 'Z', '') AS TIMESTAMP) AS assigned_at
FROM read_csv('{p["exp"]}', all_varchar = true, header = true);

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
"""


# --------------------------------------------------------------------------
# The 12 questions.  (id, slug, text, sql, formatter)
# --------------------------------------------------------------------------
def f_int(df, ctx):
    return f"{int(df.iloc[0, 0]):,}"


def f_pct(df, ctx):
    return f"{float(df.iloc[0, 0]):.2f}%"


def f_period(col, fmt):
    def _f(df, ctx):
        d = df.set_index("period")[col]
        return f"Night {fmt(d['night'])} | Day {fmt(d['day'])}"
    return _f


def f_q2(df, ctx):
    return "; ".join(f"{int(r.rnk)}. {r.city} INR {r.net_gmv:,.2f}" for r in df.itertuples())


def f_q7(df, ctx):
    r = df.dropna(subset=["cm_per_night_order"]).iloc[0]
    return f"{r.city} (INR {r.cm_per_night_order:,.2f} per night order)"


def f_q8(df, ctx):
    r = df.iloc[0]
    return f"{r.repeat_rate_pct:.2f}% ({int(r.repeaters):,} of {int(r.night_customers):,} night customers)"


def f_q12(df, ctx):
    s = ctx["q12"]
    return (f"free_delivery {s['t_mean']:.4f} vs control {s['c_mean']:.4f} night orders per assigned user; "
            f"lift {s['lift_pct']:+.2f}% (95% CI {s['ci_lo_pct']:+.2f}% to {s['ci_hi_pct']:+.2f}%, p={s['p_value']:.3g})")


QUESTIONS = [
    ("q01", "delivered_orders",
     "How many delivered orders are there after cleaning (all 16 weeks)?",
     "SELECT COUNT(*) AS delivered_orders_after_cleaning\nFROM delivered_all;",
     f_int),
    ("q02", "city_net_gmv",
     "Net GMV (GMV minus refunds) by city since launch, ranked.",
     "SELECT city,\n       ROUND(SUM(gmv - refund_amount), 2) AS net_gmv,\n"
     "       ROUND(SUM(gmv), 2)                 AS gmv,\n"
     "       ROUND(SUM(refund_amount), 2)       AS refunds,\n"
     "       RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS rnk\n"
     "FROM delivered_launch\nGROUP BY city\nORDER BY net_gmv DESC;",
     f_q2),
    ("q03", "night_share",
     "Share of orders since launch that are night orders (%).",
     "SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE period = 'night') / COUNT(*), 2) AS night_share_pct,\n"
     "       COUNT(*) FILTER (WHERE period = 'night') AS night_orders,\n"
     "       COUNT(*) AS total_orders\nFROM delivered_launch;",
     f_pct),
    ("q04", "aov",
     "Average order value (GMV) of night and of day orders since launch.",
     "SELECT period, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov\n"
     "FROM delivered_launch\nGROUP BY period\nORDER BY period DESC;",
     f_period("aov", lambda v: f"INR {v:,.2f}")),
    ("q05", "on_time",
     "On-time % (delivered within the promised minutes) for night and day orders since launch.",
     "SELECT period, COUNT(*) AS orders,\n       ROUND(100.0 * AVG(on_time), 2) AS on_time_pct\n"
     "FROM delivered_launch\nGROUP BY period\nORDER BY period DESC;",
     f_period("on_time_pct", lambda v: f"{v:.2f}%")),
    ("q06", "contribution_margin",
     "Contribution margin per order, night and day, since launch (night store cost incl. empty store-nights).",
     "WITH v AS (\n    SELECT period, COUNT(*) AS orders, SUM(variable_cm) AS variable_cm\n"
     "    FROM delivered_launch GROUP BY period\n),\n"
     "f AS (SELECT 'night' AS period, SUM(cost) AS fixed_cost, COUNT(DISTINCT store_id) AS night_stores,\n"
     "             COUNT(DISTINCT night_date) AS nights FROM store_nights)\n"
     "SELECT v.period, v.orders,\n       ROUND(v.variable_cm, 2) AS variable_cm,\n"
     "       coalesce(f.fixed_cost, 0) AS fixed_store_cost,\n"
     "       ROUND((v.variable_cm - coalesce(f.fixed_cost, 0)) / v.orders, 2) AS cm_per_order\n"
     "FROM v LEFT JOIN f USING (period)\nORDER BY v.period DESC;",
     f_period("cm_per_order", lambda v: f"INR {v:,.2f}")),
    ("q07", "city_night_cm",
     "Which city has the most negative contribution margin per night order?",
     "WITH v AS (\n    SELECT city, COUNT(*) AS n, SUM(variable_cm) AS vcm\n"
     "    FROM delivered_launch WHERE period = 'night' GROUP BY city\n),\n"
     "f AS (\n    SELECT city, SUM(cost) AS fixed, COUNT(DISTINCT store_id) AS stores\n"
     "    FROM store_nights GROUP BY city\n)\n"
     "SELECT city, coalesce(v.n, 0) AS night_orders,\n"
     "       ROUND(coalesce(v.vcm, 0), 2) AS variable_cm,\n"
     "       coalesce(f.fixed, 0) AS fixed_store_cost, f.stores AS night_stores,\n"
     "       ROUND((coalesce(v.vcm, 0) - coalesce(f.fixed, 0)) / NULLIF(v.n, 0), 2) AS cm_per_night_order\n"
     "FROM v FULL OUTER JOIN f USING (city)\nORDER BY cm_per_night_order;",
     f_q7),
    ("q08", "night_repeat",
     "Night repeat rate: of customers with a night order since launch, what % placed 2 or more?",
     "WITH u AS (\n    SELECT customer_id, COUNT(*) AS n\n    FROM delivered_launch\n"
     "    WHERE period = 'night' AND customer_id IS NOT NULL\n    GROUP BY customer_id\n)\n"
     "SELECT COUNT(*) AS night_customers,\n"
     "       COUNT(*) FILTER (WHERE n >= 2) AS repeaters,\n"
     "       ROUND(100.0 * COUNT(*) FILTER (WHERE n >= 2) / COUNT(*), 2) AS repeat_rate_pct\nFROM u;",
     f_q8),
    ("q09", "refund_rate",
     "Refund rate (refunded GMV as % of GMV) for night and day orders since launch.",
     "SELECT period, ROUND(SUM(gmv), 2) AS gmv, ROUND(SUM(refund_amount), 2) AS refunded_gmv,\n"
     "       ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct\n"
     "FROM delivered_launch\nGROUP BY period\nORDER BY period DESC;",
     f_period("refund_rate_pct", lambda v: f"{v:.2f}%")),
    ("q10", "duplicates_removed",
     "How many duplicate order rows did you remove?",
     "SELECT (SELECT COUNT(*) FROM orders_norm) - (SELECT COUNT(*) FROM orders_dedup)\n"
     "       AS duplicate_rows_removed;",
     f_int),
    ("q11", "utc_rows",
     "How many raw rows have timestamps in UTC?",
     "SELECT COUNT(*) FILTER (WHERE is_utc) AS raw_rows_in_utc,\n"
     "       COUNT(*) FILTER (WHERE is_legacy_pos) AS legacy_pos_rows,\n"
     "       COUNT(*) FILTER (WHERE utc_marker) AS rows_with_z_or_plus0000\n"
     "FROM orders_norm;",
     f_int),
    ("q12", "experiment_lift",
     "Experiment: night orders per assigned user (free-delivery vs control) since launch, and % lift.",
     "WITH a AS (\n    SELECT grp, COUNT(*) AS users, SUM(night_orders) AS night_orders,\n"
     "           AVG(night_orders) AS per_user\n    FROM exp_user_metrics GROUP BY grp\n)\n"
     "SELECT t.users AS free_delivery_users, c.users AS control_users,\n"
     "       ROUND(t.per_user, 4) AS free_delivery_per_user,\n"
     "       ROUND(c.per_user, 4) AS control_per_user,\n"
     "       ROUND(100.0 * (t.per_user / c.per_user - 1), 2) AS lift_pct\n"
     "FROM a t, a c WHERE t.grp = 'free_delivery' AND c.grp = 'control';",
     f_q12),
]


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
class Log:
    def __init__(self):
        self.lines: list[str] = []

    def __call__(self, *a):
        s = " ".join(str(x) for x in a)
        print(s)
        self.lines.append(s)

    def table(self, title: str, df: pd.DataFrame):
        self(f"\n--- {title}")
        self(df.to_string(index=False) if len(df) else "(no rows)")


def sqlpath(p: Path) -> str:
    return p.as_posix().replace("'", "''")


def exp_stats(con) -> dict:
    d = con.execute("""SELECT grp, COUNT(*) AS n, AVG(night_orders) AS m, VAR_SAMP(night_orders) AS v
                       FROM exp_user_metrics GROUP BY grp""").df().set_index("grp")
    if "free_delivery" not in d.index or "control" not in d.index:
        raise RuntimeError("Experiment must contain both free_delivery and control groups.")

    t, c = d.loc["free_delivery"], d.loc["control"]
    out = {"t_n": int(t.n), "c_n": int(c.n), "t_mean": float(t.m), "c_mean": float(c.m)}
    out["lift_pct"] = 100.0 * (t.m / c.m - 1) if c.m else float("nan")

    if c.m > 0 and t.m > 0 and pd.notna(t.v) and pd.notna(c.v):
        se_log = math.sqrt(t.v / (t.n * t.m ** 2) + c.v / (c.n * c.m ** 2))
        out["ci_lo_pct"] = 100.0 * (math.exp(math.log(t.m / c.m) - 1.96 * se_log) - 1)
        out["ci_hi_pct"] = 100.0 * (math.exp(math.log(t.m / c.m) + 1.96 * se_log) - 1)
    else:
        out["ci_lo_pct"] = out["ci_hi_pct"] = float("nan")

    se = math.sqrt(t.v / t.n + c.v / c.n) if pd.notna(t.v) and pd.notna(c.v) else float("nan")
    z = (t.m - c.m) / se if se > 0 else float("nan")
    out["z"] = float(z)
    out["p_value"] = math.erfc(abs(z) / math.sqrt(2)) if math.isfinite(z) else float("nan")

    # Sensitivity: count only orders on/after each user's assignment timestamp.
    # Users with missing assignment timestamps remain in the denominator with zero orders;
    # the data-quality check below separately flags any such rows.
    s = con.execute("""
        SELECT grp, AVG(cnt) AS m
        FROM (
            SELECT e.customer_id, e.grp,
                   COUNT(d.order_id) FILTER (
                       WHERE d.period = 'night'
                         AND e.assigned_at IS NOT NULL
                         AND d.order_ts_ist >= e.assigned_at
                   ) AS cnt
            FROM exp_users e
            LEFT JOIN delivered_launch d
                ON d.customer_id = e.customer_id
            GROUP BY e.customer_id, e.grp, e.assigned_at
        )
        GROUP BY grp
    """).df().set_index("grp")["m"]
    out["lift_pct_orders_after_assigned_at"] = (
        100.0 * (s["free_delivery"] / s["control"] - 1)
        if s.get("control", 0) else float("nan")
    )
    return out



def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--out-dir", default="outputs")
    ap.add_argument("--sql-dir", default="sql")
    ap.add_argument("--expected-nights", type=int, default=57,
                    help="nights since launch you expect in the data (inclusive calendar nights); only a warning")
    args = ap.parse_args()

    data, out, sqld = Path(args.data_dir), Path(args.out_dir), Path(args.sql_dir)
    out.mkdir(parents=True, exist_ok=True)
    sqld.mkdir(parents=True, exist_ok=True)
    log = Log()

    paths = {"orders": data / "orders.csv", "stores": data / "stores.csv",
             "exp": data / "experiment_assignment.csv", "rider": data / "cost_rider_by_hour.csv"}
    cost_path = data / "cost_sheet.json"
    for f in [*paths.values(), cost_path]:
        if not f.exists():
            sys.exit(f"Missing input file: {f}")

    cfg = json.loads(cost_path.read_text(encoding="utf-8"))
    log("cost_sheet.json (check for notes on how revenue/cost must be defined):")
    log(json.dumps(cfg, indent=2))
    for k in REQUIRED_COST_KEYS:
        if k not in cfg:
            sys.exit(f"cost_sheet.json has no key '{k}'. Keys found: {sorted(cfg)}")
    gm = float(cfg["gross_margin_on_goods"])
    if gm > 1:
        log(f"NOTE: gross_margin_on_goods={gm} looks like a percent; using {gm/100}")
        gm /= 100
    pack = float(cfg["packaging_cost_per_order"])
    store_cost = float(cfg["night_store_cost_per_store_per_night_inr"])

    con = duckdb.connect(":memory:")

    # ---- schema check -----------------------------------------------------
    for fname, cols in REQUIRED_COLUMNS.items():
        key = {"orders.csv": "orders", "stores.csv": "stores",
               "experiment_assignment.csv": "exp", "cost_rider_by_hour.csv": "rider"}[fname]
        found = {r[0].lower() for r in con.execute(
            f"DESCRIBE SELECT * FROM read_csv('{sqlpath(paths[key])}', all_varchar=true, header=true)").fetchall()}
        missing = [c for c in cols if c not in found]
        if missing:
            sys.exit(f"{fname}: missing columns {missing}.\n  columns found: {sorted(found)}\n"
                     f"  -> edit REQUIRED_COLUMNS / the setup SQL to the real names.")

    # ---- build tables -----------------------------------------------------
    p = {k: sqlpath(v) for k, v in paths.items()}
    setup = setup_sql(p, gm, pack, store_cost)
    (sqld / "00_setup.sql").write_text(setup, encoding="utf-8")
    con.execute(setup)

    # ---- fatal data checks ------------------------------------------------
    fatal: list[str] = []

    def zero(label: str, sql: str, sample_sql: str | None = None):
        n = con.execute(sql).fetchone()[0]
        if n:
            fatal.append(f"{label}: {n} rows")
            if sample_sql:
                log(f"\nSAMPLE for '{label}':")
                log(con.execute(sample_sql).df().to_string(index=False))

    zero("unparseable created_at", "SELECT COUNT(*) FROM orders_norm WHERE order_ts_ist IS NULL",
         "SELECT o.order_id, r.created_at FROM orders_norm o JOIN raw_orders r USING (raw_row_id) "
         "WHERE o.order_ts_ist IS NULL LIMIT 8")
    for col, label in [("gmv", "gmv"), ("discount", "discount"), ("delivery_fee", "delivery_fee"),
                       ("promised_minutes", "promised_minutes"), ("delivered_minutes", "delivered_minutes")]:
        zero(f"non-numeric {label} (would be silently treated as missing)",
             f"SELECT COUNT(*) FROM raw_orders WHERE NULLIF(trim({col}), '') IS NOT NULL "
             f"AND TRY_CAST(trim({col}) AS DOUBLE) IS NULL",
             f"SELECT order_id, {col} FROM raw_orders WHERE NULLIF(trim({col}), '') IS NOT NULL "
             f"AND TRY_CAST(trim({col}) AS DOUBLE) IS NULL LIMIT 8")
    zero("unmapped city names (add to CITY_ALIASES)",
         "SELECT COUNT(*) FROM orders_norm WHERE city IS NULL",
         "SELECT city_raw, COUNT(*) AS n FROM orders_norm WHERE city IS NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 10")
    zero("delivered orders without minutes (on-time undefined)",
         "SELECT COUNT(*) FROM delivered_all WHERE on_time IS NULL")
    zero("delivered orders with missing gmv",
         "SELECT COUNT(*) FROM orders_clean WHERE status = 'delivered' AND gmv IS NULL")
    zero("delivered-since-launch orders with no rider cost for their hour",
         "SELECT COUNT(*) FROM delivered_launch WHERE rider_cost IS NULL")
    zero("rider cost table is not exactly one row per hour 0-23",
         "SELECT CASE WHEN COUNT(*) = 24 AND COUNT(DISTINCT hr) = 24 AND MIN(hr) = 0 AND MAX(hr) = 23 "
         "THEN 0 ELSE 1 END FROM rider_cost")
    zero("experiment rows with unrecognised group label",
         "SELECT COUNT(*) FROM exp_raw WHERE grp IS NULL",
         "SELECT grp_raw, COUNT(*) AS n FROM exp_raw WHERE grp IS NULL GROUP BY 1")
    zero("experiment users with unparsed assigned_at",
         "SELECT COUNT(*) FROM exp_users WHERE assigned_at IS NULL",
         "SELECT customer_id, grp_raw, assigned_at FROM exp_users WHERE assigned_at IS NULL LIMIT 8")
    zero("night_enabled stores: none found", "SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END FROM night_stores")
    zero("night_stores with unmapped city", "SELECT COUNT(*) FROM night_stores WHERE city IS NULL")

    # ---- diagnostics (always printed + saved) ------------------------------
    log("\n================ DATA-QUALITY DIAGNOSTICS ================")
    log.table("row funnel", con.execute("""
        SELECT (SELECT COUNT(*) FROM raw_orders)                              AS raw_rows,
               (SELECT COUNT(DISTINCT order_id) FROM raw_orders)              AS distinct_raw_ids,
               (SELECT COUNT(DISTINCT order_id) FROM orders_norm)             AS distinct_trimmed_ids,
               (SELECT COUNT(*) FROM orders_dedup)                            AS after_dedup,
               (SELECT COUNT(*) FROM orders_clean)                            AS after_test_removed,
               (SELECT COUNT(*) FROM delivered_all)                           AS delivered_all""").df())
    log.table("status x test flag (after dedup)", con.execute(
        "SELECT status, is_test, COUNT(*) AS n FROM orders_dedup GROUP BY ALL ORDER BY n DESC").df())
    log.table("UTC detection: source_system vs explicit Z/+00:00 marker (raw rows)", con.execute(
        "SELECT source_system, is_legacy_pos, utc_marker, COUNT(*) AS n FROM orders_norm GROUP BY ALL ORDER BY n DESC").df())
    log.table("duplicate groups (do the copies disagree?)", con.execute("""
        SELECT COUNT(*) AS dup_groups,
               COUNT(*) FILTER (WHERE n_status > 1 OR n_gmv > 1 OR n_ts > 1) AS groups_whose_copies_differ
        FROM (SELECT order_id, COUNT(DISTINCT status) AS n_status, COUNT(DISTINCT gmv) AS n_gmv,
                     COUNT(DISTINCT order_ts_ist) AS n_ts
              FROM orders_norm GROUP BY order_id HAVING COUNT(*) > 1)""").df())
    log.table("refund rows: id pattern x status", con.execute(
        "SELECT regexp_matches(order_id, '-R$') AS id_ends_with_R, status, COUNT(*) AS n "
        "FROM orders_clean GROUP BY ALL ORDER BY n DESC").df())
    log.table("refund linking", con.execute("""
        SELECT COUNT(*) AS refund_orders,
               COUNT(*) FILTER (WHERE d.order_id IS NULL) AS refunds_not_matching_a_delivered_order,
               COUNT(*) FILTER (WHERE r.refund_amount > d.gmv + 0.01) AS refund_exceeds_order_gmv
        FROM refunds r LEFT JOIN delivered_all d ON d.order_id = r.order_id""").df())
    log.table("night orders: launch sanity", con.execute(f"""
        SELECT COUNT(*) FILTER (WHERE period = 'night' AND order_ts_ist <  TIMESTAMP '{LAUNCH_TS}') AS night_before_launch,
               COUNT(*) FILTER (WHERE period = 'night' AND order_ts_ist >= TIMESTAMP '{LAUNCH_TS}') AS night_since_launch,
               MIN(order_ts_ist) AS first_order_ist, MAX(order_ts_ist) AS last_order_ist
        FROM delivered_all""").df())
    nights = con.execute("SELECT COUNT(*) FROM night_dates").fetchone()[0]
    log.table("night store cost basis", con.execute(
        "SELECT city, COUNT(DISTINCT store_id) AS night_stores, COUNT(*) AS store_nights, "
        f"COUNT(*) * CAST({store_cost!r} AS DOUBLE) AS fixed_cost FROM store_nights GROUP BY city ORDER BY city").df())
    log(f"nights since launch in data: {nights}" +
        ("" if nights == args.expected_nights else f"   <-- WARNING: expected {args.expected_nights}"))
    log.table("night orders vs store flags", con.execute("""
        SELECT COUNT(*) AS night_orders,
               COUNT(*) FILTER (WHERE s.store_id IS NULL) AS from_non_night_enabled_stores,
               COUNT(*) FILTER (WHERE s.city IS NOT NULL AND s.city <> d.city) AS order_city_differs_from_store_city
        FROM delivered_launch d LEFT JOIN night_stores s ON s.store_id = d.store_id
        WHERE d.period = 'night'""").df())
    log.table("experiment assignment", con.execute(f"""
        SELECT (SELECT COUNT(*) FROM exp_raw) AS raw_rows,
               (SELECT COUNT(*) FROM exp_users) AS unique_users,
               (SELECT COUNT(*) FROM (SELECT customer_id FROM exp_raw GROUP BY 1 HAVING COUNT(DISTINCT grp) > 1))
                   AS users_in_both_groups,
               (SELECT COUNT(*) FROM exp_users WHERE assigned_at >= TIMESTAMP '{LAUNCH_TS}') AS assigned_after_launch,
               (SELECT COUNT(*) FROM exp_users WHERE assigned_at IS NULL) AS assigned_at_unparsed""").df())

    if fatal:
        log("\n!!!!!!!! STOPPING - fix these first !!!!!!!!")
        for f in fatal:
            log(" -", f)
        (out / "diagnostics.txt").write_text("\n".join(log.lines), encoding="utf-8")
        sys.exit(1)

    # ---- answers ----------------------------------------------------------
    stats = exp_stats(con)
    ctx = {"q12": stats}
    rows, md = [], ["# Answer table\n",
                    "Night = IST hour 0-3 (00:00 to <04:00). Since launch = on/after 2026-09-28 00:00 IST. "
                    "All on de-duplicated, non-test, delivered orders.\n"]
    for qid, slug, text, sql, fmt in QUESTIONS:
        df = con.execute(sql).df()
        (sqld / f"{qid}_{slug}.sql").write_text(f"-- {text}\n{sql}\n", encoding="utf-8")
        df.to_csv(out / f"{qid}_{slug}.csv", index=False)
        ans = fmt(df, ctx)
        rows.append({"question_id": qid.upper(), "question": text, "answer": ans, "query": sql})
        md += [f"## {qid.upper()}. {text}\n", f"**Answer:** {ans}\n", f"```sql\n{sql}\n```\n"]
        log(f"\n{qid.upper()}  {ans}")
    pd.DataFrame(rows).to_csv(out / "answer_table.csv", index=False)
    (out / "answer_table.md").write_text("\n".join(md), encoding="utf-8")

    # ---- extras: CM sensitivity, experiment economics ----------------------
    fixed = float(con.execute("SELECT SUM(cost) FROM store_nights").fetchone()[0])
    s = con.execute(f"""
        SELECT period, COUNT(*) AS n,
               SUM(variable_cm)                                              AS primary_v,
               SUM(CAST({gm!r} AS DOUBLE) * gmv - discount + delivery_fee - rider_cost
                   - CAST({pack!r} AS DOUBLE))                               AS old_formula_v,
               SUM(variable_cm - refund_amount)                              AS net_of_refunds_v
        FROM delivered_launch GROUP BY period""").df().set_index("period")
    sens = []
    for per in ("night", "day"):
        fx = fixed if per == "night" else 0.0
        n = s.loc[per, "n"]
        sens.append({"period": per,
                     "required: GM*(gmv-discount)+fee": (s.loc[per, "primary_v"] - fx) / n,
                     "old alternative: GM*gmv-discount+fee": (s.loc[per, "old_formula_v"] - fx) / n,
                     "primary minus refunded GMV": (s.loc[per, "net_of_refunds_v"] - fx) / n})
    sens = pd.DataFrame(sens).round(2)
    sens.to_csv(out / "extra_cm_sensitivity.csv", index=False)
    log.table("Q6 sensitivity: CM per order under other net-revenue definitions", sens)

    pd.DataFrame([stats]).round(6).to_csv(out / "extra_experiment_stats.csv", index=False)
    log.table("Q12 statistics", pd.DataFrame([stats]).round(5).T.reset_index().rename(columns={"index": "metric", 0: "value"}))
    arm = con.execute("""
        SELECT grp, COUNT(*) AS users,
               ROUND(AVG(night_orders), 4) AS night_orders_per_user,
               ROUND(AVG(day_orders), 4)   AS day_orders_per_user,
               ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 1) / COUNT(*), 2) AS pct_users_with_night_order,
               ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2)
                     / NULLIF(COUNT(*) FILTER (WHERE night_orders >= 1), 0), 2) AS night_repeat_pct_within_arm,
               ROUND(AVG(night_var_cm), 2) AS night_variable_cm_per_user,
               ROUND(SUM(night_var_cm) / NULLIF(SUM(night_orders), 0), 2) AS variable_cm_per_night_order
        FROM exp_user_metrics GROUP BY grp ORDER BY grp""").df()
    arm.to_csv(out / "extra_experiment_arm_economics.csv", index=False)
    log.table("Q12b: does the fee waiver pay for itself? (variable CM only; store cost is the same in both arms)", arm)

    (out / "diagnostics.txt").write_text("\n".join(log.lines), encoding="utf-8")
    print(f"\nDone. See {out}/answer_table.md, {out}/diagnostics.txt and {sqld}/")


if __name__ == "__main__":
    main()
