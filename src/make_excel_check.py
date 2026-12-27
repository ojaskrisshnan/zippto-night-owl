"""Write checks/hyderabad_excel_check.xlsx: raw Hyderabad rows plus Excel formulas that redo the cleaning and margin.

Only the raw values, and the pipeline figures to compare against, are written here. Excel does every
calculation, so open and save the file in Excel once after running this.
"""
import json
import pandas as pd
import xlsxwriter
from pipeline import ROOT, build

RAW, PATH = ROOT / "data/raw", ROOT / "checks/hyderabad_excel_check.xlsx"
CITY = "Hyderabad"


def pipeline_values():
    con = build()
    one = lambda s: con.execute(s).fetchone()[0]
    f = f"FROM fact_orders WHERE city = '{CITY}'"
    raw = "FROM raw_orders WHERE store_id LIKE 'SHYD%'"
    opu = "SELECT count(*)::DOUBLE / (SELECT count(*) FROM experiment JOIN customers USING (customer_id) WHERE city = '%s' AND experiment_group = '%s') %s AND since_launch AND is_night AND experiment_group = '%s'"
    return [one(s) for s in (
        f"SELECT count(*) {raw}", f"SELECT count(*) - count(DISTINCT order_id) {raw}", f"SELECT count(*) {raw} AND created_at LIKE '%Z'",
        f"SELECT count(*) {f}", f"SELECT count(*) {f} AND since_launch AND is_night", f"SELECT count(*) {f} AND since_launch AND NOT is_night",
        f"SELECT sum(gmv - refund_gmv) {f} AND since_launch", f"SELECT avg(gmv) {f} AND since_launch AND is_night",
        f"SELECT avg(on_time::INT) {f} AND since_launch AND is_night", f"SELECT sum(refund_gmv) / sum(gmv) {f} AND since_launch AND is_night",
        f"SELECT avg(contribution_margin) {f} AND since_launch AND is_night", f"SELECT avg(contribution_margin) {f} AND since_launch AND NOT is_night",
        opu % (CITY, "free_delivery", f, "free_delivery"), opu % (CITY, "control", f, "control"))]


def main():
    o = pd.read_csv(RAW / "orders.csv")
    stores = pd.read_csv(RAW / "stores.csv").query("city == @CITY")
    exp = pd.read_csv(RAW / "experiment_assignment.csv").set_index("customer_id").experiment_group
    cust = pd.read_csv(RAW / "customers.csv").query("city == @CITY")
    o = o[o.store_id.isin(stores.store_id)].sort_values("order_id", kind="stable")
    o["grp"] = o.customer_id.map(exp).fillna("")
    cols = ["order_id", "store_id", "city", "created_at", "status", "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes", "is_test", "grp"]
    o = o[cols].astype(object).where(o[cols].notna(), None)
    cost, rider = json.loads((RAW / "cost_sheet.json").read_text()), pd.read_csv(RAW / "cost_rider_by_hour.csv")
    n = len(o) + 1

    wb = xlsxwriter.Workbook(str(PATH))
    wb.formats[0].set_font_name("Arial"); wb.formats[0].set_font_size(10)
    F = lambda **k: wb.add_format({"font_name": "Arial", "font_size": 10, **k})
    head, bold, inp = F(bold=True, bottom=1, text_wrap=True, valign="top"), F(bold=True), F(font_color="#0000FF")
    title, wrap = F(bold=True, font_size=14), F(text_wrap=True, valign="top")
    checks, costs, rows = wb.add_worksheet("Checks"), wb.add_worksheet("Costs"), wb.add_worksheet("Raw rows")

    # Costs
    costs.set_column(0, 0, 44); costs.set_column(1, 1, 14); costs.set_column(3, 4, 16)
    costs.write_row(0, 0, ["Input (from the cost sheet)", "Value"], head); costs.write_row(0, 3, ["Hour (IST)", "Rider cost (₹)"], head)
    paid = exp.reindex(cust.customer_id).value_counts()
    for i, (k, v) in enumerate([("Gross margin on goods", cost["gross_margin_on_goods"]), ("Packaging per order (₹)", cost["packaging_cost_per_order"]),
                                ("Night store cost per store per night (₹)", cost["night_store_cost_per_store_per_night_inr"]),
                                ("Night-enabled stores in Hyderabad (stores.csv)", int(stores.night_enabled.sum())), ("Nights, 28 Sep to 22 Nov 2026", 56),
                                ("Customers assigned: free delivery", int(paid["free_delivery"])), ("Customers assigned: control", int(paid["control"]))], 1):
        costs.write(i, 0, k); costs.write(i, 1, v, inp)
    for i, r in enumerate(rider.itertuples(), 1):
        costs.write(i, 3, r.hour); costs.write(i, 4, r.rider_cost_per_order, inp)

    # Raw rows: A-L are raw, M-S are formulas
    rows.write_row(0, 0, cols[:-1] + ["experiment_group", "Duplicate?", "Time in IST", "Count it?", "Since launch?", "Night?", "Refund (₹)", "Margin before store (₹)"], head)
    dt, money = F(num_format="yyyy-mm-dd hh:mm:ss"), F(num_format="#,##0.00")
    for i, r in enumerate(o.itertuples(index=False), 1):
        x = i + 1
        rows.write_row(i, 0, r)
        rows.write_formula(i, 12, f"=IF(A{x}=A{x-1},1,0)")
        rows.write_formula(i, 13, f'=DATE(LEFT(D{x},4),MID(D{x},6,2),MID(D{x},9,2))+TIME(MID(D{x},12,2),MID(D{x},15,2),MID(D{x},18,2))+IF(RIGHT(D{x},1)="Z",5.5/24,0)', dt)
        rows.write_formula(i, 14, f'=IF(AND(M{x}=0,NOT(K{x}),E{x}="DELIVERED"),1,0)')
        rows.write_formula(i, 15, f'=IF(E{x}="REFUNDED",P{x-1},IF(N{x}>=DATE(2026,9,28),1,0))')
        rows.write_formula(i, 16, f'=IF(E{x}="REFUNDED",Q{x-1},IF(HOUR(N{x})<4,1,0))')
        rows.write_formula(i, 17, f'=IF(AND(E{x}="REFUNDED",M{x}=0),-F{x},0)', money)
        rows.write_formula(i, 18, f"=IF(O{x}=1,Costs!$B$2*(F{x}-G{x})+H{x}-INDEX(Costs!$E$2:$E$25,HOUR(N{x})+1)-Costs!$B$3,0)", money)
    rows.set_column(0, 2, 12); rows.set_column(3, 3, 21); rows.set_column(4, 12, 11); rows.set_column(13, 13, 19); rows.set_column(14, 18, 12)
    rows.freeze_panes(1, 1); rows.autofilter(0, 0, n - 1, 18)

    # Checks
    c = lambda col: f"'Raw rows'!${col}$2:${col}${n}"
    flags = lambda night: f"{c('O')},1,{c('P')},1,{c('Q')},{night}"
    night = f"COUNTIFS({flags(1)})"
    tests = [("Raw rows", f"=COUNTA({c('A')})", "#,##0"), ("Duplicate rows", f"=SUM({c('M')})", "#,##0"), ("Rows stamped in UTC", f'=COUNTIF({c("D")},"*Z")', "#,##0"),
             ("Delivered orders after cleaning, 16 weeks", f"=SUM({c('O')})", "#,##0"), ("Night orders since launch", f"={night}", "#,##0"),
             ("Day orders since launch", f"=COUNTIFS({flags(0)})", "#,##0"),
             ("Net GMV since launch (₹)", f"=SUMIFS({c('F')},{c('O')},1,{c('P')},1)-SUMIFS({c('R')},{c('P')},1)", "#,##0.00"),
             ("Night average order value (₹)", f"=SUMIFS({c('F')},{flags(1)})/{night}", "#,##0.00"),
             ("Night on-time rate", f"=SUMPRODUCT({c('O')}*{c('P')}*{c('Q')}*({c('J')}<={c('I')}))/{night}", "0.00%"),
             ("Night refund rate", f"=SUMIFS({c('R')},{c('P')},1,{c('Q')},1)/SUMIFS({c('F')},{flags(1)})", "0.00%"),
             ("Contribution margin per night order (₹)", f"=(SUMIFS({c('S')},{flags(1)})-Costs!$B$4*Costs!$B$5*Costs!$B$6)/{night}", "#,##0.00"),
             ("Contribution margin per day order (₹)", f"=SUMIFS({c('S')},{flags(0)})/COUNTIFS({flags(0)})", "#,##0.00"),
             ("Night orders per assigned user, free delivery", f'=COUNTIFS({flags(1)},{c("L")},"free_delivery")/Costs!$B$7', "0.0000"),
             ("Night orders per assigned user, control", f'=COUNTIFS({flags(1)},{c("L")},"control")/Costs!$B$8', "0.0000")]
    checks.set_column(0, 0, 46); checks.set_column(1, 3, 17)
    checks.write(0, 0, "Hyderabad, recalculated in Excel from the raw rows", title)
    checks.merge_range(1, 0, 1, 3, "Column B is calculated by formulas on the 'Raw rows' sheet. Column C (blue) is the figure from the SQL pipeline, pasted in for comparison. "
                       "The raw rows are sorted by order_id, so copies and refunds sit directly under their order.", wrap)
    checks.set_row(1, 42)
    checks.write_row(3, 0, ["Figure", "Excel", "SQL pipeline", "Match?"], head)
    for i, ((name, formula, fmt), v) in enumerate(zip(tests, pipeline_values(), strict=True), 4):
        checks.write(i, 0, name); checks.write_formula(i, 1, formula, F(num_format=fmt)); checks.write(i, 2, v, F(num_format=fmt, font_color="#0000FF"))
        checks.write_formula(i, 3, f'=IF(ABS(B{i+1}-C{i+1})<0.00001*MAX(1,ABS(C{i+1})),"Match","CHECK")')
    last = 4 + len(tests)
    checks.write(last + 1, 0, "Figures that match", bold); checks.write_formula(last + 1, 1, f'=COUNTIF(D5:D{last},"Match")&" of "&ROWS(D5:D{last})', bold)
    wb.close()


if __name__ == "__main__":
    main()
