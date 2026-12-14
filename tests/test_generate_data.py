import pandas as pd

from loan_risk import generate_data as g


def test_reproducible():
    a = g.generate(seed=5)
    b = g.generate(seed=5)
    for x, y in zip(a, b):
        pd.testing.assert_frame_equal(x, y)


def test_cutoff_follows_the_policy():
    loans, _ = g.generate(seed=5)
    before = loans[loans["origination_month"] < str(g.POLICY_CHANGE)]
    after = loans[loans["origination_month"] >= str(g.POLICY_CHANGE)]
    assert before["credit_score"].min() >= g.OLD_CUTOFF
    assert after["credit_score"].min() >= g.NEW_CUTOFF
    assert (after["credit_score"] < g.OLD_CUTOFF).any()


def test_each_loan_ends_at_most_once():
    _, perf = g.generate(seed=5)
    ends = perf[perf["status"] != "Active"].groupby("loan_id").size()
    assert (ends == 1).all()
    last = perf.sort_values("snapshot_month").groupby("loan_id").tail(1)
    ended = last[last["loan_id"].isin(ends.index)]
    assert (ended["status"] != "Active").all()


def test_balances_never_go_negative_and_closed_loans_are_zero():
    _, perf = g.generate(seed=5)
    assert (perf["balance"] >= 0).all()
    assert (perf.loc[perf["status"] == "Paid off", "balance"] == 0).all()


def test_instalment_repays_the_loan():
    pay = g.instalment(1000.0, 0.24, 12)
    bal = 1000.0
    for _ in range(12):
        bal = bal * (1 + 0.24 / 12) - pay
    assert abs(bal) < 1e-6
