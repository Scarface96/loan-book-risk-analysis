"""Build the one-page project dashboard from the files in reports/.

Writes docs/dashboard.svg (shown in the README) and docs/index.html (the same
dashboard with hover tooltips and the data behind every chart).

Usage:
    python -m loan_risk.dashboard            # reads reports/, writes docs/
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from . import svgkit as k

ROOT = Path(__file__).resolve().parents[2]
REPO_URL = "https://github.com/Scarface96/loan-book-risk-analysis"
POLICY_MONTH = "2025-07"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
BANDS = ["560-599", "600-639", "640-679", "680-719", "720+"]
CHANNELS = ["Digital", "Branch", "Payroll deduction"]


def _rows(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def pct(v, d=1):
    return f"{round(v * 100 + 1e-9, d):.{d}f}%"


def money(v):
    return f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}K"


def build_dashboard(reports: Path) -> k.Dashboard:
    f = json.loads((reports / "findings.json").read_text())
    p = f["policy_change"]
    seg = _rows(reports / "risk_by_channel_and_score_band.csv")
    trend = _rows(reports / "portfolio_trend.csv")
    vint = _rows(reports / "vintage_curves_at_months_3_6_9_and_12.csv")
    roll = _rows(reports / "roll_rate_matrix.csv")

    # 1. early arrears before and after the policy change
    groups = [("Before the change", p["pre_rate"], "s1"), ("After the change", p["post_rate"], "s1"),
              ("After, without 560-599", p["post_rate_without_new_band"], "s1"),
              ("The 560-599 band", p["new_band_rate"], "s2")]

    def draw_policy(x, y, w, h):
        rows = [{"label": g, "value": v * 100, "cls": c} for g, v, c in groups]
        return k.hbars(x, y + 14, w, h - 14, rows, xmax=19, fmt=lambda v: f"{v:.1f}%", label_w=170,
                       ref=(p["pre_rate"] * 100, f"Before {pct(p['pre_rate'])}"))

    # 2. the new band's share of loans, arrears and write-offs after the change
    shares = [("New loans", p["new_band_share_of_post_loans"], "s1"),
              ("Early arrears", p["new_band_share_of_post_early_arrears"], "s2"),
              ("Write-offs", p["new_band_share_of_post_write_offs"], "s2")]

    def draw_shares(x, y, w, h):
        rows = [{"label": g, "value": v * 100, "cls": c} for g, v, c in shares]
        return k.hbars(x, y + 14, w, h - 14, rows, xmax=42, fmt=lambda v: f"{v:.0f}%", label_w=120,
                       thickness=24)

    # 3. channel by score band heatmap
    look = {(r["channel"], r["score_band"]): r for r in seg}
    mat = [[float(look[(c, b)]["ever_30_by_month_6"]) for b in BANDS] for c in CHANNELS]
    flat = [v for row in mat for v in row]

    def draw_seg(x, y, w, h):
        return k.heatmap(x, y, w, h - 22, CHANNELS, [f"Score {b}" for b in BANDS], mat,
                         fmt=lambda v: pct(v), vmin=min(flat), vmax=max(flat), row_w=150) + \
            k.ramp_key(x + w - 170, y + h - 10, "Lower risk", "Higher")

    # 4. PAR30 and PAR90 over time
    months = [r["snapshot_month"] for r in trend]
    par30 = [float(r["par30"]) * 100 for r in trend]
    par90 = [float(r["par90"]) * 100 for r in trend]
    xl = [f"{MONTHS[int(m[5:]) - 1]} {m[2:4]}" if m[5:] in ("01", "07") else "" for m in months]
    i_policy = months.index(POLICY_MONTH)
    after = par30[i_policy:]

    def draw_par(x, y, w, h):
        return k.lines(x, y, w, h, xl,
                       [k.Series("PAR30", par30, "s1", end_label=f"PAR30 {par30[-1]:.1f}%"),
                        k.Series("PAR90", par90, "s2", end_label=f"PAR90 {par90[-1]:.1f}%")],
                       ymin=0, ymax=5, yfmt=lambda v: f"{v:g}%", tip_fmt=lambda v: f"{v:.1f}%",
                       vmarks=[(i_policy, "Cut-off lowered from 600 to 560", "right", 12)],
                       right=120, left=44)

    # 5. vintage curves
    vrows = [r["vintage"] for r in vint]
    vcols = ["mob_3", "mob_6", "mob_9", "mob_12"]
    vmat = [[float(r[c]) if r[c] else None for c in vcols] for r in vint]
    vflat = [v for row in vmat for v in row if v is not None]

    def draw_vint(x, y, w, h):
        return k.heatmap(x, y, w, h - 22, vrows, ["Month 3", "Month 6", "Month 9", "Month 12"], vmat,
                         fmt=lambda v: pct(v), vmin=min(vflat), vmax=max(vflat), row_w=80,
                         tip_fmt=lambda v: f"{pct(v)} ever 30+ days late") + \
            k.ramp_key(x + w - 170, y + h - 10, "Fewer late", "More")

    # 6. roll rate matrix
    to_cols = ["Current", "1-30", "31-60", "61-90", "90+", "Written off", "Closed"]
    rmat = [[float(r[c]) or None for c in to_cols] for r in roll]
    rflat = [v for row in rmat for v in row if v is not None]

    def draw_roll(x, y, w, h):
        return k.heatmap(x, y, w, h - 22, [r["from_bucket"] for r in roll],
                         ["Current", "1-30", "31-60", "61-90", "90+", "Write-off", "Closed"], rmat,
                         fmt=lambda v: f"{v * 100:.0f}%", vmin=0, vmax=max(rflat), row_w=70,
                         tip_fmt=lambda v: f"{pct(v)} move here next month") + \
            k.text(x, y + h - 2, "Row: where a loan is this month. Column: where it is next month.", 11.5, "t2")

    cards = [
        k.Card("Early arrears before and after the change",
               "Share of loans more than 30 days late within 6 months",
               draw_policy, height=200,
               data=(["Group", "Ever 30+ days late by month 6"], [[g, pct(v)] for g, v, _ in groups])),
        k.Card("The 560-599 band since the change",
               "Its share of new loans against its share of the problems",
               draw_shares, height=200,
               data=(["Measure", "560-599 band share"], [[g, pct(v)] for g, v, _ in shares])),
        k.Card("Early arrears by channel and credit score band",
               "Channel matters as much as score: digital loans in the new band ran at "
               f"{pct(mat[0][0])}, payroll deduction at {pct(mat[2][0])}",
               draw_seg, height=190, span=2,
               data=(["Channel", "Score band", "Loans", "Ever 30+ by month 6", "Written off share"],
                     [[r["channel"], r["score_band"], r["loans"], pct(float(r["ever_30_by_month_6"])),
                       pct(float(r["written_off_share"]))] for r in seg])),
        k.Card("Portfolio at risk, month end",
               "PAR30 and PAR90: share of the outstanding balance more than 30 and 90 days late. "
               "Book growth kept it flat, which hid the riskier loans.",
               draw_par, height=220, span=2,
               legend=[("PAR30", "s1", "line"), ("PAR90", "s2", "line"), ("Policy change", "", "dash")],
               data=(["Month", "Active loans", "Outstanding", "PAR30", "PAR90"],
                     [[r["snapshot_month"], r["active_loans"], f"{float(r['outstanding']):,.0f}",
                       pct(float(r["par30"])), pct(float(r["par90"]))] for r in trend])),
        k.Card("Vintage curves: share ever 30+ days late",
               "By quarter paid out. Quarters from 2025-Q3 include the new band",
               draw_vint, height=330,
               data=(["Vintage", "Month 3", "Month 6", "Month 9", "Month 12"],
                     [[r["vintage"]] + [pct(float(r[c])) if r[c] else "" for c in vcols] for r in vint])),
        k.Card("Roll rates: how late loans move each month",
               "Most late payers catch up; past 90 days, 3 in 4 are written off",
               draw_roll, height=330,
               data=(["From"] + to_cols,
                     [[r["from_bucket"]] + [pct(float(r[c])) for c in to_cols] for r in roll])),
    ]

    return k.Dashboard(
        title="Loan Book Risk Analysis",
        subtitle="A consumer lender's book, January 2024 to November 2026 · did lowering the credit score cut-off pay off?",
        chips=["SQL", "Python", "Vintage analysis", "Roll rates", "pytest + CI", "Synthetic data"],
        kpis=[
            ("Loans paid out", f"{f['loans']:,}", f"{money(f['disbursed'])} in total"),
            ("Written off so far", pct(f["written_off"] / f["disbursed"]), f"{money(f['written_off'])} of the amount paid out"),
            ("Early arrears after the change", pct(p["post_rate"]), f"up from {pct(p['pre_rate'])} before it"),
            ("PAR30, latest month", pct(f["par30_latest"]), f"between {min(after):.1f}% and {max(after):.1f}% since the change"),
        ],
        hero_value=pct(p["new_band_rate"]),
        hero_text=(f"of loans in the newly eligible 560-599 score band fell 30+ days behind within 6 months. "
                   f"Without that band, loans made after the change ran at {pct(p['post_rate_without_new_band'])}: "
                   f"the band explains the whole rise."),
        cards=cards,
        actions=[
            "Keep the 560-599 band only through payroll deduction, where early arrears stay near the old book average.",
            "Close the band for digital and branch loans, where it ran at 26% and 17%.",
            "Track vintage curves monthly alongside PAR30, so a policy change shows up within a few months.",
            "Put collections effort into loans at 31-60 days, the last bucket where about a quarter still catch up.",
        ],
        footer=("Synthetic data generated with a fixed seed; the lender and borrowers are fictional and amounts are in a "
                "generic currency unit. Built from reports/ by src/loan_risk/dashboard.py."),
    )


def build(reports: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    dash = build_dashboard(reports)
    (out_dir / "dashboard.svg").write_text(dash.svg(), encoding="utf-8")
    (out_dir / "index.html").write_text(dash.html(REPO_URL), encoding="utf-8")
    return out_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", default=ROOT / "reports", type=Path)
    parser.add_argument("--out", default=ROOT / "docs", type=Path)
    args = parser.parse_args(argv)
    print("Wrote", build(args.reports, args.out))


if __name__ == "__main__":
    main()
