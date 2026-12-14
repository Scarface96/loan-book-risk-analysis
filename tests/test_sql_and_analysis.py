import pandas as pd
import pytest

from loan_risk import analysis, db


def _tables():
    loans = pd.DataFrame(
        {
            "loan_id": ["A", "B", "C", "D"],
            "origination_month": ["2026-01", "2026-01", "2026-02", "2026-02"],
            "channel": ["Branch", "Branch", "Digital", "Digital"],
            "region": ["Central"] * 4,
            "term_months": [6] * 4,
            "principal": [1000.0, 1000.0, 500.0, 500.0],
            "apr": [0.3] * 4,
            "credit_score": [650, 590, 610, 700],
            "score_band": ["640-679", "560-599", "600-639", "680-719"],
        }
    )
    rows = []
    paths = {
        "A": ["Current", "Current", "Current"],
        "B": ["1-30", "31-60", "61-90"],
        "C": ["Current", "1-30"],
        "D": ["Current", "Closed"],
    }
    starts = {"A": "2026-02", "B": "2026-02", "C": "2026-03", "D": "2026-03"}
    for loan, buckets in paths.items():
        for k, b in enumerate(buckets):
            rows.append(
                {
                    "loan_id": loan,
                    "snapshot_month": str(pd.Period(starts[loan], "M") + k),
                    "months_on_book": k + 1,
                    "balance": 0.0 if b == "Closed" else 500.0,
                    "dpd_bucket": b,
                    "status": "Paid off" if b == "Closed" else "Active",
                }
            )
    return {"loans": loans, "loan_performance": pd.DataFrame(rows)}


def test_vintage_curve_counts_only_months_reached():
    v = db.run_sql(db.connect(_tables()), "01_vintage_curves.sql")
    q1 = v[v["vintage"] == "2026-Q1"].set_index("months_on_book")
    # every Q1 loan has reached month 2 by April; one of the four was 30+ late by then
    assert q1.loc[2, "ever_30_plus"] == 0.25
    assert q1.loc[1, "ever_30_plus"] == 0.0
    assert q1.index.max() == 2


def test_roll_rates_add_up_per_bucket():
    r = db.run_sql(db.connect(_tables()), "02_roll_rates.sql")
    sums = r.groupby("from_bucket")["share"].sum()
    assert sums.round(6).eq(1).all()
    cur = r[r["from_bucket"] == "Current"].set_index("to_bucket")["share"]
    # Current moves: A twice to Current, C to 1-30, D to Closed
    assert cur["Current"] == 0.5


def test_par30_uses_balance_over_30_days():
    trend = db.run_sql(db.connect(_tables()), "04_portfolio_trend.sql").set_index("snapshot_month")
    # March 2026: A current, B 31-60, C current, D current, all 500 each
    assert trend.loc["2026-03", "par30"] == pytest.approx(0.25)


def test_policy_comparison_splits_the_new_band():
    t = _tables()
    out = analysis.loan_outcomes(t["loans"], t["loan_performance"], mob=2)
    pc = analysis.policy_comparison(out, "2026-01", "560-599", mob=2)
    assert pc["new_band_loans"] == 1
    assert pc["new_band_share_of_post_loans"] == 0.25


def test_curves_by_group():
    t = _tables()
    groups = t["loans"]["score_band"].eq("560-599").map({True: "new", False: "old"})
    c = analysis.curves_by_group(t["loans"], t["loan_performance"], groups, max_mob=2)
    new = c[(c["group"] == "new") & (c["months_on_book"] == 2)]["ever_30_plus"].iat[0]
    assert new == 1.0
