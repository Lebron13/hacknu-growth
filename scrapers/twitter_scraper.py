#!/usr/bin/env python3
"""Twitter/X scraper using free Basic tier API for influencer mapping."""

import csv
import os
import sys
import time
from typing import Dict, List, Optional

import requests
from dotenv import load_dotenv

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
load_dotenv(ENV_PATH)
BEARER_TOKEN = os.getenv("TWITTER_BEARER_TOKEN")
if not BEARER_TOKEN:
    raise SystemExit("TWITTER_BEARER_TOKEN not found in %s" % ENV_PATH)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")
OUTPUT_CSV = os.path.join(DATA_DIR, "twitter_influencers.csv")

SEARCH_URL = "https://api.twitter.com/2/tweets/search/recent"
REQUEST_DELAY = 16  # Free tier: 1 request per 15s
MAX_REQUESTS = 5

QUERIES = [
    "(Claude AI OR Anthropic) -is:retweet lang:en",
    "(claude.ai OR Claude API) -is:retweet lang:en",
]

FIELDS = [
    "tweet_id", "text", "created_at",
    "like_count", "retweet_count", "reply_count", "impression_count",
    "author_id", "username", "follower_count", "verified",
    "influencer_tier", "search_query",
]

os.makedirs(DATA_DIR, exist_ok=True)


def log(msg):
    print(msg)
    sys.stdout.flush()


def classify_tier(followers):
    # type: (Optional[int]) -> str
    if followers is None:
        return "micro"
    if followers > 1_000_000:
        return "mega"
    if followers > 100_000:
        return "macro"
    if followers > 10_000:
        return "mid"
    return "micro"


def search_tweets(query, requests_left):
    # type: (str, int) -> tuple
    """Search tweets, respecting rate limits. Returns (tweets, requests_used)."""
    headers = {"Authorization": "Bearer " + BEARER_TOKEN}
    params = {
        "query": query,
        "max_results": 100,
        "tweet.fields": "created_at,public_metrics,author_id",
        "user.fields": "username,public_metrics,verified",
        "expansions": "author_id",
    }

    all_tweets = []
    users = {}  # type: Dict[str, dict]
    used = 0
    next_token = None

    while used < requests_left:
        if next_token:
            params["next_token"] = next_token
        elif "next_token" in params:
            del params["next_token"]

        log("  Request %d (waiting %ds for rate limit)..." % (used + 1, REQUEST_DELAY))
        time.sleep(REQUEST_DELAY)

        try:
            resp = requests.get(SEARCH_URL, headers=headers, params=params, timeout=30)
        except requests.exceptions.RequestException as e:
            log("  Request failed: %s" % e)
            break

        used += 1

        if resp.status_code == 429:
            log("  Rate limited (429) — stopping immediately")
            break

        if resp.status_code != 200:
            log("  HTTP %d: %s" % (resp.status_code, resp.text[:200]))
            break

        data = resp.json()

        # Build user lookup from includes
        for user in data.get("includes", {}).get("users", []):
            uid = user.get("id", "")
            pm = user.get("public_metrics", {})
            users[uid] = {
                "username": user.get("username", ""),
                "follower_count": pm.get("followers_count"),
                "verified": user.get("verified", False),
            }

        # Process tweets
        tweets = data.get("data", [])
        for tweet in tweets:
            pm = tweet.get("public_metrics", {})
            aid = tweet.get("author_id", "")
            user_info = users.get(aid, {})
            fc = user_info.get("follower_count")

            all_tweets.append({
                "tweet_id": tweet.get("id", ""),
                "text": (tweet.get("text") or "")[:500],
                "created_at": tweet.get("created_at", ""),
                "like_count": pm.get("like_count", 0),
                "retweet_count": pm.get("retweet_count", 0),
                "reply_count": pm.get("reply_count", 0),
                "impression_count": pm.get("impression_count"),
                "author_id": aid,
                "username": user_info.get("username", ""),
                "follower_count": fc,
                "verified": user_info.get("verified", False),
                "influencer_tier": classify_tier(fc),
                "search_query": query,
            })

        log("    Got %d tweets (total: %d)" % (len(tweets), len(all_tweets)))

        next_token = data.get("meta", {}).get("next_token")
        if not next_token:
            break

    return all_tweets, used


def main():
    all_tweets = []
    requests_remaining = MAX_REQUESTS

    log("=== Twitter Influencer Mapping ===")
    log("  Max requests: %d" % MAX_REQUESTS)
    log("  Delay between requests: %ds" % REQUEST_DELAY)

    for query in QUERIES:
        if requests_remaining <= 0:
            log("\n  Request budget exhausted, skipping remaining queries")
            break

        log("\nQuery: %s" % query)
        tweets, used = search_tweets(query, requests_remaining)
        all_tweets.extend(tweets)
        requests_remaining -= used
        log("  Used %d requests, %d remaining" % (used, requests_remaining))

    # Deduplicate by tweet_id, keeping first occurrence
    seen = set()
    unique_tweets = []
    for t in all_tweets:
        tid = t["tweet_id"]
        if tid not in seen:
            seen.add(tid)
            unique_tweets.append(t)

    # Sort by follower count descending for influencer ranking
    unique_tweets.sort(key=lambda t: t.get("follower_count") or 0, reverse=True)

    # Write CSV
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(unique_tweets)
    log("\nWrote %d tweets to %s" % (len(unique_tweets), OUTPUT_CSV))

    # Summary
    log("\n" + "=" * 60)
    log("SUMMARY")
    log("=" * 60)
    log("  Total tweets:    %d" % len(unique_tweets))

    authors = set(t["username"] for t in unique_tweets if t.get("username"))
    log("  Unique authors:  %d" % len(authors))

    tier_counts = {}  # type: Dict[str, int]
    for t in unique_tweets:
        tier = t.get("influencer_tier", "micro")
        tier_counts[tier] = tier_counts.get(tier, 0) + 1

    log("  By influencer tier:")
    for tier in ["mega", "macro", "mid", "micro"]:
        count = tier_counts.get(tier, 0)
        if count > 0:
            log("    %-8s %d tweets" % (tier, count))

    log("  Requests used:   %d / %d" % (MAX_REQUESTS - requests_remaining, MAX_REQUESTS))
    log("=" * 60)


if __name__ == "__main__":
    main()
