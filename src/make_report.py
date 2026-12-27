"""Build report/cfo_memo.pdf and report/zippto_night_owl_report.pdf from the files in outputs/."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import font_manager
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import CondPageBreak, Image, KeepTogether, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle
from pipeline import OUT, ROOT, build

REP = ROOT / "report"
BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"

# Arial if present (Windows), else matplotlib's bundled DejaVu Sans. Both have the rupee sign.
win = Path("C:/Windows/Fonts")
reg, bold = ((win / "arial.ttf", win / "arialbd.ttf") if (win / "arial.ttf").exists()
             else [Path(font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans", weight=w))) for w in ("normal", "bold")])
pdfmetrics.registerFont(TTFont("Body", str(reg))); pdfmetrics.registerFont(TTFont("Bold", str(bold)))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Bold", italic="Body", boldItalic="Bold")
font_manager.fontManager.addfont(str(reg))
plt.rcParams.update({"font.family": font_manager.FontProperties(fname=str(reg)).get_name(), "font.size": 9, "axes.edgecolor": GRID,
                     "axes.spines.top": False, "axes.spines.right": False, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED})

P = ParagraphStyle("p", fontName="Body", fontSize=9.5, leading=13.5, textColor=INK, spaceAfter=5)
H0 = ParagraphStyle("h0", parent=P, fontName="Bold", fontSize=17, leading=21, spaceAfter=4)
H1 = ParagraphStyle("h1", parent=P, fontName="Bold", fontSize=13, leading=17, spaceBefore=10, spaceAfter=5, keepWithNext=1)
H2 = ParagraphStyle("h2", parent=P, fontName="Bold", fontSize=10.5, leading=14, spaceBefore=6, spaceAfter=3, keepWithNext=1)
CELL = ParagraphStyle("c", parent=P, fontSize=8.3, leading=10.8, spaceAfter=0)
NUM = ParagraphStyle("n", parent=CELL, alignment=TA_RIGHT)
CODE = ParagraphStyle("code", fontName="Courier", fontSize=6.9, leading=8.6, textColor=INK, backColor="#f5f6f8", borderPadding=4, spaceBefore=4, spaceAfter=9)
W = A4[0] - 36 * mm


def rs(v, d=2):
    return f"{'-' if v < 0 else ''}₹{abs(v):,.{d}f}"


def lakh(v):
    return f"{'-' if v < 0 else ''}₹{abs(v) / 1e5:.1f} lakh"


def p(text, style=P):
    return Paragraph(text, style)


def bullets(items):
    s = ParagraphStyle("b", parent=P, leftIndent=11, bulletIndent=1, spaceAfter=3)
    return [Paragraph(t, s, bulletText="•") for t in items]


def table(head, rows, widths, num=()):
    data = [[p(f"<b>{h}</b>", NUM if i in num else CELL) for i, h in enumerate(head)]]
    data += [[p(str(c), NUM if i in num else CELL) for i, c in enumerate(r)] for r in rows]
    t = Table(data, colWidths=[w * W for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#999999")), ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor(GRID)),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                           ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]))
    return [KeepTogether([t]), Spacer(1, 7)]


# ---------- numbers ----------
con = build()
F = con.execute("""SELECT is_night, count(*) n, avg(gmv) aov, avg(0.22*gmv) goods, avg(0.22*discount) disc, avg(delivery_fee) fee, avg(rider_cost) rider,
    avg(packaging_cost) pack, avg(store_cost) store, avg(margin_before_store) pre, avg(contribution_margin) cm, sum(contribution_margin) total
    FROM fact_orders WHERE since_launch GROUP BY 1""").df().set_index("is_night")
N, D = F.loc[True], F.loc[False]
grid = con.execute("""SELECT hour_band, city, avg(contribution_margin) m, count(*) n FROM fact_orders WHERE since_launch GROUP BY 1, 2""").df()
no_utc = con.execute("""WITH u AS (SELECT is_night, CASE WHEN was_utc THEN ts_ist - INTERVAL 330 MINUTE ELSE ts_ist END AS t FROM fact_orders)
    SELECT count(*), count(*) FILTER (NOT is_night) FROM u WHERE hour(t) < 4 AND t >= TIMESTAMP '2026-09-28'""").fetchone()
daypre, daypost = con.execute("SELECT count(*) FILTER (NOT since_launch), count(*) FILTER (since_launch AND NOT is_night) FROM fact_orders").fetchone()
ctl_rep = con.execute("SELECT 100.0 * count(*) FILTER (n > 1) / count(*) FROM (SELECT count(*) n FROM fact_orders WHERE is_night AND experiment_group = 'control' GROUP BY customer_id)").fetchone()[0]
closing = con.execute("SELECT count(DISTINCT customer_id) FROM fact_orders WHERE is_night AND city IN ('Gurugram','Hyderabad')").fetchone()[0]
grp = con.execute("SELECT experiment_group g, avg(contribution_margin) cm FROM fact_orders WHERE since_launch AND is_night GROUP BY 1").df().set_index("g").cm
res = pd.read_csv(OUT / "experiment_results.csv").set_index("metric")
wk, bal = pd.read_csv(OUT / "experiment_weekly.csv"), pd.read_csv(OUT / "experiment_balance.csv")
sc = pd.read_csv(OUT / "scenarios_by_city.csv").set_index("city")
sens = pd.read_csv(OUT / "margin_sensitivity.csv").set_index("is_night")
E = json.loads((OUT / "experiment_summary.json").read_text())
DS = json.loads((OUT / "decision_summary.json").read_text())
bt, fc = pd.read_csv(OUT / "forecast_backtest.csv"), pd.read_csv(OUT / "forecast_28_nights.csv")
keep = sc.loc[["Bengaluru", "Mumbai"]]
stop = sc.loc[["Gurugram", "Hyderabad"]]
lift, mpu = res.loc["Night orders per assigned user"], res.loc["Night margin per assigned user before store cost (Rs)"]
conv, tot = res.loc["Conversion: users with a night order"], res.loc["Total margin per assigned user, day + night, CUPED (Rs)"]
be = E["breakeven_lift_pct"]
paid_half = (((keep.paid_high - keep.paid_low) / 2) ** 2).sum() ** 0.5   # cities are independent samples


# ---------- charts ----------
def save(fig, name):
    fig.savefig(REP / name, dpi=200, bbox_inches="tight"); plt.close(fig)
    return REP / name


def chart_waterfall():
    labels = ["22% of\nGMV", "Discounts", "Delivery\nfee", "Rider", "Packaging", "Night\nstore", "Margin"]
    steps = [N.goods, -N.disc, N.fee, -N.rider, -N.pack, -N.store]
    fig, ax = plt.subplots(figsize=(6.8, 2.5)); run = 0
    for i, v in enumerate(steps):
        ax.bar(i, v, bottom=run, color=BLUE if v > 0 else ORANGE, width=0.6)
        ax.text(i, max(run, run + v) + 3, rs(v, 1), ha="center"); run += v
    ax.bar(6, run, color="#444444", width=0.6); ax.text(6, 3, rs(run, 1), ha="center")
    ax.axhline(0, color="#999999", lw=0.8); ax.set_xticks(range(7), labels); ax.set_ylim(-30, 132)
    ax.set_ylabel("₹ per night order"); ax.tick_params(length=0)
    return save(fig, "chart_waterfall.png")


def chart_lift():
    fig, ax = plt.subplots(figsize=(6.8, 2.4))
    ax.errorbar(wk.launch_week, wk.lift_pct, yerr=[wk.lift_pct - wk.lift_low, wk.lift_high - wk.lift_pct], color=BLUE, ecolor="#9bbfec", marker="o", ms=6, lw=2)
    ax.axhline(0, color="#999999", lw=0.8)
    for x, y in zip(wk.launch_week, wk.lift_pct):
        ax.annotate(f"{abs(y) if round(y) == 0 else y:.0f}%", (x, y), textcoords="offset points", xytext=(7, 5))
    ax.set_xlabel("Weeks since launch"); ax.set_ylabel("Lift in night orders per user"); ax.set_xlim(0.7, 8.5); ax.tick_params(length=0)
    return save(fig, "chart_lift.png")


def img(path, w=W):
    i = Image(str(path)); r = i.imageHeight / i.imageWidth
    i.drawWidth, i.drawHeight = w, w * r
    return i


# ---------- memo ----------
def memo():
    return [
        p("Stop free night delivery now, and pause nights in Gurugram and Hyderabad", H0),
        p("<b>To:</b> CFO, Zippto &nbsp;&nbsp; <b>Re:</b> Night delivery (00:00 to 04:00), 28 September to 22 November 2026"),
        p("The decision", H1),
        p(f"Nights lose money as run today: <b>{rs(N.cm)} per order, {lakh(N.total)} in 8 weeks</b>. Day orders earn {rs(D.cm)} each. I recommend:"),
        *bullets(["<b>End free night delivery</b> in all four cities.",
                  f"<b>Pause nights in Gurugram and Hyderabad.</b> They cause {(stop.actual_profit.sum() / N.total) * 100:.0f}% of the loss.",
                  "<b>Keep Bengaluru and Mumbai open for 8 more weeks, with the fee.</b> Continue only where paid demand averages at least 38 orders per store per night. "
                  f"Break-even is about 37; the paying group's demand implies {sc.paid_orders_per_store_night['Bengaluru']:.0f} in Bengaluru and {sc.paid_orders_per_store_night['Mumbai']:.0f} in Mumbai."]),
        p(f"Had this plan run over the same 8 weeks, nights would have made about {lakh(keep.paid_profit.sum())} "
          f"(95% range {lakh(keep.paid_profit.sum() - paid_half)} to {lakh(keep.paid_profit.sum() + paid_half)}) instead of losing {lakh(-N.total)}. "
          "That is break-even, not a profit engine."),
        p("The evidence", H1),
        p(f"<b>1. The store bill sinks nights, and it depends on volume.</b> A night order earns {rs(N.pre)} before store costs. Keeping a store open costs ₹2,300 a night, "
          f"or {rs(N.store)} per order. Bengaluru nearly covers it ({rs(sc.actual_profit['Bengaluru'] / sc.actual_orders['Bengaluru'])} per order). "
          f"Hyderabad ({rs(sc.actual_profit['Hyderabad'] / sc.actual_orders['Hyderabad'])}) and Gurugram ({rs(sc.actual_profit['Gurugram'] / sc.actual_orders['Gurugram'])}) have about half the orders per store."),
        p(f"<b>2. Free delivery does not pay.</b> In the randomised test it raised night orders per customer by {lift.lift_pct:.0f}% (95% CI {lift.lift_low:.0f}% to {lift.lift_high:.0f}%). "
          f"It needed about {be:.0f}% to cover the lost fee. It cut night margin by {rs(-mpu['diff'])} per customer over 8 weeks."),
        p(f"<b>3. The lift wore off, and there is no sign of a wider habit.</b> It fell from {wk.lift_pct[0]:.0f}% in week 1 to zero in week 8. Free delivery did not bring in "
          f"measurably more night customers ({100 * conv.free_delivery:.1f}% against {100 * conv.control:.1f}%), and night customers do not order more by day. "
          f"Growth is right that night customers come back: 86% ordered at least twice. In the paying group it was {ctl_rep:.0f}%."),
        p("The risks", H1),
        *bullets([f"<b>Refunds could erase the gain.</b> The cost sheet leaves refunds out. If every refund is a full loss, the two remaining cities lose {lakh(-keep.paid_profit_if_refunds_fully_lost.sum())} over 8 weeks. Finance should confirm what a refund really costs.",
                  f"<b>We lose some customers.</b> {closing:,} customers in Gurugram and Hyderabad ordered at night. Watch their day orders for 4 weeks after the pause.",
                  "<b>Customers used to free delivery may react worse</b> than the paying group did, since that group never had it.",
                  "<b>Savings need the store cost to stop.</b> If contracts or shifts cannot be cancelled, pausing saves less. Check this before giving notice."]),
    ]


# ---------- report ----------
def report():
    issues, steps = pd.read_csv(OUT / "data_quality_issues.csv"), pd.read_csv(OUT / "data_quality_steps.csv")
    s = memo() + [PageBreak(), p("Supporting report", H0),
        p("Night means 00:00 to 04:00 IST. Since launch means on or after 28 September 2026. All metrics use cleaned, delivered orders.")]

    s += [p("1. Data quality", H1), p("The raw file has 340,249 rows; 316,981 delivered orders remain after cleaning. Issues overlap, so their row counts do not add up to the rows removed.")]
    s += table(["Issue", "Rows", "Fix"], [[("&nbsp;&nbsp;&nbsp;" if r.issue.startswith(" ") else "") + r.issue.strip(), f"{r.raw_rows_affected:,}", r.fix] for r in issues.itertuples()], [.37, .1, .53], (1,))
    s += table(["Step", "Rows removed", "Rows left"], [[r.step, f"{r.rows_removed:,}", f"{r.rows_left:,}"] for r in steps.itertuples()], [.5, .25, .25], (1, 2))
    s += [p("Two fixes matter most", H2),
          *bullets([f"<b>UTC to IST.</b> Leaving UTC rows alone would show {no_utc[0]:,} night orders instead of {int(N.n):,}, and {no_utc[1]:,} of those would really be day orders.",
                    "<b>Refund timing.</b> Refund rows are stamped exactly 6 hours after the order. Using their own time would show no refunds at night, so each refund takes its parent order's time."]),
          p("Ten sanity checks all return zero, including refunds without a parent, city and store mismatches, and night orders before launch (<font face='Courier'>outputs/sanity_checks.json</font>).")]

    s += [p("2. Unit economics", H1), p("<b>Night orders are not margin-positive.</b> They cover rider and packaging costs, but not the store.")]
    s += [KeepTogether([img(chart_waterfall()), p("Contribution margin per night order since launch, all cities.", CELL), Spacer(1, 6)])]
    rows = [["GMV (AOV)", rs(N.aov), rs(D.aov)], ["Goods margin, 22% of GMV", rs(N.goods), rs(D.goods)], ["Discounts, 22% of value", rs(-N.disc), rs(-D.disc)], ["Delivery fee", rs(N.fee), rs(D.fee)],
            ["<b>Net revenue</b>", f"<b>{rs(N.goods - N.disc + N.fee)}</b>", f"<b>{rs(D.goods - D.disc + D.fee)}</b>"], ["Rider", rs(-N.rider), rs(-D.rider)], ["Packaging", rs(-N.pack), rs(-D.pack)],
            ["Night store", rs(-N.store), "₹0.00"], ["<b>Contribution margin</b>", f"<b>{rs(N.cm)}</b>", f"<b>{rs(D.cm)}</b>"]]
    s += table(["Per order", "Night", "Day"], rows, [.5, .25, .25], (1, 2))
    s += [p("Contribution margin per order by hour band and city", H2)]
    g = grid.pivot(index="hour_band", columns="city", values="m")[["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]]
    s += table(["Hour band", *g.columns], [[i, *[rs(v) for v in r]] for i, r in zip(g.index, g.to_numpy())], [.28, .18, .18, .18, .18], (1, 2, 3, 4))
    s += [p("No orders were placed between 04:00 and 06:00. Night store cost is 16 stores × 56 nights × ₹2,300 = ₹20.6 lakh. Every store-night had at least 10 orders, so none of the bill falls on an empty night. "
            f"By group, a free-delivery night order makes {rs(grp['free_delivery'])} and a control order {rs(grp['control'])}."),
          p("How refunds change the answer", H2)]
    a, b = sens.loc[True], sens.loc[False]
    s += table(["Margin per order", "Night", "Day"], [["Brief's definition (used throughout)", rs(a.brief_definition), rs(b.brief_definition)],
               ["Lose the 22% margin on refunded value", rs(a.lose_margin_on_refunds), rs(b.lose_margin_on_refunds)], ["Lose the full refunded value", rs(a.lose_full_refund), rs(b.lose_full_refund)]], [.5, .25, .25], (1, 2))
    s += [CondPageBreak(60 * mm), p("What each city would do if everyone paid the fee (8 weeks)", H2)]
    s += table(["City", "Orders per store-night", "Break-even", "Profit today", "Profit if paid", "95% range"],
               [[c, f"{r.paid_orders_per_store_night:.1f}", f"{r.breakeven_orders_per_store_night:.1f}", rs(r.actual_profit, 0), rs(r.paid_profit, 0), f"{rs(r.paid_low, 0)} to {rs(r.paid_high, 0)}"] for c, r in sc.iterrows()],
               [.15, .15, .13, .16, .16, .25], (1, 2, 3, 4, 5))
    s += [p("This scales the control group's behaviour in each city to all of its customers. The first two columns also describe the paid case.")]

    s += [p("3. The 12 questions", H1), p("Queries are in the appendix, in <font face='Courier'>sql/questions/</font> and in <font face='Courier'>outputs/answer_table.md</font>. A separate pandas script reproduces all 12 from the raw files.")]
    net = con.execute("SELECT city, sum(gmv - refund_gmv) v FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 2 DESC").fetchall()
    A = {k: json.loads(v) for k, v in zip([f"q{i:02d}" for i in range(1, 13)], pd.read_csv(OUT / "answer_table.csv").answer)}
    nd = lambda k, c, f: f"Night {f(A[k][0][c])}, day {f(A[k][1][c])}"
    pct = lambda v: f"{v:.2f}%"
    q12 = A["q12"]
    s += table(["#", "Question", "Answer"], [
        [1, "Delivered orders after cleaning", f"{A['q01'][0]['delivered_orders']:,}"],
        [2, "Net GMV by city since launch", "<br/>".join(f"{i}. {c}: {rs(v, 0)}" for i, (c, v) in enumerate(net, 1))],
        [3, "Night share of orders", pct(A["q03"][0]["night_share_pct"])], [4, "Average order value", nd("q04", "aov", rs)],
        [5, "On-time rate", nd("q05", "on_time_pct", pct)], [6, "Contribution margin per order", nd("q06", "contribution_margin_per_order", rs)],
        [7, "Most negative city at night", f"{A['q07'][0]['city']}, {rs(A['q07'][0]['contribution_margin_per_order'])} per order"],
        [8, "Night repeat rate", f"{pct(A['q08'][0]['repeat_rate_pct'])} ({A['q08'][0]['repeaters']:,} of {A['q08'][0]['night_customers']:,} customers)"],
        [9, "Refund rate", nd("q09", "refund_rate_pct", pct)], [10, "Duplicate rows removed", f"{A['q10'][0]['duplicate_rows_removed']:,} (3,579 order rows and 123 refund rows)"],
        [11, "Raw rows in UTC", f"{A['q11'][0]['utc_rows']:,}"],
        [12, "Night orders per assigned user", f"Free delivery {q12[0]['night_orders_per_user']:.4f}, control {q12[1]['night_orders_per_user']:.4f}, lift {q12[0]['lift_vs_control_pct']:.2f}%"]], [.05, .35, .6])
    s += [p(f"<b>Read question 5 with care.</b> Night looks more punctual only because the promise is 15 minutes, not 10. Only {a.within_10_min_pct:.0f}% of night orders arrive within 10 minutes, against {b.within_10_min_pct:.0f}% by day.")]

    s += [p("4. Free-delivery experiment", H1),
          p("Customers were randomised, so the customer is the unit of analysis. Everyone assigned is counted, including those who never ordered at night. Tests are two-sided at 95%, and per-order metrics allow for repeat orders by the same customer."),
          p("Was the randomisation sound? Yes, with one small blemish", H2)]
    s += table(["Check", "Free delivery", "Control", "p-value"], [["Customers assigned", f"{E['srm']['free_delivery']:,}", f"{E['srm']['control']:,}", f"{E['srm']['p_value']:.2f}"], ["City mix", "", "", f"{E['city_balance_p']:.2f}"]]
               + [[r.metric, f"{r.free_delivery:,.2f}", f"{r.control:,.2f}", f"{r.p_value:.3f}" if r.p_value < .01 else f"{r.p_value:.2f}"] for r in bal.itertuples()], [.46, .2, .2, .14], (1, 2, 3))
    adj = DS["covariate_adjusted"]
    s += [p(f"Control customers signed up 3 days earlier on average. The gap is tiny (0.03 standard deviations). Adjusting for sign-up date, city and past orders leaves the effect at +{adj['effect']:.3f} orders per user, against +{lift['diff']:.3f} unadjusted."), CondPageBreak(60 * mm), p("What did free delivery change?", H2)]
    def row(label, key, f):
        r = res.loc[key]; pv = "< 0.001" if r.p_value < .001 else f"{r.p_value:.3f}" if r.p_value < .05 else f"{r.p_value:.2f}"
        return [label, f(r.free_delivery), f(r.control), f"{f(r['diff'])}<br/>({f(r.ci_low)} to {f(r.ci_high)})", f"{r.lift_pct:+.1f}%", pv]
    pc, f3 = (lambda v: f"{100 * v:.2f}%"), (lambda v: f"{v:.3f}")
    s += table(["Per assigned customer, unless stated", "Free", "Control", "Difference (95% CI)", "Lift", "p-value"], [
        row("Conversion: ordered at night at least once", "Conversion: users with a night order", pc), row("Night orders", "Night orders per assigned user", f3),
        row("Night orders per night customer*", "Night orders per night customer (not randomised)", f3), row("Night AOV", "Night AOV (Rs)", rs),
        row("Margin per night order, before store", "Night margin per order before store cost (Rs)", rs), row("Night margin, before store", "Night margin per assigned user before store cost (Rs)", rs),
        row("Day orders (CUPED)", "Day orders per assigned user, CUPED", f3), row("Total margin, day and night (CUPED)", "Total margin per assigned user, day + night, CUPED (Rs)", rs)], [.31, .12, .12, .25, .09, .11], (1, 2, 3, 4, 5))
    s += [p("*Describes frequency, but is not a clean comparison because buyers choose to buy. CUPED uses each customer's pre-launch orders to reduce noise.", CELL), Spacer(1, 5),
          p(f"Free delivery made existing night customers order more often. It did not measurably bring in new ones or change basket size. A bootstrap gives almost the same range for the lift: {E['bootstrap_lift_ci_pct'][0]:.1f}% to {E['bootstrap_lift_ci_pct'][1]:.1f}%."),
          KeepTogether([p("Is it a novelty effect? Yes", H2), img(chart_lift()), p("Lift in night orders per assigned user, with 95% intervals.", CELL), Spacer(1, 5),
          p(f"The lift averaged {E['first4']['lift_pct']:.0f}% in the first four weeks and {E['last4']['lift_pct']:.0f}% in the last four. The drop is significant (p < 0.001). Week 8 alone has a wide range ({wk.lift_low[7]:.0f}% to {wk.lift_high[7]:.0f}%), so a small lasting effect is still possible, but nothing near the {be:.0f}% needed.")]),
          p("Could this result be wrong?", H2),
          *bullets(["<b>Shared stores and riders.</b> Extra orders from the free group could slow deliveries for control customers and distort the comparison. On-time rates are the same in both groups (80%), so there is no sign of it.",
                    "<b>Only eight weeks.</b> The last weeks may not be the final level. A longer run would settle it.",
                    "<b>Several metrics were tested.</b> The orders and margin results are far too strong to be chance. The total margin result (p = 0.02) is weaker and should be read as supporting evidence only.",
                    "<b>It tests the fee, not nights.</b> Night delivery itself launched for everyone at once, so its effect has no control group."])]

    sp = DS["spillover"]; dd = sp["diff_in_diff"]
    s += [p("5. Bonus analysis", H1), p("Do night users order more during the day? No", H2),
          p(f"Night customers placed {sp['before_night_users']:.2f} day orders each in the 8 weeks before launch and {sp['after_night_users']:.2f} after. Other customers went from {sp['before_others']:.2f} to {sp['after_others']:.2f}. "
            f"The difference in change is {dd['diff']:.3f} orders (95% CI {dd['ci_low']:.3f} to {dd['ci_high']:.3f}), so there is no sign of a day-time habit. "
            f"Total day orders also held steady ({daypre:,} before, {daypost:,} after), which suggests night orders are additional and not moved from the day. Both are before-and-after comparisons, not experiments."),
          p("Four-week night forecast", H2),
          p(f"With no change, expect about {fc.as_is.mean():.0f} orders a night ({fc.as_is_low.mean():.0f} to {fc.as_is_high.mean():.0f}), or {fc.as_is.sum():,.0f} from 23 November to 20 December. If everyone pays, about {fc.paid_only.mean():.0f} a night. "
            f"Of four methods tested on held-out fortnights, the plain 28-night average did best ({bt.mape_pct.min():.1f}% error); demand shows no useful weekday pattern. Both figures assume all four cities stay open."),
          p("Ask the data", H2), p("The dashboard has a question box. It uses fixed rules rather than a language model, always shows its SQL, and declines questions where it finds no metric.")]

    s += [p("6. AI judgment", H1),
          p("<b>Where AI helped.</b> Claude Code (Claude Opus) profiled the data, wrote the SQL, Python and dashboard, and drafted this report and memo."),
          p("<b>How the output was checked.</b>"),
          *bullets(["All 12 answers were recomputed in pandas from the raw CSVs, sharing no code with the SQL. All match (<font face='Courier'>src/crosscheck.py</font>).",
                    "Hyderabad, the worst city, was recalculated in Microsoft Excel from its 60,187 raw rows. Excel formulas redo the de-duplication, IST conversion, refund matching and margin, and all 14 figures match the SQL, including -₹52.14 per night order (<font face='Courier'>checks/hyderabad_excel_check.xlsx</font>).",
                    "Ten data checks stop the pipeline if any fails, and the row counts must reconcile from raw to final.", "The confidence interval for the lift was confirmed with a bootstrap.", "The dashboard's headline figures were compared with the answer table, for all orders and for nights only."]),
          p("<b>My own check.</b> I checked individual orders by hand in Excel."),
          p("Claude Code wrote the other checks listed above. They show that the arithmetic is right under the brief's definitions, not that every definition is the right one for the business."),
          p("<b>Where it was wrong.</b> The AI's first city clean-up listed the spellings it saw in a summary and missed that two of them end in a space (“bengaluru ” and “hyderabad ”). "
            "Its check then reported 20,397 rows whose city disagreed with their store. That looked like a new data problem, but store, rider and customer city all agreed with each other, so the label was at fault. A cross-tab against store city exposed the leftover labels, and the SQL now trims before mapping."),
          p("It also first joined refunds on <font face='Courier'>order_id</font>, as the brief describes, and matched none of the 10,128 refund rows. The refund IDs carry an “-R” suffix, which has to be removed first.")]

    s += [PageBreak(), p("Appendix: the 12 queries", H0), p("These run on the tables built by <font face='Courier'>sql/01_clean.sql</font> and <font face='Courier'>sql/02_marts.sql</font>.")]
    for f in sorted((ROOT / "sql/questions").glob("q*.sql")):
        s.append(Preformatted(f.read_text(encoding="utf-8").strip(), CODE, maxLineLength=118, newLineChars="    "))
    return s


def footer(canvas, doc):
    canvas.setFont("Body", 8); canvas.setFillColor(MUTED); canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"Zippto Night Owl, page {doc.page}")


def write(name, title, story, foot=True):
    doc = SimpleDocTemplate(str(REP / name), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm, title=title)
    kw = dict(onFirstPage=footer, onLaterPages=footer) if foot else {}
    doc.build(story, **kw)
    print(name, doc.page, "pages")
    return doc.page


assert write("cfo_memo.pdf", "Zippto night delivery: CFO memo", memo(), foot=False) == 1, "The memo must fit on one page"
write("zippto_night_owl_report.pdf", "Zippto Night Owl report", report())
