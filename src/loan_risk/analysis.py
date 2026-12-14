"""Loan-level measures and the before/after comparison of the credit policy change."""
from __future__ import annotations

import pandas as pd

BAD_BUCKETS = ["31-60", "61-90", "90+", "Written off"]
BUCKET_ORDER = ["Current", "1-30", "31-60", "61-90", "90+", "Written off", "Closed"]


def months_observed(loans: pd.DataFrame, perf: pd.DataFrame) -> pd.Series:
    last = pd.Period(perf["snapshot_month"].max(), "M")
    start = pd.PeriodIndex(loans["origination_month"], freq="M")
    return pd.Series([(last - s).n for s in start], index=loans.index)


def loan_outcomes(loans: pd.DataFrame, perf: pd.DataFrame, mob: int = 6) -> pd.DataFrame:
    """One row per loan: was it ever 30+ days late by `mob`, and was it written off."""
    early = (
        perf[perf["months_on_book"] <= mob]
        .assign(bad=lambda d: d["dpd_bucket"].isin(BAD_BUCKETS))
        .groupby("loan_id")["bad"]
        .max()
    )
    wo = perf[perf["status"] == "Written off"].set_index("loan_id")["balance"]
    out = loans.copy()
    out["observed_months"] = months_observed(loans, perf)
    out[f"ever_30_by_{mob}"] = out["loan_id"].map(early).fillna(False).astype(bool)
    out["written_off_amount"] = out["loan_id"].map(wo).fillna(0.0)
    out["seasoned"] = out["observed_months"] >= mob
    return out


def policy_comparison(outcomes: pd.DataFrame, change_month: str, new_band: str,
                      mob: int = 6) -> dict:
    """Early delinquency before and after the policy change, with and without the new band."""
    col = f"ever_30_by_{mob}"
    s = outcomes[outcomes["seasoned"]]
    pre = s[s["origination_month"] < change_month]
    post = s[s["origination_month"] >= change_month]
    post_old_rules = post[post["score_band"] != new_band]
    all_post = outcomes[outcomes["origination_month"] >= change_month]
    band = all_post[all_post["score_band"] == new_band]
    return {
        "pre_rate": float(pre[col].mean()),
        "post_rate": float(post[col].mean()),
        "post_rate_without_new_band": float(post_old_rules[col].mean()),
        "new_band_rate": float(post.loc[post["score_band"] == new_band, col].mean()),
        "new_band_share_of_post_loans": float(len(band) / len(all_post)),
        "new_band_share_of_post_disbursed": float(band["principal"].sum() / all_post["principal"].sum()),
        "new_band_share_of_post_early_arrears": float(
            post.loc[post["score_band"] == new_band, col].sum() / post[col].sum()
        ),
        "new_band_share_of_post_write_offs": float(
            band["written_off_amount"].sum() / max(all_post["written_off_amount"].sum(), 1e-9)
        ),
        "new_band_loans": int(len(band)),
        "new_band_disbursed": float(band["principal"].sum()),
    }


def roll_matrix(roll_rates: pd.DataFrame) -> pd.DataFrame:
    m = roll_rates.pivot(index="from_bucket", columns="to_bucket", values="share").fillna(0)
    rows = [b for b in BUCKET_ORDER if b in m.index]
    cols = [b for b in BUCKET_ORDER if b in m.columns]
    return m.loc[rows, cols]


def curves_by_group(loans: pd.DataFrame, perf: pd.DataFrame, groups: pd.Series,
                    max_mob: int = 12) -> pd.DataFrame:
    """Ever-30+ rate by month on book for any grouping of loans.

    At each month on book only loans that have reached it are counted.
    """
    first_bad = (
        perf[perf["dpd_bucket"].isin(BAD_BUCKETS)].groupby("loan_id")["months_on_book"].min()
    )
    df = pd.DataFrame(
        {
            "group": groups.to_numpy(),
            "observed": months_observed(loans, perf).to_numpy(),
            "first_bad": loans["loan_id"].map(first_bad).to_numpy(),
        }
    )
    rows = []
    for mob in range(1, max_mob + 1):
        seen = df[df["observed"] >= mob]
        rate = (seen["first_bad"] <= mob).groupby(seen["group"]).mean()
        for g, r in rate.items():
            rows.append({"group": g, "months_on_book": mob, "ever_30_plus": float(r)})
    return pd.DataFrame(rows)
