"""
05 Developer Adoption Analysis
- Cumulative star growth & velocity
- Star velocity spikes vs Reddit/HN spikes
- Cookbook vs SDK ratio
- Community repo growth & languages
- Issue sentiment and volume
- Show HN ratio over time
"""

import re
from collections import Counter
from pathlib import Path

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from textblob import TextBlob

# ── paths ────────────────────────────────────────��─────────────────────
ROOT = Path(__file__).resolve().parent.parent
DATA_STARS = ROOT / "data" / "raw" / "github_star_timeline.csv"
DATA_REPOS = ROOT / "data" / "raw" / "github_repos.csv"
DATA_ISSUES = ROOT / "data" / "raw" / "github_issues.csv"
DATA_HN = ROOT / "data" / "raw" / "hn_stories.csv"
CHART_DIR = ROOT / "output" / "charts"
REPORT_DIR = ROOT / "output" / "reports"
CHART_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

KEY_EVENTS = [
    ("2023-03-01", "Claude 1"), ("2023-07-01", "Claude 2"),
    ("2024-03-01", "Claude 3"), ("2024-06-01", "Claude 3.5 + Artifacts"),
    ("2024-10-01", "Computer Use"), ("2025-02-01", "Claude 3.7"),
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

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "need", "dare", "ought",
    "used", "to", "of", "in", "for", "on", "with", "at", "by", "from",
    "as", "into", "through", "during", "before", "after", "above", "below",
    "between", "out", "off", "over", "under", "again", "further", "then",
    "once", "here", "there", "when", "where", "why", "how", "all", "each",
    "every", "both", "few", "more", "most", "other", "some", "such", "no",
    "nor", "not", "only", "own", "same", "so", "than", "too", "very",
    "just", "because", "but", "and", "or", "if", "while", "about", "up",
    "it", "its", "i", "me", "my", "we", "our", "you", "your", "he", "him",
    "his", "she", "her", "they", "them", "their", "what", "which", "who",
    "this", "that", "these", "those", "am", "s", "t", "don", "doesn",
    "didn", "won", "isn", "aren", "wasn", "weren", "hasn", "haven",
    "hadn", "wouldn", "couldn", "shouldn", "re", "ve", "ll", "d", "m",
    "using", "use", "get", "also", "like", "new", "one", "way",
}


# ═════════════════════════════════���═════════════════════════════════════
# 1. CUMULATIVE STAR GROWTH
# ════════════════════��══════════════════════════════════════════════════
log("=" * 60)
log("1. CUMULATIVE STAR GROWTH")
log("=" * 60)

stars = pd.read_csv(DATA_STARS)
stars["starred_at"] = pd.to_datetime(stars["starred_at"], errors="coerce", utc=True)
stars = stars.dropna(subset=["starred_at"]).sort_values("starred_at")

repo_colors = {
    "anthropics/anthropic-cookbook": "#2188ff",
    "anthropics/anthropic-sdk-python": "#e36209",
    "anthropics/anthropic-sdk-typescript": "#6f42c1",
}

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10), sharex=True)

peak_velocity = {}

for repo, grp in stars.groupby("repo_name"):
    grp = grp.sort_values("starred_at")
    grp["cumulative"] = range(1, len(grp) + 1)
    color = repo_colors.get(repo, "grey")

    # Cumulative
    ax1.plot(grp["starred_at"], grp["cumulative"], label=repo, color=color, linewidth=1.5)

    # Monthly velocity
    monthly = grp.set_index("starred_at").resample("MS").size().reset_index(name="new_stars")
    ax2.plot(monthly["starred_at"], monthly["new_stars"], label=repo, color=color, linewidth=1.2)

    peak_month = monthly.loc[monthly["new_stars"].idxmax()]
    peak_velocity[repo] = (peak_month["starred_at"], peak_month["new_stars"])
    total = len(grp)
    months_span = max((grp["starred_at"].max() - grp["starred_at"].min()).days / 30, 1)
    rate = total / months_span

    log(f"  {repo}")
    log(f"    Total stars: {total}")
    log(f"    Growth rate: {rate:.0f} stars/month")
    log(f"    Peak velocity: {peak_month['starred_at'].strftime('%Y-%m')} ({peak_month['new_stars']} stars)")

add_event_lines(ax1)
add_event_lines(ax2)
ax1.set_title("Cumulative GitHub Stars", fontsize=13, fontweight="bold")
ax1.set_ylabel("Cumulative Stars")
ax1.legend(loc="upper left", fontsize=8)
ax2.set_title("Monthly Star Velocity (New Stars per Month)", fontsize=13, fontweight="bold")
ax2.set_xlabel("Date")
ax2.set_ylabel("New Stars")
ax2.legend(loc="upper left", fontsize=8)
for a in [ax1, ax2]:
    a.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    a.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "05_cumulative_stars.png", dpi=150)
plt.close(fig)
log(f"\n  Saved {CHART_DIR / '05_cumulative_stars.png'}")


# ══════════════════════════════════════════════════════════��════════════
# 2. STAR VELOCITY SPIKES
# ═══════════��════════════════════════════════════════════��══════════════
log("\n" + "=" * 60)
log("2. STAR VELOCITY SPIKES vs REDDIT/HN SPIKES")
log("=" * 60)

# Build weekly star counts (all repos combined)
star_weekly = (
    stars.set_index("starred_at")
    .resample("W")
    .size()
    .reset_index(name="star_count")
)
star_weekly.columns = ["week_start", "star_count"]
star_weekly["roll_avg"] = star_weekly["star_count"].rolling(4, min_periods=1).mean().shift(1)
star_weekly["is_spike"] = star_weekly["star_count"] > 2 * star_weekly["roll_avg"]
star_spike_weeks = star_weekly.loc[star_weekly["is_spike"], "week_start"].tolist()

# Load Reddit/HN spike weeks from the unified data
unified = pd.read_csv(ROOT / "data" / "processed" / "unified_events.csv", low_memory=False)
unified["created_at"] = pd.to_datetime(unified["created_at"], errors="coerce", utc=True)
unified = unified[(unified["created_at"] >= "2023-01-01") & (unified["created_at"] < "2026-04-01")]

reddit_hn = unified[unified["source_platform"].isin(["reddit", "hackernews"])].copy()
reddit_hn["week"] = reddit_hn["created_at"].dt.to_period("W")
rhn_weekly = reddit_hn.groupby("week").size().reset_index(name="count")
rhn_weekly["week_start"] = rhn_weekly["week"].apply(lambda w: w.start_time.tz_localize("UTC"))
rhn_weekly["roll_avg"] = rhn_weekly["count"].rolling(4, min_periods=1).mean().shift(1)
rhn_weekly["is_spike"] = rhn_weekly["count"] > 2 * rhn_weekly["roll_avg"]
rhn_spike_weeks = rhn_weekly.loc[rhn_weekly["is_spike"], "week_start"].tolist()

# Calculate lag: for each Reddit/HN spike, find nearest GitHub star spike after it
lags_days = []
for rhn_sw in rhn_spike_weeks:
    future_gh = [gw for gw in star_spike_weeks if gw >= rhn_sw - pd.Timedelta(days=3)]
    if future_gh:
        nearest = min(future_gh, key=lambda gw: abs((gw - rhn_sw).days))
        lag = (nearest - rhn_sw).days
        if -14 <= lag <= 30:
            lags_days.append(lag)

if lags_days:
    avg_lag = np.mean(lags_days)
    log(f"  GitHub star spike weeks: {len(star_spike_weeks)}")
    log(f"  Reddit/HN spike weeks: {len(rhn_spike_weeks)}")
    log(f"  Matched spike pairs (within ±14/+30 days): {len(lags_days)}")
    log(f"  Average lag (Reddit/HN spike -> GitHub star spike): {avg_lag:.1f} days")
    if avg_lag > 0:
        log(f"  -> GitHub stars spike ~{avg_lag:.0f} days AFTER Reddit/HN buzz")
    elif avg_lag < 0:
        log(f"  -> GitHub stars spike ~{-avg_lag:.0f} days BEFORE Reddit/HN buzz")
    else:
        log(f"  -> Spikes occur roughly simultaneously")
else:
    avg_lag = float("nan")
    log("  No matched spike pairs found")


# ══════════════════════════════���═════════════════════════���══════════════
# 3. COOKBOOK VS SDK RATIO
# ══════════════════════════���═══════════════════════════════���════════════
log("\n" + "=" * 60)
log("3. COOKBOOK VS SDK RATIO")
log("=" * 60)

cookbook = stars[stars["repo_name"] == "anthropics/anthropic-cookbook"].copy()
sdk_py = stars[stars["repo_name"] == "anthropics/anthropic-sdk-python"].copy()

# Monthly cumulative for each
def monthly_cumulative(grp):
    monthly = grp.set_index("starred_at").resample("MS").size().cumsum().reset_index(name="cumulative")
    monthly.columns = ["month", "cumulative"]
    return monthly

ck_monthly = monthly_cumulative(cookbook)
sdk_monthly = monthly_cumulative(sdk_py)

ratio_df = pd.merge(ck_monthly, sdk_monthly, on="month", suffixes=("_cookbook", "_sdk"))
ratio_df["ratio"] = ratio_df["cumulative_cookbook"] / ratio_df["cumulative_sdk"].replace(0, np.nan)
ratio_df = ratio_df.dropna(subset=["ratio"])

if len(ratio_df) > 1:
    first_ratio = ratio_df["ratio"].iloc[0]
    last_ratio = ratio_df["ratio"].iloc[-1]
    if last_ratio > first_ratio:
        ratio_trend = "INCREASING (more explorers relative to builders)"
    else:
        ratio_trend = "DECREASING (developer base maturing)"
    log(f"  First ratio: {first_ratio:.2f}")
    log(f"  Last ratio:  {last_ratio:.2f}")
    log(f"  Trend: {ratio_trend}")
else:
    ratio_trend = "N/A"

fig, ax = plt.subplots(figsize=(12, 5))
ax.plot(ratio_df["month"], ratio_df["ratio"], color="#2188ff", linewidth=2, marker="o", markersize=3)
ax.fill_between(ratio_df["month"], 0, ratio_df["ratio"], alpha=0.1, color="#2188ff")
add_event_lines(ax)
ax.set_title("Cookbook / SDK-Python Cumulative Star Ratio Over Time",
             fontsize=13, fontweight="bold")
ax.set_xlabel("Month")
ax.set_ylabel("Ratio (Cookbook / SDK-Python)")
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "05_cookbook_sdk_ratio.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '05_cookbook_sdk_ratio.png'}")


# ═��═════════════════════════════════��═══════════════════════════════════
# 4. COMMUNITY REPO GROWTH
# ═════════════════════════════════���══════════════════════════��══════════
log("\n" + "=" * 60)
log("4. COMMUNITY REPO GROWTH")
log("=" * 60)

repos = pd.read_csv(DATA_REPOS, low_memory=False)
repos["stargazers_count"] = pd.to_numeric(repos["stargazers_count"], errors="coerce")

log(f"  Total community repos: {len(repos)}")
log(f"  Total stars across all repos: {repos['stargazers_count'].sum():,.0f}")

# Top languages by total stars
lang_stars = (
    repos.dropna(subset=["language"])
    .groupby("language")["stargazers_count"]
    .sum()
    .sort_values(ascending=False)
)

log("\n  Top 10 languages by total stars:")
for lang, s in lang_stars.head(10).items():
    log(f"    {lang:<20s} {s:>10,.0f}")

fig, ax = plt.subplots(figsize=(10, 5))
top10 = lang_stars.head(10)
bars = ax.barh(top10.index[::-1], top10.values[::-1], color="#24292e", alpha=0.85)
ax.bar_label(bars, fmt="%,.0f", fontsize=8)
ax.set_title("Top 10 Languages in Community Repos by Total Stars",
             fontsize=13, fontweight="bold")
ax.set_xlabel("Total Stars")
plt.tight_layout()
fig.savefig(CHART_DIR / "05_repo_languages.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '05_repo_languages.png'}")

# Use-case clustering from descriptions
USE_CASE_KEYWORDS = ["chatbot", "assistant", "coding", "rag", "agent",
                     "automation", "api", "wrapper"]
desc_text = repos["description"].fillna("").str.lower()
use_case_counts = {}
for kw in USE_CASE_KEYWORDS:
    mask = desc_text.str.contains(kw, regex=False)
    use_case_counts[kw] = int(mask.sum())

log("\n  Use-case keyword frequency in repo descriptions:")
for kw, cnt in sorted(use_case_counts.items(), key=lambda x: -x[1]):
    log(f"    {kw:<15s} {cnt:>4d}")

top3_usecases = sorted(use_case_counts, key=use_case_counts.get, reverse=True)[:3]


# ���═══════════════════════════════════════════════════���══════════════════
# 5. ISSUE SENTIMENT AND VOLUME
# ══��════════════════════════════════════════════════════════════════════
log("\n" + "=" * 60)
log("5. ISSUE SENTIMENT AND VOLUME")
log("=" * 60)

issues = pd.read_csv(DATA_ISSUES, low_memory=False)
issues["created_at"] = pd.to_datetime(issues["created_at"], errors="coerce", utc=True)
issues["title"] = issues["title"].fillna("")
issues["body"] = issues["body"].fillna("")

log(f"  Total issues: {len(issues)}")
log(f"  Computing TextBlob sentiment on issue title+body...")

issues["combined"] = issues["title"] + " " + issues["body"].str[:500]
issues["sentiment"] = issues["combined"].apply(lambda t: TextBlob(str(t)).sentiment.polarity)

log(f"  Mean issue sentiment: {issues['sentiment'].mean():.4f}")

# Monthly issue volume
issues["year_month"] = issues["created_at"].dt.to_period("M")
issue_monthly = issues.groupby("year_month").size().reset_index(name="issue_count")
issue_monthly["month_ts"] = issue_monthly["year_month"].apply(lambda p: p.start_time.tz_localize("UTC"))

# Compare to star growth rate
all_star_monthly = stars.set_index("starred_at").resample("MS").size().reset_index(name="new_stars")
all_star_monthly.columns = ["month_ts", "new_stars"]

merged_growth = pd.merge(
    issue_monthly[["month_ts", "issue_count"]],
    all_star_monthly,
    on="month_ts", how="inner"
)
if len(merged_growth) > 3:
    # Growth rates as ratio of last 3 months vs first 3 months
    first_issues = merged_growth["issue_count"].iloc[:3].mean()
    last_issues = merged_growth["issue_count"].iloc[-3:].mean()
    first_stars = merged_growth["new_stars"].iloc[:3].mean()
    last_stars = merged_growth["new_stars"].iloc[-3:].mean()

    issue_growth = last_issues / first_issues if first_issues > 0 else float("inf")
    star_growth = last_stars / first_stars if first_stars > 0 else float("inf")

    log(f"  Issue volume growth (last/first 3 months): {issue_growth:.1f}x")
    log(f"  Star velocity growth (last/first 3 months): {star_growth:.1f}x")
    if issue_growth > star_growth:
        log("  -> Issues growing FASTER than stars = engagement deepening")
    else:
        log("  -> Issues growing SLOWER than stars")

# Top 10 most common words in issue titles
all_words = []
for title in issues["title"]:
    words = re.findall(r"[a-z]+", str(title).lower())
    all_words.extend(w for w in words if w not in STOPWORDS and len(w) > 2)

word_counts = Counter(all_words).most_common(10)
log("\n  Top 10 keywords in issue titles:")
for word, cnt in word_counts:
    log(f"    {word:<20s} {cnt:>4d}")


# ═══════════════════════════════════════════════════════════════════════
# 6. SHOW HN RATIO OVER TIME
# ════���═════════════════════════════════════════════════════���════════════
log("\n" + "=" * 60)
log("6. SHOW HN RATIO OVER TIME")
log("=" * 60)

hn = pd.read_csv(DATA_HN, low_memory=False)
hn["created_at"] = pd.to_datetime(hn["created_at"], errors="coerce", utc=True)
hn["year_month"] = hn["created_at"].dt.to_period("M")

hn_monthly = hn.groupby("year_month").agg(
    total=("story_type", "size"),
    show_hn=("story_type", lambda x: (x == "show_hn").sum()),
).reset_index()
hn_monthly["show_ratio"] = hn_monthly["show_hn"] / hn_monthly["total"]
hn_monthly["month_ts"] = hn_monthly["year_month"].apply(lambda p: p.start_time)
hn_monthly = hn_monthly[hn_monthly["total"] >= 3].sort_values("month_ts")

earliest_show = hn_monthly.iloc[0]
latest_show = hn_monthly.iloc[-1]

log(f"  Earliest month ({earliest_show['year_month']}): "
    f"show_ratio={earliest_show['show_ratio']:.1%} "
    f"({earliest_show['show_hn']:.0f}/{earliest_show['total']:.0f})")
log(f"  Latest month  ({latest_show['year_month']}):  "
    f"show_ratio={latest_show['show_ratio']:.1%} "
    f"({latest_show['show_hn']:.0f}/{latest_show['total']:.0f})")

if latest_show["show_ratio"] > earliest_show["show_ratio"]:
    log("  -> Show HN ratio INCREASING: more builders relative to evaluators")
else:
    log("  -> Show HN ratio DECREASING: more evaluators relative to builders")

fig, ax = plt.subplots(figsize=(12, 5))
ax.plot(hn_monthly["month_ts"], hn_monthly["show_ratio"],
        color="#FF6600", linewidth=2, marker="o", markersize=4)
ax.fill_between(hn_monthly["month_ts"], 0, hn_monthly["show_ratio"],
                alpha=0.1, color="#FF6600")
add_event_lines(ax)
ax.set_title("Show HN / Total Stories Ratio Over Time", fontsize=13, fontweight="bold")
ax.set_xlabel("Month")
ax.set_ylabel("Show HN Ratio")
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
fig.savefig(CHART_DIR / "05_show_hn_ratio.png", dpi=150)
plt.close(fig)
log(f"  Saved {CHART_DIR / '05_show_hn_ratio.png'}")


# ═══════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════��═══════════════════════════════════════════════════
log("\n" + "=" * 60)
log("SUMMARY")
log("=" * 60)

log("\n  Stars per repo & growth:")
for repo, grp in stars.groupby("repo_name"):
    total = len(grp)
    months_span = max((grp["starred_at"].max() - grp["starred_at"].min()).days / 30, 1)
    log(f"    {repo}: {total:,} stars, {total/months_span:.0f}/month")

log("\n  Peak star velocity week per repo:")
for repo, (dt, cnt) in peak_velocity.items():
    log(f"    {repo}: {dt.strftime('%Y-%m')} ({cnt} stars)")

if not np.isnan(avg_lag):
    log(f"\n  Avg lag Reddit/HN spike -> GitHub star spike: {avg_lag:.1f} days")
else:
    log(f"\n  Avg lag: N/A")

log(f"\n  Cookbook/SDK ratio trend: {ratio_trend}")
log(f"\n  Top 3 use-case clusters: {', '.join(top3_usecases)}")
log(f"\n  Most common issue keywords: {', '.join(w for w, _ in word_counts[:5])}")
log(f"\n  Show HN ratio: {earliest_show['year_month']}={earliest_show['show_ratio']:.1%}"
    f" -> {latest_show['year_month']}={latest_show['show_ratio']:.1%}")

# ── save report ─────────────��──────────────────────────────────────────
report_path = REPORT_DIR / "05_developer_findings.txt"
report_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
log(f"\nReport saved to {report_path}")
