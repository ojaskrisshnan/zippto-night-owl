"""Scenarios for the CFO, plus the bonus analyses (day spillover and 4-week forecast)."""
import json
import warnings
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from experiment import diff, user_table
from pipeline import OUT, build

warnings.filterwarnings("ignore")
RNG = np.random.default_rng(7)
NIGHTS, STORES, COST = 56, 4, 2300


def scenarios(con, u):
    """8-week profit by city: what happened, and what if everyone behaved like the control group."""
    rows = []
    refunds = con.execute("""SELECT city, sum(refund_gmv) / count(*) AS per_order FROM fact_orders
        WHERE since_launch AND is_night AND experiment_group = 'control' GROUP BY 1""").df().set_index("city").per_order
    for city, g in u.groupby("city"):
        bill, ctl = NIGHTS * STORES * COST, g[~g.treated]
        x = ctl[["night_orders", "night_margin"]].to_numpy()
        boot = np.array([x[RNG.integers(0, len(x), len(x)), 1].mean() for _ in range(2000)]) * len(g) - bill
        orders, margin = ctl.night_orders.mean() * len(g), ctl.night_margin.mean() * len(g)
        rows.append(dict(city=city, actual_orders=g.night_orders.sum(), store_bill=bill,
                         actual_profit=g.night_margin.sum() - bill,
                         paid_orders=orders, paid_profit=margin - bill,
                         paid_low=np.percentile(boot, 2.5), paid_high=np.percentile(boot, 97.5),
                         paid_orders_per_store_night=orders / (NIGHTS * STORES),
                         breakeven_orders_per_store_night=COST / (margin / orders),
                         paid_profit_if_refunds_fully_lost=margin - bill - orders * refunds[city]))
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "scenarios_by_city.csv", index=False)
    return d


def spillover(u):
    """Do night users order more by day? Compare each customer with their own pre-launch weeks."""
    u = u.assign(night_user=u.night_orders > 0, change=u.day_orders - u.pre_orders)
    a, b = u[u.night_user], u[~u.night_user]
    return dict(night_users=len(a), others=len(b),
                before_night_users=a.pre_orders.mean(), after_night_users=a.day_orders.mean(),
                before_others=b.pre_orders.mean(), after_others=b.day_orders.mean(),
                diff_in_diff=diff(a.change, b.change))


def f_mean28(h, n): return np.repeat(h[-28:].mean(), n)
def f_lastweek(h, n): return np.resize(h[-7:], n)
def f_weekday(h, n):
    return np.resize(h[-28:].reshape(4, 7).mean(axis=0), n)
def f_ets(h, n):
    return ExponentialSmoothing(h, trend="add", damped_trend=True, initialization_method="estimated").fit().forecast(n)


def forecast(con, u):
    """28-night forecast. Models are chosen by backtest: train on 28/35/42 nights, predict the next 14."""
    d = con.execute("""SELECT order_date, count(*) AS actual, count(*) FILTER (experiment_group = 'control') AS control
        FROM fact_orders WHERE since_launch AND is_night GROUP BY 1 ORDER BY 1""").df()
    y = d.actual.to_numpy(float)
    paid = d.control.to_numpy(float) * len(u) / (~u.treated).sum()   # scale control group to all customers
    models = {"Mean of last 28 nights": f_mean28, "Same night last week": f_lastweek,
              "Weekday mean, last 4 weeks": f_weekday, "Exponential smoothing, damped trend": f_ets}
    bt = pd.DataFrame([{"model": k, "mape_pct": 100 * np.mean([np.mean(abs(f(y[:o], 14) - y[o:o + 14]) / y[o:o + 14])
                        for o in (28, 35, 42)])} for k, f in models.items()]).sort_values("mape_pct")
    bt.to_csv(OUT / "forecast_backtest.csv", index=False)
    best = models[bt.model.iloc[0]]
    dates = pd.date_range(d.order_date.max(), periods=29)[1:]
    out = pd.DataFrame({"date": dates})
    for name, s in (("as_is", y), ("paid_only", paid)):
        err = np.concatenate([s[o:o + 14] - best(s[:o], 14) for o in (28, 35, 42)])
        half = 1.96 * np.sqrt(np.mean(err ** 2))
        out[name] = best(s, 28); out[name + "_low"] = out[name] - half; out[name + "_high"] = out[name] + half
    out.to_csv(OUT / "forecast_28_nights.csv", index=False)
    d.assign(paid_only=paid).to_csv(OUT / "night_orders_daily.csv", index=False)
    return bt, out


def main():
    con = build()
    u = user_table(con)
    sc = scenarios(con, u)
    sp = spillover(u)
    bt, fc = forecast(con, u)
    # Tenure differed slightly between groups, so check that adjusting for it leaves the effect alone.
    m = smf.ols("night_orders ~ treated + tenure_days + pre_orders + C(city)", data=u.assign(treated=u.treated.astype(int))).fit(cov_type="HC1")
    adj = dict(effect=m.params["treated"], ci=m.conf_int().loc["treated"].tolist())
    ref = con.execute("""SELECT is_night, avg(contribution_margin) AS brief_definition,
        avg(contribution_margin - 0.22 * refund_gmv) AS lose_margin_on_refunds,
        avg(contribution_margin - refund_gmv) AS lose_full_refund,
        avg(delivered_minutes) AS avg_minutes, 100 * avg((delivered_minutes <= 10)::INT) AS within_10_min_pct
        FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 1""").df()
    ref.to_csv(OUT / "margin_sensitivity.csv", index=False)
    (OUT / "decision_summary.json").write_text(json.dumps(dict(spillover=sp, covariate_adjusted=adj), indent=1, default=float))
    print(sc.round(1).T.to_string(), json.dumps(sp, indent=1, default=float), adj, bt.to_string(), fc.iloc[[0, -1]].T.to_string(),
          fc[["as_is", "paid_only"]].sum(), ref.T.to_string(), sep="\n\n")


if __name__ == "__main__":
    main()
