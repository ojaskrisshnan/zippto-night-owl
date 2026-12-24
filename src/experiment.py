"""Free delivery vs control, analysed by assigned group (intention to treat).

The unit is the customer, because customers were randomised, not orders. Customers with no
night orders count as zeros. Night store cost is fixed, so it is left out of margin here.
"""
import json
import numpy as np
import pandas as pd
from scipy import stats
from pipeline import OUT, build, one

RNG = np.random.default_rng(42)
B = 4000


def user_table(con):
    return con.execute("""
        SELECT e.customer_id, e.experiment_group = 'free_delivery' AS treated, c.city,
               date_diff('day', c.signup_date, DATE '2026-09-28') AS tenure_days,
               count(f.order_id) FILTER (NOT since_launch)                    AS pre_orders,
               coalesce(sum(f.gmv) FILTER (NOT since_launch), 0)              AS pre_gmv,
               coalesce(sum(f.margin_before_store) FILTER (NOT since_launch), 0) AS pre_margin,
               count(f.order_id) FILTER (since_launch AND is_night)           AS night_orders,
               coalesce(sum(f.gmv) FILTER (since_launch AND is_night), 0)     AS night_gmv,
               coalesce(sum(f.margin_before_store) FILTER (since_launch AND is_night), 0) AS night_margin,
               coalesce(sum(f.goods_margin) FILTER (since_launch AND is_night), 0) AS night_goods_margin,
               count(f.order_id) FILTER (since_launch AND NOT is_night)       AS day_orders,
               coalesce(sum(f.margin_before_store) FILTER (since_launch), 0)  AS total_margin,
               count(f.order_id) FILTER (since_launch AND is_night AND week_no BETWEEN 9 AND 12)  AS night_first4,
               count(f.order_id) FILTER (since_launch AND is_night AND week_no BETWEEN 13 AND 16) AS night_last4
        FROM experiment e JOIN customers c USING (customer_id)
        LEFT JOIN fact_orders f USING (customer_id)
        GROUP BY ALL ORDER BY e.customer_id""").df()


def diff(t, c):
    """Difference in means with Welch test and 95% CI, plus relative lift (delta method CI)."""
    t, c = np.asarray(t, float), np.asarray(c, float)
    mt, mc = t.mean(), c.mean()
    vt, vc = t.var(ddof=1) / len(t), c.var(ddof=1) / len(c)
    se = np.sqrt(vt + vc)
    rel_se = np.sqrt(vt / mc**2 + vc * mt**2 / mc**4)
    lift = mt / mc - 1
    p = 2 * stats.norm.sf(abs(mt - mc) / se)
    return dict(free_delivery=mt, control=mc, diff=mt - mc, ci_low=mt - mc - 1.96 * se, ci_high=mt - mc + 1.96 * se,
                lift_pct=100 * lift, lift_low=100 * (lift - 1.96 * rel_se), lift_high=100 * (lift + 1.96 * rel_se), p_value=p)


def ratio_diff(num, den, treated):
    """Per-order ratio (e.g. AOV) whose orders cluster by customer: linearised variance."""
    out = []
    for g in (True, False):
        n, d = num[treated == g].to_numpy(float), den[treated == g].to_numpy(float)
        r = n.sum() / d.sum()
        out.append((r, ((n - r * d) / d.mean()).var(ddof=1) / len(n)))
    (rt, vt), (rc, vc) = out
    se, lift = np.sqrt(vt + vc), rt / rc - 1
    rel_se = np.sqrt(vt / rc**2 + vc * rt**2 / rc**4)
    return dict(free_delivery=rt, control=rc, diff=rt - rc, ci_low=rt - rc - 1.96 * se, ci_high=rt - rc + 1.96 * se,
                lift_pct=100 * lift, lift_low=100 * (lift - 1.96 * rel_se), lift_high=100 * (lift + 1.96 * rel_se),
                p_value=2 * stats.norm.sf(abs(rt - rc) / se))


def cuped(y, x):
    """Remove the part of y explained by pre-launch behaviour x. Cuts noise and chance imbalance."""
    theta = np.cov(y, x)[0, 1] / np.var(x, ddof=1)
    return y - theta * (x - x.mean())


def main():
    con = build()
    u = user_table(con)
    T = u.treated
    s = {}

    # 1. Randomisation
    nt, nc = int(T.sum()), int((~T).sum())
    s["srm"] = dict(free_delivery=nt, control=nc, p_value=stats.chisquare([nt, nc]).pvalue)
    s["city_balance_p"] = stats.chi2_contingency(pd.crosstab(u.city, T))[1]
    bal = []
    for col, label in [("pre_orders", "Orders per user, 8 weeks before"), ("pre_gmv", "GMV per user, 8 weeks before"),
                       ("pre_margin", "Margin per user, 8 weeks before"), ("tenure_days", "Days since signup")]:
        d = diff(u[T][col], u[~T][col])
        d["std_diff"] = d["diff"] / np.sqrt((u[T][col].var() + u[~T][col].var()) / 2)
        bal.append({"metric": label, **d})
    pd.DataFrame(bal).to_csv(OUT / "experiment_balance.csv", index=False)

    # 2. Effects
    rows = []
    add = lambda name, d: rows.append({"metric": name, **d})
    add("Conversion: users with a night order", diff(u[T].night_orders > 0, u[~T].night_orders > 0))
    buyers = u.night_orders > 0
    add("Night orders per assigned user", diff(u[T].night_orders, u[~T].night_orders))
    add("Night orders per night customer (not randomised)", diff(u[T & buyers].night_orders, u[~T & buyers].night_orders))
    add("Night AOV (Rs)", ratio_diff(u.night_gmv, u.night_orders, T))
    add("Night margin per order before store cost (Rs)", ratio_diff(u.night_margin, u.night_orders, T))
    add("Night margin per assigned user before store cost (Rs)", diff(u[T].night_margin, u[~T].night_margin))
    add("Day orders per assigned user", diff(u[T].day_orders, u[~T].day_orders))
    y = pd.Series(cuped(u.day_orders.astype(float), u.pre_orders))
    add("Day orders per assigned user, CUPED", diff(y[T], y[~T]))
    y = pd.Series(cuped(u.total_margin, u.pre_margin))
    add("Total margin per assigned user, day + night, CUPED (Rs)", diff(y[T], y[~T]))
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "experiment_results.csv", index=False)

    # Bootstrap cross-check of the headline lift (resample customers)
    a, b = u[T].night_orders.to_numpy(), u[~T].night_orders.to_numpy()
    boots = [RNG.choice(a, len(a)).mean() / RNG.choice(b, len(b)).mean() - 1 for _ in range(B)]
    s["bootstrap_lift_ci_pct"] = [100 * v for v in np.percentile(boots, [2.5, 97.5])]

    # 3. Novelty: weekly effect, then a customer-level test of (last 4 weeks - first 4 weeks)
    wk = con.execute("""SELECT customer_id, week_no, count(*) AS n FROM fact_orders
                        WHERE since_launch AND is_night GROUP BY ALL""").df()
    wide = (wk.pivot(index="customer_id", columns="week_no", values="n")
              .reindex(u.customer_id).fillna(0).reset_index(drop=True))
    weekly = pd.DataFrame([{"week_no": w, "launch_week": w - 8, **diff(wide[w][T], wide[w][~T])} for w in range(9, 17)])
    weekly.to_csv(OUT / "experiment_weekly.csv", index=False)
    s["first4"] = diff(u[T].night_first4, u[~T].night_first4)
    s["last4"] = diff(u[T].night_last4, u[~T].night_last4)
    s["novelty_change"] = diff((u.night_last4 - u.night_first4)[T], (u.night_last4 - u.night_first4)[~T])
    # Per-customer slope of weekly orders, compared between groups: is the effect trending down?
    k = np.arange(8) - 3.5
    slope = pd.Series(wide.to_numpy() @ k / (k @ k))
    s["effect_slope_per_week"] = diff(slope[T], slope[~T])

    # 4. What would free delivery need? Lift at which it pays back the fee it gives up.
    m = res.set_index("metric").loc["Night margin per order before store cost (Rs)"]
    s["breakeven_lift_pct"] = 100 * (m.control / m.free_delivery - 1)

    # 5. By city
    city = pd.DataFrame([{"city": c, "metric": n, **diff(g[g.treated][col], g[~g.treated][col])}
                         for c, g in u.groupby("city")
                         for n, col in [("night_orders", "night_orders"), ("night_margin", "night_margin")]])
    city.to_csv(OUT / "experiment_by_city.csv", index=False)

    (OUT / "experiment_summary.json").write_text(json.dumps(s, indent=1, default=float))
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    for d in (pd.DataFrame(bal), res, weekly, city):
        print(d.round(4).to_string(), "\n")
    print(json.dumps(s, indent=1, default=float))


if __name__ == "__main__":
    main()
