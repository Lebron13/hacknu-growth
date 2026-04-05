"""
01 Temporal Analysis
- Monthly event volume by platform (stacked bar)
- GitHub star acceleration curves
- Spike detection on Reddit / HN
- Platform lag analysis
"""

import sys
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np

# ── paths ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
DATA_UNIFIED = ROOT / "data" / "processed" / "unified_events.csv"
DATA_STARS = ROOT / "data" / "raw" / "github_star_timeline.csv"
CHART_DIR = ROOT / "output" / "charts"
REPORT_DIR = ROOT / "output" / "reports"
CHART_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# ── key events ─────────────────────────────────────────────────────────
KEY_EVENTS = [
    ("2023-03-01", "Claude 1"),
    ("2023-07-01", "Claude 2"),
    ("2024-03-01", "Claude 3"),
    ("2024-06-01", "Claude 3.5 + Artifacts"),
    ("2024-10-01", "Computer Use"),
    ("2025-02-01", "Claude 3.7"),
]
KEY_EVENTS_DT = [(pd.Timestamp(d), l) for d, l in KEY_EVENTS]

# ── colour palette ─────────────────────────────────────────────────────
PLATFORM_COLORS = {
    "github": "#24292e",
    "reddit": "#FF4500",
    "hackernews": "#FF6600",
    "youtube": "#FF0000",
}

# ── helpers ─────────────────────────────────────────────────────────────
output_lines: list[str] = []

def log(msg: str = ""):
    print(msg)
    output_lines.append(msg)

def add_event_lines(ax, ymax=None):
    """Add vertical dashed lines for key events."""
    for dt, label in KEY_EVENTS_DT:
        ax.axvline(dt, color="grey", linestyle="--", linewidth=0.8, alpha=0.7)
        y = ymax * 0.95 if ymax else ax.get_ylim()[1] * 0.95
        ax.text(dt, y, label, rotation=90, fontsize=6, va="top", ha="right",
                color="grey", alpha=0.9)


# ═══════════════════════════════════════════════════════════════════════
# 1. MONTHLY EVENT VOLUME
# ═══════════════════════════════════════════════════════════════════════
log("=" * 60)
log("1. MONTHLY EVENT VOLUME")
log("=" * 60)

df = pd.read_csv(DATA_UNIFIED, low_memory=False)
df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
df = df.dropna(subset=["created_at"])

# filter date range
mask = (df["created_at"] >= "2023-01-01") & (df["created_at"] < "2026-04-01")
df_filt = df.loc[mask].copy()
df_filt["year_month"] = df_filt["created_at"].dt.to_period("M")

# keep only known platforms
known_platforms = ["github", "reddit", "hackernews", "youtube"]
df_filt = df_filt[df_filt["source_platform"].isin(known_platforms)]

monthly = (
    df_filt.groupby(["year_month", "source_platform"])
    .size()
    .unstack(fill_value=0)
)

# plot stacked bar
fig, ax = plt.subplots(figsize=(16, 6))
x_dates = monthly.index.to_timestamp()
bottom = np.zeros(len(monthly))

for plat in known_platforms:
    if plat in monthly.columns:
        vals = monthly[plat].values.astype(float)
        ax.bar(x_dates, vals, bottom=bottom, width=25, label=plat,
               color=PLATFORM_COLORS.get(plat, None), alpha=0.85)
        bottom += vals

add_event_lines(ax)
ax.set_title("Monthly Event Volume by Platform", fontsize=14, fontweight="bold")
ax.set_xlabel("Month")
ax.set_ylabel("Event Count")
ax.legend(loc="upper left")
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "01_monthly_volume.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '01_monthly_volume.png'}")

# print peak month per platform
log("\n  Peak month per platform:")
for plat in known_platforms:
    if plat in monthly.columns:
        peak = monthly[plat].idxmax()
        log(f"    {plat:15s} -> {peak}  ({monthly[plat].max()} events)")


# ═══════════════════════════════════════════════════════════════════════
# 2. GITHUB STAR ACCELERATION
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("2. GITHUB STAR ACCELERATION")
log("=" * 60)

stars = pd.read_csv(DATA_STARS)
stars["starred_at"] = pd.to_datetime(stars["starred_at"], errors="coerce", utc=True)
stars = stars.dropna(subset=["starred_at"]).sort_values("starred_at")

fig, ax = plt.subplots(figsize=(14, 6))
repo_colors = ["#2188ff", "#e36209", "#6f42c1"]

for idx, (repo, grp) in enumerate(stars.groupby("repo_name")):
    grp = grp.sort_values("starred_at")
    grp["cumulative"] = range(1, len(grp) + 1)
    ax.plot(grp["starred_at"], grp["cumulative"],
            label=repo, color=repo_colors[idx % len(repo_colors)], linewidth=1.5)
    log(f"  {repo}: {len(grp)} total stars")

add_event_lines(ax)
ax.set_title("Cumulative GitHub Stars Over Time", fontsize=14, fontweight="bold")
ax.set_xlabel("Date")
ax.set_ylabel("Cumulative Stars")
ax.legend(loc="upper left")
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "01_github_star_curve.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '01_github_star_curve.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 3. SPIKE DETECTION
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("3. SPIKE DETECTION")
log("=" * 60)

all_spikes: list[dict] = []

for plat in ["reddit", "hackernews"]:
    sub = df_filt[df_filt["source_platform"] == plat].copy()
    sub["week"] = sub["created_at"].dt.to_period("W")
    weekly = sub.groupby("week").size().reset_index(name="count")
    weekly["week_start"] = weekly["week"].apply(lambda w: w.start_time.tz_localize("UTC"))
    weekly = weekly.sort_values("week_start")
    weekly["rolling_avg"] = weekly["count"].rolling(4, min_periods=1).mean().shift(1)
    weekly["is_spike"] = weekly["count"] > 2 * weekly["rolling_avg"]

    spikes = weekly[weekly["is_spike"]].copy()
    for _, row in spikes.iterrows():
        all_spikes.append({
            "platform": plat,
            "week_start": row["week_start"],
            "count": row["count"],
            "rolling_avg": row["rolling_avg"],
        })

    log(f"\n  {plat.upper()} - Top 10 spike weeks:")
    log(f"  {'Week Start':>12s}  {'Count':>6s}  {'4wk Avg':>8s}  {'Ratio':>6s}")
    top = spikes.nlargest(10, "count")
    for _, row in top.iterrows():
        ratio = row["count"] / row["rolling_avg"] if row["rolling_avg"] > 0 else float("inf")
        log(f"  {str(row['week_start'].date()):>12s}  {row['count']:6.0f}  {row['rolling_avg']:8.1f}  {ratio:6.1f}x")

spike_df = pd.DataFrame(all_spikes)
log(f"\n  Total spike events detected: {len(spike_df)}")


# ═══════════════════════════════════════════════════════════════════════
# 4. PLATFORM LAG ANALYSIS
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("4. PLATFORM LAG ANALYSIS")
log("=" * 60)

# Build weekly series for GitHub stars and YouTube
stars_weekly = (
    stars.set_index("starred_at")
    .resample("W")
    .size()
    .reset_index(name="star_count")
)
stars_weekly.columns = ["week_start", "star_count"]
stars_weekly["star_rolling"] = stars_weekly["star_count"].rolling(4, min_periods=1).mean().shift(1)
stars_weekly["star_spike"] = stars_weekly["star_count"] > 2 * stars_weekly["star_rolling"]

yt_sub = df_filt[df_filt["source_platform"] == "youtube"].copy()
yt_sub["week"] = yt_sub["created_at"].dt.to_period("W")
yt_weekly = yt_sub.groupby("week").size().reset_index(name="yt_count")
yt_weekly["week_start"] = yt_weekly["week"].apply(lambda w: w.start_time.tz_localize("UTC"))
yt_weekly["yt_rolling"] = yt_weekly["yt_count"].rolling(4, min_periods=1).mean().shift(1)
yt_weekly["yt_spike"] = yt_weekly["yt_count"] > 2 * yt_weekly["yt_rolling"]

log(f"\n  {'Spike Platform':<15s} {'Spike Week':>12s}  {'GH Stars Spike?':>16s}  {'YT Spike?':>12s}  {'First Mover':>12s}")
log("  " + "-" * 75)

first_mover_counts: dict[str, int] = {}

for _, spike_row in spike_df.iterrows():
    sw = pd.Timestamp(spike_row["week_start"]).tz_localize(None).tz_localize("UTC")

    # Check GitHub star spike within +/- 2 weeks
    gh_mask = (
        stars_weekly["star_spike"]
        & (stars_weekly["week_start"] >= sw - pd.Timedelta(weeks=2))
        & (stars_weekly["week_start"] <= sw + pd.Timedelta(weeks=2))
    )
    gh_hit = stars_weekly[gh_mask]
    gh_spiked = len(gh_hit) > 0
    gh_first_week = gh_hit["week_start"].min() if gh_spiked else None

    # Check YouTube spike within 4 weeks after
    yt_mask = (
        yt_weekly["yt_spike"]
        & (yt_weekly["week_start"] >= sw)
        & (yt_weekly["week_start"] <= sw + pd.Timedelta(weeks=4))
    )
    yt_hit = yt_weekly[yt_mask]
    yt_spiked = len(yt_hit) > 0

    # Determine first mover
    candidates = [(spike_row["platform"], sw)]
    if gh_spiked and gh_first_week is not None:
        candidates.append(("github_stars", gh_first_week))
    first = min(candidates, key=lambda x: x[1])[0]
    first_mover_counts[first] = first_mover_counts.get(first, 0) + 1

    gh_label = f"Yes ({gh_hit['week_start'].min().date()})" if gh_spiked else "No"
    yt_label = f"Yes ({yt_hit['week_start'].min().date()})" if yt_spiked else "No"

    log(f"  {spike_row['platform']:<15s} {str(sw.date()):>12s}  {gh_label:>16s}  {yt_label:>12s}  {first:>12s}")


# ═══════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("SUMMARY")
log("=" * 60)

# Biggest single spike week
if len(spike_df) > 0:
    biggest = spike_df.loc[spike_df["count"].idxmax()]
    log(f"  Biggest spike week:  {biggest['week_start'].date()}  "
        f"({biggest['platform']}, {biggest['count']:.0f} events)")
else:
    log("  No spikes detected.")

# Total spike events
log(f"  Total spike events:  {len(spike_df)}")

# Average weeks between spikes
if len(spike_df) > 1:
    sorted_spikes = spike_df.sort_values("week_start")
    diffs = sorted_spikes["week_start"].diff().dropna()
    avg_gap = diffs.mean().days / 7
    log(f"  Avg weeks between spikes:  {avg_gap:.1f}")
else:
    log("  Avg weeks between spikes:  N/A (< 2 spikes)")

# Which platform spiked first most often
if first_mover_counts:
    top_mover = max(first_mover_counts, key=first_mover_counts.get)
    log(f"  Most frequent first mover:  {top_mover} ({first_mover_counts[top_mover]} times)")
    for k, v in sorted(first_mover_counts.items(), key=lambda x: -x[1]):
        log(f"    {k}: {v}")

# Peak month per platform (repeat for summary)
log("\n  Peak month per platform:")
for plat in known_platforms:
    if plat in monthly.columns:
        peak = monthly[plat].idxmax()
        log(f"    {plat:15s} -> {peak}  ({monthly[plat].max()} events)")

# ── save report ────────────────────────────────────────────────────────
report_path = REPORT_DIR / "01_temporal_findings.txt"
report_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
log(f"\nReport saved to {report_path}")
