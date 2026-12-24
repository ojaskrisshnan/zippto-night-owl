"""'Ask the data': turns a plain-English question into SQL with fixed rules, no language model.

It recognises a metric, optional filters and an optional breakdown. Anything it cannot read is
refused rather than guessed, and the SQL is always shown.
"""
import re

METRICS = {  # name: (keywords, SQL, format)
    "Margin per order (Rs)": (r"margin|profit|loss|losing|burn|money", "avg(contribution_margin)", "{:,.2f}"),
    "Repeat rate (%)": (r"repeat", None, "{:.1f}%"),
    "Refund rate (%)": (r"refund", "100.0 * sum(refund_gmv) / sum(gmv)", "{:.2f}%"),
    "On-time (%)": (r"on[- ]?time|\blate\b(?![- ]night)|punctual", "100.0 * avg(on_time::INT)", "{:.1f}%"),
    "Average order value (Rs)": (r"\baov\b|average order|basket|order value", "avg(gmv)", "{:,.2f}"),
    "Discount per order (Rs)": (r"discount", "avg(discount)", "{:,.2f}"),
    "Net GMV (Rs)": (r"net gmv", "sum(gmv - refund_gmv)", "{:,.0f}"),
    "GMV (Rs)": (r"\bgmv\b|sales", "sum(gmv)", "{:,.0f}"),
    "Customers": (r"customers|users", "count(DISTINCT customer_id)", "{:,.0f}"),
    "Orders": (r"orders|how many|demand|volume", "count(*)", "{:,.0f}"),
}
REPEAT_SQL = "100.0 * count(*) FILTER (n >= 2) / count(*)"
CITIES = {"Bengaluru": r"bengaluru|bangalore|\bblr\b", "Mumbai": r"mumbai|bombay",
          "Gurugram": r"gurugram|gurgaon", "Hyderabad": r"hyderabad|\bhyd\b"}
BREAKDOWNS = {
    "city": r"(by|per|each|which|across|every) (city|cities)", "store_id": r"(by|per|each|which|across|every) stores?\b",
    "week_no": r"(by|per|each|which|every) week|weekly|over time|trend",
    "order_hour": r"(by|per|each|which|every) hour\b|hourly", "hour_band": r"(by|per|each|which) (hour )?band",
    "experiment_group": r"(by|per|each|which) (experiment )?group|free delivery (vs|versus|and|or) control|control (vs|versus|and|or) free",
}


def parse(question):
    """Return dict(metric, sql, breakdown, format, filters) or None if no metric is recognised."""
    q = question.lower().strip()
    metric = next((m for m, (pat, _, _) in METRICS.items() if re.search(pat, q)), None)
    if metric is None:
        return None
    where, said = [], []
    dim = next((d for d, pat in BREAKDOWNS.items() if re.search(pat, q)), None)

    has_night, has_day = re.search(r"\bnights?\b", q), re.search(r"\bdays?\b|daytime", q)
    if has_night and has_day and dim is None:
        dim = "period"
    elif has_night and not has_day:
        where.append("is_night"); said.append("night (00:00-04:00)")
    elif has_day and not has_night:
        where.append("NOT is_night"); said.append("day")

    cities = [c for c, pat in CITIES.items() if re.search(pat, q)]
    if cities:
        where.append("city IN (" + ", ".join(f"'{c}'" for c in cities) + ")"); said.append(", ".join(cities))
        if len(cities) > 1 and dim is None:
            dim = "city"
    if dim != "experiment_group":
        if re.search(r"free[- ]delivery", q):
            where.append("experiment_group = 'free_delivery'"); said.append("free-delivery group")
        elif re.search(r"\bcontrol\b", q):
            where.append("experiment_group = 'control'"); said.append("control group")
    week = re.search(r"\bweek (\d{1,2})\b", q)
    if week:
        where.append(f"week_no = {int(week.group(1))}"); said.append(f"week {int(week.group(1))} of 16")
    if re.search(r"before (the )?launch|pre-?launch", q):
        where.append("NOT since_launch"); said.append("before launch")
    elif re.search(r"all 16 weeks|all weeks|whole period", q) or week:
        pass
    else:
        where.append("since_launch"); said.append("since launch")

    group = "CASE WHEN is_night THEN 'night' ELSE 'day' END" if dim == "period" else dim
    cond = "WHERE " + " AND ".join(where) if where else ""
    if metric == "Repeat rate (%)":
        inner = f"SELECT {group + ' AS grp, ' if dim else ''}customer_id, count(*) AS n FROM orders {cond} GROUP BY ALL"
        sql = f"SELECT {'grp, ' if dim else ''}{REPEAT_SQL} AS value FROM ({inner})" + (" GROUP BY grp" if dim else "")
    else:
        sql = f"SELECT {group + ' AS grp, ' if dim else ''}{METRICS[metric][1]} AS value FROM orders {cond}" + (" GROUP BY grp" if dim else "")
    if dim:
        sql += " ORDER BY grp" if dim in ("week_no", "order_hour", "hour_band") else " ORDER BY value DESC"
    return dict(metric=metric, sql=sql, breakdown=dim, format=METRICS[metric][2], filters=said)
