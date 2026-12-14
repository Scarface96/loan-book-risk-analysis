"""Generate a synthetic, reproducible consumer loan book.

A fictional lender makes short-term personal loans through three channels
from January 2024 to October 2026. Each loan is followed month by month until it
is repaid, written off, or the data ends in November 2026.

On 1 July 2025 the lender lowered its minimum credit score from 600 to 560 to
grow volume. Loans to the newly eligible band carry more risk, which is the
kind of change a vintage analysis is built to catch.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

FIRST_ORIGINATION = pd.Period("2024-01", "M")
LAST_ORIGINATION = pd.Period("2026-10", "M")
LAST_SNAPSHOT = pd.Period("2026-11", "M")
POLICY_CHANGE = pd.Period("2025-07", "M")
OLD_CUTOFF, NEW_CUTOFF = 600, 560

# channel: (share of loans, risk multiplier, typical loan size)
CHANNELS = {
    "Payroll deduction": (0.40, 0.45, 1_400),
    "Branch": (0.30, 1.00, 1_000),
    "Digital": (0.30, 1.45, 650),
}
TERMS = [6, 12, 18, 24]
TERM_P = [0.25, 0.40, 0.20, 0.15]
APR_BY_CHANNEL = {"Payroll deduction": 0.28, "Branch": 0.36, "Digital": 0.42}
REGIONS = ["Central", "Coast", "Lake", "Highlands", "North"]

# Monthly chance a current loan misses a payment, before risk adjustment
BASE_MISS = 0.040
# Chance of each move from a delinquent state: (cure to current, roll forward)
ROLL = {
    1: (0.52, 0.30),  # 1-30 days past due
    2: (0.28, 0.48),  # 31-60
    3: (0.14, 0.62),  # 61-90
    4: (0.05, 0.70),  # 90+ (roll forward = written off)
}
PREPAY = 0.018
BUCKETS = {0: "Current", 1: "1-30", 2: "31-60", 3: "61-90", 4: "90+"}


def score_risk(score: np.ndarray) -> np.ndarray:
    """Relative risk by credit score: doubles roughly every 45 points lower."""
    return np.exp((640 - score) / 65.0)


def seasoning(mob: np.ndarray) -> np.ndarray:
    """Missed payments peak a few months after the loan is paid out."""
    return 0.55 + 0.9 * np.exp(-((mob - 4) ** 2) / 18.0)


def build_loans(rng: np.random.Generator) -> pd.DataFrame:
    months = pd.period_range(FIRST_ORIGINATION, LAST_ORIGINATION, freq="M")
    rows = []
    loan_no = 0
    for m in months:
        growth = 1 + 0.012 * (m - FIRST_ORIGINATION).n
        cutoff = NEW_CUTOFF if m >= POLICY_CHANGE else OLD_CUTOFF
        n_apps = int(rng.poisson(480 * growth))
        scores = np.clip(rng.normal(645, 55, n_apps), 450, 850).round().astype(int)
        scores = scores[scores >= cutoff]
        for s in scores:
            loan_no += 1
            ch = rng.choice(list(CHANNELS), p=[v[0] for v in CHANNELS.values()])
            size = CHANNELS[ch][2]
            rows.append(
                {
                    "loan_id": f"L{loan_no:06d}",
                    "origination_month": str(m),
                    "channel": ch,
                    "region": REGIONS[int(rng.integers(0, len(REGIONS)))],
                    "term_months": int(rng.choice(TERMS, p=TERM_P)),
                    "principal": float(round(rng.lognormal(np.log(size), 0.45), -1)),
                    "apr": APR_BY_CHANNEL[ch] + float(round(rng.normal(0, 0.02), 3)),
                    "credit_score": int(s),
                }
            )
    loans = pd.DataFrame(rows)
    loans["principal"] = loans["principal"].clip(lower=100)
    loans["score_band"] = pd.cut(
        loans["credit_score"],
        [0, 600, 640, 680, 720, 1000],
        labels=["560-599", "600-639", "640-679", "680-719", "720+"],
        right=False,
    ).astype(str)
    return loans


def instalment(principal, apr, term):
    r = apr / 12
    return principal * r / (1 - (1 + r) ** -term)


def simulate_performance(rng, loans: pd.DataFrame) -> pd.DataFrame:
    n = len(loans)
    start = pd.PeriodIndex(loans["origination_month"], freq="M")
    start_idx = np.array([(p - FIRST_ORIGINATION).n for p in start])
    end_idx = (LAST_SNAPSHOT - FIRST_ORIGINATION).n
    principal = loans["principal"].to_numpy()
    apr = loans["apr"].to_numpy()
    term = loans["term_months"].to_numpy()
    pay = instalment(principal, apr, term)
    risk = score_risk(loans["credit_score"].to_numpy()) * loans["channel"].map(
        {k: v[1] for k, v in CHANNELS.items()}
    ).to_numpy()

    balance = principal.copy()
    state = np.zeros(n, dtype=int)      # 0 current .. 4 = 90+
    paid_count = np.zeros(n, dtype=int)  # instalments paid
    status = np.full(n, "Active", dtype=object)

    out = []
    for t in range(0, end_idx + 1):
        mob = t - start_idx
        live = (mob >= 1) & (status == "Active")
        if not live.any():
            continue
        idx = np.where(live)[0]
        u = rng.random(len(idx))
        s = state[idx]
        new = s.copy()

        cur = s == 0
        p_miss = np.clip(BASE_MISS * risk[idx] * seasoning(mob[idx]), 0, 0.6)
        new[cur & (u < p_miss)] = 1
        for d, (cure, fwd) in ROLL.items():
            m = s == d
            new[m & (u < cure)] = 0
            roll = m & (u >= cure) & (u < cure + fwd)
            new[roll] = d + 1  # 5 = written off
        # Payments: current loans pay one instalment; a cure pays the arrears
        pays = (new == 0)
        catch_up = np.where(pays & (s > 0), s + 1, pays.astype(int))
        for j, k in enumerate(idx):
            for _ in range(catch_up[j]):
                if paid_count[k] < term[k] and balance[k] > 0:
                    interest = balance[k] * apr[k] / 12
                    balance[k] = max(0.0, balance[k] + interest - pay[k])
                    paid_count[k] += 1
        # Prepayment by current borrowers
        prepay = (new == 0) & (rng.random(len(idx)) < PREPAY)
        state[idx] = np.minimum(new, 5)
        st = status[idx]
        st = np.where(state[idx] == 5, "Written off", st)
        done = (paid_count[idx] >= term[idx]) | (balance[idx] < 1) | prepay
        st = np.where((st == "Active") & done, "Paid off", st)
        wo_balance = np.where(st == "Written off", balance[idx], 0.0)
        balance[idx] = np.where(st == "Paid off", 0.0, balance[idx])
        status[idx] = st

        snap = FIRST_ORIGINATION + t
        out.append(
            pd.DataFrame(
                {
                    "loan_id": loans["loan_id"].to_numpy()[idx],
                    "snapshot_month": str(snap),
                    "months_on_book": mob[idx],
                    "balance": np.round(np.where(st == "Written off", wo_balance, balance[idx]), 2),
                    "dpd_bucket": [
                        "Written off" if x == "Written off" else ("Closed" if x == "Paid off" else BUCKETS[min(v, 4)])
                        for x, v in zip(st, state[idx])
                    ],
                    "status": st,
                }
            )
        )
    return pd.concat(out, ignore_index=True)


def generate(seed: int = 7):
    rng = np.random.default_rng(seed)
    loans = build_loans(rng)
    perf = simulate_performance(rng, loans)
    return loans, perf


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data", type=Path)
    parser.add_argument("--seed", default=7, type=int)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    loans, perf = generate(args.seed)
    loans.to_csv(args.out / "loans.csv", index=False)
    perf.to_csv(args.out / "loan_performance.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    print(f"loans: {len(loans):,}, monthly performance rows: {len(perf):,}")


if __name__ == "__main__":
    main()
