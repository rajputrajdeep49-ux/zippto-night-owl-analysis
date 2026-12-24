# ==========================================
# ZIPPTO NIGHT OWL - DATA ANALYSIS
# Step 1: Import libraries and load files
# ==========================================

import pandas as pd
import duckdb
import json
from pathlib import Path

# Project folders
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "outputs"

# Create outputs folder if it does not exist
OUTPUT_DIR.mkdir(exist_ok=True)

# Load datasets
orders = pd.read_csv(DATA_DIR / "orders.csv")
customers = pd.read_csv(DATA_DIR / "customers.csv")
stores = pd.read_csv(DATA_DIR / "stores.csv")
riders = pd.read_csv(DATA_DIR / "riders.csv")
experiment = pd.read_csv(DATA_DIR / "experiment_assignment.csv")
rider_cost = pd.read_csv(DATA_DIR / "cost_rider_by_hour.csv")

# Load cost configuration
with open(DATA_DIR / "cost_sheet.json", "r") as file:
    cost_sheet = json.load(file)

# Display dataset information
datasets = {
    "Orders": orders,
    "Customers": customers,
    "Stores": stores,
    "Riders": riders,
    "Experiment": experiment,
    "Rider Cost": rider_cost
}

print("\n========== DATASET SUMMARY ==========")

for name, df in datasets.items():
    print(f"\n{name}")
    print("Rows:", len(df))
    print("Columns:", list(df.columns))

print("\n========== COST CONFIGURATION ==========")
print(cost_sheet)

print("\nAll datasets loaded successfully!")


# ==========================================
# STEP 2: DATA QUALITY CHECK
# ==========================================

print("\n========== DATA QUALITY REPORT ==========")

# 1. Missing values
print("\n1. MISSING VALUES")
print(orders.isnull().sum())

# 2. Duplicate rows
print("\n2. DUPLICATE CHECK")
print("Exact duplicate rows:", orders.duplicated().sum())
print("Duplicate order IDs:", orders["order_id"].duplicated().sum())
print("Unique order IDs:", orders["order_id"].nunique())

# 3. Order status distribution
print("\n3. ORDER STATUS")
print(orders["status"].value_counts(dropna=False))

# 4. City variations
print("\n4. CITY VALUES")
print(orders["city"].value_counts(dropna=False))

# 5. Test order values
print("\n5. TEST ORDER VALUES")
print(orders["is_test"].value_counts(dropna=False))

# 6. Timestamp source distribution
print("\n6. TIMESTAMP SOURCE")
print(orders["source_system"].value_counts(dropna=False))

# 7. UTC timestamp count
timestamps = orders["created_at"].astype("string").str.strip()

utc_mask = timestamps.str.contains(
    r"(Z|[+]00:00)$",
    case=False,
    regex=True,
    na=False
)

print("\n7. UTC TIMESTAMPS")
print("UTC rows:", utc_mask.sum())
print("Non-UTC rows:", (~utc_mask).sum())

# 8. Sample timestamps
print("\n8. SAMPLE TIMESTAMPS")
print("UTC examples:")
print(orders.loc[utc_mask, "created_at"].head(5).to_list())

print("\nOther examples:")
print(orders.loc[~utc_mask, "created_at"].head(5).to_list())

# 9. Store night-enabled values
print("\n9. NIGHT ENABLED STORES")
print(stores["night_enabled"].value_counts(dropna=False))

# 10. Experiment groups
print("\n10. EXPERIMENT GROUPS")
print(experiment["experiment_group"].value_counts(dropna=False))

print("\n========== QUALITY CHECK COMPLETE ==========")


# ==========================================
# STEP 3: INVESTIGATE DUPLICATE ORDER IDs
# ==========================================

print("\n========== DUPLICATE ID INVESTIGATION ==========")

# Find all rows having repeated order IDs
duplicate_records = orders[
    orders.duplicated(subset=["order_id"], keep=False)
].copy()

# Sort by order ID
duplicate_records = duplicate_records.sort_values("order_id")

print("\n1. DUPLICATE RECORD SAMPLE")
print(
    duplicate_records[
        ["order_id", "customer_id", "status", "gmv",
         "created_at", "source_system"]
    ].head(30).to_string(index=False)
)

# Count statuses within repeated IDs
print("\n2. STATUS COMBINATIONS")

status_combinations = (
    duplicate_records.groupby("order_id")["status"]
    .agg(lambda x: " + ".join(sorted(set(x))))
    .value_counts()
)

print(status_combinations)

# Check IDs having multiple different statuses
print("\n3. ORDER IDs WITH MULTIPLE STATUSES")

multiple_status_ids = (
    duplicate_records.groupby("order_id")["status"]
    .nunique()
)

print("Count:", (multiple_status_ids > 1).sum())

# Check refund ID linking
print("\n4. REFUND LINK CHECK")

refunds = orders[orders["status"] == "REFUNDED"].copy()

refunds["original_order_id"] = refunds["order_id"].str.replace(
    r"-R$", "", regex=True
)

base_order_ids = set(orders["order_id"].dropna())

refunds["matching_original"] = (
    refunds["original_order_id"].isin(base_order_ids)
)

print("Total refund rows:", len(refunds))
print("Matching original IDs:", refunds["matching_original"].sum())
print("Unmatched refund IDs:", (~refunds["matching_original"]).sum())

print("\nRefund examples:")
print(
    refunds[
        ["order_id", "original_order_id", "gmv", "matching_original"]
    ].head(10).to_string(index=False)
)

print("\n========== INVESTIGATION COMPLETE ==========")


# ==========================================
# STEP 4: VERIFY DUPLICATES AFTER IST CONVERSION
# ==========================================

print("\n========== NORMALIZED DUPLICATE CHECK ==========")

timestamps = orders["created_at"].astype("string").str.strip()

utc_mask = timestamps.str.contains(
    r"(Z|[+]00:00)$",
    case=False,
    regex=True,
    na=False
)

# Convert UTC timestamps to IST
orders["_created_at_ist"] = pd.NaT

orders.loc[utc_mask, "_created_at_ist"] = (
    pd.to_datetime(
        timestamps[utc_mask],
        utc=True
    )
    .dt.tz_convert("Asia/Kolkata")
    .dt.tz_localize(None)
)

# Treat timezone-naive timestamps as IST
orders.loc[~utc_mask, "_created_at_ist"] = pd.to_datetime(
    timestamps[~utc_mask],
    errors="coerce"
)

# Compare all business columns, excluding original timestamp
# and source_system
compare_columns = [
    col for col in orders.columns
    if col not in ["created_at", "source_system"]
]

# Create a signature for each row
orders["_row_signature"] = pd.util.hash_pandas_object(
    orders[compare_columns],
    index=False
)

# Investigate repeated order IDs
repeated = orders[
    orders.duplicated("order_id", keep=False)
].copy()

signature_counts = (
    repeated.groupby("order_id")["_row_signature"]
    .nunique()
)

print("Repeated order IDs:", signature_counts.size)

print(
    "IDs with identical business records:",
    (signature_counts == 1).sum()
)

print(
    "IDs with conflicting business records:",
    (signature_counts > 1).sum()
)

# Show conflicting records, if any
conflict_ids = signature_counts[
    signature_counts > 1
].index

print("\nConflicting order ID examples:")

print(
    repeated[repeated["order_id"].isin(conflict_ids)]
    [["order_id", "status", "gmv", "discount",
      "delivery_fee", "_created_at_ist", "source_system"]]
    .head(20)
    .to_string(index=False)
)

print("\n========== CHECK COMPLETE ==========")


# ==========================================
# STEP 5: IDENTIFY CONFLICTING COLUMNS
# ==========================================

print("\n========== CONFLICT DETAILS ==========")

# Find IDs with conflicting business records
conflict_ids = signature_counts[
    signature_counts > 1
].index.tolist()

# Compare all columns except original timestamp and source
for order_id in conflict_ids[:5]:

    group = orders[orders["order_id"] == order_id]

    differing_columns = []

    for col in compare_columns:
        if group[col].nunique(dropna=False) > 1:
            differing_columns.append(col)

    print("\n--------------------------------")
    print("ORDER ID:", order_id)
    print("Different columns:", differing_columns)

    print(
        group[
            ["order_id"] + differing_columns +
            ["created_at", "source_system"]
        ].to_string(index=False)
    )

print("\nTotal conflicting IDs:", len(conflict_ids))
print("\n========== CONFLICT DETAILS COMPLETE ==========")


# ==========================================
# STEP 6: RECHECK AFTER CITY STANDARDIZATION
# ==========================================

print("\n========== FINAL DUPLICATE VALIDATION ==========")

city_map = {
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad"
}

orders["_city_clean"] = (
    orders["city"]
    .astype("string")
    .str.strip()
    .str.lower()
    .map(city_map)
)

# Business columns after standardizing city and timestamp
business_columns = [
    col for col in orders.columns
    if col not in [
        "created_at", "source_system", "_created_at_ist",
        "_row_signature", "_city_clean"
    ]
]

business_columns.remove("city")
business_columns.append("_city_clean")
business_columns.append("_created_at_ist")

repeated = orders[
    orders.duplicated("order_id", keep=False)
].copy()

# Find which columns still differ within repeated IDs
difference_counts = {}

for col in business_columns:
    counts = repeated.groupby("order_id")[col].nunique(dropna=False)
    difference_counts[col] = int((counts > 1).sum())

print("\n1. IDs with differences in each column:")

for col, count in difference_counts.items():
    if count > 0:
        print(col, ":", count)

# Build a signature after normalization
repeated["_normalized_signature"] = pd.util.hash_pandas_object(
    repeated[business_columns],
    index=False
)

normalized_counts = (
    repeated.groupby("order_id")["_normalized_signature"].nunique()
)

print("\n2. Repeated IDs:", len(normalized_counts))
print("3. Identical after normalization:", (normalized_counts == 1).sum())
print("4. Still conflicting:", (normalized_counts > 1).sum())

# Save remaining conflicts for inspection
remaining_conflicts = normalized_counts[
    normalized_counts > 1
].index

conflict_report = repeated[
    repeated["order_id"].isin(remaining_conflicts)
].sort_values("order_id")

conflict_report.to_csv(
    OUTPUT_DIR / "remaining_duplicate_conflicts.csv",
    index=False
)

print("\nConflict report saved in outputs folder.")
print("\n========== VALIDATION COMPLETE ==========")

# ==========================================
# STEP 17: REMOVE DUPLICATE ORDER RECORDS
# ==========================================

print("\n========== CLEANING DUPLICATE ORDERS ==========")

# One record per order_id
clean_orders = orders.drop_duplicates(
    subset=["order_id"],
    keep="first"
).copy()

print("Raw order rows:", len(orders))
print("Clean order rows:", len(clean_orders))
print("Rows removed:", len(orders) - len(clean_orders))

print(
    "Remaining duplicate IDs:",
    clean_orders["order_id"].duplicated().sum()
)

# Save cleaned data
clean_orders.to_csv(
    OUTPUT_DIR / "clean_orders.csv",
    index=False
)

print("\nCleaned orders saved successfully.")

# ==========================================
# STEP 18: STANDARDIZE CITY NAMES
# ==========================================

print("\n========== CITY STANDARDIZATION ==========")

city_map = {
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad"
}

clean_orders["city"] = (
    clean_orders["city"]
    .astype("string")
    .str.strip()
    .str.lower()
    .map(city_map)
)

print("\nStandardized city counts:")

print(clean_orders["city"].value_counts(dropna=False))

print("\nUnique cities:")
print(clean_orders["city"].unique())

# Save updated clean data
clean_orders.to_csv(
    OUTPUT_DIR / "clean_orders.csv",
    index=False
)

print("\nCity standardization completed.")

# ==========================================
# STEP 19: REMOVE TEST ORDERS
# ==========================================

print("\n========== TEST ORDER FILTERING ==========")

print("Orders before filtering:", len(clean_orders))

# Count test orders
test_count = clean_orders["is_test"].sum()

print("Test orders found:", test_count)

# Keep only non-test orders
analysis_orders = clean_orders[
    clean_orders["is_test"] == False
].copy()

print("Orders after filtering:", len(analysis_orders))
print("Rows removed:", len(clean_orders) - len(analysis_orders))

# Save dataset
analysis_orders.to_csv(
    OUTPUT_DIR / "analysis_orders.csv",
    index=False
)

print("\nAnalysis dataset saved successfully.")

# ==========================================
# STEP 20: VERIFY TEST ORDER COUNTS
# ==========================================

print("\n========== TEST COUNT VALIDATION ==========")

print(
    "Test rows in raw dataset:",
    (orders["is_test"] == True).sum()
)

print(
    "Test rows in clean dataset:",
    (clean_orders["is_test"] == True).sum()
)

print(
    "Test rows removed during duplicate cleaning:",
    (orders["is_test"] == True).sum()
    - (clean_orders["is_test"] == True).sum()
)

print("\n========== VALIDATION COMPLETE ==========")

# ==========================================
# STEP 21: CORRECT TIMESTAMP CONVERSION
# ==========================================

print("\n========== TIMESTAMP CONVERSION ==========")

# Create an empty datetime column
analysis_orders["created_at_ist"] = pd.Series(
    pd.NaT,
    index=analysis_orders.index,
    dtype="datetime64[ns]"
)

# Separate source masks
utc_mask = analysis_orders["source_system"] == "legacy_pos"
app_mask = analysis_orders["source_system"] == "app"

# 1. App timestamps are already in IST
analysis_orders.loc[app_mask, "created_at_ist"] = pd.to_datetime(
    analysis_orders.loc[app_mask, "created_at"],
    errors="coerce"
)

# 2. Legacy timestamps are UTC: convert to IST
legacy_ist = (
    pd.to_datetime(
        analysis_orders.loc[utc_mask, "created_at"],
        utc=True,
        errors="coerce"
    )
    .dt.tz_convert("Asia/Kolkata")
    .dt.tz_localize(None)
)

analysis_orders.loc[utc_mask, "created_at_ist"] = legacy_ist

# Validation
print("Total analysis orders:", len(analysis_orders))
print("App rows:", app_mask.sum())
print("Legacy UTC rows:", utc_mask.sum())

print(
    "Missing converted timestamps:",
    analysis_orders["created_at_ist"].isna().sum()
)

print("\nSample timestamp comparison:")

print(
    analysis_orders[
        ["source_system", "created_at", "created_at_ist"]
    ].head(10).to_string(index=False)
)

# Save updated dataset
analysis_orders.to_csv(
    OUTPUT_DIR / "analysis_orders.csv",
    index=False
)

print("\nTimestamp conversion completed.")

# ==========================================
# STEP 22: NIGHT AND DAY CLASSIFICATION
# ==========================================

print("\n========== NIGHT / DAY CLASSIFICATION ==========")

# Extract hour from IST timestamp
analysis_orders["order_hour"] = (
    analysis_orders["created_at_ist"].dt.hour
)

# Classify night and day
analysis_orders["time_period"] = "Day"

analysis_orders.loc[
    analysis_orders["order_hour"].between(0, 3),
    "time_period"
] = "Night"

# Count orders
print("\nNight and Day order counts:")

print(
    analysis_orders["time_period"].value_counts()
)

# Percentage distribution
print("\nNight and Day percentage:")

print(
    (
        analysis_orders["time_period"]
        .value_counts(normalize=True) * 100
    ).round(2)
)

# Verify hour-wise distribution
print("\nHour-wise order distribution:")

print(
    analysis_orders["order_hour"]
    .value_counts()
    .sort_index()
)

# Save updated dataset
analysis_orders.to_csv(
    OUTPUT_DIR / "analysis_orders.csv",
    index=False
)

print("\nNight/Day classification completed.")

# ==========================================
# STEP 23: ORDER STATUS VALIDATION
# ==========================================

print("\n========== ORDER STATUS VALIDATION ==========")

# Overall status counts
print("\nOverall status counts:")

print(
    analysis_orders["status"].value_counts(dropna=False)
)

# Status distribution by Night and Day
print("\nStatus by Night / Day:")

status_table = pd.crosstab(
    analysis_orders["time_period"],
    analysis_orders["status"],
    margins=True
)

print(status_table)

# Delivered orders only
delivered_orders = analysis_orders[
    analysis_orders["status"] == "DELIVERED"
].copy()

print("\nTotal delivered orders:", len(delivered_orders))

# Night and Day delivered orders
print("\nDelivered orders by time period:")

print(
    delivered_orders["time_period"].value_counts()
)

print("\n========== STATUS VALIDATION COMPLETE ==========")

# ==========================================
# STEP 24: LINK REFUNDS WITH ORIGINAL ORDERS
# ==========================================

print("\n========== REFUND LINK VALIDATION ==========")

refund_orders = analysis_orders[
    analysis_orders["status"] == "REFUNDED"
].copy()

refund_orders["original_order_id"] = (
    refund_orders["order_id"]
    .str.replace(r"-R$", "", regex=True)
)

original_orders = analysis_orders[
    analysis_orders["status"] == "DELIVERED"
][
    [
        "order_id",
        "customer_id",
        "city",
        "time_period",
        "created_at_ist",
        "gmv"
    ]
].copy()

refund_linked = refund_orders.merge(
    original_orders,
    left_on="original_order_id",
    right_on="order_id",
    how="left",
    suffixes=("_refund", "_original"),
    indicator=True,
    validate="many_to_one"
)

print("Total refund records:", len(refund_orders))

print(
    "Successfully matched refunds:",
    (refund_linked["_merge"] == "both").sum()
)

print(
    "Unmatched refunds:",
    (refund_linked["_merge"] == "left_only").sum()
)

print(
    "Refunds linked to delivered orders:",
    refund_linked["time_period_original"].notna().sum()
)

print(
    "\nTotal refund amount:",
    -refund_orders["gmv"].sum()
)

print("\nRefunds by ORIGINAL order time period:")

refund_summary = (
    refund_linked.groupby("time_period_original", dropna=False)
    .agg(
        refund_records=("order_id_refund", "count"),
        refund_amount=("gmv_refund", lambda x: -x.sum())
    )
)

print(refund_summary)

refund_linked.to_csv(
    OUTPUT_DIR / "refunds_linked.csv",
    index=False
)

print("\nLinked refund data saved successfully.")
print("\n========== REFUND VALIDATION COMPLETE ==========")

# ==========================================
# STEP 25: CREATE FINAL DELIVERED DATASET
# ==========================================

print("\n========== FINAL DELIVERED DATASET ==========")

# 1. Keep only delivered orders
delivered_orders = analysis_orders[
    analysis_orders["status"] == "DELIVERED"
].copy()

# 2. Aggregate refunds by original order ID
refund_summary = (
    refund_linked
    .groupby("original_order_id", as_index=False)
    .agg(
        refund_amount=("gmv_refund", lambda x: -x.sum()),
        refund_records=("order_id_refund", "count")
    )
)

# 3. Attach refund summary to delivered orders
delivered_analysis = delivered_orders.merge(
    refund_summary,
    left_on="order_id",
    right_on="original_order_id",
    how="left",
    validate="one_to_one"
)

# 4. Orders without refunds get zero refund
delivered_analysis["refund_amount"] = (
    delivered_analysis["refund_amount"].fillna(0)
)

delivered_analysis["refund_records"] = (
    delivered_analysis["refund_records"].fillna(0).astype(int)
)

# 5. Calculate net GMV
delivered_analysis["net_gmv"] = (
    delivered_analysis["gmv"]
    - delivered_analysis["refund_amount"]
)

# 6. Validation
print("Total delivered orders:", len(delivered_analysis))

print(
    "Orders with refunds:",
    (delivered_analysis["refund_amount"] > 0).sum()
)

print(
    "Orders without refunds:",
    (delivered_analysis["refund_amount"] == 0).sum()
)

print(
    "Total refund amount:",
    delivered_analysis["refund_amount"].sum()
)

print(
    "Total GMV:",
    delivered_analysis["gmv"].sum()
)

print(
    "Net GMV:",
    delivered_analysis["net_gmv"].sum()
)

print("\nNight / Day delivered order counts:")

print(
    delivered_analysis["time_period"].value_counts()
)

# 7. Save final dataset
delivered_analysis.to_csv(
    OUTPUT_DIR / "delivered_analysis.csv",
    index=False
)

print("\nFinal delivered dataset saved successfully.")

# ==========================================
# STEP 27: NET GMV BY CITY SINCE LAUNCH
# ==========================================

print("\n========== NET GMV BY CITY SINCE LAUNCH ==========")

# Launch date
launch_date = pd.Timestamp("2026-09-28 00:00:00")

# Filter delivered orders since launch
launch_orders = delivered_analysis[
    delivered_analysis["created_at_ist"] >= launch_date
].copy()

# Calculate city-wise GMV and refunds
city_gmv = (
    launch_orders
    .groupby("city")
    .agg(
        delivered_orders=("order_id", "count"),
        total_gmv=("gmv", "sum"),
        total_refunds=("refund_amount", "sum"),
        net_gmv=("net_gmv", "sum")
    )
    .sort_values("net_gmv", ascending=False)
)

print("\nCity-wise Net GMV:")

print(city_gmv.round(2).to_string())

# Save result
city_gmv.to_csv(
    OUTPUT_DIR / "city_net_gmv_since_launch.csv"
)

print("\nCity Net GMV report saved successfully.")

# ==========================================
# STEP 28: NIGHT ORDER SHARE SINCE LAUNCH
# ==========================================

print("\n========== NIGHT ORDER SHARE SINCE LAUNCH ==========")

# launch_orders was created in Step 27
total_orders = len(launch_orders)

night_orders = (
    launch_orders["time_period"] == "Night"
).sum()

day_orders = (
    launch_orders["time_period"] == "Day"
).sum()

night_share = (
    night_orders / total_orders * 100
    if total_orders > 0 else 0
)

print("Total delivered orders since launch:", total_orders)
print("Night delivered orders:", night_orders)
print("Day delivered orders:", day_orders)

print("Night order share:", round(night_share, 2), "%")

print("\n========== NIGHT SHARE COMPLETE ==========")

# ==========================================
# STEP 29: NIGHT VS DAY AOV
# ==========================================

print("\n========== NIGHT VS DAY AOV ==========")

aov_summary = (
    launch_orders
    .groupby("time_period")
    .agg(
        delivered_orders=("order_id", "count"),
        total_gmv=("gmv", "sum")
    )
)

aov_summary["AOV"] = (
    aov_summary["total_gmv"]
    / aov_summary["delivered_orders"]
)

print("\nAOV comparison:")

print(aov_summary.round(2).to_string())

# Calculate difference
night_aov = aov_summary.loc["Night", "AOV"]
day_aov = aov_summary.loc["Day", "AOV"]

difference = night_aov - day_aov

percentage_difference = (
    difference / day_aov * 100
)

print("\nNight AOV:", round(night_aov, 2))
print("Day AOV:", round(day_aov, 2))
print("AOV difference:", round(difference, 2))
print(
    "Night AOV difference (%):",
    round(percentage_difference, 2),
    "%"
)

print("\n========== AOV ANALYSIS COMPLETE ==========")

# ==========================================
# STEP 30: ON-TIME DELIVERY NIGHT VS DAY
# ==========================================

print("\n========== ON-TIME DELIVERY ANALYSIS ==========")

# Create on-time flag
launch_orders["is_on_time"] = (
    launch_orders["delivered_minutes"]
    <= launch_orders["promised_minutes"]
)

# Group by Night and Day
ontime_summary = (
    launch_orders
    .groupby("time_period")
    .agg(
        total_orders=("order_id", "count"),
        on_time_orders=("is_on_time", "sum")
    )
)

# Calculate on-time percentage
ontime_summary["on_time_percentage"] = (
    ontime_summary["on_time_orders"]
    / ontime_summary["total_orders"] * 100
)

print("\nNight vs Day On-time Performance:")

print(ontime_summary.round(2).to_string())

# Difference
night_ontime = ontime_summary.loc[
    "Night", "on_time_percentage"
]

day_ontime = ontime_summary.loc[
    "Day", "on_time_percentage"
]

print("\nNight On-time %:", round(night_ontime, 2))
print("Day On-time %:", round(day_ontime, 2))

print(
    "Difference (Night - Day):",
    round(night_ontime - day_ontime, 2),
    "percentage points"
)

print("\n========== ON-TIME ANALYSIS COMPLETE ==========")

# ==========================================
# STEP 31: CONTRIBUTION MARGIN NIGHT VS DAY
# ==========================================

print("\n========== CONTRIBUTION MARGIN ANALYSIS ==========")

# 1. Cost configuration
gross_margin = 0.22
packaging_cost = 7
night_store_cost = 2300

# 2. Rider cost mapping by hour
rider_cost_map = {
    0: 58, 1: 58, 2: 58, 3: 58,
    4: 42, 5: 42,
    6: 34, 7: 34, 8: 34, 9: 34,
    10: 34, 11: 34, 12: 34, 13: 34,
    14: 34, 15: 34, 16: 34, 17: 34,
    18: 34, 19: 34, 20: 34, 21: 34,
    22: 42, 23: 42
}

# 3. Calculate revenue and variable costs per order
launch_orders["net_revenue"] = (
    gross_margin *
    (launch_orders["gmv"] - launch_orders["discount"])
    + launch_orders["delivery_fee"]
)

launch_orders["rider_cost"] = (
    launch_orders["order_hour"].map(rider_cost_map)
)

launch_orders["variable_cm"] = (
    launch_orders["net_revenue"]
    - launch_orders["rider_cost"]
    - packaging_cost
)

# 4. Calculate Night store fixed cost
# Read store data
stores_df = pd.read_csv("data/stores.csv")

# Select night-enabled stores
night_stores = stores_df[
    stores_df["night_enabled"].astype(str).str.lower() == "true"
]

# Find full date range from launch to dataset's last order date
launch_date = pd.Timestamp("2026-09-28")

last_date = (
    analysis_orders["created_at_ist"].max().normalize()
)

total_nights = len(
    pd.date_range(start=launch_date, end=last_date, freq="D")
)

total_night_store_cost = (
    len(night_stores) * total_nights * night_store_cost
)

# 5. Calculate Night and Day variable contribution
cm_summary = (
    launch_orders
    .groupby("time_period")
    .agg(
        delivered_orders=("order_id", "count"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        variable_cm=("variable_cm", "sum")
    )
)

# 6. Add fixed store cost to Night
night_orders = cm_summary.loc["Night", "delivered_orders"]

night_total_cm = (
    cm_summary.loc["Night", "variable_cm"]
    - total_night_store_cost
)

day_total_cm = cm_summary.loc["Day", "variable_cm"]

# 7. Calculate CM per order
cm_summary["total_cm_after_fixed_cost"] = (
    cm_summary["variable_cm"]
)

cm_summary.loc["Night", "total_cm_after_fixed_cost"] = night_total_cm

cm_summary.loc["Day", "total_cm_after_fixed_cost"] = day_total_cm

cm_summary["cm_per_order"] = (
    cm_summary["total_cm_after_fixed_cost"]
    / cm_summary["delivered_orders"]
)

# 8. Display results
print("\nNight-enabled stores:", len(night_stores))
print("Total nights considered:", total_nights)
print("Total night store fixed cost: Rs.", round(total_night_store_cost, 2))

print("\nContribution Margin Summary:")
print(cm_summary.round(2).to_string())

print("\nNight CM per order:",
      round(cm_summary.loc["Night", "cm_per_order"], 2))

print("Day CM per order:",
      round(cm_summary.loc["Day", "cm_per_order"], 2))

print("\n========== CONTRIBUTION MARGIN COMPLETE ==========")


# ==========================================
# STEP 32: CITY-WISE NIGHT FIXED COST
# ==========================================

print("\n========== CITY-WISE NIGHT FIXED COST ==========")

# Night-enabled stores only
night_stores = stores[stores["night_enabled"] == True].copy()

# Standardize city names
city_map = {
    "bombay": "Mumbai",
    "mumbai": "Mumbai",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad"
}

night_stores["city"] = (
    night_stores["city"]
    .str.strip()
    .str.lower()
    .map(city_map)
)

# Fixed cost per city
city_fixed_cost = (
    night_stores.groupby("city")
    .size()
    .reset_index(name="night_enabled_stores")
)

city_fixed_cost["total_fixed_cost"] = (
    city_fixed_cost["night_enabled_stores"] * 57 * 2300
)

print("\nCity-wise Night Store Fixed Cost:")
print(city_fixed_cost.to_string(index=False))

print("\n========== FIXED COST CALCULATION COMPLETE ==========")


# ==========================================
# STEP 33: CITY-WISE NIGHT CONTRIBUTION
# ==========================================

print("\n========== CITY-WISE NIGHT CONTRIBUTION ==========")

# Night orders since launch
city_night_orders = launch_orders[
    launch_orders["time_period"] == "Night"
].copy()

# Revenue and variable costs per order
city_night_orders["net_revenue"] = (
    0.22 * (city_night_orders["gmv"] - city_night_orders["discount"])
    + city_night_orders["delivery_fee"]
)

city_night_orders["rider_cost"] = (
    city_night_orders["order_hour"]
    .map(rider_cost.set_index("hour")["rider_cost_per_order"])
)

city_night_orders["variable_cm"] = (
    city_night_orders["net_revenue"]
    - city_night_orders["rider_cost"]
    - 7.0
)

# Aggregate city-wise order data
city_cm = (
    city_night_orders.groupby("city")
    .agg(
        delivered_orders=("order_id", "count"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        variable_cm=("variable_cm", "sum")
    )
    .reset_index()
)

# Add city-wise fixed cost
city_cm = city_cm.merge(
    city_fixed_cost[["city", "total_fixed_cost"]],
    on="city",
    how="left"
)

city_cm["total_fixed_cost"] = (
    city_cm["total_fixed_cost"].fillna(0)
)

# Final contribution margin
city_cm["total_cm"] = (
    city_cm["variable_cm"] - city_cm["total_fixed_cost"]
)

city_cm["cm_per_order"] = (
    city_cm["total_cm"] / city_cm["delivered_orders"]
)

# Most negative city first
city_cm = city_cm.sort_values("cm_per_order")

print("\nCity-wise Night Contribution Margin:")
print(city_cm.round(2).to_string(index=False))

print("\nWorst city:", city_cm.iloc[0]["city"])
print("CM per order:", round(city_cm.iloc[0]["cm_per_order"], 2))

print("\n========== CITY ANALYSIS COMPLETE ==========")


# ==========================================
# STEP 34: NIGHT REPEAT CUSTOMER RATE
# ==========================================

print("\n========== NIGHT REPEAT CUSTOMER ANALYSIS ==========")

# Night delivered orders since launch
night_customer_orders = launch_orders[
    launch_orders["time_period"] == "Night"
].copy()

# Count night orders per customer
customer_night_counts = (
    night_customer_orders
    .groupby("customer_id")
    .agg(
        night_orders=("order_id", "count")
    )
    .reset_index()
)

# Customers with at least 1 night order
total_night_customers = len(customer_night_counts)

# Customers with 2 or more night orders
repeat_customers = (
    customer_night_counts["night_orders"] >= 2
).sum()

# Repeat rate
repeat_rate = (
    repeat_customers / total_night_customers * 100
)

print("\nTotal customers with at least 1 night order:",
      total_night_customers)

print("Customers with 2 or more night orders:",
      repeat_customers)

print("Night Repeat Customer Rate:",
      round(repeat_rate, 2), "%")

print("\n========== REPEAT ANALYSIS COMPLETE =======");


# ==========================================
# STEP 35: NIGHT VS DAY REFUND RATE
# ==========================================

print("\n========== REFUND RATE ANALYSIS ==========")

# Use delivered orders since launch
refund_rate_data = launch_orders.copy()

# Calculate refund rate by original order period
refund_summary = (
    refund_rate_data
    .groupby("time_period")
    .agg(
        total_gmv=("gmv", "sum"),
        total_refunds=("refund_amount", "sum"),
        delivered_orders=("order_id", "count")
    )
)

refund_summary["refund_rate"] = (
    refund_summary["total_refunds"]
    / refund_summary["total_gmv"] * 100
)

print("\nNight vs Day Refund Rate:")
print(refund_summary.round(2).to_string())

night_refund_rate = refund_summary.loc[
    "Night", "refund_rate"
]

day_refund_rate = refund_summary.loc[
    "Day", "refund_rate"
]

print("\nNight Refund Rate:", round(night_refund_rate, 2), "%")
print("Day Refund Rate:", round(day_refund_rate, 2), "%")

print("\n========== REFUND RATE COMPLETE ==========")


# ==========================================
# STEP 36: RAW UTC TIMESTAMP COUNT
# ==========================================

print("\n========== RAW UTC TIMESTAMP ANALYSIS ==========")

# Check raw orders, not cleaned orders
utc_mask = orders["created_at"].astype(str).str.contains(
    r"(?:Z|[+]00:00)$",
    regex=True
)

utc_count = utc_mask.sum()
non_utc_count = len(orders) - utc_count

print("Total raw order rows:", len(orders))
print("Raw UTC timestamp rows:", utc_count)
print("Raw non-UTC timestamp rows:", non_utc_count)

print("\nUTC timestamp percentage:",
      round(utc_count / len(orders) * 100, 2), "%")

print("\n========== UTC ANALYSIS COMPLETE ==========")


# ==========================================
# STEP 37: FREE DELIVERY EXPERIMENT
# ==========================================

print("\n========== FREE DELIVERY EXPERIMENT ==========")

# Copy all assigned customers
experiment_data = experiment.copy()

# Convert assignment date to datetime
experiment_data["assigned_at"] = pd.to_datetime(
    experiment_data["assigned_at"],
    errors="coerce"
)

# Count delivered night orders after assignment
night_orders_after_assignment = launch_orders[
    (launch_orders["time_period"] == "Night")
].merge(
    experiment_data[["customer_id", "assigned_at"]],
    on="customer_id",
    how="inner"
)

night_orders_after_assignment = night_orders_after_assignment[
    night_orders_after_assignment["created_at_ist"]
    >= night_orders_after_assignment["assigned_at"]
]

# Count night orders per customer
customer_orders = (
    night_orders_after_assignment
    .groupby("customer_id")
    .size()
    .reset_index(name="night_orders")
)

# Merge counts with ALL assigned customers
experiment_result = experiment_data.merge(
    customer_orders,
    on="customer_id",
    how="left"
)

experiment_result["night_orders"] = (
    experiment_result["night_orders"].fillna(0)
)

# Group-level metrics
experiment_summary = (
    experiment_result
    .groupby("experiment_group")
    .agg(
        assigned_users=("customer_id", "count"),
        total_night_orders=("night_orders", "sum")
    )
)

experiment_summary["night_orders_per_user"] = (
    experiment_summary["total_night_orders"]
    / experiment_summary["assigned_users"]
)

print("\nExperiment Results:")
print(experiment_summary.round(4).to_string())

# Calculate percentage lift
free_rate = experiment_summary.loc[
    "free_delivery", "night_orders_per_user"
]

control_rate = experiment_summary.loc[
    "control", "night_orders_per_user"
]

lift = ((free_rate - control_rate) / control_rate) * 100

print("\nFree Delivery Orders/User:", round(free_rate, 4))
print("Control Orders/User:", round(control_rate, 4))
print("Percentage Lift:", round(lift, 2), "%")

print("\n========== EXPERIMENT ANALYSIS COMPLETE ==========")


