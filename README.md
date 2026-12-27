# Zippto Night Owl: are late-night orders making or losing money?

**Losing.** Since launch, a night order (00:00 to 04:00 IST) loses ₹21.52, against a ₹97.17 profit by day. Free delivery raised night orders by 14.9% overall, but the lift faded to zero by week 8, and it needed about 66% to pay for itself.

**Recommendation:** end free night delivery, pause nights in Gurugram and Hyderabad, and keep Bengaluru and Mumbai open for 8 more weeks with the fee.

- **Report (PDF, memo on page 1):** [report/zippto_night_owl_report.pdf](report/zippto_night_owl_report.pdf)
- **CFO memo (1 page):** [report/cfo_memo.pdf](report/cfo_memo.pdf)
- **Answers to the 12 questions, with queries:** [outputs/answer_table.md](outputs/answer_table.md)
- **Excel check of one city, from raw rows:** [checks/hyderabad_excel_check.xlsx](checks/hyderabad_excel_check.xlsx)
- **Live dashboard:** https://zippto-night-owl-fe6zvywax7b96resxz3fye.streamlit.app/

## Where each requirement is

| Requirement | Report | Code |
|---|---|---|
| M1 Data quality | Section 1 | `sql/01_clean.sql`, `src/pipeline.py` |
| M2 Unit economics | Section 2 | `sql/02_marts.sql` |
| M3 The 12 questions | Section 3 and appendix | `sql/questions/` |
| M4 Experiment | Section 4 | `src/experiment.py` |
| M5 Dashboard | | `app/streamlit_app.py` |
| M6 CFO memo | Page 1 | `src/make_report.py` |
| M7 AI judgment | Section 6 | `src/crosscheck.py`, `src/make_excel_check.py` |
| Bonus: day orders, forecast, ask the data | Section 5 | `src/decision.py`, `app/ask.py` |

## Run it

The dashboard works straight from this repo, using `data/clean/orders.parquet`:

```
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

To rebuild everything, unzip the [dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip) into `data/raw/`, then:

```
pip install -r requirements-analysis.txt
python src/pipeline.py      # clean, check, answer the 12 questions
python src/crosscheck.py    # recompute all 12 in pandas and compare
python src/experiment.py
python src/decision.py
python src/make_report.py
python src/make_excel_check.py  # then open and save the workbook in Excel
```

## Choices that affect the numbers

- **Duplicates** are repeated `order_id` values. The count of 3,702 covers every raw row, including 123 refund rows and 17 test rows.
- **Refunds** take the time of the original order, because refund rows are stamped 6 hours later.
- **Margin** follows the cost sheet: 22% of (GMV minus discount), plus delivery fee, minus rider, packaging and night store cost. Refunds are not deducted; the report shows how the answer changes if they are.
- **Night store cost** is ₹2,300 for each of 16 stores on each of 56 nights, split equally over that store-night's delivered orders.
