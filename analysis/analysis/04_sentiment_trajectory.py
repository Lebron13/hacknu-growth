"""
04 Sentiment Trajectory
- Platform sentiment over time
- Topic sentiment comparison
- Switching / complaint / praise engagement analysis
- HN comment sentiment vs story points
- Sentiment around launch events
"""

from pathlib import Path

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from textblob import TextBlob

# ── paths ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
DATA_UNIFIED = ROOT / "data" / "processed" / "unified_events.csv"
DATA_HN_COMMENTS = ROOT / "data" / "raw" / "hn_comments.csv"
DATA_HN_STORIES = ROOT / "data" / "raw" / "hn_stories.csv"
DATA_REDDIT = ROOT / "data" / "raw" / "reddit_posts.csv"
CHART_DIR = ROOT / "output" / "charts"
REPORT_DIR = ROOT / "output" / "reports"
CHART_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

KEY_EVENTS = [
    ("2023-03-01", "Claude 1"),
    ("2023-07-01", "Claude 2"),
    ("2024-03-01", "Claude 3"),
    ("2024-06-01", "Claude 3.5 + Artifacts"),
    ("2024-10-01", "Computer Use"),
    ("2025-02-01", "Claude 3.7"),
]

output_lines: list[str] = []

def log(msg: str = ""):
    print(msg)
    output_lines.append(msg)

def add_event_lines(ax):
    for dt_str, label in KEY_EVENTS:
        dt = pd.Timestamp(dt_str)
        ax.axvline(dt, color="grey", linestyle="--", linewidth=0.7, alpha=0.6)
        ax.text(dt, ax.get_ylim()[1] * 0.95, label, rotation=90,
                fontsize=6, va="top", ha="right", color="grey")


# ═══════════════════════════════════════════════════════════════════════
# Load data
# ═══════════════════════════════════════════════════════════════════════
unified = pd.read_csv(DATA_UNIFIED, low_memory=False)
unified["created_at"] = pd.to_datetime(unified["created_at"], errors="coerce", utc=True)
unified["sentiment_score"] = pd.to_numeric(unified["sentiment_score"], errors="coerce")
unified["engagement_score"] = pd.to_numeric(unified["engagement_score"], errors="coerce")
unified["reach_estimate"] = pd.to_numeric(unified["reach_estimate"], errors="coerce")

for col in ["topic_coding", "topic_writing", "topic_switching",
            "topic_enterprise", "topic_complaint", "topic_praise"]:
    unified[col] = unified[col].astype(str).str.lower().isin(["true", "1", "1.0"])

# Filter date range
mask = (unified["created_at"] >= "2023-01-01") & (unified["created_at"] < "2026-04-01")
uf = unified.loc[mask].copy()


# ═══════════════════════════════════════════════════════════════════════
# 1. PLATFORM SENTIMENT OVER TIME
# ═══════════════════════════════════════════════════════════════════════
log("=" * 60)
log("1. PLATFORM SENTIMENT OVER TIME")
log("=" * 60)

plat_df = uf[uf["source_platform"].isin(["reddit", "hackernews"])].copy()
plat_df["year_month"] = plat_df["created_at"].dt.to_period("M")

monthly_sent = (
    plat_df.groupby(["year_month", "source_platform"])["sentiment_score"]
    .mean()
    .unstack()
)

fig, ax = plt.subplots(figsize=(14, 5))
x = monthly_sent.index.to_timestamp()
for plat, color in [("reddit", "#FF4500"), ("hackernews", "#FF6600")]:
    if plat in monthly_sent.columns:
        ax.plot(x, monthly_sent[plat], label=plat, color=color, linewidth=1.5)

add_event_lines(ax)
ax.axhline(0, color="black", linewidth=0.5, alpha=0.3)
ax.set_title("Mean Sentiment Score Over Time by Platform", fontsize=13, fontweight="bold")
ax.set_xlabel("Month")
ax.set_ylabel("Mean Sentiment Score")
ax.legend(loc="upper left")
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "04_sentiment_timeline.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '04_sentiment_timeline.png'}")

# Check if HN leads Reddit: cross-correlation on monthly sentiment
if "reddit" in monthly_sent.columns and "hackernews" in monthly_sent.columns:
    both = monthly_sent[["reddit", "hackernews"]].dropna()
    if len(both) >= 6:
        best_lag = 0
        best_corr = -2
        for lag in range(-4, 5):
            if lag >= 0:
                r = both["reddit"].iloc[lag:].values
                h = both["hackernews"].iloc[:len(r)].values
            else:
                h = both["hackernews"].iloc[-lag:].values
                r = both["reddit"].iloc[:len(h)].values
            if len(r) > 3:
                corr = np.corrcoef(r, h)[0, 1]
                if corr > best_corr:
                    best_corr = corr
                    best_lag = lag
        if best_lag > 0:
            log(f"  HN sentiment LEADS Reddit by ~{best_lag} month(s) (corr={best_corr:.3f})")
            hn_lead_weeks = best_lag * 4
        elif best_lag < 0:
            log(f"  Reddit sentiment LEADS HN by ~{-best_lag} month(s) (corr={best_corr:.3f})")
            hn_lead_weeks = best_lag * 4
        else:
            log(f"  No clear lead/lag (best at lag=0, corr={best_corr:.3f})")
            hn_lead_weeks = 0
    else:
        log("  Not enough overlapping months for lag analysis")
        hn_lead_weeks = 0
else:
    hn_lead_weeks = 0

# Overall trend
if "reddit" in monthly_sent.columns:
    r_vals = monthly_sent["reddit"].dropna()
    first_half = r_vals.iloc[:len(r_vals)//2].mean()
    second_half = r_vals.iloc[len(r_vals)//2:].mean()
    if second_half > first_half:
        overall_trend = "IMPROVING"
    else:
        overall_trend = "DECLINING"
    log(f"  Overall Reddit sentiment trend: {overall_trend} ({first_half:.4f} -> {second_half:.4f})")

# Most positive / negative platform
plat_means = plat_df.groupby("source_platform")["sentiment_score"].mean()
most_pos = plat_means.idxmax()
most_neg = plat_means.idxmin()
log(f"  Most positive platform: {most_pos} ({plat_means[most_pos]:.4f})")
log(f"  Most negative platform: {most_neg} ({plat_means[most_neg]:.4f})")


# ═══════════════════════════════════════════════════════════════════════
# 2. TOPIC SENTIMENT COMPARISON
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("2. TOPIC SENTIMENT COMPARISON")
log("=" * 60)

topic_cols = {
    "coding": "topic_coding",
    "writing": "topic_writing",
    "switching": "topic_switching",
    "enterprise": "topic_enterprise",
    "complaint": "topic_complaint",
    "praise": "topic_praise",
}

topic_sentiments = {}
for label, col in topic_cols.items():
    mean_s = uf.loc[uf[col], "sentiment_score"].mean()
    topic_sentiments[label] = mean_s
    count = uf[col].sum()
    log(f"  {label:<15s} mean_sentiment={mean_s:>7.4f}  n={count}")

fig, ax = plt.subplots(figsize=(9, 5))
labels = list(topic_sentiments.keys())
vals = [topic_sentiments[l] for l in labels]
colors = ["#4A90D9" if v >= 0 else "#E74C3C" for v in vals]
bars = ax.bar(labels, vals, color=colors)
ax.bar_label(bars, fmt="%.3f", fontsize=9)
ax.axhline(0, color="black", linewidth=0.5)
ax.set_title("Mean Sentiment by Topic", fontsize=13, fontweight="bold")
ax.set_ylabel("Mean Sentiment Score")
plt.tight_layout()
fig.savefig(CHART_DIR / "04_topic_sentiment.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '04_topic_sentiment.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 3. SWITCHING POST ENGAGEMENT
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("3. SWITCHING POST ENGAGEMENT")
log("=" * 60)

switch_eng = uf.groupby("topic_switching")["engagement_score"].mean()
switch_reach = uf.groupby("topic_switching")["reach_estimate"].mean()

sw_true = switch_eng.get(True, 0)
sw_false = switch_eng.get(False, 0)
ratio_switch = sw_true / sw_false if sw_false > 0 else float("inf")

log(f"  Switching=True  mean_engagement={sw_true:.6f}  mean_reach={switch_reach.get(True, 0):.2f}")
log(f"  Switching=False mean_engagement={sw_false:.6f}  mean_reach={switch_reach.get(False, 0):.2f}")
log(f"  Switching engagement ratio: {ratio_switch:.2f}x")


# ═══════════════════════════════════════════════════════════════════════
# 4. COMPLAINT VS PRAISE ENGAGEMENT
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("4. COMPLAINT VS PRAISE ENGAGEMENT")
log("=" * 60)

comp_eng = uf.loc[uf["topic_complaint"], "engagement_score"].mean()
praise_eng = uf.loc[uf["topic_praise"], "engagement_score"].mean()
baseline_eng = uf["engagement_score"].mean()

log(f"  Complaint mean engagement: {comp_eng:.6f}")
log(f"  Praise mean engagement:    {praise_eng:.6f}")
log(f"  Baseline mean engagement:  {baseline_eng:.6f}")

comp_praise_ratio = comp_eng / praise_eng if praise_eng > 0 else float("inf")
log(f"  Complaint / Praise ratio:  {comp_praise_ratio:.2f}x")

if comp_eng > praise_eng:
    log("  -> Complaints drive MORE engagement than praise")
else:
    log("  -> Praise drives MORE engagement than complaints")


# ═══════════════════════════════════════════════════════════════════════
# 5. HN COMMENT SENTIMENT
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("5. HN COMMENT SENTIMENT (TextBlob)")
log("=" * 60)

hn_comments = pd.read_csv(DATA_HN_COMMENTS, low_memory=False)
hn_comments["text"] = hn_comments["text"].fillna("")

log(f"  Computing TextBlob sentiment on {len(hn_comments)} comments...")
hn_comments["tb_sentiment"] = hn_comments["text"].apply(
    lambda t: TextBlob(str(t)).sentiment.polarity
)

comment_by_story = (
    hn_comments.groupby("story_id")
    .agg(mean_comment_sentiment=("tb_sentiment", "mean"),
         comment_count=("tb_sentiment", "size"))
    .reset_index()
)

hn_stories = pd.read_csv(DATA_HN_STORIES, low_memory=False)
hn_stories["objectID"] = pd.to_numeric(hn_stories["objectID"], errors="coerce")
comment_by_story["story_id"] = pd.to_numeric(comment_by_story["story_id"], errors="coerce")

merged = pd.merge(
    comment_by_story, hn_stories,
    left_on="story_id", right_on="objectID", how="inner"
)
merged["points"] = pd.to_numeric(merged["points"], errors="coerce")
merged = merged.dropna(subset=["points", "mean_comment_sentiment"])

corr = merged["points"].corr(merged["mean_comment_sentiment"])
log(f"  Stories matched: {len(merged)}")
log(f"  Correlation (story points vs mean comment sentiment): {corr:.3f}")

if corr > 0.05:
    log("  -> Higher-point stories tend to have more POSITIVE comments")
elif corr < -0.05:
    log("  -> Higher-point stories tend to have more NEGATIVE comments")
else:
    log("  -> No strong relationship between story points and comment sentiment")

fig, ax = plt.subplots(figsize=(10, 6))
ax.scatter(merged["points"], merged["mean_comment_sentiment"],
           alpha=0.4, s=15, color="#FF6600")

# Trend line
if len(merged) > 5:
    z = np.polyfit(merged["points"], merged["mean_comment_sentiment"], 1)
    p = np.poly1d(z)
    x_range = np.linspace(merged["points"].min(), merged["points"].max(), 100)
    ax.plot(x_range, p(x_range), color="black", linewidth=1.5, linestyle="--",
            label=f"Trend (r={corr:.3f})")
    ax.legend()

ax.set_title("HN Story Points vs Mean Comment Sentiment", fontsize=13, fontweight="bold")
ax.set_xlabel("Story Points")
ax.set_ylabel("Mean Comment Sentiment (TextBlob)")
ax.axhline(0, color="grey", linewidth=0.5, alpha=0.5)
plt.tight_layout()
fig.savefig(CHART_DIR / "04_hn_comment_sentiment.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '04_hn_comment_sentiment.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 6. SENTIMENT AROUND LAUNCH EVENTS
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("6. SENTIMENT AROUND LAUNCH EVENTS")
log("=" * 60)

# Use reddit + hackernews from unified for this
launch_df = plat_df.copy()

log(f"\n  {'Launch':<28s} {'Before':>8s}  {'After':>8s}  {'Delta':>8s}  Direction")
log("  " + "-" * 70)

best_launch = None
best_delta = -999

for dt_str, label in KEY_EVENTS:
    dt = pd.Timestamp(dt_str, tz="UTC")
    before_mask = (launch_df["created_at"] >= dt - pd.Timedelta(days=30)) & (launch_df["created_at"] < dt)
    after_mask = (launch_df["created_at"] >= dt) & (launch_df["created_at"] < dt + pd.Timedelta(days=30))

    before_sent = launch_df.loc[before_mask, "sentiment_score"].mean()
    after_sent = launch_df.loc[after_mask, "sentiment_score"].mean()
    delta = after_sent - before_sent if pd.notna(before_sent) and pd.notna(after_sent) else float("nan")

    direction = ""
    if pd.notna(delta):
        direction = "IMPROVED" if delta > 0 else "WORSENED"
        if delta > best_delta:
            best_delta = delta
            best_launch = label

    before_s = f"{before_sent:.4f}" if pd.notna(before_sent) else "N/A"
    after_s = f"{after_sent:.4f}" if pd.notna(after_sent) else "N/A"
    delta_s = f"{delta:+.4f}" if pd.notna(delta) else "N/A"

    log(f"  {label:<28s} {before_s:>8s}  {after_s:>8s}  {delta_s:>8s}  {direction}")


# ═══════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("SUMMARY")
log("=" * 60)

log(f"  Overall sentiment trend: {overall_trend}")
log(f"  Most positive platform:  {most_pos} ({plat_means[most_pos]:.4f})")
log(f"  Most negative platform:  {most_neg} ({plat_means[most_neg]:.4f})")
log(f"  Switching engagement ratio vs baseline: {ratio_switch:.2f}x")
log(f"  Complaint / Praise engagement ratio:    {comp_praise_ratio:.2f}x")
if best_launch:
    log(f"  Biggest sentiment improvement after:     {best_launch} ({best_delta:+.4f})")
else:
    log(f"  Biggest sentiment improvement: N/A")
if hn_lead_weeks != 0:
    if hn_lead_weeks > 0:
        log(f"  HN leads Reddit in sentiment by ~{hn_lead_weeks} weeks")
    else:
        log(f"  Reddit leads HN in sentiment by ~{-hn_lead_weeks} weeks")
else:
    log(f"  No clear lead/lag in sentiment between HN and Reddit")

# ── save report ────────────────────────────────────────────────────────
report_path = REPORT_DIR / "04_sentiment_findings.txt"
report_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
log(f"\nReport saved to {report_path}")
