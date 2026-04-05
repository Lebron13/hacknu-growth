#!/usr/bin/env python3
"""Process raw CSVs into unified event table with sentiment and topic flags."""

import csv
import os
import re
import sys
from typing import Dict, List, Optional

from textblob import TextBlob

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
PROC_DIR = os.path.join(BASE_DIR, "data", "processed")
OUTPUT_CSV = os.path.join(PROC_DIR, "unified_events.csv")

os.makedirs(PROC_DIR, exist_ok=True)

CROSSOVER_SUBS = {
    "programming", "webdev", "python", "cscareerquestions",
    "softwareengineering", "productivity", "entrepreneur",
    "startups", "technology", "todayilearned",
}

PLATFORM_WEIGHTS = {
    "reddit": 1.0,
    "hackernews": 1.3,
    "github": 1.5,
    "youtube": 0.8,
    "g2": 1.4,
}

TOPIC_KEYWORDS = {
    "topic_coding": [
        "code", "coding", "programming", "python", "javascript",
        "api", "github", "developer", "engineer",
    ],
    "topic_writing": [
        "writing", "essay", "content", "blog", "copywriting",
    ],
    "topic_switching": [
        "switched", "switch", "moved from", "instead of",
        "better than", "used to use",
    ],
    "topic_enterprise": [
        "enterprise", "company", "team", "business", "production",
        "workflow", "professional",
    ],
    "topic_complaint": [
        "worse", "bad", "problem", "issue", "bug", "broken",
        "disappointing", "refused", "slow",
    ],
    "topic_praise": [
        "amazing", "incredible", "best", "love", "perfect",
        "excellent", "outperforms",
    ],
}

OUTPUT_FIELDS = [
    "event_id", "source_platform", "content_type", "created_at",
    "raw_text", "reach_estimate", "engagement_score",
    "is_crossover", "crosspost_flag", "views_per_subscriber",
    "topic_coding", "topic_writing", "topic_switching",
    "topic_enterprise", "topic_complaint", "topic_praise",
    "sentiment_score",
]


def log(msg):
    print(msg)
    sys.stdout.flush()


def safe_float(val, default=0.0):
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def read_csv(filename):
    # type: (str) -> List[Dict]
    path = os.path.join(RAW_DIR, filename)
    if not os.path.exists(path):
        log("  Skipping %s (not found)" % filename)
        return []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    log("  Loaded %s: %d rows" % (filename, len(rows)))
    return rows


def check_topics(text):
    # type: (str) -> Dict[str, bool]
    lower = text.lower()
    flags = {}
    for topic, keywords in TOPIC_KEYWORDS.items():
        flags[topic] = any(kw in lower for kw in keywords)
    return flags


def get_sentiment(text):
    # type: (str) -> float
    if not text or not text.strip():
        return 0.0
    # Truncate to avoid slow processing on very long texts
    snippet = text[:1000]
    try:
        return round(TextBlob(snippet).sentiment.polarity, 4)
    except Exception:
        return 0.0


def minmax_normalize(events, key="engagement_score"):
    # type: (List[Dict], str) -> None
    """In-place min-max normalization of a field to 0-1."""
    vals = [safe_float(e.get(key)) for e in events]
    if not vals:
        return
    lo, hi = min(vals), max(vals)
    rng = hi - lo
    for e in events:
        v = safe_float(e.get(key))
        e[key] = ((v - lo) / rng) if rng > 0 else 0.0


# ── Source mappers ───────────────────────────────────────────

def map_reddit(rows):
    # type: (List[Dict]) -> List[Dict]
    events = []
    for r in rows:
        title = r.get("title", "")
        selftext = r.get("selftext", "")
        raw_text = (title + " " + selftext).strip()
        score = safe_float(r.get("score"), 0)
        ratio = safe_float(r.get("upvote_ratio"), 0)
        sub = (r.get("subreddit") or "").lower()
        cps = r.get("crosspost_parent_subreddit") or ""

        events.append({
            "event_id": "reddit_" + (r.get("post_id") or ""),
            "source_platform": "reddit",
            "content_type": "post",
            "created_at": r.get("created_utc", ""),
            "raw_text": raw_text,
            "reach_estimate": score,
            "engagement_score": score * ratio,
            "is_crossover": sub in CROSSOVER_SUBS,
            "crosspost_flag": bool(cps),
            "views_per_subscriber": "",
        })
    return events


def map_hn(rows):
    # type: (List[Dict]) -> List[Dict]
    events = []
    for r in rows:
        pts = safe_float(r.get("points"), 0)
        events.append({
            "event_id": "hn_" + (r.get("objectID") or ""),
            "source_platform": "hackernews",
            "content_type": r.get("story_type", "standard"),
            "created_at": r.get("created_at", ""),
            "raw_text": r.get("title", ""),
            "reach_estimate": pts,
            "engagement_score": pts,
            "is_crossover": False,
            "crosspost_flag": False,
            "views_per_subscriber": "",
        })
    return events


def map_github_stars(rows):
    # type: (List[Dict]) -> List[Dict]
    events = []
    for i, r in enumerate(rows):
        repo = r.get("repo_name", "")
        events.append({
            "event_id": "github_star_%s_%d" % (repo.replace("/", "_"), i),
            "source_platform": "github",
            "content_type": "star_event",
            "created_at": r.get("starred_at", ""),
            "raw_text": repo,
            "reach_estimate": 1,
            "engagement_score": 1,
            "is_crossover": False,
            "crosspost_flag": False,
            "views_per_subscriber": "",
        })
    return events


def map_youtube(rows):
    # type: (List[Dict]) -> List[Dict]
    events = []
    for r in rows:
        title = r.get("title", "")
        desc = r.get("description", "")
        raw_text = (title + " " + desc).strip()
        events.append({
            "event_id": "youtube_" + (r.get("video_id") or ""),
            "source_platform": "youtube",
            "content_type": "video",
            "created_at": r.get("published_at", ""),
            "raw_text": raw_text,
            "reach_estimate": safe_float(r.get("view_count"), 0),
            "engagement_score": safe_float(r.get("engagement_rate"), 0),
            "is_crossover": False,
            "crosspost_flag": False,
            "views_per_subscriber": r.get("views_per_subscriber", ""),
        })
    return events


def map_g2(rows):
    # type: (List[Dict]) -> List[Dict]
    events = []
    for i, r in enumerate(rows):
        pros = r.get("pros_text", "")
        cons = r.get("cons_text", "")
        raw_text = (pros + " " + cons).strip()
        rating = safe_float(r.get("star_rating"), 0)
        events.append({
            "event_id": "g2_%d" % i,
            "source_platform": "g2",
            "content_type": "review",
            "created_at": r.get("review_date", ""),
            "raw_text": raw_text,
            "reach_estimate": 1,
            "engagement_score": rating / 5.0 if rating else 0.0,
            "is_crossover": False,
            "crosspost_flag": False,
            "views_per_subscriber": "",
        })
    return events


# ── Main ────────────────────────────────────────────────────

def main():
    log("=== Loading raw data ===")
    reddit_rows = read_csv("reddit_posts.csv")
    hn_rows = read_csv("hn_stories.csv")
    github_rows = read_csv("github_star_timeline.csv")
    youtube_rows = read_csv("youtube_videos.csv")
    g2_rows = read_csv("g2_reviews.csv")

    log("\n=== Mapping to unified schema ===")
    platform_events = {}  # type: Dict[str, List[Dict]]

    if reddit_rows:
        platform_events["reddit"] = map_reddit(reddit_rows)
        log("  reddit: %d events" % len(platform_events["reddit"]))
    if hn_rows:
        platform_events["hackernews"] = map_hn(hn_rows)
        log("  hackernews: %d events" % len(platform_events["hackernews"]))
    if github_rows:
        platform_events["github"] = map_github_stars(github_rows)
        log("  github: %d events" % len(platform_events["github"]))
    if youtube_rows:
        platform_events["youtube"] = map_youtube(youtube_rows)
        log("  youtube: %d events" % len(platform_events["youtube"]))
    if g2_rows:
        platform_events["g2"] = map_g2(g2_rows)
        log("  g2: %d events" % len(platform_events["g2"]))

    # Normalize engagement_score within each platform, then apply weights
    log("\n=== Normalizing engagement scores ===")
    for platform, events in platform_events.items():
        minmax_normalize(events, "engagement_score")
        weight = PLATFORM_WEIGHTS.get(platform, 1.0)
        for e in events:
            e["engagement_score"] = round(e["engagement_score"] * weight, 6)
        log("  %s: normalized and weighted (x%.1f)" % (platform, weight))

    # Merge all events
    all_events = []
    for events in platform_events.values():
        all_events.extend(events)
    log("\n  Total events before enrichment: %d" % len(all_events))

    # Topic flags and sentiment
    log("\n=== Adding topic flags and sentiment ===")
    total = len(all_events)
    for i, event in enumerate(all_events):
        raw = event.get("raw_text", "")

        # Topic flags
        topics = check_topics(raw)
        event.update(topics)

        # Sentiment
        event["sentiment_score"] = get_sentiment(raw)

        if (i + 1) % 5000 == 0 or i + 1 == total:
            log("  Processed %d / %d" % (i + 1, total))

    # Sort by created_at
    all_events.sort(key=lambda e: e.get("created_at") or "")

    # Write output
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(all_events)
    log("\nWrote %d events to %s" % (len(all_events), OUTPUT_CSV))

    # ── Summary ──
    log("\n" + "=" * 60)
    log("SUMMARY")
    log("=" * 60)
    log("  Total rows: %d" % len(all_events))

    # Platform breakdown
    plat_counts = {}  # type: Dict[str, int]
    plat_sentiment = {}  # type: Dict[str, List[float]]
    for e in all_events:
        p = e["source_platform"]
        plat_counts[p] = plat_counts.get(p, 0) + 1
        if p not in plat_sentiment:
            plat_sentiment[p] = []
        plat_sentiment[p].append(e["sentiment_score"])

    log("\n  Platform breakdown:")
    for p, c in sorted(plat_counts.items(), key=lambda x: -x[1]):
        log("    %-12s %6d rows" % (p, c))

    # Date range
    dates = [e["created_at"] for e in all_events if e.get("created_at")]
    if dates:
        log("\n  Date range: %s to %s" % (min(dates), max(dates)))

    # Average sentiment per platform
    log("\n  Average sentiment per platform:")
    for p in sorted(plat_sentiment.keys()):
        vals = plat_sentiment[p]
        avg = sum(vals) / len(vals) if vals else 0
        log("    %-12s %.4f" % (p, avg))

    # Topic flag percentages
    log("\n  Topic flag coverage:")
    for topic in TOPIC_KEYWORDS:
        count = sum(1 for e in all_events if e.get(topic))
        pct = 100.0 * count / len(all_events) if all_events else 0
        log("    %-20s %5d (%5.1f%%)" % (topic, count, pct))

    log("=" * 60)


if __name__ == "__main__":
    main()
