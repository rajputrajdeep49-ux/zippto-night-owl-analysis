
from pathlib import Path

import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go


# =========================================================
# CONFIGURATION
# =========================================================

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SQL = ROOT / "sql"
ASSETS = Path(__file__).parent / "assets"

st.set_page_config(
    page_title="Zippto | Night Delivery Intelligence",
    page_icon="🌙",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =========================================================
# CUSTOM CSS
# =========================================================

css_file = ASSETS / "style.css"

if css_file.exists():
    st.markdown(
        f"<style>{css_file.read_text(encoding='utf-8')}</style>",
        unsafe_allow_html=True,
    )


# =========================================================
# DATA LOADING
# =========================================================

@st.cache_data
def load_csv(filename):
    path = OUT / filename

    if not path.exists():
        return pd.DataFrame()

    return pd.read_csv(path)


@st.cache_data
def load_text(filename):
    path = OUT / filename

    if not path.exists():
        return "File not found."

    return path.read_text(encoding="utf-8")


answers = load_csv("answer_table.csv")
summary = load_csv("answers_summary.csv")
city_gmv = load_csv("city_net_gmv_since_launch.csv")
city_cm = load_csv("q07_city_night_cm.csv")
aov = load_csv("q04_aov.csv")
ontime = load_csv("q05_on_time.csv")
cm_period = load_csv("q06_contribution_margin.csv")
repeat = load_csv("q08_night_repeat.csv")
refund = load_csv("q09_refund_rate.csv")
experiment = load_csv("q12_experiment_lift.csv")
exp_economics = load_csv("extra_experiment_arm_economics.csv")
exp_stats = load_csv("extra_experiment_stats.csv")
sensitivity = load_csv("extra_cm_sensitivity.csv")
diagnostics = load_text("diagnostics.txt")
orders = load_csv("delivered_analysis.csv")

if not orders.empty:
    orders["created_at_ist"] = pd.to_datetime(
        orders["created_at_ist"], errors="coerce"
    )
    for col in [
        "gmv", "discount", "net_gmv", "refund_amount",
        "delivered_minutes", "promised_minutes"
    ]:
        if col in orders.columns:
            orders[col] = pd.to_numeric(orders[col], errors="coerce")


# =========================================================
# HELPERS
# =========================================================

def money(value, decimals=0):
    try:
        return f"₹{float(value):,.{decimals}f}"
    except (ValueError, TypeError):
        return "N/A"


def number(value):
    try:
        return f"{int(float(value)):,}"
    except (ValueError, TypeError):
        return "N/A"


def percent(value):
    try:
        return f"{float(value):.2f}%"
    except (ValueError, TypeError):
        return "N/A"


def metric_card(label, value, caption="", color="blue"):
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-label">{label}</div>
            <div class="metric-value {color}">{value}</div>
            <div class="metric-caption">{caption}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def section_heading(title, subtitle=None):
    st.markdown(f'<div class="section-title">{title}</div>',
                unsafe_allow_html=True)
    if subtitle:
        st.markdown(
            f'<div class="section-subtitle">{subtitle}</div>',
            unsafe_allow_html=True,
        )


def show_empty(message):
    st.info(message)



def chart_layout(fig, height=350):
    fig.update_layout(
        height=height,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(
            family="Arial, sans-serif",
            color="#344054",
            size=13,
        ),
        margin=dict(l=35, r=45, t=45, b=45),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            font=dict(color="#344054", size=12),
            title_font=dict(color="#344054"),
        ),
        hoverlabel=dict(
            bgcolor="#182230",
            font_color="#FFFFFF",
            font_size=13,
        ),
    )

    fig.update_xaxes(
        showgrid=True,
        gridcolor="#EAECF0",
        zeroline=False,
        tickfont=dict(color="#475467", size=12),
        title_font=dict(color="#344054"),
    )

    fig.update_yaxes(
        showgrid=False,
        zeroline=False,
        tickfont=dict(color="#475467", size=12),
        title_font=dict(color="#344054"),
    )

    return fig


def show_table(df):
    if df.empty:
        show_empty("No data available.")
    else:
        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True,
        )


# =========================================================
# SIDEBAR
# =========================================================

with st.sidebar:
    st.markdown(
        """
        <div class="brand">
            <div class="brand-icon">Z</div>
            <div>
                <div class="brand-name">zippto</div>
                <div class="brand-subtitle">NIGHT INTELLIGENCE</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("---")
    st.markdown('<div class="nav-label">WORKSPACE</div>',
                unsafe_allow_html=True)

    page = st.radio(
        "Navigation",
        [
            "Executive Overview",
            "Night vs Day",
            "City Profitability",
            "Customer & Experiment",
            "Data Quality & SQL",
            "Filtered Analysis",
        ],
        label_visibility="collapsed",
    )

    st.markdown("---")
    st.markdown("### INTERACTIVE FILTERS")

    city_options = (
        sorted(orders["city"].dropna().unique().tolist())
        if not orders.empty else []
    )
    selected_cities = st.multiselect(
        "City",
        options=city_options,
        default=city_options,
    )

    launch_date = pd.Timestamp("2026-09-28").date()
    max_date = (
        orders["created_at_ist"].max().date()
        if not orders.empty else launch_date
    )

    selected_dates = st.date_input(
        "Date range",
        value=(launch_date, max_date),
        min_value=launch_date,
        max_value=max_date,
    )

    selected_period = st.selectbox(
        "Time period",
        ["All", "Night", "Day"],
    )

    st.markdown(
        """
        <div class="sidebar-note">
            <div class="status-dot"></div>
            Analysis pipeline completed
            <br><br>
            <span>16 weeks of delivery data</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.caption("Zippto | Hackathon Analytics")


# Apply filters to the delivered order-level dataset.
filtered_orders = orders.copy()

if not filtered_orders.empty:
    if selected_cities:
        filtered_orders = filtered_orders[
            filtered_orders["city"].isin(selected_cities)
        ]
    else:
        filtered_orders = filtered_orders.iloc[0:0]

    if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2:
        start_date, end_date = selected_dates
        filtered_orders = filtered_orders[
            (filtered_orders["created_at_ist"] >= pd.Timestamp(start_date))
            & (filtered_orders["created_at_ist"] < (
                pd.Timestamp(end_date) + pd.Timedelta(days=1)
            ))
        ]

    if selected_period != "All":
        filtered_orders = filtered_orders[
            filtered_orders["time_period"].str.lower()
            == selected_period.lower()
        ]


# =========================================================
# PAGE HEADER
# =========================================================

st.markdown(
    """
    <div class="top-header">
        <div>
            <div class="eyebrow">DELIVERY PERFORMANCE ANALYTICS</div>
            <h1>Night Delivery Intelligence</h1>
            <p>Understand growth, customer behaviour and unit economics.</p>
        </div>
        <div class="header-tag">🌙 00:00 – 04:00 IST</div>
    </div>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# FILTERED ANALYSIS PAGE
# =========================================================

if page == "Filtered Analysis":

    section_heading(
        "Interactive Filtered Analysis",
        "Live order-level analysis using the selected sidebar filters.",
    )

    if filtered_orders.empty:
        st.warning("No delivered orders match the selected filters.")
    else:
        total_orders = filtered_orders["order_id"].nunique()
        total_gmv = filtered_orders["gmv"].sum()
        total_net_gmv = filtered_orders["net_gmv"].sum()
        aov_value = filtered_orders["gmv"].mean()

        valid_delivery = (
            filtered_orders["delivered_minutes"].notna()
            & filtered_orders["promised_minutes"].notna()
        )
        if valid_delivery.any():
            ontime_value = (
                filtered_orders.loc[valid_delivery, "delivered_minutes"]
                <= filtered_orders.loc[valid_delivery, "promised_minutes"]
            ).mean() * 100
        else:
            ontime_value = float("nan")

        refund_amount = filtered_orders["refund_amount"].fillna(0).sum()
        refund_rate = (
            refund_amount / total_gmv * 100 if total_gmv else 0
        )

        st.caption(
            f"Selected cities: {', '.join(selected_cities)} | "
            f"Period: {selected_period} | "
            f"Date range: {selected_dates[0]} to {selected_dates[1]}"
            if isinstance(selected_dates, (tuple, list))
            and len(selected_dates) == 2
            else f"Selected period: {selected_period}"
        )

        k1, k2, k3 = st.columns(3)
        k4, k5, k6 = st.columns(3)

        with k1:
            metric_card("Delivered Orders", number(total_orders), "Filtered orders", "blue")
        with k2:
            metric_card("Gross GMV", money(total_gmv, 2), "Before discounts", "purple")
        with k3:
            metric_card("Net GMV", money(total_net_gmv, 2), "GMV less discounts", "green")
        with k4:
            metric_card("Average Order Value", money(aov_value, 2), "Average GMV per order", "blue")
        with k5:
            metric_card(
                "On-time Delivery",
                percent(ontime_value),
                "Delivered within promised minutes",
                "green",
            )
        with k6:
            metric_card(
                "Refund Rate",
                percent(refund_rate),
                "Refunded GMV / Gross GMV",
                "red",
            )

        st.markdown("---")
        left, right = st.columns(2)

        with left:
            section_heading("Orders by City")
            city_data = (
                filtered_orders.groupby("city", as_index=False)
                .agg(orders=("order_id", "nunique"))
                .sort_values("orders", ascending=True)
            )
            fig = px.bar(
                city_data, x="orders", y="city",
                orientation="h", text_auto=",.0f",
            )
            st.plotly_chart(chart_layout(fig), use_container_width=True)

        with right:
            section_heading("Orders by Time Period")
            period_data = (
                filtered_orders.groupby("time_period", as_index=False)
                .agg(orders=("order_id", "nunique"))
            )
            fig = px.bar(
                period_data, x="time_period", y="orders",
                color="time_period", text_auto=",.0f",
            )
            st.plotly_chart(chart_layout(fig), use_container_width=True)

        section_heading("Daily Order Trend")
        daily_data = (
            filtered_orders.assign(
                order_date=filtered_orders["created_at_ist"].dt.date
            )
            .groupby("order_date", as_index=False)
            .agg(orders=("order_id", "nunique"))
        )
        fig = px.line(
            daily_data, x="order_date", y="orders",
            markers=True,
        )
        st.plotly_chart(chart_layout(fig, 380), use_container_width=True)

        section_heading("Filtered City-wise Data")
        show_table(city_data)

        section_heading("Filtered Order Sample")
        show_table(
            filtered_orders[
                [
                    "order_id", "city", "created_at_ist",
                    "time_period", "gmv", "net_gmv",
                    "refund_amount",
                ]
            ].head(100)
        )


# =========================================================
# PAGE 1: EXECUTIVE OVERVIEW
# =========================================================

if page == "Executive Overview":

    section_heading(
        "Executive Overview",
        "A complete snapshot of Zippto's night delivery performance.",
    )

    # Main KPI values from the verified analysis
    k1, k2, k3, k4 = st.columns(4)

    with k1:
        metric_card("Delivered Orders", "316,981",
                    "All 16 weeks", "blue")

    with k2:
        metric_card("Night Order Share", "16.89%",
                    "Since launch", "purple")

    with k3:
        metric_card("Night CM / Order", "−₹22.78",
                    "Including fixed night store cost", "red")

    with k4:
        metric_card("Free Delivery Lift", "+14.85%",
                    "Night orders per assigned user", "green")

    st.markdown("<br>", unsafe_allow_html=True)

    left, right = st.columns([1.2, 1])

    with left:
        section_heading("Net GMV by City", "Since night delivery launch")

        if not city_gmv.empty and {"city", "net_gmv"}.issubset(city_gmv.columns):
            data = city_gmv.sort_values("net_gmv", ascending=True)

            fig = px.bar(
                data,
                x="net_gmv",
                y="city",
                orientation="h",
                text_auto=",.0f",
                color="net_gmv",
                color_continuous_scale=["#B8C7FF", "#4169E1"],
            )

            fig.update_layout(coloraxis_showscale=False)
            fig.update_traces(
               textposition="inside",
textfont=dict(color="white", size=12),
                marker_line_width=0,
            )
            st.plotly_chart(chart_layout(fig, 350),
                            use_container_width=True)
        else:
            show_empty("City GMV data unavailable.")

    with right:
        section_heading("Night vs Day Contribution Margin")

        if not cm_period.empty and {
            "period", "cm_per_order"
        }.issubset(cm_period.columns):

            fig = px.bar(
                cm_period,
                x="period",
                y="cm_per_order",
                color="period",
                text_auto=".2f",
                color_discrete_map={
                    "night": "#6D5CE8",
                    "day": "#3B82F6",
                },
            )

            fig.add_hline(y=0, line_dash="dash",
                          line_color="#98A2B3")
            fig.update_traces(textposition="outside")
            st.plotly_chart(chart_layout(fig, 350),
                            use_container_width=True)
        else:
            show_empty("Contribution margin data unavailable.")

    st.markdown("<br>", unsafe_allow_html=True)

    section_heading("Key Business Findings")

    f1, f2, f3 = st.columns(3)

    with f1:
        st.markdown(
            """
            <div class="insight-card">
                <div class="insight-icon blue-bg">📈</div>
                <h3>Strong Night Engagement</h3>
                <p>Night orders represent 16.89% of orders since launch.
                Customer repeat behaviour is encouraging.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with f2:
        st.markdown(
            """
            <div class="insight-card">
                <div class="insight-icon red-bg">₹</div>
                <h3>Profitability Challenge</h3>
                <p>Night contribution margin is negative after allocating
                fixed night store costs.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with f3:
        st.markdown(
            """
            <div class="insight-card">
                <div class="insight-icon purple-bg">🎯</div>
                <h3>Experiment Shows Lift</h3>
                <p>Free delivery increased night orders per assigned user
                by 14.85%, but reduced CM per night order.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    section_heading("Q1–Q12 Answer Summary")
    show_table(answers)


# =========================================================
# PAGE 2: NIGHT VS DAY
# =========================================================

elif page == "Night vs Day":

    section_heading(
        "Night vs Day Analysis",
        "Compare delivery experience, order value and unit economics.",
    )

    if not aov.empty and "period" in aov.columns:
        aov_map = dict(zip(aov["period"], aov["aov"]))
        night_aov = aov_map.get("night", 0)
        day_aov = aov_map.get("day", 0)

        c1, c2 = st.columns(2)

        with c1:
            metric_card("Night AOV", money(night_aov, 2),
                        "00:00–04:00 IST", "purple")

        with c2:
            metric_card("Day AOV", money(day_aov, 2),
                        "Outside night window", "blue")

    left, right = st.columns(2)

    with left:
        section_heading("Average Order Value")

        if not aov.empty:
            fig = px.bar(
                aov,
                x="period",
                y="aov",
                color="period",
                text_auto=".2f",
                color_discrete_map={
                    "night": "#725CE8",
                    "day": "#3B82F6",
                },
            )
            fig.update_traces(textposition="outside")
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

    with right:
        section_heading("On-time Delivery")

        if not ontime.empty:
            fig = px.bar(
                ontime,
                x="period",
                y="on_time_pct",
                color="period",
                text_auto=".2f",
                color_discrete_map={
                    "night": "#725CE8",
                    "day": "#3B82F6",
                },
            )
            fig.update_traces(textposition="outside")
            fig.update_yaxes(title="On-time %")
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

    st.markdown("<br>", unsafe_allow_html=True)

    left, right = st.columns(2)

    with left:
        section_heading("Contribution Margin per Order")

        if not cm_period.empty:
            fig = px.bar(
                cm_period,
                x="period",
                y="cm_per_order",
                color="period",
                text_auto=".2f",
                color_discrete_map={
                    "night": "#725CE8",
                    "day": "#3B82F6",
                },
            )
            fig.add_hline(y=0, line_dash="dash",
                          line_color="#98A2B3")
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

    with right:
        section_heading("Refund Rate")

        if not refund.empty:
            fig = px.bar(
                refund,
                x="period",
                y="refund_rate_pct",
                color="period",
                text_auto=".2f",
                color_discrete_map={
                    "night": "#725CE8",
                    "day": "#3B82F6",
                },
            )
            fig.update_traces(textposition="outside")
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

    section_heading("Detailed Metrics")
    st.markdown("**Average Order Value**")
    show_table(aov)
    st.markdown("**On-time Delivery**")
    show_table(ontime)
    st.markdown("**Contribution Margin**")
    show_table(cm_period)
    st.markdown("**Refund Rate**")
    show_table(refund)


# =========================================================
# PAGE 3: CITY PROFITABILITY
# =========================================================

elif page == "City Profitability":

    section_heading(
        "City Profitability",
        "Identify cities where night delivery economics need improvement.",
    )

    if not city_cm.empty:

        if "cm_per_night_order" in city_cm.columns:
            worst = city_cm.loc[
                city_cm["cm_per_night_order"].idxmin()
            ]

            c1, c2, c3 = st.columns(3)

            with c1:
                metric_card(
                    "Worst CM / Order",
                    money(worst["cm_per_night_order"], 2),
                    str(worst["city"]),
                    "red",
                )

            with c2:
                metric_card(
                    "Total Night Orders",
                    number(city_cm["night_orders"].sum()),
                    "Across four cities",
                    "blue",
                )

            with c3:
                metric_card(
                    "Night Store Cost",
                    money(city_cm["fixed_store_cost"].sum()),
                    "Allocated fixed cost",
                    "purple",
                )

        left, right = st.columns(2)

        with left:
            section_heading("CM per Night Order by City")

            fig = px.bar(
                city_cm.sort_values("cm_per_night_order"),
                x="city",
                y="cm_per_night_order",
                color="cm_per_night_order",
                color_continuous_scale=["#EF6B72", "#F5B84B", "#35B58A"],
                text_auto=".2f",
            )
            fig.add_hline(y=0, line_dash="dash",
                          line_color="#98A2B3")
            fig.update_layout(coloraxis_showscale=False)
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

        with right:
            section_heading("Night Orders by City")

            fig = px.bar(
                city_cm.sort_values("night_orders"),
                x="city",
                y="night_orders",
                color="city",
                text_auto=",.0f",
                color_discrete_sequence=[
                    "#4169E1", "#725CE8", "#17A6A6", "#E7A33E"
                ],
            )
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

        section_heading("City-wise Financial Breakdown")
        show_table(city_cm)

        st.markdown(
            """
            <div class="business-note">
                <b>Business interpretation</b><br>
                Hyderabad has the lowest contribution margin per night
                order. Gurugram has the largest absolute city-level loss.
                These are different measures and should not be confused.
            </div>
            """,
            unsafe_allow_html=True,
        )

    else:
        show_empty("City profitability data unavailable.")


# =========================================================
# PAGE 4: CUSTOMER & EXPERIMENT
# =========================================================

elif page == "Customer & Experiment":

    section_heading(
        "Customer & Experiment",
        "Understand night repeat behaviour and free-delivery experiment results.",
    )

    if not repeat.empty:
        row = repeat.iloc[0]

        c1, c2, c3 = st.columns(3)

        with c1:
            metric_card(
                "Night Customers",
                number(row["night_customers"]),
                "At least one night order",
                "blue",
            )

        with c2:
            metric_card(
                "Repeat Customers",
                number(row["repeaters"]),
                "Two or more night orders",
                "purple",
            )

        with c3:
            metric_card(
                "Night Repeat Rate",
                percent(row["repeat_rate_pct"]),
                "Observed repeat rate",
                "green",
            )

    st.markdown("<br>", unsafe_allow_html=True)

    section_heading("Free Delivery Experiment")

    if not experiment.empty:
        row = experiment.iloc[0]

        c1, c2, c3 = st.columns(3)

        with c1:
            metric_card(
                "Free Delivery",
                f'{float(row["free_delivery_per_user"]):.4f}',
                "Night orders / assigned user",
                "purple",
            )

        with c2:
            metric_card(
                "Control",
                f'{float(row["control_per_user"]):.4f}',
                "Night orders / assigned user",
                "blue",
            )

        with c3:
            metric_card(
                "Relative Lift",
                f'+{float(row["lift_pct"]):.2f}%',
                "Free delivery vs control",
                "green",
            )

    if not exp_economics.empty:
        left, right = st.columns(2)

        with left:
            section_heading("Night Orders per User")

            fig = px.bar(
                exp_economics,
                x="grp",
                y="night_orders_per_user",
                color="grp",
                text_auto=".4f",
                color_discrete_map={
                    "control": "#3B82F6",
                    "free_delivery": "#725CE8",
                },
            )
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

        with right:
            section_heading("Variable CM per Night Order")

            fig = px.bar(
                exp_economics,
                x="grp",
                y="variable_cm_per_night_order",
                color="grp",
                text_auto=".2f",
                color_discrete_map={
                    "control": "#3B82F6",
                    "free_delivery": "#725CE8",
                },
            )
            st.plotly_chart(chart_layout(fig),
                            use_container_width=True)

        section_heading("Experiment Arm Economics")
        show_table(exp_economics)

    if not exp_stats.empty:
        section_heading("Statistical Evidence")
        show_table(exp_stats)

    st.markdown(
        """
        <div class="business-note">
            <b>Important interpretation</b><br>
            Free delivery increased night orders per assigned user.
            However, variable contribution margin per night order was
            lower in the free-delivery group. The experiment indicates
            higher usage, not automatically higher profitability.
        </div>
        """,
        unsafe_allow_html=True,
    )


# =========================================================
# PAGE 5: DATA QUALITY & SQL
# =========================================================

elif page == "Data Quality & SQL":

    section_heading(
        "Data Quality & SQL",
        "Explore cleaning diagnostics and the SQL used for analysis.",
    )

    st.markdown(
        """
        <div class="data-banner">
            <div class="data-banner-title">Data pipeline status</div>
            <div class="data-banner-sub">
                Raw data cleaned, duplicate IDs handled, test orders removed,
                and analytical outputs generated.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    section_heading("Data Quality Diagnostics")

    st.code(diagnostics, language="text")

    section_heading("Available SQL Queries")

    sql_files = sorted(SQL.glob("*.sql"))

    if sql_files:
        selected_sql = st.selectbox(
            "Choose SQL query",
            [file.name for file in sql_files],
        )

        sql_content = (SQL / selected_sql).read_text(
            encoding="utf-8"
        )

        st.code(sql_content, language="sql")

    else:
        show_empty("SQL files not found.")

    section_heading("Contribution Margin Sensitivity")

    if not sensitivity.empty:
        show_table(sensitivity)

    st.markdown(
        """
        <div class="business-note">
            <b>Data integrity note</b><br>
            The reported results depend on the cleaning rules and
            business definitions documented in the analysis pipeline.
            Always review the diagnostics before interpreting results.
        </div>
        """,
        unsafe_allow_html=True,
    )


# =========================================================
# FOOTER
# =========================================================

st.markdown(
    """
    <div class="footer">
        <div><b>ZIP P T O</b> · Night Delivery Intelligence</div>
        <div>Built for data-driven delivery decisions</div>
    </div>
    """,
    unsafe_allow_html=True,
)
