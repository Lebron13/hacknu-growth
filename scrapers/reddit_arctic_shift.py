#!/usr/bin/env python3
"""Reddit scraper using Arctic Shift public API (no auth required).

API: https://arctic-shift.photon-reddit.com/api
- Requires subreddit or author param (no global text-only search)
- Sort: asc/desc by created_utc only; client-side sort by score
- Pagination via before/after timestamps
- Max limit: 100 per request
"""

import csv
import logging
import os
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

import requests

BASE_URL = "https://arctic-shift.photon-reddit.com/api"
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")
ERROR_LOG = os.path.join(DATA_DIR, "arctic_shift_errors.log")
POSTS_CSV = os.path.join(DATA_DIR, "reddit_posts.csv")
COMMENTS_CSV = os.path.join(DATA_DIR, "reddit_comments.csv")

REQUEST_DELAY = 0.5
MAX_RETRIES = 3
RETRY_BACKOFF = 2

# For Step 1: search Claude mentions across broad subreddits
# Since the API requires subreddit param, we search title across all target subs
TITLE_QUERIES = ["Claude Anthropic", "Claude AI", "claude.ai"]

SUBREDDIT_TIERS = {
    "AI native": [
        "ClaudeAI", "ChatGPT", "OpenAI", "artificial",
        "MachineLearning", "LocalLLaMA", "singularity",
    ],
    "Developer": [
        "programming", "webdev", "Python",
        "cscareerquestions", "softwareengineering",
    ],
    "Professional": [
        "productivity", "Entrepreneur",
        "startups", "technology", "todayilearned",
    ],
}

ALL_SUBREDDITS = []
for subs in SUBREDDIT_TIERS.values():
    ALL_SUBREDDITS.extend(subs)

POST_FIELDS = [
    "post_id", "title", "selftext", "subreddit", "score",
    "upvote_ratio", "num_comments", "created_utc",
    "post_type", "link_flair_text", "crosspost_parent_subreddit",
    "total_awards_received", "author", "author_flair_text",
]

COMMENT_FIELDS = [
    "comment_id", "post_id", "body", "score", "author",
    "created_utc", "depth", "is_submitter",
]

os.makedirs(DATA_DIR, exist_ok=True)
error_logger = logging.getLogger("arctic_shift_errors")
error_logger.setLevel(logging.WARNING)
fh = logging.FileHandler(ERROR_LOG, mode="w")
fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
error_logger.addHandler(fh)

stats = {"errors": 0, "skipped_deleted": 0}


def api_get(endpoint, params=None):
    # type: (str, Optional[Dict]) -> Optional[Dict]
    """GET request with retry + rate limiting."""
    url = BASE_URL + endpoint
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            time.sleep(REQUEST_DELAY)
            resp = requests.get(url, params=params, timeout=30)
            if resp.status_code == 404:
                error_logger.warning("404 for %s params=%s", url, params)
                stats["errors"] += 1
                return None
            resp.raise_for_status()
            data = resp.json()
            if data.get("error"):
                error_logger.warning("API error for %s: %s", url, data["error"])
                stats["errors"] += 1
                return None
            return data
        except Exception as e:
            error_logger.warning("Attempt %d/%d failed for %s: %s", attempt, MAX_RETRIES, url, e)
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF * attempt)
            else:
                stats["errors"] += 1
                return None
    return None


def parse_utc(ts):
    # type: (object) -> str
    if ts is None:
        return ""
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
    except (ValueError, TypeError, OSError):
        return str(ts)


def extract_post(raw):
    # type: (dict) -> Optional[Dict]
    title = raw.get("title", "")
    if title in ("[deleted]", "[removed]"):
        stats["skipped_deleted"] += 1
        return None

    post_type = "self"
    if raw.get("is_video"):
        post_type = "video"
    elif raw.get("post_hint") == "image":
        post_type = "image"
    elif raw.get("is_self") is False:
        post_type = "link"

    crosspost_sub = ""
    cp_list = raw.get("crosspost_parent_list")
    if cp_list and isinstance(cp_list, list) and len(cp_list) > 0:
        crosspost_sub = cp_list[0].get("subreddit", "")

    return {
        "post_id": raw.get("id", ""),
        "title": title,
        "selftext": (raw.get("selftext") or "")[:5000],
        "subreddit": raw.get("subreddit", ""),
        "score": raw.get("score", 0),
        "upvote_ratio": raw.get("upvote_ratio", 0),
        "num_comments": raw.get("num_comments", 0),
        "created_utc": parse_utc(raw.get("created_utc")),
        "post_type": post_type,
        "link_flair_text": raw.get("link_flair_text") or "",
        "crosspost_parent_subreddit": crosspost_sub,
        "total_awards_received": raw.get("total_awards_received", 0),
        "author": raw.get("author", ""),
        "author_flair_text": raw.get("author_flair_text") or "",
    }


def fetch_posts_paginated(params, max_pages=20):
    # type: (dict, int) -> List[Dict]
    """Fetch posts with pagination via 'before' until < 10 results."""
    all_posts = []
    current_params = dict(params)
    current_params.setdefault("limit", 100)
    current_params["sort"] = "desc"

    for page in range(max_pages):
        data = api_get("/posts/search", current_params)
        if data is None:
            break
        items = data.get("data")
        if not items or not isinstance(items, list):
            break
        for raw in items:
            post = extract_post(raw)
            if post:
                all_posts.append(post)
        if len(items) < 10:
            break
        # Paginate backwards in time
        oldest_ts = items[-1].get("created_utc")
        if not oldest_ts:
            break
        current_params["before"] = oldest_ts
        print("    ...page %d, %d posts so far" % (page + 2, len(all_posts)))
    return all_posts


def fetch_comments_for_post(post_id):
    # type: (str) -> List[Dict]
    data = api_get("/comments/search", {"link_id": post_id, "limit": 100, "sort": "desc"})
    if data is None:
        return []
    items = data.get("data")
    if not items or not isinstance(items, list):
        return []
    comments = []
    for raw in items:
        comments.append({
            "comment_id": raw.get("id", ""),
            "post_id": post_id,
            "body": (raw.get("body") or "")[:5000],
            "score": raw.get("score", 0),
            "author": raw.get("author", ""),
            "created_utc": parse_utc(raw.get("created_utc")),
            "depth": raw.get("depth", 0),
            "is_submitter": raw.get("is_submitter", False),
        })
    # Sort by score descending, take top 10
    comments.sort(key=lambda c: c["score"], reverse=True)
    return comments[:10]


def main():
    all_posts = {}  # type: Dict[str, dict]
    sub_to_tier = {}  # type: Dict[str, str]
    for tier, subs in SUBREDDIT_TIERS.items():
        for sub in subs:
            sub_to_tier[sub.lower()] = tier

    # --- Step 1: Cross-subreddit keyword searches ---
    print("=== Step 1: Cross-subreddit keyword searches ===")
    for query in TITLE_QUERIES:
        print("\nTitle search: '%s'" % query)
        for sub in ALL_SUBREDDITS:
            posts = fetch_posts_paginated({"subreddit": sub, "title": query, "limit": 100})
            new = 0
            for p in posts:
                if p["post_id"] not in all_posts:
                    all_posts[p["post_id"]] = p
                    new += 1
            if new > 0:
                print("  r/%-25s %3d new posts" % (sub, new))

    print("\nAfter Step 1: %d unique posts" % len(all_posts))

    # --- Step 2: Per-subreddit top Claude posts ---
    print("\n=== Step 2: Per-subreddit 'Claude' search ===")
    for tier, subs in SUBREDDIT_TIERS.items():
        print("\n--- %s ---" % tier)
        for sub in subs:
            posts = fetch_posts_paginated({"subreddit": sub, "title": "Claude", "limit": 100})
            new = 0
            for p in posts:
                if p["post_id"] not in all_posts:
                    all_posts[p["post_id"]] = p
                    new += 1
            total_sub = sum(1 for p in all_posts.values() if p["subreddit"].lower() == sub.lower())
            print("  r/%-25s %3d new (%d total)" % (sub, new, total_sub))

    # Sort by score descending
    posts_list = sorted(all_posts.values(), key=lambda p: p.get("score", 0), reverse=True)

    # Write posts CSV
    with open(POSTS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=POST_FIELDS)
        writer.writeheader()
        writer.writerows(posts_list)
    print("\nWrote %d posts to %s" % (len(posts_list), POSTS_CSV))

    # --- Step 3: Fetch comments for top 100 posts by score ---
    print("\n=== Step 3: Fetching comments for top 100 posts ===")
    top_posts = posts_list[:100]
    all_comments = []
    for i, post in enumerate(top_posts, 1):
        pid = post["post_id"]
        if i % 10 == 1 or i <= 5:
            print("  [%d/100] %s (score=%s) r/%s" % (i, pid, post["score"], post["subreddit"]))
        comments = fetch_comments_for_post(pid)
        all_comments.extend(comments)

    with open(COMMENTS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COMMENT_FIELDS)
        writer.writeheader()
        writer.writerows(all_comments)
    print("Wrote %d comments to %s" % (len(all_comments), COMMENTS_CSV))

    # --- Summary ---
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)

    tier_counts = {"AI native": 0, "Developer": 0, "Professional": 0, "Other": 0}
    for p in posts_list:
        tier = sub_to_tier.get(p["subreddit"].lower(), "Other")
        tier_counts[tier] += 1

    for tier, count in sorted(tier_counts.items(), key=lambda x: -x[1]):
        if count > 0:
            print("  %-15s %d posts" % (tier, count))

    print("  Total posts:   %d" % len(posts_list))
    print("  Total comments: %d" % len(all_comments))

    dates = [p["created_utc"] for p in posts_list if p["created_utc"]]
    if dates:
        print("  Date range:    %s to %s" % (min(dates), max(dates)))

    print("  Skipped deleted/removed: %d" % stats["skipped_deleted"])
    print("  Errors:        %d" % stats["errors"])
    print("=" * 60)


if __name__ == "__main__":
    main()
