
from pathlib import Path

import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go


# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="Zippto | Night Delivery Intelligence",
    page_icon="🌙",
    layout="wide",
    initial_sidebar_state="expanded"
)

BASE_DIR = Path(__file__).resolve().parent
OUT = BASE_DIR / "outputs"
SQL_DIR = BASE_DIR / "sql"


# --------------------------------------------------
# DATA LOADER
# --------------------------------------------------

@st.cache_data
def load_csv(filename):
    path = OUT / filename

    if not path.exists():
        return pd.DataFrame()

    return pd.read_csv(path)


def load_text(path):
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "File not found."


city_gmv = load_csv("q02_city_net_gmv.csv")
night_share = load_csv("q03_night_share.csv")
aov = load_csv("q04_aov.csv")
on_time = load_csv("q05_on_time.csv")
cm = load_csv("q06_contribution_margin.csv")
city_cm = load_csv("q07_city_night_cm.csv")
repeat = load_csv("q08_night_repeat.csv")
refund = load_csv("q09_refund_rate.csv")
duplicates = load_csv("q10_duplicates_removed.csv")
utc = load_csv("q11_utc_rows.csv")
experiment = load_csv("q12_experiment_lift.csv")

arm_economics = load_csv("extra_experiment_arm_economics.csv")
exp_stats = load_csv("extra_experiment_stats.csv")
sensitivity = load_csv("extra_cm_sensitivity.csv")

answers = load_csv("answer_table.csv")


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def money(value):
    return f"₹{value:,.2f}"


def metric_row(label, value, help_text=None):
    st.metric(label, value, help=help_text)


def section_title(title, subtitle=None):
    st.subheader(title)
    if subtitle:
        st.caption(subtitle)


# --------------------------------------------------
# CUSTOM STYLING
# --------------------------------------------------

st.markdown("""
<style>
    .main {
        background-color: #0e1117;
    }

    [data-testid="stMetric"] {
        background: #171c28;
        border: 1px solid #293348;
        padding: 18px;
        border-radius: 12px;
    }

    [data-testid="stMetricLabel"] {
        color: #aab6cc;
    }

    [data-testid="stMetricValue"] {
        color: #ffffff;
    }

    .block-container {
        padding-top: 2rem;
        padding-bottom: 2rem;
    }

    div[data-testid="stTabs"] button {
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)


# --------------------------------------------------
# HEADER
# --------------------------------------------------

st.title("🌙 ZIPPTO NIGHT OWL")
st.markdown(
    "**Night Delivery Intelligence | CFO vs Growth Analytics**"
)

st.caption(
    "Business analysis of Zippto's midnight delivery experiment | "
    "00:00–04:00 IST | Launch: 28 September 2026"
)

st.divider()


# --------------------------------------------------
# SIDEBAR
# --------------------------------------------------

st.sidebar.title("🌙 Zippto Analytics")

page = st.sidebar.radio(
    "Navigate Dashboard",
    [
        "Executive Overview",
        "Night vs Day",
        "City Profitability",
        "Customer & Experiment",
        "Data Quality & SQL"
    ]
)

st.sidebar.divider()
st.sidebar.caption("Data source: Project CSV outputs")
st.sidebar.caption("Analysis period: 16 weeks")


# --------------------------------------------------
# EXECUTIVE OVERVIEW
# --------------------------------------------------

if page == "Executive Overview":

    section_title(
        "Executive Summary",
        "Overall business performance and night delivery economics"
    )

    delivered = 316981

    night_pct = (
        night_share.iloc[0]["night_share_pct"]
        if not night_share.empty else 0
    )

    night_cm_value = (
        cm.loc[cm["period"] == "night", "cm_per_order"].iloc[0]
        if not cm.empty else 0
    )

    day_cm_value = (
        cm.loc[cm["period"] == "day", "cm_per_order"].iloc[0]
        if not cm.empty else 0
    )

    lift = (
        experiment.iloc[0]["lift_pct"]
        if not experiment.empty else 0
    )

    k1, k2, k3, k4 = st.columns(4)

    k1.metric("Delivered Orders", f"{delivered:,}")
    k2.metric("Night Order Share", f"{night_pct:.2f}%")
    k3.metric("Night CM / Order", money(night_cm_value))
    k4.metric("Free Delivery Lift", f"+{lift:.2f}%")

    st.divider()

    left, right = st.columns(2)

    with left:
        section_title("Night vs Day Contribution Margin")

        if not cm.empty:
            fig = px.bar(
                cm,
                x="period",
                y="cm_per_order",
                color="period",
                text="cm_per_order",
                title="Contribution Margin per Order",
                labels={
                    "period": "Time Period",
                    "cm_per_order": "CM per Order (₹)"
                },
                color_discrete_map={
                    "night": "#e69b37",
                    "day": "#20b486"
                }
            )

            fig.add_hline(y=0, line_dash="dash")
            fig.update_layout(template="plotly_dark")
            st.plotly_chart(fig, use_container_width=True)

    with right:
        section_title("Net GMV by City")

        if not city_gmv.empty:
            fig = px.bar(
                city_gmv.sort_values("net_gmv"),
                x="net_gmv",
                y="city",
                orientation="h",
                text="net_gmv",
                title="Net GMV Since Launch",
                labels={
                    "net_gmv": "Net GMV (₹)",
                    "city": "City"
                },
                color="net_gmv",
                color_continuous_scale="Teal"
            )

            fig.update_layout(template="plotly_dark")
            st.plotly_chart(fig, use_container_width=True)

    st.divider()

    section_title("Business Decision")

    st.warning(
        "Night delivery currently loses ₹22.78 per order after "
        "night store fixed costs, compared with a positive ₹97.17 "
        "per day order."
    )

    st.info(
        "The free-delivery experiment increases night orders per "
        "assigned user by 14.85%. However, the free-delivery group "
        "has lower variable contribution margin per night order. "
        "Growth does not automatically mean profitability."
    )


# --------------------------------------------------
# NIGHT VS DAY
# --------------------------------------------------

elif page == "Night vs Day":

    section_title(
        "Night vs Day Performance",
        "Comparison of customer order value, delivery reliability and refunds"
    )

    col1, col2 = st.columns(2)

    with col1:
        if not aov.empty:
            fig = px.bar(
                aov,
                x="period",
                y="aov",
                color="period",
                text="aov",
                title="Average Order Value",
                labels={
                    "period": "Period",
                    "aov": "AOV (₹)"
                },
                color_discrete_map={
                    "night": "#e69b37",
                    "day": "#20b486"
                }
            )
            fig.update_layout(template="plotly_dark")
            st.plotly_chart(fig, use_container_width=True)

    with col2:
        if not on_time.empty:
            fig = px.bar(
                on_time,
                x="period",
                y="on_time_pct",
                color="period",
                text="on_time_pct",
                title="On-Time Delivery Percentage",
                labels={
                    "period": "Period",
                    "on_time_pct": "On-Time (%)"
                }
            )
            fig.update_layout(template="plotly_dark")
            st.plotly_chart(fig, use_container_width=True)

    if not refund.empty:
        fig = px.bar(
            refund,
            x="period",
            y="refund_rate_pct",
            color="period",
            text="refund_rate_pct",
            title="Refund Rate Comparison",
            labels={
                "period": "Period",
                "refund_rate_pct": "Refund Rate (%)"
            }
        )
        fig.update_layout(template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)

    st.divider()

    st.markdown("### Performance Data")

    c1, c2, c3 = st.columns(3)

    with c1:
        st.write("**Average Order Value**")
        st.dataframe(aov, hide_index=True, use_container_width=True)

    with c2:
        st.write("**On-Time Delivery**")
        st.dataframe(on_time, hide_index=True, use_container_width=True)

    with c3:
        st.write("**Refund Rate**")
        st.dataframe(refund, hide_index=True, use_container_width=True)


# --------------------------------------------------
# CITY PROFITABILITY
# --------------------------------------------------

elif page == "City Profitability":

    section_title(
        "City-wise Night Delivery Profitability",
        "Identify cities where night operations are losing money"
    )

    if not city_cm.empty:

        fig = px.bar(
            city_cm.sort_values("cm_per_night_order"),
            x="city",
            y="cm_per_night_order",
            color="cm_per_night_order",
            text="cm_per_night_order",
            title="Contribution Margin per Night Order by City",
            labels={
                "city": "City",
                "cm_per_night_order": "CM per Order (₹)"
            },
            color_continuous_scale="RdYlGn"
        )

        fig.add_hline(y=0, line_dash="dash")
        fig.update_layout(template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)

        st.dataframe(
            city_cm,
            hide_index=True,
            use_container_width=True
        )

        worst = city_cm.loc[
            city_cm["cm_per_night_order"].idxmin()
        ]

        st.error(
            f"{worst['city']} has the worst night contribution "
            f"margin per order: {money(worst['cm_per_night_order'])}."
        )

    st.divider()

    section_title("City-wise Net GMV")

    if not city_gmv.empty:

        fig = px.bar(
            city_gmv.sort_values("net_gmv"),
            x="city",
            y="net_gmv",
            color="city",
            text="net_gmv",
            title="Net GMV by City",
            labels={
                "city": "City",
                "net_gmv": "Net GMV (₹)"
            }
        )

        fig.update_layout(template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)

    section_title("Night Contribution Margin Details")
    st.dataframe(cm, hide_index=True, use_container_width=True)


# --------------------------------------------------
# CUSTOMER & EXPERIMENT
# --------------------------------------------------

elif page == "Customer & Experiment":

    section_title(
        "Customer Retention and A/B Experiment",
        "Measure repeat usage and free-delivery experiment performance"
    )

    if not repeat.empty:

        r1, r2, r3 = st.columns(3)

        r1.metric(
            "Night Repeat Rate",
            f"{repeat.iloc[0]['repeat_rate_pct']:.2f}%"
        )

        r2.metric(
            "Repeat Customers",
            f"{int(repeat.iloc[0]['repeaters']):,}"
        )

        r3.metric(
            "Night Customers",
            f"{int(repeat.iloc[0]['night_customers']):,}"
        )

    st.divider()

    section_title("A/B Test: Free Delivery vs Control")

    if not experiment.empty:

        e = experiment.iloc[0]

        c1, c2, c3 = st.columns(3)

        c1.metric(
            "Free Delivery",
            f"{e['free_delivery_per_user']:.4f} orders/user"
        )

        c2.metric(
            "Control",
            f"{e['control_per_user']:.4f} orders/user"
        )

        c3.metric(
            "Relative Lift",
            f"+{e['lift_pct']:.2f}%"
        )

    if not exp_stats.empty:

        s = exp_stats.iloc[0]

        st.markdown("### Statistical Evidence")

        a, b, c = st.columns(3)

        a.metric(
            "95% CI Lower",
            f"{s['ci_lo_pct']:.2f}%"
        )

        b.metric(
            "95% CI Upper",
            f"{s['ci_hi_pct']:.2f}%"
        )

        c.metric(
            "Z Score",
            f"{s['z']:.3f}"
        )

        if s["p_value"] == 0:
            st.caption(
                "The exported p-value rounded to 0. "
                "The reported z-score indicates very strong statistical evidence."
            )
        else:
            st.metric("P-value", f"{s['p_value']:.3e}")

    st.divider()

    section_title(
        "Experiment Arm Economics",
        "More usage versus contribution margin"
    )

    if not arm_economics.empty:

        fig = go.Figure()

        fig.add_trace(go.Bar(
            name="Night Orders per User",
            x=arm_economics["grp"],
            y=arm_economics["night_orders_per_user"]
        ))

        fig.add_trace(go.Bar(
            name="Variable CM per Night Order (₹)",
            x=arm_economics["grp"],
            y=arm_economics["variable_cm_per_night_order"]
        ))

        fig.update_layout(
            barmode="group",
            title="Experiment Group Comparison",
            template="plotly_dark"
        )

        st.plotly_chart(fig, use_container_width=True)

        st.dataframe(
            arm_economics,
            hide_index=True,
            use_container_width=True
        )

        st.warning(
            "Free delivery increased usage, but variable contribution "
            "margin per night order was lower in the treatment group. "
            "The experiment does not establish that the fee waiver pays for itself."
        )


# --------------------------------------------------
# DATA QUALITY & SQL
# --------------------------------------------------

elif page == "Data Quality & SQL":

    section_title(
        "Data Quality and Validation",
        "Cleaning checks and dataset integrity"
    )

    c1, c2, c3 = st.columns(3)

    if not duplicates.empty:
        c1.metric(
            "Duplicate Rows Removed",
            f"{int(duplicates.iloc[0, 0]):,}"
        )

    if not utc.empty:
        c2.metric(
            "UTC Timestamp Rows",
            f"{int(utc.iloc[0, 0]):,}"
        )

    if not night_share.empty:
        c3.metric(
            "Night Orders",
            f"{int(night_share.iloc[0]['night_orders']):,}"
        )

    st.divider()

    section_title("Data Quality Diagnostics")

    diagnostics = load_text(OUT / "diagnostics.txt")

    st.text_area(
        "Pipeline Diagnostics",
        diagnostics,
        height=350
    )

    st.divider()

    section_title(
        "SQL Query Evidence",
        "Each business answer is linked with its generated SQL query"
    )

    if not answers.empty:

        for _, row in answers.iterrows():

            qid = row["question_id"]
            question = row["question"]
            answer = row["answer"]

            with st.expander(f"{qid} | {question}"):

                st.markdown("**Business Answer**")
                st.write(answer)

                sql_path = SQL_DIR / f"{qid.lower()}_{qid[1:3]}"

                # Match the actual generated SQL filename
                matching_files = list(
                    SQL_DIR.glob(f"{qid.lower()}_*.sql")
                )

                if matching_files:
                    st.markdown("**SQL Query**")
                    st.code(
                        load_text(matching_files[0]),
                        language="sql"
                    )
                else:
                    st.caption("SQL file not found for this question.")

    st.divider()

    section_title("Contribution Margin Sensitivity")

    if not sensitivity.empty:
        st.dataframe(
            sensitivity,
            hide_index=True,
            use_container_width=True
        )


# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.divider()

st.caption(
    "ZIPPTO NIGHT OWL | Analytics & Business Intelligence | "
    "All figures are based on generated project analysis outputs."
)
