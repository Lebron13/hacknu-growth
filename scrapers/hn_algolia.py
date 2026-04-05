#!/usr/bin/env python3
"""Hacker News scraper using Algolia API (no auth required)."""

import csv
import os
import time
from typing import Dict, List, Optional

import requests

BASE_URL = "https://hn.algolia.com/api/v1"
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")
STORIES_CSV = os.path.join(DATA_DIR, "hn_stories.csv")
COMMENTS_CSV = os.path.join(DATA_DIR, "hn_comments.csv")

REQUEST_DELAY = 0.5
MAX_RETRIES = 3
RETRY_DELAY = 2
MAX_RESULTS_PER_QUERY = 1000
HITS_PER_PAGE = 20

SEARCH_QUERIES = ["Claude Anthropic", "Anthropic", "Claude API", "claude.ai"]

STORY_FIELDS = [
    "objectID", "title", "url", "points", "num_comments",
    "created_at", "author", "story_type", "found_by_queries",
]
COMMENT_FIELDS = [
    "comment_id", "story_id", "text", "points", "author",
    "created_at", "parent_id", "depth",
]

os.makedirs(DATA_DIR, exist_ok=True)


def api_get(url, params=None):
    # type: (str, Optional[Dict]) -> Optional[Dict]
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            time.sleep(REQUEST_DELAY)
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.RequestException as e:
            print("    Attempt %d/%d failed: %s" % (attempt, MAX_RETRIES, e))
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)
            else:
                return None


def classify_story(title):
    # type: (str) -> str
    if not title:
        return "standard"
    if title.startswith("Show HN:"):
        return "show_hn"
    if title.startswith("Ask HN:"):
        return "ask_hn"
    return "standard"


def search_stories(query):
    # type: (str) -> List[Dict]
    stories = []
    page = 0
    max_pages = MAX_RESULTS_PER_QUERY // HITS_PER_PAGE

    while page < max_pages:
        data = api_get(
            BASE_URL + "/search",
            params={
                "query": query,
                "tags": "story",
                "hitsPerPage": HITS_PER_PAGE,
                "page": page,
            },
        )
        if data is None:
            break

        hits = data.get("hits", [])
        for hit in hits:
            stories.append({
                "objectID": hit.get("objectID"),
                "title": hit.get("title"),
                "url": hit.get("url"),
                "points": hit.get("points"),
                "num_comments": hit.get("num_comments"),
                "created_at": hit.get("created_at"),
                "author": hit.get("author"),
                "story_type": classify_story(hit.get("title", "")),
            })

        if len(hits) < HITS_PER_PAGE:
            break
        page += 1

    return stories


def fetch_comment_tree(story_id):
    # type: (str) -> List[Dict]
    data = api_get(BASE_URL + "/items/" + str(story_id))
    if data is None:
        return []

    comments = []

    def walk(node, depth):
        # type: (dict, int) -> None
        for child in node.get("children") or []:
            if child.get("type") == "comment":
                comments.append({
                    "comment_id": child.get("id"),
                    "story_id": story_id,
                    "text": child.get("text"),
                    "points": child.get("points"),
                    "author": child.get("author"),
                    "created_at": child.get("created_at"),
                    "parent_id": child.get("parent_id"),
                    "depth": depth,
                })
            walk(child, depth + 1)

    walk(data, 0)
    return comments


def main():
    all_stories = {}  # type: Dict[str, dict]  # objectID -> story

    # --- Step 1: Search all queries ---
    print("=== Step 1: Searching stories ===")
    for query in SEARCH_QUERIES:
        print("\nQuery: '%s'" % query)
        results = search_stories(query)
        new_count = 0
        dup_count = 0
        for story in results:
            oid = story["objectID"]
            if oid in all_stories:
                existing_queries = all_stories[oid]["found_by_queries"]
                if query not in existing_queries:
                    all_stories[oid]["found_by_queries"] += "," + query
                dup_count += 1
            else:
                story["found_by_queries"] = query
                all_stories[oid] = story
                new_count += 1
        print("  %d results, %d new, %d duplicates" % (len(results), new_count, dup_count))

    stories_list = sorted(all_stories.values(), key=lambda s: s.get("points") or 0, reverse=True)

    # Write stories CSV
    with open(STORIES_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=STORY_FIELDS)
        writer.writeheader()
        writer.writerows(stories_list)
    print("\nWrote %d stories to %s" % (len(stories_list), STORIES_CSV))

    # --- Step 2: Fetch comments for top 50 ---
    print("\n=== Step 2: Fetching comments for top 50 stories ===")
    top_stories = stories_list[:50]
    all_comments = []
    for i, story in enumerate(top_stories, 1):
        sid = story["objectID"]
        pts = story.get("points") or 0
        if i <= 5 or i % 10 == 1:
            print("  [%d/50] %s (points=%s) %s" % (i, sid, pts, (story.get("title") or "")[:50]))
        comments = fetch_comment_tree(sid)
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
    print("  Total stories:  %d" % len(stories_list))
    print("  Total comments: %d" % len(all_comments))

    type_counts = {}  # type: Dict[str, int]
    for s in stories_list:
        st = s.get("story_type", "standard")
        type_counts[st] = type_counts.get(st, 0) + 1
    for st, count in sorted(type_counts.items(), key=lambda x: -x[1]):
        print("    %-12s %d" % (st, count))

    dates = [s["created_at"] for s in stories_list if s.get("created_at")]
    if dates:
        print("  Date range:     %s to %s" % (min(dates), max(dates)))
    print("=" * 60)


if __name__ == "__main__":
    main()
