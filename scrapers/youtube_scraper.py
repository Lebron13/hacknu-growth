#!/usr/bin/env python3
"""YouTube scraper using Data API v3 with quota tracking."""

import csv
import os
import re
import sys
import time
from typing import Dict, List, Optional

from dotenv import load_dotenv
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
load_dotenv(ENV_PATH)
API_KEY = os.getenv("YOUTUBE_API_KEY")
if not API_KEY:
    raise SystemExit("YOUTUBE_API_KEY not found in %s" % ENV_PATH)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")
VIDEOS_CSV = os.path.join(DATA_DIR, "youtube_videos.csv")
COMMENTS_CSV = os.path.join(DATA_DIR, "youtube_comments.csv")

QUOTA_LIMIT = 10000
QUOTA_SAFETY = 500

SEARCHES = [
    ("Claude AI tutorial", "tutorial"),
    ("Claude vs ChatGPT", "comparison"),
    ("Claude AI review", "review"),
    ("Claude AI coding", "use_case"),
    ("Anthropic Claude update", "news"),
    ("Claude AI problems", "critique"),
]

VIDEO_FIELDS = [
    "video_id", "title", "channel_id", "channel_name", "published_at",
    "description", "tags", "view_count", "like_count", "comment_count",
    "duration_seconds", "intents", "engagement_rate", "comment_rate",
    "subscriber_count", "views_per_subscriber",
]
COMMENT_FIELDS = [
    "comment_id", "video_id", "text_display", "like_count",
    "author_channel_id", "published_at", "reply_count",
]

os.makedirs(DATA_DIR, exist_ok=True)

quota_used = 0


def use_quota(units, label=""):
    # type: (int, str) -> bool
    """Track quota. Returns False if we should stop."""
    global quota_used
    quota_used += units
    remaining = QUOTA_LIMIT - quota_used
    if label:
        log("    [Quota] +%d (%s) = %d used, %d remaining" % (units, label, quota_used, remaining))
    return remaining >= QUOTA_SAFETY


def log(msg):
    # type: (str) -> None
    print(msg)
    sys.stdout.flush()


def safe_int(val):
    # type: (object) -> Optional[int]
    if val is None:
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def parse_duration(iso):
    # type: (str) -> Optional[int]
    """Convert ISO 8601 duration (PT4M13S) to total seconds."""
    if not iso:
        return None
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    if not m:
        return None
    h = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    s = int(m.group(3) or 0)
    return h * 3600 + mins * 60 + s


def safe_div(a, b):
    # type: (object, object) -> Optional[float]
    try:
        a_f, b_f = float(a), float(b)
        if b_f == 0:
            return None
        return round(a_f / b_f, 8)
    except (TypeError, ValueError):
        return None


# ── Search ───────────────────────────────────────────────────

def search_videos(youtube, query, intent, max_results=50):
    # type: (object, str, str, int) -> List[Dict]
    """Search for videos, paginate with pageToken."""
    global quota_used
    results = []
    page_token = None
    fetched = 0

    while fetched < max_results:
        remaining = QUOTA_LIMIT - quota_used
        if remaining < QUOTA_SAFETY:
            log("    Stopping search — quota low (%d remaining)" % remaining)
            break

        batch = min(50, max_results - fetched)
        try:
            req = youtube.search().list(
                part="snippet",
                q=query,
                type="video",
                maxResults=batch,
                order="relevance",
                pageToken=page_token,
            )
            resp = req.execute()
        except HttpError as e:
            log("    Search error: %s" % e)
            break

        if not use_quota(100, "search '%s'" % query):
            log("    Quota safety reached, stopping searches")
            break

        items = resp.get("items", [])
        for item in items:
            snippet = item.get("snippet", {})
            results.append({
                "video_id": item.get("id", {}).get("videoId", ""),
                "title": snippet.get("title", ""),
                "channel_id": snippet.get("channelId", ""),
                "channel_name": snippet.get("channelTitle", ""),
                "published_at": snippet.get("publishedAt", ""),
                "description": (snippet.get("description") or "")[:300],
                "intent": intent,
            })

        fetched += len(items)
        page_token = resp.get("nextPageToken")
        if not page_token or len(items) == 0:
            break

    return results


# ── Video details (statistics + contentDetails) ──────────────

def fetch_video_details(youtube, video_ids):
    # type: (object, List[str]) -> Dict[str, dict]
    """Batch fetch video stats and duration. 50 IDs per call."""
    details = {}  # type: Dict[str, dict]
    for i in range(0, len(video_ids), 50):
        remaining = QUOTA_LIMIT - quota_used
        if remaining < QUOTA_SAFETY:
            log("    Quota low, stopping video details")
            break

        batch = video_ids[i:i + 50]
        try:
            resp = youtube.videos().list(
                part="statistics,contentDetails,snippet",
                id=",".join(batch),
            ).execute()
        except HttpError as e:
            log("    Video details error: %s" % e)
            continue

        if not use_quota(1, "videos.list batch %d-%d" % (i, i + len(batch))):
            pass  # still process this batch

        for item in resp.get("items", []):
            vid = item["id"]
            stats = item.get("statistics", {})
            cd = item.get("contentDetails", {})
            snippet = item.get("snippet", {})
            details[vid] = {
                "view_count": safe_int(stats.get("viewCount")),
                "like_count": safe_int(stats.get("likeCount")),
                "comment_count": safe_int(stats.get("commentCount")),
                "duration_seconds": parse_duration(cd.get("duration", "")),
                "tags": ",".join(snippet.get("tags") or []),
            }

        if i > 0 and i % 200 == 0:
            log("    Fetched details for %d/%d videos" % (i + len(batch), len(video_ids)))

    return details


# ── Channel subscriber counts ────────────────────────────────

def fetch_channel_subs(youtube, channel_ids):
    # type: (object, List[str]) -> Dict[str, Optional[int]]
    """Batch fetch subscriber counts. 50 IDs per call."""
    subs = {}  # type: Dict[str, Optional[int]]
    unique_ids = list(set(channel_ids))
    for i in range(0, len(unique_ids), 50):
        remaining = QUOTA_LIMIT - quota_used
        if remaining < QUOTA_SAFETY:
            log("    Quota low, stopping channel details")
            break

        batch = unique_ids[i:i + 50]
        try:
            resp = youtube.channels().list(
                part="statistics",
                id=",".join(batch),
            ).execute()
        except HttpError as e:
            log("    Channel details error: %s" % e)
            continue

        if not use_quota(1, "channels.list batch %d-%d" % (i, i + len(batch))):
            pass

        for item in resp.get("items", []):
            cid = item["id"]
            stats = item.get("statistics", {})
            if stats.get("hiddenSubscriberCount"):
                subs[cid] = None
            else:
                subs[cid] = safe_int(stats.get("subscriberCount"))

    return subs


# ── Comments ─────────────────────────────────────────────────

def fetch_comments(youtube, video_id, max_comments=20):
    # type: (object, str, int) -> List[Dict]
    remaining = QUOTA_LIMIT - quota_used
    if remaining < QUOTA_SAFETY:
        return []

    try:
        resp = youtube.commentThreads().list(
            part="snippet",
            videoId=video_id,
            maxResults=max_comments,
            order="relevance",
            textFormat="plainText",
        ).execute()
    except HttpError as e:
        # Comments disabled or other error
        if "commentsDisabled" in str(e) or "disabled" in str(e).lower():
            return []
        log("    Comment error for %s: %s" % (video_id, e))
        return []

    use_quota(1, "commentThreads %s" % video_id)

    comments = []
    for item in resp.get("items", []):
        snippet = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
        comments.append({
            "comment_id": item.get("id", ""),
            "video_id": video_id,
            "text_display": (snippet.get("textDisplay") or "")[:2000],
            "like_count": safe_int(snippet.get("likeCount")),
            "author_channel_id": (snippet.get("authorChannelId") or {}).get("value", ""),
            "published_at": snippet.get("publishedAt", ""),
            "reply_count": item.get("snippet", {}).get("totalReplyCount", 0),
        })
    return comments


# ── Main ────────────────────────────────────────────────────

def main():
    youtube = build("youtube", "v3", developerKey=API_KEY)

    # ── Step 1: Search ──
    log("=== Step 1: Search videos ===")
    all_videos = {}  # type: Dict[str, dict]  # video_id -> video

    for query, intent in SEARCHES:
        log("\n  Search: '%s' (intent=%s)" % (query, intent))
        results = search_videos(youtube, query, intent)
        new = 0
        dup = 0
        for v in results:
            vid = v["video_id"]
            if not vid:
                continue
            if vid in all_videos:
                existing = all_videos[vid]["intents"]
                if intent not in existing:
                    all_videos[vid]["intents"] += "," + intent
                dup += 1
            else:
                v["intents"] = intent
                del v["intent"]
                all_videos[vid] = v
                new += 1
        log("    %d results, %d new, %d duplicates (total: %d)" % (
            len(results), new, dup, len(all_videos)))

        remaining = QUOTA_LIMIT - quota_used
        if remaining < QUOTA_SAFETY:
            log("  Quota safety reached, stopping searches")
            break

    # ── Step 2: Video details ──
    log("\n=== Step 2: Fetch video details ===")
    video_ids = list(all_videos.keys())
    details = fetch_video_details(youtube, video_ids)
    for vid, info in details.items():
        if vid in all_videos:
            all_videos[vid].update(info)

    # Fill missing fields
    for v in all_videos.values():
        v.setdefault("view_count", None)
        v.setdefault("like_count", None)
        v.setdefault("comment_count", None)
        v.setdefault("duration_seconds", None)
        v.setdefault("tags", "")
        v["engagement_rate"] = safe_div(v["like_count"], v["view_count"])
        v["comment_rate"] = safe_div(v["comment_count"], v["view_count"])

    # ── Step 3: Channel subscribers ──
    log("\n=== Step 3: Fetch channel subscriber counts ===")
    channel_ids = [v["channel_id"] for v in all_videos.values() if v.get("channel_id")]
    channel_subs = fetch_channel_subs(youtube, channel_ids)
    log("  Fetched stats for %d channels" % len(channel_subs))

    for v in all_videos.values():
        cid = v.get("channel_id", "")
        sub_count = channel_subs.get(cid)
        v["subscriber_count"] = sub_count
        v["views_per_subscriber"] = safe_div(v.get("view_count"), sub_count)

    # Sort by view_count descending
    videos_list = sorted(
        all_videos.values(),
        key=lambda v: v.get("view_count") or 0,
        reverse=True,
    )

    # Write videos CSV
    with open(VIDEOS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=VIDEO_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(videos_list)
    log("\nWrote %d videos to %s" % (len(videos_list), VIDEOS_CSV))

    # ── Step 4: Comments for top 50 videos ──
    log("\n=== Step 4: Fetch comments for top 50 videos ===")
    top_videos = videos_list[:50]
    all_comments = []
    for i, v in enumerate(top_videos, 1):
        vid = v["video_id"]
        views = v.get("view_count") or 0
        if i <= 5 or i % 10 == 1:
            log("  [%d/50] %s (views=%s) %s" % (i, vid, views, (v.get("title") or "")[:50]))
        comments = fetch_comments(youtube, vid)
        all_comments.extend(comments)
        remaining = QUOTA_LIMIT - quota_used
        if remaining < QUOTA_SAFETY:
            log("  Quota safety reached at video %d, stopping comments" % i)
            break

    with open(COMMENTS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COMMENT_FIELDS)
        writer.writeheader()
        writer.writerows(all_comments)
    log("Wrote %d comments to %s" % (len(all_comments), COMMENTS_CSV))

    # ── Summary ──
    log("\n" + "=" * 60)
    log("SUMMARY")
    log("=" * 60)
    log("  Total videos: %d" % len(videos_list))

    intent_counts = {}  # type: Dict[str, int]
    for v in videos_list:
        for intent in (v.get("intents") or "").split(","):
            intent = intent.strip()
            if intent:
                intent_counts[intent] = intent_counts.get(intent, 0) + 1
    log("  By intent:")
    for intent, count in sorted(intent_counts.items(), key=lambda x: -x[1]):
        log("    %-15s %d" % (intent, count))

    log("  Total comments: %d" % len(all_comments))
    log("  Quota used:     %d / %d" % (quota_used, QUOTA_LIMIT))
    log("=" * 60)


if __name__ == "__main__":
    main()
