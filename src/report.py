"""Charts for the notebook, memo and README.

Run:  python -m src.report   -> reports/figures/*.png  (needs reports/results.json and data/)

Style rules: one accent colour (blue) against neutral grey for control; pass/fail uses the
status colours AND a text label (never colour alone); thin marks; recessive grid; direct labels.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from src.warehouse import build, load_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIG_DIR = ROOT / "reports" / "figures"

# Palette (reference dataviz palette, light mode)
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
SURFACE = "#ffffff"
CONTROL = "#9c9c9c"
ACCENT = "#257de0"        # categorical slot 1
GOOD = "#0aac23"          # status: good
CRITICAL = "#dc3c3d"      # status: critical
BAND = "#fde8e8"          # light tint for the bug window

SEGMENT_LABELS = {("user_type", "new"): "New users", ("user_type", "returning"): "Returning users",
                  ("platform", "ios"): "iOS", ("platform", "android"): "Android",
                  ("country", "MY"): "Malaysia", ("country", "SG"): "Singapore",
                  ("country", "ID"): "Indonesia"}
SEGMENT_ORDER = [("user_type", "returning"), ("user_type", "new"), ("platform", "ios"),
                 ("platform", "android"), ("country", "MY"), ("country", "SG"), ("country", "ID")]


def _style():
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "font.size": 10, "font.family": "sans-serif",
        "text.color": TEXT, "axes.labelcolor": TEXT_2, "xtick.color": TEXT_2, "ytick.color": TEXT_2,
        "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.titlepad": 22, "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight",
    })


def _subtitle(ax, text):
    ax.text(0, 1.015, text, transform=ax.transAxes, color=TEXT_2, fontsize=9, va="bottom")


def _status(ok: bool) -> tuple[str, str]:
    return (GOOD, "PASS") if ok else (CRITICAL, "FAIL")


def _passing_story(results: dict) -> str:
    """Plain-language summary of which planned segments pass the risk limit."""
    late = results["guardrails"]["late_repayment_rate"]
    def label(s):
        name = SEGMENT_LABELS[(s["segment"], s["value"])]
        return name.lower() if s["segment"] == "user_type" else name
    ok = [label(s) for s in results["segments"] if s["late_passed"]]
    failing = [label(s) for s in results["segments"] if not s["late_passed"]]
    if late["passed"]:
        if not failing:
            return "every segment repays within the limit"
        if len(failing) > 2:
            return f"overall within the limit, but {len(failing)} of 7 segments are not"
        return "overall within the limit, but not " + " or ".join(failing)
    if not ok:
        return "no segment repays within the limit"
    return "only " + " and ".join(ok) + " repay within the limit"


def load_results() -> dict:
    return json.loads((ROOT / "reports" / "results.json").read_text())


# --------------------------------------------------------------------------- charts

def daily_split(split_by_day: pd.DataFrame, bug_dates: list[str] | None = None):
    """Treatment share of users with a checkout view, by assignment date."""
    _style()
    df = split_by_day.copy()
    df["assigned_date"] = pd.to_datetime(df["assigned_date"])
    fig, ax = plt.subplots(figsize=(8, 3.4))
    if bug_dates:
        d = pd.to_datetime(bug_dates)
        ax.axvspan(d.min() - pd.Timedelta(hours=12), d.max() + pd.Timedelta(hours=12),
                   color=BAND, lw=0, zorder=0)
        ax.text(d.min() + (d.max() - d.min()) / 2, 0.56, "Android 4.12.0\nlogging bug",
                ha="center", va="bottom", fontsize=9, color=CRITICAL)
    ax.axhline(0.5, color=TEXT_2, lw=1, ls=(0, (4, 3)), zorder=1)
    ax.text(df["assigned_date"].max() + pd.Timedelta(hours=18), 0.5, "planned 50%",
            va="center", fontsize=8.5, color=TEXT_2)
    ax.plot(df["assigned_date"], df["treatment_share"], color=ACCENT, lw=2, zorder=3)
    ax.scatter(df["assigned_date"], df["treatment_share"], s=22, color=ACCENT, zorder=4,
               edgecolor=SURFACE, linewidth=1.2)
    ax.set_ylim(0.25, 0.65)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
    ax.set_ylabel("Treatment share")
    ax.set_title("The split broke on 4 days")
    _subtitle(ax, "Share of users with a checkout view who were in treatment, by day assigned")
    return fig


def conversion(results: dict):
    """Conversion rate per group with 95% CI (dot and whisker)."""
    _style()
    p = results["primary"]
    import math
    rows = []
    for name, rate, n, col in [("Control", p["control"], p["n_control"], CONTROL),
                               ("Treatment\n(Pay in 3)", p["treatment"], p["n_treatment"], ACCENT)]:
        se = math.sqrt(rate * (1 - rate) / n)
        rows.append((name, rate, rate - 1.96 * se, rate + 1.96 * se, col))
    fig, ax = plt.subplots(figsize=(7, 2.6))
    for i, (name, rate, lo, hi, col) in enumerate(rows):
        ax.plot([lo, hi], [i, i], color=col, lw=2, solid_capstyle="round")
        ax.scatter([rate], [i], s=90, color=col, zorder=3, edgecolor=SURFACE, linewidth=2)
        ax.text(hi + 0.0012, i, f"{rate:.2%}", va="center", fontsize=10, color=TEXT,
                fontweight="bold")
    ax.set_yticks([0, 1], [r[0] for r in rows])
    ax.set_ylim(-0.6, 1.6)
    ax.set_xlim(0.115, 0.15)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}" if abs(v * 100 - round(v * 100)) < 1e-9
                                 else f"{v:.1%}")
    ax.grid(axis="y", visible=False)
    ax.set_title(f"Pay in 3 lifted checkout conversion by {p['rel_lift']:+.1%}")
    _subtitle(ax, f"Users who bought ÷ users who viewed checkout, 95% CI.  "
                  f"Relative lift CI {p['rel_ci'][0]:+.1%} to {p['rel_ci'][1]:+.1%}, "
                  f"p = {p['p_value']:.2g}")
    return fig


def segment_lift(results: dict):
    """Forest plot: relative lift per segment with 95% CI; label shows late-repayment status."""
    _style()
    segs = {(s["segment"], s["value"]): s for s in results["segments"]}
    p = results["primary"]
    late = results["guardrails"]["late_repayment_rate"]
    rows = [("All users", p["rel_lift"], p["rel_ci"], late["rate"], late["passed"])]
    rows += [(SEGMENT_LABELS[k], segs[k]["rel_lift"], segs[k]["rel_ci"], segs[k]["late_rate"],
              segs[k]["late_passed"]) for k in SEGMENT_ORDER]
    fig, ax = plt.subplots(figsize=(8.4, 4.6))
    y = list(range(len(rows)))[::-1]
    for yi, (name, lift, ci, lr, ok) in zip(y, rows):
        col, word = _status(ok)
        ax.plot(ci, [yi, yi], color=ACCENT, lw=2, solid_capstyle="round")
        ax.scatter([lift], [yi], s=70 if name != "All users" else 110, color=ACCENT, zorder=3,
                   edgecolor=SURFACE, linewidth=1.5, marker="o" if name != "All users" else "D")
        ax.text(ci[1] + 0.008, yi, f"{lift:+.1%}", va="center", fontsize=9, color=TEXT)
        ax.text(1.02, yi, f"{lr:.1%}  ", transform=ax.get_yaxis_transform(), va="center",
                ha="left", fontsize=9, color=TEXT)
        ax.text(1.115, yi, word, transform=ax.get_yaxis_transform(), va="center", ha="left",
                fontsize=8.5, color=SURFACE, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.25", fc=col, ec="none"))
    ax.axvline(0, color=TEXT_2, lw=1)
    ax.axhline(len(rows) - 1.5, color=GRID, lw=1)
    ax.text(1.02, len(rows) - 0.55, f"Late repayment (limit {late['ceiling']:.1%})",
            transform=ax.get_yaxis_transform(),
            fontsize=8.5, color=TEXT_2, va="center")
    ax.set_ylim(-0.6, len(rows) - 0.2)
    ax.set_yticks(y, [r[0] for r in rows])
    ax.grid(axis="y", visible=False)
    ax.set_xlim(-0.05, 0.36)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:+.0%}" if v else "0")
    ax.set_xlabel("Relative lift in conversion (95% CI)")
    ax.set_title(f"Every segment converts better; {_passing_story(results)}")
    _subtitle(ax, "Lift with treatment vs control by planned segment; right: late repayment "
                  "among Pay in 3 users")
    return fig


def late_repayment(results: dict):
    """Late repayment rate per segment: dot = observed, whisker to one-sided 95% upper bound."""
    _style()
    segs = {(s["segment"], s["value"]): s for s in results["segments"]}
    late = results["guardrails"]["late_repayment_rate"]
    ceiling = late["ceiling"]
    rows = [("All Pay in 3 users", late["rate"], late["upper_95"], late["passed"], late["pay_in_3_users"])]
    rows += [(SEGMENT_LABELS[k], segs[k]["late_rate"], segs[k]["late_upper_95"],
              segs[k]["late_passed"], segs[k]["pay_in_3_users"]) for k in SEGMENT_ORDER]
    fig, ax = plt.subplots(figsize=(8.4, 4.6))
    y = list(range(len(rows)))[::-1]
    ax.axvline(ceiling, color=CRITICAL, lw=1.2, ls=(0, (4, 3)))
    ax.text(ceiling + 0.002, -0.85, f"risk limit {ceiling:.0%}", color=CRITICAL, fontsize=8.5,
            va="center")
    for yi, (name, rate, upper, ok, n) in zip(y, rows):
        col, word = _status(ok)
        ax.plot([rate, upper], [yi, yi], color=col, lw=2, solid_capstyle="round")
        ax.scatter([rate], [yi], s=70, color=col, zorder=3, edgecolor=SURFACE, linewidth=1.5)
        ax.scatter([upper], [yi], s=60, color=col, marker="|", zorder=3, linewidth=2)
        ax.text(upper + 0.003, yi, f"{rate:.1%} (≤{upper:.1%})  {word}", va="center",
                fontsize=9, color=TEXT)
    ax.axhline(len(rows) - 1.5, color=GRID, lw=1)
    ax.set_yticks(y, [f"{r[0]}  n={r[4]}" for r in rows])
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, 0.22)
    ax.set_ylim(-1.2, len(rows) - 0.4)
    ax.set_xticks([0, 0.05, 0.10, 0.15, 0.20])
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.set_xlabel("Users with a missed instalment (dot) and one-sided 95% upper bound (tick)")
    ax.set_title(f"Upper bound vs the {ceiling:.1%} limit: {_passing_story(results)}")
    _subtitle(ax, "Pay in 3 users in treatment, by planned segment")
    return fig


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    results = load_results()
    con = build(cfg=cfg)
    sbd = con.execute("SELECT * FROM split_by_day").df()
    con.close()
    sens = (cfg["analysis"].get("sensitivity_exclusions") or {}).get("assignment_dates")
    figs = {"01_daily_split.png": daily_split(sbd, sens),
            "02_conversion.png": conversion(results),
            "03_segment_lift.png": segment_lift(results),
            "04_late_repayment.png": late_repayment(results)}
    for name, fig in figs.items():
        fig.savefig(FIG_DIR / name)
        plt.close(fig)
        print(f"reports/figures/{name}")


if __name__ == "__main__":
    main()
