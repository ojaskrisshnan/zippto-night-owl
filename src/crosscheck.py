"""Recompute the 12 answers in pandas, straight from the raw CSVs, sharing no code with the SQL. Fails on any mismatch."""
import json
import re
import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
o = pd.read_csv(RAW / "orders.csv")
stores, exp = pd.read_csv(RAW / "stores.csv"), pd.read_csv(RAW / "experiment_assignment.csv")
rider = pd.read_csv(RAW / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
cost = json.loads((RAW / "cost_sheet.json").read_text())

utc = o.source_system.eq("legacy_pos")
dupes = int(o.order_id.duplicated().sum())
o = o.drop_duplicates("order_id")
o = o[o.customer_id.ne("C_TEST_QA")]
raw_time = o.created_at.str.replace("T", " ").str.replace("Z", "")
o["ts"] = pd.to_datetime(raw_time) + pd.to_timedelta(np.where(o.source_system.eq("legacy_pos"), 5.5, 0), unit="h")
o["city"] = o.store_id.map(stores.set_index("store_id").city)      # city from the store, not the messy label
ref = o[o.status.eq("REFUNDED")].copy()
ref["parent"] = ref.order_id.str[:-2]
d = o[o.status.eq("DELIVERED")].copy()
d["refund"] = d.order_id.map(-ref.groupby("parent").gmv.sum()).fillna(0)
s = d[d.ts.ge("2026-09-28")].copy()
s["night"] = s.ts.dt.hour.lt(4)
s["m"] = cost["gross_margin_on_goods"] * (s.gmv - s.discount) + s.delivery_fee - s.ts.dt.hour.map(rider) - cost["packaging_cost_per_order"]
n, day = s[s.night], s[~s.night]
night_stores = stores[stores.night_enabled]
bill = night_stores.groupby("city").size() * 56 * cost["night_store_cost_per_store_per_night_inr"]
per = n.customer_id.value_counts()
grp = exp.set_index("customer_id").experiment_group
opu = n.customer_id.map(grp).value_counts() / exp.experiment_group.value_counts()
city_m = (n.groupby("city").m.sum() - bill) / n.groupby("city").size()
net = s.groupby("city").apply(lambda g: (g.gmv - g.refund).sum()).sort_values(ascending=False)

mine = {
    "q01": [len(d)], "q02": [round(v, 2) for v in net], "q03": [round(100 * len(n) / len(s), 2)],
    "q04": [round(n.gmv.mean(), 2), round(day.gmv.mean(), 2)],
    "q05": [round(100 * (x.delivered_minutes <= x.promised_minutes).mean(), 2) for x in (n, day)],
    "q06": [round((n.m.sum() - bill.sum()) / len(n), 2), round(day.m.mean(), 2)],
    "q07": [city_m.idxmin(), round(city_m.min(), 2)], "q08": [round(100 * (per >= 2).mean(), 2)],
    "q09": [round(100 * x.refund.sum() / x.gmv.sum(), 2) for x in (n, day)],
    "q10": [dupes], "q11": [int(utc.sum())],
    "q12": [round(opu["free_delivery"], 4), round(opu["control"], 4), round(100 * (opu["free_delivery"] / opu["control"] - 1), 2)],
}
answers = pd.read_csv(ROOT / "outputs/answer_table.csv").set_index("question").answer
sql = {f"q{int(re.match(r'Q(\d+)', k).group(1)):02d}": json.loads(v) for k, v in answers.items()}
pick = {"q01": ["delivered_orders"], "q02": ["net_gmv"], "q03": ["night_share_pct"], "q04": ["aov"], "q05": ["on_time_pct"],
        "q06": ["contribution_margin_per_order"], "q08": ["repeat_rate_pct"], "q09": ["refund_rate_pct"],
        "q10": ["duplicate_rows_removed"], "q11": ["utc_rows"]}
theirs = {k: [r[c] for r in sql[k] for c in cols] for k, cols in pick.items()}
theirs["q07"] = [sql["q07"][0]["city"], sql["q07"][0]["contribution_margin_per_order"]]
theirs["q12"] = [sql["q12"][0]["night_orders_per_user"], sql["q12"][1]["night_orders_per_user"], sql["q12"][0]["lift_vs_control_pct"]]
ok = True
for k in sorted(mine):
    same = all(a == b if isinstance(a, str) else abs(a - b) <= 0.011 for a, b in zip(mine[k], theirs[k], strict=True))
    ok &= same
    print(k, "OK " if same else "MISMATCH", mine[k], theirs[k] if not same else "")
assert ok, "SQL and pandas disagree"
print("All 12 answers match.")
