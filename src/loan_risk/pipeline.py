"""Run the whole analysis: SQL, vintage curves, policy review, charts and report.

Usage:
    python -m loan_risk.pipeline
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from . import analysis, dashboard, db  # noqa: E402
from .generate_data import NEW_CUTOFF, OLD_CUTOFF, POLICY_CHANGE  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BLUE, ORANGE, GREEN, GREY = "#2a6f97", "#e07a5f", "#81b29a", "#9a9a9a"
NEW_BAND = f"{NEW_CUTOFF}-{OLD_CUTOFF - 1}"


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def chart_vintages(v, path):
    fig, ax = plt.subplots(figsize=(8, 4.3))
    change_q = f"{POLICY_CHANGE.year}-Q{POLICY_CHANGE.quarter}"
    pre_vint = sorted(x for x in v["vintage"].unique() if x < change_q)
    post_vint = sorted(x for x in v["vintage"].unique() if x >= change_q)
    for i, q in enumerate(pre_vint):
        d = v[v["vintage"] == q]
        ax.plot(d["months_on_book"], d["ever_30_plus"] * 100, color=BLUE,
                alpha=0.35 + 0.6 * i / max(1, len(pre_vint)), lw=1.2,
                label="Before the cut-off change" if i == len(pre_vint) - 1 else None)
    for i, q in enumerate(post_vint):
        d = v[v["vintage"] == q]
        if len(d) < 3:
            continue
        ax.plot(d["months_on_book"], d["ever_30_plus"] * 100, color=ORANGE,
                alpha=0.5 + 0.5 * i / max(1, len(post_vint)), lw=1.6,
                label="After the cut-off change" if i == 0 else None)
    ax.set_xlabel("Months on book")
    ax.set_ylabel("Loans ever more than 30 days late (%)")
    ax.set_xticks(range(1, 19))
    ax.set_title("Vintage curves by quarter of origination")
    ax.legend(frameon=False, fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    _save(fig, path)


def chart_policy(curves, path):
    colours = {"Before the change": BLUE, "After the change, 600 and above": GREEN,
               f"After the change, {NEW_BAND}": ORANGE}
    fig, ax = plt.subplots(figsize=(8, 4))
    for g, c in colours.items():
        d = curves[curves["group"] == g]
        ax.plot(d["months_on_book"], d["ever_30_plus"] * 100, color=c, marker="o", ms=3, label=g)
    ax.set_xlabel("Months on book")
    ax.set_ylabel("Loans ever more than 30 days late (%)")
    ax.set_title(f"The {NEW_BAND} band accounts for the rise in arrears")
    ax.set_xticks(range(1, 13))
    ax.legend(frameon=False, fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    _save(fig, path)


def chart_par(trend, path):
    t = trend[trend["outstanding"] > 1_000_000]
    x = pd.PeriodIndex(t["snapshot_month"], freq="M").to_timestamp()
    fig, ax = plt.subplots(figsize=(8, 3.8))
    ax.plot(x, t["par30"] * 100, color=BLUE, marker="o", ms=3, label="PAR30")
    ax.plot(x, t["par90"] * 100, color=ORANGE, marker="o", ms=3, label="PAR90")
    ax.axvline(POLICY_CHANGE.to_timestamp(), color=GREY, ls="--", lw=1)
    ax.text(POLICY_CHANGE.to_timestamp(), ax.get_ylim()[1] * 0.95,
            f"  Cut-off lowered to {NEW_CUTOFF}", fontsize=8, color=GREY, va="top")
    ax.set_ylabel("Share of outstanding balance (%)")
    ax.set_title("Portfolio at risk, month end")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    _save(fig, path)


def chart_segments(seg, path):
    p = seg.pivot(index="score_band", columns="channel", values="ever_30_by_month_6") * 100
    fig, ax = plt.subplots(figsize=(8, 4))
    p.plot.bar(ax=ax, color=[BLUE, ORANGE, GREEN], width=0.8)
    ax.set_xlabel("Credit score band")
    ax.set_ylabel("Ever more than 30 days late by month 6 (%)")
    ax.set_title("Early arrears by score band and channel")
    ax.legend(frameon=False, fontsize=8)
    plt.setp(ax.get_xticklabels(), rotation=0)
    ax.spines[["top", "right"]].set_visible(False)
    _save(fig, path)


def chart_roll(matrix, path):
    fig, ax = plt.subplots(figsize=(7, 4))
    im = ax.imshow(matrix.values * 100, cmap="Blues", vmin=0, vmax=100)
    ax.set_xticks(range(len(matrix.columns)), matrix.columns, rotation=25, ha="right")
    ax.set_yticks(range(len(matrix.index)), matrix.index)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            val = matrix.values[i, j] * 100
            ax.text(j, i, f"{val:.0f}%", ha="center", va="center", fontsize=8,
                    color="white" if val > 55 else "black")
    ax.set_xlabel("Bucket one month later")
    ax.set_ylabel("Bucket this month")
    ax.set_title("Roll rates between arrears buckets")
    fig.colorbar(im, ax=ax, fraction=0.03)
    _save(fig, path)


def _img(path):
    return f'<img src="data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}" style="max-width:100%">'


def write_html(path, findings, tables, figures):
    style = ("body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#222}"
             "table{border-collapse:collapse;font-size:13px;margin:1rem 0}"
             "td,th{border:1px solid #ddd;padding:4px 8px;text-align:right}th{background:#f4f4f4}"
             "td:first-child,th:first-child{text-align:left}")
    parts = ["<html><head><meta charset='utf-8'><title>Loan book risk report</title>"
             f"<style>{style}</style></head><body><h1>Loan book risk report</h1>",
             "<p>Consumer loans originated January 2024 to October 2026, performance to November 2026. "
             "Synthetic data.</p><h2>Key findings</h2><ul>"]
    parts += [f"<li>{h}</li>" for h in findings["headlines"]] + ["</ul>"]
    parts += [_img(f) for f in figures]
    for title, df in tables.items():
        parts += [f"<h2>{title}</h2>", df.to_html(index=False, float_format=lambda x: f"{x:,.4f}")]
    parts.append("</body></html>")
    path.write_text("\n".join(parts))


def run(data_dir: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(exist_ok=True)

    t = db.load_tables(data_dir)
    con = db.connect(t)
    vintages = db.run_sql(con, "01_vintage_curves.sql")
    rolls = db.run_sql(con, "02_roll_rates.sql")
    segments = db.run_sql(con, "03_segment_risk.sql")
    trend = db.run_sql(con, "04_portfolio_trend.sql")

    loans, perf = t["loans"], t["loan_performance"]
    outcomes = analysis.loan_outcomes(loans, perf)
    pc = analysis.policy_comparison(outcomes, str(POLICY_CHANGE), NEW_BAND)
    matrix = analysis.roll_matrix(rolls)
    post = loans["origination_month"] >= str(POLICY_CHANGE)
    group = pd.Series("Before the change", index=loans.index)
    group[post] = "After the change, 600 and above"
    group[post & (loans["score_band"] == NEW_BAND)] = f"After the change, {NEW_BAND}"
    policy_curves = analysis.curves_by_group(loans, perf, group)

    seasoned = outcomes[outcomes["seasoned"]]
    by_channel = seasoned.groupby("channel")["ever_30_by_6"].mean()
    by_band = seasoned.groupby("score_band")["ever_30_by_6"].mean()
    loss_by_channel = outcomes.groupby("channel").apply(
        lambda g: g["written_off_amount"].sum() / g["principal"].sum(), include_groups=False)
    par_start = trend.loc[trend["snapshot_month"] == "2025-06", "par30"].iat[0]
    par_end = trend["par30"].iat[-1]
    par_after = trend.loc[trend["snapshot_month"] >= str(POLICY_CHANGE), "par30"]
    cure_1_30 = matrix.loc["1-30", "Current"]
    roll_90_wo = matrix.loc["90+", "Written off"]
    roll_cur_late = matrix.loc["Current", "1-30"]
    chain = (matrix.loc["1-30", "31-60"] * matrix.loc["31-60", "61-90"]
             * matrix.loc["61-90", "90+"] * matrix.loc["90+", "Written off"])
    total_wo = outcomes["written_off_amount"].sum()
    total_disbursed = outcomes["principal"].sum()

    headlines = [
        f"The lender paid out {len(loans):,} loans worth {total_disbursed:,.0f} between January 2024 and "
        f"October 2026. {total_wo:,.0f} ({total_wo / total_disbursed:.1%} of the amount paid out) has been "
        f"written off so far.",
        f"Lowering the minimum credit score from {OLD_CUTOFF} to {NEW_CUTOFF} in July 2025 raised early arrears. "
        f"Loans that were more than 30 days late within 6 months rose from {pc['pre_rate']:.1%} before the change "
        f"to {pc['post_rate']:.1%} after it.",
        f"The new {NEW_BAND} band explains the whole rise. Without it, loans made after the change ran at "
        f"{pc['post_rate_without_new_band']:.1%}, no worse than before. The band itself ran at "
        f"{pc['new_band_rate']:.1%}.",
        f"The band brought {pc['new_band_share_of_post_loans']:.0%} of loans after the change but "
        f"{pc['new_band_share_of_post_early_arrears']:.0%} of early arrears and "
        f"{pc['new_band_share_of_post_write_offs']:.0%} of write-offs so far.",
        f"Channel matters as much as score. Digital loans fell behind at {by_channel['Digital']:.1%} by month 6, "
        f"against {by_channel['Payroll deduction']:.1%} for payroll deduction, and write-offs were "
        f"{loss_by_channel['Digital']:.1%} of the amount paid out against "
        f"{loss_by_channel['Payroll deduction']:.1%}.",
        f"Each month {roll_cur_late:.1%} of current loans miss a payment, and {cure_1_30:.0%} of those catch up "
        f"the next month. Once a loan reaches 90+ days, {roll_90_wo:.0%} are written off the following month. "
        f"At these rates, {chain:.0%} of loans that reach 1-30 days roll straight through to a write-off "
        f"without catching up.",
        f"The month-end view hid the problem. PAR30 stayed between {par_after.min():.1%} and {par_after.max():.1%} "
        f"after the change, because a growing book of young loans that had not yet had time to fall behind "
        f"diluted the arrears. Only the vintage curves show the riskier loans.",
    ]
    findings = {
        "loans": int(len(loans)),
        "disbursed": round(float(total_disbursed), 0),
        "written_off": round(float(total_wo), 0),
        "policy_change": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in pc.items()},
        "ever_30_by_6_by_channel": by_channel.round(4).to_dict(),
        "ever_30_by_6_by_score_band": by_band.round(4).to_dict(),
        "par30_june_2025": float(par_start),
        "par30_latest": float(par_end),
        "headlines": headlines,
    }

    figures = [fig_dir / n for n in ["policy_change_curves.png", "vintage_curves.png",
                                     "portfolio_at_risk.png", "arrears_by_segment.png", "roll_rates.png"]]
    chart_policy(policy_curves, figures[0])
    chart_vintages(vintages, figures[1])
    chart_par(trend, figures[2])
    chart_segments(segments, figures[3])
    chart_roll(matrix, figures[4])

    vint_wide = vintages[vintages["months_on_book"].isin([3, 6, 9, 12])].pivot(
        index="vintage", columns="months_on_book", values="ever_30_plus").reset_index()
    vint_wide.columns = ["vintage"] + [f"mob_{c}" for c in vint_wide.columns[1:]]
    policy_table = pd.DataFrame(
        [
            {"group": "Loans before the change", "ever_30_by_month_6": pc["pre_rate"]},
            {"group": "Loans after the change", "ever_30_by_month_6": pc["post_rate"]},
            {"group": f"After the change, without {NEW_BAND}", "ever_30_by_month_6": pc["post_rate_without_new_band"]},
            {"group": f"The {NEW_BAND} band", "ever_30_by_month_6": pc["new_band_rate"]},
        ]
    )
    tables = {
        "Credit policy change": policy_table,
        "Vintage curves at months 3, 6, 9 and 12": vint_wide,
        "Risk by channel and score band": segments,
        "Roll rate matrix": matrix.reset_index(),
        "Portfolio trend": trend,
    }
    write_html(out_dir / "report.html", findings, tables, figures)
    for name, df in tables.items():
        df.to_csv(out_dir / (name.lower().replace(" ", "_").replace(",", "") + ".csv"), index=False)
    (out_dir / "findings.json").write_text(json.dumps(findings, indent=2))
    dashboard.build(out_dir, out_dir.parent / "docs")
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=ROOT / "data", type=Path)
    parser.add_argument("--out", default=ROOT / "reports", type=Path)
    args = parser.parse_args(argv)
    for line in run(args.data, args.out)["headlines"]:
        print("-", line)


if __name__ == "__main__":
    main()
