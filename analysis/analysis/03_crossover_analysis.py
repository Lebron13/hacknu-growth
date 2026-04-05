"""
03 Crossover Analysis
- Subreddit tier classification
- Engagement by tier
- Crossover post detection
- Crossover timing vs ai_native spikes
- Crosspost analysis
- Escape rate metric
"""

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
DATA_REDDIT = ROOT / "data" / "raw" / "reddit_posts.csv"
CHART_DIR = ROOT / "output" / "charts"
REPORT_DIR = ROOT / "output" / "reports"
CHART_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

output_lines: list[str] = []

def log(msg: str = ""):
    print(msg)
    output_lines.append(msg)


# ═══════════════════════════════════════════════════════════════════════
# Load data
# ═══════════════════════════════════════════════════════════════════════
reddit = pd.read_csv(DATA_REDDIT, low_memory=False)
reddit["score"] = pd.to_numeric(reddit["score"], errors="coerce")
reddit["num_comments"] = pd.to_numeric(reddit["num_comments"], errors="coerce")
reddit["created_utc"] = pd.to_datetime(reddit["created_utc"], errors="coerce", utc=True)

# ═══════════════════════════════════════════════════════════════════════
# 1. SUBREDDIT TIER CLASSIFICATION
# ═══════════════════════════════════════════════════════════════════════
log("=" * 60)
log("1. SUBREDDIT TIER CLASSIFICATION")
log("=" * 60)

AI_NATIVE = {"ClaudeAI", "ChatGPT", "OpenAI", "artificial",
             "MachineLearning", "LocalLLaMA", "singularity"}
DEVELOPER = {"programming", "webdev", "Python",
             "cscareerquestions", "SoftwareEngineering"}
PROFESSIONAL = {"productivity", "Entrepreneur", "startups",
                "technology", "todayilearned"}

def classify_tier(sub):
    if sub in AI_NATIVE:
        return "ai_native"
    if sub in DEVELOPER:
        return "developer"
    if sub in PROFESSIONAL:
        return "professional"
    return None

reddit["tier"] = reddit["subreddit"].apply(classify_tier)
reddit_tiered = reddit.dropna(subset=["tier"]).copy()

log(f"  Total posts with a tier: {len(reddit_tiered)}")
log(f"  Tier breakdown:")
for t, cnt in reddit_tiered["tier"].value_counts().items():
    log(f"    {t:<15s} {cnt:>6d}")


# ═══════════════════════════════════════════════════════════════════════
# 2. ENGAGEMENT BY TIER
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("2. ENGAGEMENT BY TIER")
log("=" * 60)

tier_order = ["ai_native", "developer", "professional"]

tier_stats = (
    reddit_tiered.groupby("tier")
    .agg(
        total_posts=("score", "size"),
        mean_score=("score", "mean"),
        mean_comments=("num_comments", "mean"),
        total_engagement=("score", "sum"),
    )
    .reindex(tier_order)
)
tier_stats["engagement_per_post"] = tier_stats["total_engagement"] / tier_stats["total_posts"]

log(tier_stats.to_string())

fig, ax = plt.subplots(figsize=(8, 5))
colors = ["#4A90D9", "#2ECC71", "#E67E22"]
bars = ax.bar(tier_stats.index, tier_stats["mean_score"], color=colors)
ax.bar_label(bars, fmt="%.0f", fontsize=10)
ax.set_title("Mean Reddit Score by Subreddit Tier", fontsize=13, fontweight="bold")
ax.set_xlabel("Tier")
ax.set_ylabel("Mean Score")
plt.tight_layout()
fig.savefig(CHART_DIR / "03_tier_engagement.png", dpi=150)
plt.close(fig)
log(f"\n  Saved {CHART_DIR / '03_tier_engagement.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 3. CROSSOVER POST DETECTION
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("3. CROSSOVER POST DETECTION")
log("=" * 60)

ai_native_median = reddit_tiered.loc[
    reddit_tiered["tier"] == "ai_native", "score"
].median()
log(f"  AI-native median score: {ai_native_median}")

crossover_mask = (
    reddit_tiered["tier"].isin(["developer", "professional"])
    & (reddit_tiered["score"] > ai_native_median)
)
crossover_posts = reddit_tiered.loc[crossover_mask].copy()
total_tiered = len(reddit_tiered)
crossover_count = len(crossover_posts)
crossover_pct = crossover_count / total_tiered * 100

log(f"  Crossover posts: {crossover_count} ({crossover_pct:.1f}% of tiered posts)")

log(f"\n  Top 20 crossover posts:")
log(f"  {'#':>3s}  {'Score':>7s}  {'Subreddit':<25s} Title")
log("  " + "-" * 90)
top20 = crossover_posts.nlargest(20, "score")
for i, (_, row) in enumerate(top20.iterrows(), 1):
    title = str(row["title"])[:60].replace("\n", " ")
    log(f"  {i:3d}  {row['score']:7.0f}  {str(row['subreddit']):<25s} {title}")


# ═══════════════════════════════════════════════════════════════════════
# 4. CROSSOVER TIMING
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("4. CROSSOVER TIMING")
log("=" * 60)

# Weekly counts by tier group
reddit_tiered["week"] = reddit_tiered["created_utc"].dt.to_period("W")

ai_weekly = (
    reddit_tiered[reddit_tiered["tier"] == "ai_native"]
    .groupby("week").size()
    .reset_index(name="ai_native_count")
)
ai_weekly["week_start"] = ai_weekly["week"].apply(lambda w: w.start_time)

cross_weekly = (
    reddit_tiered[reddit_tiered["tier"].isin(["developer", "professional"])]
    .groupby("week").size()
    .reset_index(name="crossover_count")
)
cross_weekly["week_start"] = cross_weekly["week"].apply(lambda w: w.start_time)

merged = pd.merge(ai_weekly, cross_weekly, on="week_start", how="outer").fillna(0)
merged = merged.sort_values("week_start")

# Filter to 2023+
merged = merged[merged["week_start"] >= "2023-01-01"]

# Identify spike weeks (2x rolling avg for each series)
for col in ["ai_native_count", "crossover_count"]:
    merged[f"{col}_roll"] = merged[col].rolling(4, min_periods=1).mean().shift(1)
    merged[f"{col}_spike"] = merged[col] > 2 * merged[f"{col}_roll"]

# Lead/lag analysis: for each ai_native spike, check crossover within +/-2 weeks
ai_spike_weeks = merged.loc[merged["ai_native_count_spike"], "week_start"].tolist()
cross_spike_weeks = merged.loc[merged["crossover_count_spike"], "week_start"].tolist()

lead_count = 0  # crossover spiked first
lag_count = 0   # crossover spiked after
same_count = 0

for ai_sw in ai_spike_weeks:
    nearby = [
        cw for cw in cross_spike_weeks
        if abs((cw - ai_sw).days) <= 14
    ]
    for cw in nearby:
        delta = (cw - ai_sw).days
        if delta < 0:
            lead_count += 1
        elif delta > 0:
            lag_count += 1
        else:
            same_count += 1

log(f"  Crossover spikes that LEAD ai_native:  {lead_count}")
log(f"  Crossover spikes that LAG ai_native:   {lag_count}")
log(f"  Crossover spikes SAME week as ai_native: {same_count}")
if lead_count > lag_count:
    lead_lag_verdict = "Crossover spikes tend to LEAD ai_native spikes"
elif lag_count > lead_count:
    lead_lag_verdict = "Crossover spikes tend to LAG ai_native spikes"
else:
    lead_lag_verdict = "No clear lead/lag pattern between crossover and ai_native spikes"
log(f"  Verdict: {lead_lag_verdict}")

# Plot
fig, ax = plt.subplots(figsize=(14, 5))
ax.plot(merged["week_start"], merged["ai_native_count"],
        label="AI-Native", color="#4A90D9", linewidth=1.2)
ax.plot(merged["week_start"], merged["crossover_count"],
        label="Developer + Professional", color="#E67E22", linewidth=1.2)

# Mark key events
KEY_EVENTS = [
    ("2023-03-01", "Claude 1"), ("2023-07-01", "Claude 2"),
    ("2024-03-01", "Claude 3"), ("2024-06-01", "Claude 3.5 + Artifacts"),
    ("2024-10-01", "Computer Use"), ("2025-02-01", "Claude 3.7"),
]
for dt_str, label in KEY_EVENTS:
    dt = pd.Timestamp(dt_str)
    ax.axvline(dt, color="grey", linestyle="--", linewidth=0.7, alpha=0.6)
    ax.text(dt, ax.get_ylim()[1] * 0.9, label, rotation=90,
            fontsize=6, va="top", ha="right", color="grey")

ax.set_title("Weekly Posts: AI-Native vs Developer+Professional Tiers",
             fontsize=13, fontweight="bold")
ax.set_xlabel("Week")
ax.set_ylabel("Post Count")
ax.legend(loc="upper left")
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "03_crossover_timing.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '03_crossover_timing.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 5. CROSSPOST ANALYSIS
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("5. CROSSPOST ANALYSIS")
log("=" * 60)

has_crosspost = reddit["crosspost_parent_subreddit"].notna()
crossposts = reddit[has_crosspost].copy()
non_crossposts = reddit[~has_crosspost].copy()

log(f"  Crossposts: {len(crossposts)}")
log(f"  Non-crossposts: {len(non_crossposts)}")

log(f"\n  Origin subreddits (crosspost_parent_subreddit):")
origin_counts = crossposts["crosspost_parent_subreddit"].value_counts().head(10)
for sub, cnt in origin_counts.items():
    log(f"    {sub:<30s} {cnt:>4d}")

log(f"\n  Landing subreddits (subreddit where crosspost appears):")
landing_counts = crossposts["subreddit"].value_counts().head(10)
for sub, cnt in landing_counts.items():
    log(f"    {sub:<30s} {cnt:>4d}")

avg_cross = crossposts["score"].mean()
avg_non = non_crossposts["score"].mean()
log(f"\n  Avg score (crossposts):     {avg_cross:.1f}")
log(f"  Avg score (non-crossposts): {avg_non:.1f}")
log(f"  Ratio: {avg_cross / avg_non:.2f}x" if avg_non > 0 else "")


# ═══════════════════════════════════════════════════════════════════════
# 6. ESCAPE RATE METRIC
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("6. ESCAPE RATE METRIC")
log("=" * 60)

reddit_tiered["year_month"] = reddit_tiered["created_utc"].dt.to_period("M")
monthly_tier = reddit_tiered.groupby(["year_month", "tier"]).size().unstack(fill_value=0)

# Ensure columns exist
for t in tier_order:
    if t not in monthly_tier.columns:
        monthly_tier[t] = 0

monthly_tier["total"] = monthly_tier.sum(axis=1)
monthly_tier["escape_posts"] = monthly_tier["developer"] + monthly_tier["professional"]
monthly_tier["escape_rate"] = monthly_tier["escape_posts"] / monthly_tier["total"]

# Filter to meaningful range
monthly_tier = monthly_tier[monthly_tier.index >= "2023-01"]
monthly_tier = monthly_tier[monthly_tier["total"] >= 5]  # skip near-empty months

x_dates = monthly_tier.index.to_timestamp()
earliest_month = monthly_tier.index[0]
latest_month = monthly_tier.index[-1]
earliest_rate = monthly_tier["escape_rate"].iloc[0]
latest_rate = monthly_tier["escape_rate"].iloc[-1]

log(f"  Escape rate {earliest_month}: {earliest_rate:.1%}")
log(f"  Escape rate {latest_month}:  {latest_rate:.1%}")
log(f"  Change: {latest_rate - earliest_rate:+.1%}")

if latest_rate > earliest_rate:
    log("  -> Escape rate is GROWING: Claude is spreading beyond core AI communities")
else:
    log("  -> Escape rate is SHRINKING: Claude discussion is consolidating in AI communities")

fig, ax = plt.subplots(figsize=(14, 5))
ax.plot(x_dates, monthly_tier["escape_rate"], color="#E67E22", linewidth=2, marker="o", markersize=4)
ax.fill_between(x_dates, 0, monthly_tier["escape_rate"], alpha=0.15, color="#E67E22")

for dt_str, label in KEY_EVENTS:
    dt = pd.Timestamp(dt_str)
    ax.axvline(dt, color="grey", linestyle="--", linewidth=0.7, alpha=0.6)
    ax.text(dt, ax.get_ylim()[1] * 0.95, label, rotation=90,
            fontsize=6, va="top", ha="right", color="grey")

ax.set_title("Escape Rate: Developer+Professional Posts / Total Posts per Month",
             fontsize=13, fontweight="bold")
ax.set_xlabel("Month")
ax.set_ylabel("Escape Rate")
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "03_escape_rate.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '03_escape_rate.png'}")


# ═══════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("SUMMARY")
log("=" * 60)

log(f"  Total crossover posts: {crossover_count} ({crossover_pct:.1f}% of tiered)")

log(f"\n  Mean score by tier:")
for t in tier_order:
    ms = tier_stats.loc[t, "mean_score"]
    log(f"    {t:<15s} {ms:>8.1f}")

log(f"\n  Escape rate earliest ({earliest_month}): {earliest_rate:.1%}")
log(f"  Escape rate latest  ({latest_month}):  {latest_rate:.1%}")

log(f"\n  Top 5 crossover subreddits by mean score:")
cross_sub_stats = (
    crossover_posts.groupby("subreddit")
    .agg(mean_score=("score", "mean"), count=("score", "size"))
    .sort_values("mean_score", ascending=False)
)
for sub, row in cross_sub_stats.head(5).iterrows():
    log(f"    {sub:<25s} mean={row['mean_score']:>8.1f}  n={row['count']:.0f}")

log(f"\n  Lead/lag verdict: {lead_lag_verdict}")

# ── save report ────────────────────────────────────────────────────────
report_path = REPORT_DIR / "03_crossover_findings.txt"
report_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
log(f"\nReport saved to {report_path}")
