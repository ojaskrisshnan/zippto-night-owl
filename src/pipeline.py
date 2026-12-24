"""Raw CSVs -> clean tables -> answer table and dashboard data. Run: python src/pipeline.py"""
import json
from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


def build():
    con = duckdb.connect(config={"file_search_path": str(ROOT)})
    for name in ("01_clean.sql", "02_marts.sql"):
        con.execute((ROOT / "sql" / name).read_text(encoding="utf-8"))
    return con


def one(con, sql):
    return con.execute(sql).fetchone()[0]


def quality_log(con):
    """Every issue, the rows it touched and the fix."""
    n = lambda s: one(con, s)
    raw = n("SELECT count(*) FROM raw_orders")
    dedup = n("SELECT count(*) FROM dedup_orders")
    rows = [
        ("Duplicate rows", raw - dedup, "Same order_id exported twice; keep one copy per order_id"),
        ("  of which copies differ only by UTC/IST stamp",
         n("SELECT count(*) FROM (SELECT order_id FROM raw_orders GROUP BY 1 HAVING count(DISTINCT source_system) > 1)"),
         "A full-row DISTINCT would miss these; dedupe on order_id"),
        ("UTC timestamps", n("SELECT count(*) FROM raw_orders WHERE created_at LIKE '%Z'"),
         "All legacy_pos rows; add 5h30m to get IST"),
        ("  of which change day/night label after the fix",
         n("""SELECT count(*) FROM typed_orders WHERE was_utc
              AND (hour(ts_ist) < 4) <> (hour(ts_ist - INTERVAL 330 MINUTE) < 4)"""),
         "Would sit in the wrong window if left in UTC"),
        ("City spelling variants", n("SELECT count(*) FROM raw_orders WHERE city NOT IN ('Bengaluru','Mumbai','Gurugram','Hyderabad')"),
         "9 variants mapped to 4 cities (TRIM + lower + map)"),
        ("  of which have a trailing space", n("SELECT count(*) FROM raw_orders WHERE city <> trim(city)"),
         "Invisible in most viewers; TRIM before mapping"),
        ("Test orders", n("SELECT count(*) FROM raw_orders WHERE lower(is_test) = 'true'"),
         "is_test = True, customer C_TEST_QA, GMV 1; removed (17 were also duplicates)"),
        ("Refunds as negative rows", n("SELECT count(*) FROM raw_orders WHERE status = 'REFUNDED'"),
         "Joined to the parent order as refund_gmv, not counted as orders"),
        ("  of which (after dedup) belong to a night order but are stamped as day",
         n("""SELECT count(*) FROM dedup_orders r JOIN dedup_orders o ON o.order_id = r.parent_order_id
              WHERE r.status = 'REFUNDED' AND hour(o.ts_ist) < 4 AND hour(r.ts_ist) >= 4"""),
         "Refund rows are stamped 6h after the order; use the parent's time"),
        ("Cancelled orders", n("SELECT count(*) FROM raw_orders WHERE status = 'CANCELLED'"),
         "Kept in orders_clean, excluded from delivered metrics"),
    ]
    issues = pd.DataFrame(rows, columns=["issue", "raw_rows_affected", "fix"])
    tests = n("SELECT count(*) FROM dedup_orders WHERE is_test")
    refunds = n("SELECT count(*) FROM dedup_orders WHERE status = 'REFUNDED' AND NOT is_test")
    clean = n("SELECT count(*) FROM orders_clean")
    cancelled = n("SELECT count(*) FROM orders_clean WHERE status = 'CANCELLED'")
    delivered = n("SELECT count(*) FROM fact_orders")
    assert raw - (raw - dedup) - tests - refunds == clean and clean - cancelled == delivered
    steps = [("Raw rows", 0, raw), ("Remove duplicates", raw - dedup, dedup),
             ("Remove test orders", tests, dedup - tests),
             ("Move refund rows into a column", refunds, clean),
             ("Exclude cancelled orders", cancelled, delivered)]
    return issues, pd.DataFrame(steps, columns=["step", "rows_removed", "rows_left"])


def sanity_checks(con):
    """Each query must return 0."""
    checks = {
        "duplicate copies that disagree on time or amount": "SELECT count(*) FROM (SELECT order_id FROM typed_orders GROUP BY 1 HAVING count(DISTINCT (ts_ist, gmv, discount, status, city)) > 1)",
        "unmapped city names": "SELECT count(*) FROM typed_orders WHERE city IS NULL",
        "order city differs from store city": "SELECT count(*) FROM orders_clean o JOIN stores s USING (store_id) WHERE o.city <> s.city",
        "refunds without a delivered parent": "SELECT count(*) FROM refunds r LEFT JOIN fact_orders f ON f.order_id = r.parent_order_id WHERE f.order_id IS NULL",
        "refund larger than its order": "SELECT count(*) FROM fact_orders WHERE refund_gmv > gmv + 0.01",
        "night orders before launch": "SELECT count(*) FROM fact_orders WHERE is_night AND NOT since_launch",
        "night orders at stores not open at night": "SELECT count(*) FROM fact_orders f JOIN stores s USING (store_id) WHERE is_night AND NOT s.night_enabled",
        "orders with no experiment group": "SELECT count(*) FROM fact_orders WHERE experiment_group IS NULL",
        "free-delivery night orders charged a fee": "SELECT count(*) FROM fact_orders WHERE is_night AND experiment_group = 'free_delivery' AND delivery_fee <> 0",
        "control night orders not charged the fee": "SELECT count(*) FROM fact_orders WHERE is_night AND experiment_group = 'control' AND delivery_fee = 0",
    }
    result = {k: one(con, v) for k, v in checks.items()}
    bad = {k: v for k, v in result.items() if v}
    assert not bad, bad
    return result


def answer_table(con):
    md, rows = ["# Answer table: the 12 questions\n",
                "Generated by `python src/pipeline.py`. Queries run on the tables built by `sql/01_clean.sql` and `sql/02_marts.sql`.\n"], []
    for path in sorted((ROOT / "sql/questions").glob("q*.sql")):
        sql = path.read_text(encoding="utf-8")
        df = con.execute(sql).df()
        title = sql.splitlines()[0].lstrip("- ").strip()
        md += [f"## {title}\n", df.to_markdown(index=False, floatfmt=",.10g"), "\n```sql\n" + sql.strip() + "\n```\n"]
        rows.append({"question": title, "answer": df.to_json(orient="records"), "query": sql.strip()})
    (OUT / "answer_table.md").write_text("\n".join(md), encoding="utf-8")
    pd.DataFrame(rows).to_csv(OUT / "answer_table.csv", index=False)


def export_dashboard(con):
    dest = ROOT / "data/clean"
    con.execute(f"""COPY (SELECT order_id, customer_id, store_id, city, ts_ist, order_hour, hour_band, week_no,
        is_night, since_launch, experiment_group, gmv, discount, refund_gmv, delivery_fee, net_revenue,
        rider_cost, packaging_cost, store_cost, contribution_margin, on_time, delivered_minutes
        FROM fact_orders ORDER BY ts_ist) TO '{(dest / 'orders.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")


if __name__ == "__main__":
    con = build()
    issues, steps = quality_log(con)
    issues.to_csv(OUT / "data_quality_issues.csv", index=False)
    steps.to_csv(OUT / "data_quality_steps.csv", index=False)
    (OUT / "sanity_checks.json").write_text(json.dumps(sanity_checks(con), indent=1))
    answer_table(con)
    export_dashboard(con)
    print(issues.to_string(), steps.to_string(), sep="\n\n")
    print((OUT / "answer_table.md").read_text(encoding="utf-8"))
