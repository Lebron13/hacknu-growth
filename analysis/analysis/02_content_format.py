"""
02 Content Format Analysis
- Reddit format performance (post type)
- Reddit title pattern analysis
- YouTube duration bucket performance
- YouTube intent performance
- Top performing content across platforms
"""

import re
from pathlib import Path

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# ── paths ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
DATA_UNIFIED = ROOT / "data" / "processed" / "unified_events.csv"
DATA_REDDIT = ROOT / "data" / "raw" / "reddit_posts.csv"
DATA_YOUTUBE = ROOT / "data" / "raw" / "youtube_videos.csv"
CHART_DIR = ROOT / "output" / "charts"
REPORT_DIR = ROOT / "output" / "reports"
CHART_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# ── helpers ─────────────────────────────────────────────────────────────
output_lines: list[str] = []

def log(msg: str = ""):
    print(msg)
    output_lines.append(msg)

PLATFORM_COLORS = {
    "reddit": "#FF4500",
    "youtube": "#FF0000",
}

# ═══════════════════════════════════════════════════════════════════════
# 1. REDDIT FORMAT PERFORMANCE
# ═══════════════════════════════════════════════════════════════════════
log("=" * 60)
log("1. REDDIT FORMAT PERFORMANCE")
log("=" * 60)

reddit = pd.read_csv(DATA_REDDIT, low_memory=False)

# Normalise post_type: map "self" -> "text", keep link/image/video
type_map = {"self": "text", "link": "link", "image": "image", "video": "video"}
reddit["post_type_clean"] = reddit["post_type"].map(type_map)
reddit_typed = reddit.dropna(subset=["post_type_clean"]).copy()
reddit_typed["score"] = pd.to_numeric(reddit_typed["score"], errors="coerce")
reddit_typed["num_comments"] = pd.to_numeric(reddit_typed["num_comments"], errors="coerce")

fmt_stats = (
    reddit_typed.groupby("post_type_clean")
    .agg(
        mean_score=("score", "mean"),
        median_score=("score", "median"),
        mean_comments=("num_comments", "mean"),
        top10_threshold=("score", lambda x: x.quantile(0.90)),
        count=("score", "size"),
    )
    .sort_values("mean_score", ascending=False)
)

log(fmt_stats.to_string())

# Bar chart
fig, ax = plt.subplots(figsize=(8, 5))
bars = ax.bar(fmt_stats.index, fmt_stats["mean_score"], color=["#FF4500", "#FF6600", "#FF8C00", "#FFA500"][:len(fmt_stats)])
ax.bar_label(bars, fmt="%.0f", fontsize=9)
ax.set_title("Reddit: Mean Score by Post Type", fontsize=13, fontweight="bold")
ax.set_xlabel("Post Type")
ax.set_ylabel("Mean Score")
plt.tight_layout()
fig.savefig(CHART_DIR / "02_reddit_format.png", dpi=150)
plt.close(fig)
log(f"\n  Saved {CHART_DIR / '02_reddit_format.png'}")

best_type = fmt_stats.index[0]
best_type_score = fmt_stats["mean_score"].iloc[0]


# ═══════════════════════════════════════════════════════════════════════
# 2. REDDIT TITLE PATTERN ANALYSIS
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("2. REDDIT TITLE PATTERN ANALYSIS")
log("=" * 60)

top100 = reddit.nlargest(100, "score").copy()
titles = top100["title"].fillna("").str.lower()

patterns = {
    'Contains "vs" / "versus"': titles.str.contains(r"\bvs\b|versus", regex=True),
    '"why I switched" / "switched from"': titles.str.contains(r"why i switched|switched from", regex=True),
    "Contains a number": titles.str.contains(r"\b\d+\s+\w+", regex=True),
    "Starts with a question": titles.str.contains(r"^(who|what|when|where|why|how|is|are|do|does|can|should|which|will)\b", regex=True),
    'Contains "better than"': titles.str.contains(r"better than", regex=True),
    "Mentions GPT-4/ChatGPT/Gemini": titles.str.contains(r"gpt[- ]?4|chatgpt|gemini", regex=True),
}

pattern_counts = {k: int(v.sum()) for k, v in patterns.items()}
log("\n  Pattern frequencies in top 100 Reddit posts:")
for k, v in sorted(pattern_counts.items(), key=lambda x: -x[1]):
    log(f"    {k:45s} {v:3d}")

most_common_pattern = max(pattern_counts, key=pattern_counts.get)

# Bar chart
fig, ax = plt.subplots(figsize=(10, 5))
names = list(pattern_counts.keys())
vals = [pattern_counts[n] for n in names]
bars = ax.barh(names, vals, color="#FF4500", alpha=0.85)
ax.bar_label(bars, fmt="%d", fontsize=9)
ax.set_title("Title Patterns in Top 100 Reddit Posts", fontsize=13, fontweight="bold")
ax.set_xlabel("Count")
ax.invert_yaxis()
plt.tight_layout()
fig.savefig(CHART_DIR / "02_title_patterns.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '02_title_patterns.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 3. YOUTUBE FORMAT PERFORMANCE
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("3. YOUTUBE FORMAT PERFORMANCE")
log("=" * 60)

yt = pd.read_csv(DATA_YOUTUBE, low_memory=False)
yt["duration_seconds"] = pd.to_numeric(yt["duration_seconds"], errors="coerce")
yt["views_per_subscriber"] = pd.to_numeric(yt["views_per_subscriber"], errors="coerce")
yt["view_count"] = pd.to_numeric(yt["view_count"], errors="coerce")
yt["engagement_rate"] = pd.to_numeric(yt["engagement_rate"], errors="coerce")

def duration_bucket(s):
    if pd.isna(s):
        return None
    if s < 60:
        return "Short (<1m)"
    if s < 600:
        return "Medium (1-10m)"
    if s < 1800:
        return "Long (10-30m)"
    return "Very Long (>30m)"

bucket_order = ["Short (<1m)", "Medium (1-10m)", "Long (10-30m)", "Very Long (>30m)"]
yt["duration_bucket"] = yt["duration_seconds"].apply(duration_bucket)
yt_bucketed = yt.dropna(subset=["duration_bucket", "views_per_subscriber"])

dur_stats = (
    yt_bucketed.groupby("duration_bucket")
    .agg(
        mean_vps=("views_per_subscriber", "mean"),
        median_vps=("views_per_subscriber", "median"),
        mean_views=("view_count", "mean"),
        count=("view_count", "size"),
    )
    .reindex(bucket_order)
    .dropna(how="all")
)

log(dur_stats.to_string())

best_bucket = dur_stats["mean_vps"].idxmax()
best_bucket_vps = dur_stats["mean_vps"].max()

fig, ax = plt.subplots(figsize=(8, 5))
bars = ax.bar(dur_stats.index, dur_stats["mean_vps"],
              color=["#FF0000", "#CC0000", "#990000", "#660000"][:len(dur_stats)])
ax.bar_label(bars, fmt="%.2f", fontsize=9)
ax.set_title("YouTube: Mean Views/Subscriber by Duration", fontsize=13, fontweight="bold")
ax.set_xlabel("Duration Bucket")
ax.set_ylabel("Views per Subscriber")
plt.xticks(rotation=15)
plt.tight_layout()
fig.savefig(CHART_DIR / "02_youtube_duration.png", dpi=150)
plt.close(fig)
log(f"\n  Saved {CHART_DIR / '02_youtube_duration.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 4. YOUTUBE INTENT PERFORMANCE
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("4. YOUTUBE INTENT PERFORMANCE")
log("=" * 60)

# Intents are comma-separated; explode into one row per intent
yt_intents = yt.dropna(subset=["intents"]).copy()
yt_intents["intent_list"] = yt_intents["intents"].str.split(",")
yt_exploded = yt_intents.explode("intent_list")
yt_exploded["intent_list"] = yt_exploded["intent_list"].str.strip()

intent_stats = (
    yt_exploded.groupby("intent_list")
    .agg(
        mean_views=("view_count", "mean"),
        mean_engagement=("engagement_rate", "mean"),
        mean_vps=("views_per_subscriber", "mean"),
        count=("view_count", "size"),
    )
    .sort_values("mean_vps", ascending=False)
)

log(intent_stats.to_string())

best_intent = intent_stats["mean_vps"].idxmax()
best_intent_vps = intent_stats["mean_vps"].max()

fig, ax = plt.subplots(figsize=(10, 5))
bars = ax.barh(intent_stats.index, intent_stats["mean_vps"], color="#FF0000", alpha=0.85)
ax.bar_label(bars, fmt="%.2f", fontsize=9)
ax.set_title("YouTube: Mean Views/Subscriber by Intent", fontsize=13, fontweight="bold")
ax.set_xlabel("Views per Subscriber")
ax.invert_yaxis()
plt.tight_layout()
fig.savefig(CHART_DIR / "02_youtube_intent.png", dpi=150)
plt.close(fig)
log(f"\n  Saved {CHART_DIR / '02_youtube_intent.png'}")


# ═══════════════════════════════════════════════════════════════════════
# 5. TOP PERFORMING CONTENT
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("5. TOP PERFORMING CONTENT")
log("=" * 60)

unified = pd.read_csv(DATA_UNIFIED, low_memory=False)
unified["engagement_score"] = pd.to_numeric(unified["engagement_score"], errors="coerce")
unified_ryt = unified[unified["source_platform"].isin(["reddit", "youtube"])].copy()
top20 = unified_ryt.nlargest(20, "engagement_score")

log(f"\n  {'#':>3s}  {'Platform':<10s} {'Date':>12s}  {'Engagement':>12s}  Text (first 100 chars)")
log("  " + "-" * 95)
for i, (_, row) in enumerate(top20.iterrows(), 1):
    date_str = str(row["created_at"])[:10]
    text = str(row["raw_text"])[:100].replace("\n", " ")
    log(f"  {i:3d}  {row['source_platform']:<10s} {date_str:>12s}  {row['engagement_score']:12.4f}  {text}")


# ═══════════════════════════════════════════════════════════════════════
# SWITCHING-TOPIC ENGAGEMENT
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("SWITCHING-TOPIC ENGAGEMENT")
log("=" * 60)

unified["topic_switching"] = unified["topic_switching"].astype(str).str.lower()
switching = unified_ryt.copy()
switching["is_switching"] = unified.loc[switching.index, "topic_switching"].isin(["true", "1", "1.0"])

switch_eng = switching.groupby("is_switching")["engagement_score"].mean()
log(f"  Switching-topic posts avg engagement:     {switch_eng.get(True, 0):.6f}")
log(f"  Non-switching-topic posts avg engagement: {switch_eng.get(False, 0):.6f}")
if switch_eng.get(False, 0) > 0:
    ratio = switch_eng.get(True, 0) / switch_eng.get(False, 0)
    log(f"  Ratio (switching / non-switching):        {ratio:.2f}x")


# ═══════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("SUMMARY")
log("=" * 60)
log(f"  Best Reddit post type:           {best_type} (avg score {best_type_score:.0f})")
log(f"  Most common title pattern (top 100): {most_common_pattern} ({pattern_counts[most_common_pattern]})")
log(f"  Best YT duration bucket (VPS):   {best_bucket} ({best_bucket_vps:.2f})")
log(f"  Best YT intent (VPS):            {best_intent} ({best_intent_vps:.2f})")
log(f"  Switching-topic avg engagement:   {switch_eng.get(True, 0):.6f}")
log(f"  Non-switching avg engagement:     {switch_eng.get(False, 0):.6f}")

# ── save report ────────────────────────────────────────────────────────
report_path = REPORT_DIR / "02_content_findings.txt"
report_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
log(f"\nReport saved to {report_path}")
