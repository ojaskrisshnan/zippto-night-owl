"""Zippto Night Owl dashboard. Run: streamlit run app/streamlit_app.py"""
import json
from pathlib import Path
import duckdb
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from ask import parse

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
BLUE, ORANGE, AQUA, VIOLET, INK, MUTED, GRID = "#257de0", "#f47230", "#00b894", "#6a4ce2", "#191919", "#666666", "#e6e6e6"
GROUPS = {"free_delivery": ("Free delivery", AQUA), "control": ("Control", VIOLET)}
BANDS = ["00-04 Night", "04-06 Early", "06-12 Morning", "12-18 Afternoon", "18-22 Evening", "22-24 Late evening"]
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]

st.set_page_config(page_title="Zippto Night Owl", page_icon="🌙", layout="wide")


@st.cache_resource
def database():
    con = duckdb.connect()
    con.execute(f"CREATE TABLE orders AS SELECT * FROM '{(ROOT / 'data/clean/orders.parquet').as_posix()}'")
    return con


def q(sql, params=()):
    return database().cursor().execute(sql, list(params)).df()


@st.cache_data
def csv(name):
    return pd.read_csv(OUT / name)


def rs(v, d=0):
    return "n/a" if pd.isna(v) else f"{'-' if v < 0 else ''}₹{abs(v):,.{d}f}"


def style(fig, height=320, ytitle="", xtitle="", legend=False):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor="white", paper_bgcolor="white",
                      font=dict(color=INK, size=13), showlegend=legend, bargap=0.35, hovermode="x unified" if legend else "closest",
                      legend=dict(orientation="h", y=1.12, x=0))
    fig.update_xaxes(title=xtitle, showgrid=False, linecolor=GRID, tickfont_color=MUTED)
    fig.update_yaxes(title=ytitle, gridcolor=GRID, zerolinecolor="#999999", tickfont_color=MUTED)
    return fig


def show(fig, key):
    st.plotly_chart(fig, key=key, config={"displayModeBar": False})


METRICS_SQL = """count(*) AS orders, sum(gmv) AS gmv, avg(gmv) AS aov, avg(contribution_margin) AS margin,
                 100 * avg(on_time::INT) AS on_time"""

st.title("Zippto Night Owl")
st.markdown("**Nights lose ₹21.52 per order.** Free delivery adds night orders at first, but no lift is visible by week 8 and it never covers the lost fee.")

f1, f2, f3, f4 = st.columns([1.2, 1.6, 1.4, 1.2])
cities = f1.multiselect("City", CITIES, placeholder="All cities")
bands = f2.multiselect("Hour band (IST)", BANDS, placeholder="All hours")
weeks = f3.slider("Week (launch = week 9)", 1, 16, (9, 16))
group = f4.selectbox("Experiment group", ["All", "free_delivery", "control"],
                     format_func=lambda g: "All customers" if g == "All" else GROUPS[g][0])

cond, params = ["week_no BETWEEN ? AND ?"], [*weeks]
if cities:
    cond.append(f"city IN ({','.join('?' * len(cities))})"); params += cities
if bands:
    cond.append(f"hour_band IN ({','.join('?' * len(bands))})"); params += bands
if group != "All":
    cond.append("experiment_group = ?"); params.append(group)
WHERE = "WHERE " + " AND ".join(cond)

tabs = st.tabs(["Overview", "Unit economics", "Drill-down", "Experiment", "Forecast", "Ask the data"])
total = q(f"SELECT {METRICS_SQL} FROM orders {WHERE}", params).iloc[0]
if total.orders == 0:
    st.warning("No orders match these filters. Night orders only exist from week 9."); st.stop()

with tabs[0]:
    rep = q(f"SELECT 100.0 * count(*) FILTER (n >= 2) / count(*) AS r FROM (SELECT customer_id, count(*) n FROM orders {WHERE} GROUP BY 1)", params).r[0]
    k = st.columns(6)
    k[0].metric("Delivered orders", f"{int(total.orders):,}")
    k[1].metric("GMV", f"₹{total.gmv / 1e7:,.2f} Cr" if total.gmv >= 1e7 else f"₹{total.gmv / 1e5:,.1f} L")
    k[2].metric("Average order value", rs(total.aov, 2))
    k[3].metric("Margin per order", rs(total.margin, 2), help="22% of (GMV - discount) + delivery fee - rider - packaging - night store cost")
    k[4].metric("Repeat rate", f"{rep:.1f}%", help="Customers with 2 or more orders in this selection, out of customers with at least 1")
    k[5].metric("On-time", f"{total.on_time:.1f}%", help="The promise is 15 minutes at night and 10 minutes by day")

    per = q(f"SELECT is_night, {METRICS_SQL}, 100 * sum(refund_gmv) / sum(gmv) AS refund FROM orders {WHERE} GROUP BY 1 ORDER BY 1 DESC", params)
    per.insert(0, "Period", per.pop("is_night").map({True: "Night (00-04)", False: "Day"}))
    st.dataframe(per, hide_index=True, column_config={
        "orders": st.column_config.NumberColumn("Orders", format="localized"), "gmv": st.column_config.NumberColumn("GMV (₹)", format="localized"),
        "aov": st.column_config.NumberColumn("AOV (₹)", format="%.2f"), "margin": st.column_config.NumberColumn("Margin per order (₹)", format="%.2f"),
        "on_time": st.column_config.NumberColumn("On-time (%)", format="%.1f"), "refund": st.column_config.NumberColumn("Refund rate (%)", format="%.2f")})

    wk = q(f"SELECT week_no, is_night, {METRICS_SQL} FROM orders {WHERE} GROUP BY 1, 2 ORDER BY 1", params)
    a, b = st.columns(2)
    for col, field, title, fmt in ((a, "orders", "Orders per week", ",.0f"), (b, "margin", "Margin per order by week (₹)", ",.1f")):
        fig = go.Figure()
        for night, name, color in ((False, "Day", BLUE), (True, "Night", ORANGE)):
            d = wk[wk.is_night == night]
            if len(d):
                fig.add_scatter(x=d.week_no, y=d[field], name=name, mode="lines+markers", line=dict(color=color, width=2),
                                marker_size=8, hovertemplate=f"%{{y:{fmt}}}")
        fig.update_yaxes(rangemode="tozero")
        fig.update_xaxes(dtick=1)
        with col:
            st.subheader(title); show(style(fig, legend=True, xtitle="Week"), field)

with tabs[1]:
    st.subheader("From goods margin to contribution margin, per order")
    scope = st.radio("Orders", ["Night", "Day"], horizontal=True)
    w = q(f"""SELECT count(*) n, avg(0.22 * gmv) g, -avg(0.22 * discount) d, avg(delivery_fee) f, -avg(rider_cost) r,
              -avg(packaging_cost) p, -avg(store_cost) s, avg(contribution_margin) m FROM orders {WHERE} AND is_night = ?""", params + [scope == "Night"]).iloc[0]
    if w.n == 0:
        st.info(f"No {scope.lower()} orders in this selection.")
    else:
        labels = ["22% of GMV", "Discounts", "Delivery fee", "Rider", "Packaging", "Night store", "Contribution margin"]
        vals = [w.g, w.d, w.f, w.r, w.p, w.s, w.m]
        fig = go.Figure(go.Waterfall(x=labels, y=vals, measure=["relative"] * 6 + ["total"], text=[rs(v, 1) for v in vals], textposition="outside",
                                     increasing_marker_color=BLUE, decreasing_marker_color=ORANGE, totals_marker_color="#444444",
                                     connector_line_color=GRID, hovertemplate="%{x}: %{text}<extra></extra>", cliponaxis=False))
        show(style(fig, 380, "₹ per order"), "waterfall")
    a, b = st.columns(2)
    hb = q(f"SELECT hour_band, count(*) orders, avg(contribution_margin) margin FROM orders {WHERE} GROUP BY 1 ORDER BY 1", params)
    ct = q(f"SELECT city, count(*) orders, avg(contribution_margin) margin FROM orders {WHERE} AND is_night GROUP BY 1 ORDER BY 3", params)
    for col, d, x, title in ((a, hb, "hour_band", "Margin per order by hour band (₹)"), (b, ct, "city", "Margin per night order by city (₹)")):
        with col:
            st.subheader(title)
            if len(d):
                fig = go.Figure(go.Bar(x=d[x], y=d.margin, marker_color=BLUE, customdata=d.orders, text=[rs(v, 1) for v in d.margin], textposition="outside",
                                       hovertemplate="%{x}<br>₹%{y:.2f} per order<br>%{customdata:,} orders<extra></extra>", cliponaxis=False))
                show(style(fig, 340), x)
            else:
                st.info("No night orders in this selection.")
    grid = q(f"SELECT hour_band AS \"Hour band\", city, avg(contribution_margin) m FROM orders {WHERE} GROUP BY 1, 2", params)
    st.subheader("Hour band by city (₹ per order)")
    st.dataframe(grid.pivot(index="Hour band", columns="city", values="m").round(2))
    st.caption("Each night-enabled store costs ₹2,300 per night. The cost is split equally over that store-night's delivered orders, so filtering to one experiment group shows that group's share.")

with tabs[2]:
    st.subheader("City, then store, then night, then orders")
    c = st.selectbox("1. City", cities or CITIES)
    night_only = st.toggle("Night orders only", value=True)
    extra = " AND is_night" if night_only else ""
    cols = {"orders": st.column_config.NumberColumn("Orders", format="localized"), "gmv": st.column_config.NumberColumn("GMV (₹)", format="localized"),
            "aov": st.column_config.NumberColumn("AOV (₹)", format="%.2f"), "margin": st.column_config.NumberColumn("Margin per order (₹)", format="%.2f"),
            "on_time": st.column_config.NumberColumn("On-time (%)", format="%.1f"), "store_id": "Store", "date": st.column_config.DateColumn("Date")}
    stores = q(f"SELECT store_id, {METRICS_SQL} FROM orders {WHERE}{extra} AND city = ? GROUP BY 1 ORDER BY margin", params + [c])
    if stores.empty:
        st.info("No orders for this selection.")
    else:
        st.dataframe(stores, hide_index=True, column_config=cols)
        s = st.selectbox("2. Store", stores.store_id)
        days = q(f"SELECT ts_ist::DATE AS date, {METRICS_SQL} FROM orders {WHERE}{extra} AND store_id = ? GROUP BY 1 ORDER BY 1", params + [s])
        st.dataframe(days, hide_index=True, column_config=cols, height=260)
        day = st.selectbox("3. Date", pd.to_datetime(days.date).dt.date)
        st.dataframe(q(f"""SELECT order_id, ts_ist, experiment_group, gmv, discount, delivery_fee, rider_cost, packaging_cost, round(store_cost, 2) AS store_cost,
                        round(contribution_margin, 2) AS contribution_margin, refund_gmv, on_time FROM orders {WHERE}{extra} AND store_id = ? AND ts_ist::DATE = ? ORDER BY ts_ist""",
                       params + [s, day]), hide_index=True)

with tabs[3]:
    st.caption("Uses all assigned customers since launch, so the filters above do not apply here.")
    r = csv("experiment_results.csv").set_index("metric")
    e = r.loc["Night orders per assigned user"]; m = r.loc["Night margin per assigned user before store cost (Rs)"]; v = r.loc["Conversion: users with a night order"]
    k = st.columns(3)
    k[0].metric("Night orders per user", f"+{e.lift_pct:.1f}%", f"95% CI {e.lift_low:.1f}% to {e.lift_high:.1f}%", delta_color="off", delta_arrow="off")
    k[1].metric("Night margin per user, before store cost", rs(m["diff"], 2), f"95% CI {rs(m.ci_low, 2)} to {rs(m.ci_high, 2)}", delta_color="off", delta_arrow="off")
    k[2].metric("Customers who try nights", f"{100 * v['diff']:+.2f} pts", f"p = {v.p_value:.2f}, not significant", delta_color="off", delta_arrow="off")
    wk = csv("experiment_weekly.csv")
    a, b = st.columns(2)
    with a:
        st.subheader("The lift fades to zero by week 8")
        fig = go.Figure(go.Scatter(x=wk.launch_week, y=wk.lift_pct, mode="lines+markers", line=dict(color=BLUE, width=2), marker_size=9,
                                   error_y=dict(type="data", symmetric=False, array=wk.lift_high - wk.lift_pct, arrayminus=wk.lift_pct - wk.lift_low, color="#9bbfec"),
                                   hovertemplate="Launch week %{x}: %{y:.1f}%<extra></extra>"))
        show(style(fig, 340, "Lift in night orders (%), 95% CI", "Weeks since launch"), "lift")
    with b:
        st.subheader("Night orders per assigned user")
        fig = go.Figure()
        for g, (name, color) in GROUPS.items():
            fig.add_scatter(x=wk.launch_week, y=wk[g], name=name, mode="lines+markers", line=dict(color=color, width=2), marker_size=8, hovertemplate="%{y:.4f}")
        fig.update_yaxes(rangemode="tozero")
        show(style(fig, 340, xtitle="Weeks since launch", legend=True), "groups")
    st.dataframe(r.reset_index(), hide_index=True)

with tabs[4]:
    d, fc = csv("night_orders_daily.csv"), csv("forecast_28_nights.csv")
    choice = st.radio("Scenario", ["as_is", "paid_only"], horizontal=True, format_func={"as_is": "Free delivery continues", "paid_only": "Everyone pays the fee"}.get)
    hist = d.actual if choice == "as_is" else d.paid_only
    fig = go.Figure()
    fig.add_scatter(x=fc.date, y=fc[choice + "_high"], line_width=0, showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=fc.date, y=fc[choice + "_low"], line_width=0, fill="tonexty", fillcolor="rgba(244,114,48,0.18)", name="95% range", hoverinfo="skip")
    fig.add_scatter(x=d.order_date, y=hist, name="Actual" if choice == "as_is" else "Control group scaled to all users", line=dict(color=BLUE, width=2), hovertemplate="%{y:.0f}")
    fig.add_scatter(x=fc.date, y=fc[choice], name="Forecast", line=dict(color=ORANGE, width=2), hovertemplate="%{y:.0f}")
    fig.update_yaxes(rangemode="tozero")
    st.subheader(f"Next 28 nights: about {fc[choice].mean():,.0f} orders a night, {fc[choice].sum():,.0f} in total")
    show(style(fig, 380, "Night orders", legend=True), "forecast")
    st.caption("The model with the lowest backtest error was chosen. All four cities stay open in both scenarios.")
    st.dataframe(csv("forecast_backtest.csv"), hide_index=True)

with tabs[5]:
    st.caption("Fixed rules turn your question into SQL; no language model is involved. Covers all data since launch unless you say otherwise. The filters above do not apply here.")
    examples = ["What is the margin per night order by city?", "Compare on-time % for night and day", "Night orders by week in the control group", "Repeat rate at night in Mumbai"]
    cols = st.columns(4)
    for i, ex in enumerate(examples):
        if cols[i].button(ex, key=f"ex{i}"):
            st.session_state.setdefault("chat", []).append(ex)
    if typed := st.chat_input("Ask about orders, GMV, AOV, margin, refunds, repeat rate or on-time %"):
        st.session_state.setdefault("chat", []).append(typed)
    for question in reversed(st.session_state.get("chat", [])):
        st.chat_message("user").write(question)
        with st.chat_message("assistant"):
            p = parse(question)
            if p is None:
                st.write("I could not find a metric in that question. Try orders, GMV, AOV, margin, discount, refund rate, repeat rate or on-time %.")
                continue
            ans = q(p["sql"])
            label = f"**{p['metric']}** ({'; '.join(p['filters'])})"
            if ans.empty or ans.value.isna().all():
                st.write(label + ": no matching orders.")
            elif p["breakdown"]:
                st.write(label); st.dataframe(ans.rename(columns={"grp": p["breakdown"], "value": p["metric"]}).round(2), hide_index=True)
            else:
                st.write(f"{label}: {p['format'].format(ans.value[0])}")
            st.code(p["sql"], language="sql")
