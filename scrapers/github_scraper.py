#!/usr/bin/env python3
"""GitHub scraper using REST API with token auth from .env."""

import csv
import json
import os
import sys
import time
from typing import Dict, List, Optional

import requests
from dotenv import load_dotenv

# Load token from parent .env
ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
load_dotenv(ENV_PATH)
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
if not GITHUB_TOKEN:
    raise SystemExit("GITHUB_TOKEN not found in %s" % ENV_PATH)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")
REPOS_CSV = os.path.join(DATA_DIR, "github_repos.csv")
STARS_CSV = os.path.join(DATA_DIR, "github_star_timeline.csv")
ISSUES_CSV = os.path.join(DATA_DIR, "github_issues.csv")
CHECKPOINT = os.path.join(DATA_DIR, "github_checkpoint.json")

REQUEST_DELAY = 0.3
MAX_RETRIES = 3
RETRY_DELAY = 2
RATE_LIMIT_THRESHOLD = 100

SEARCH_QUERIES = [
    '"anthropic" in:description',
    '"claude ai" in:description',
    '"claude api" in:description',
]

OFFICIAL_REPOS = [
    "anthropics/anthropic-sdk-python",
    "anthropics/anthropic-sdk-typescript",
    "anthropics/anthropic-cookbook",
]

REPO_FIELDS = [
    "full_name", "description", "stargazers_count", "forks_count",
    "language", "created_at", "updated_at", "topics",
    "open_issues_count", "html_url",
]
STAR_FIELDS = ["repo_name", "starred_at"]
ISSUE_FIELDS = [
    "repo", "issue_number", "title", "state", "created_at",
    "closed_at", "labels", "comments", "body",
]

os.makedirs(DATA_DIR, exist_ok=True)

stats = {"rate_limit_hits": 0}


def log(msg):
    # type: (str) -> None
    print(msg)
    sys.stdout.flush()


def make_headers(accept=None):
    # type: (Optional[str]) -> Dict[str, str]
    h = {"Authorization": "token " + GITHUB_TOKEN}
    if accept:
        h["Accept"] = accept
    return h


def check_rate_limit(resp):
    # type: (requests.Response) -> None
    remaining = resp.headers.get("X-RateLimit-Remaining")
    reset_ts = resp.headers.get("X-RateLimit-Reset")
    if remaining is not None and int(remaining) < RATE_LIMIT_THRESHOLD:
        stats["rate_limit_hits"] += 1
        if reset_ts:
            wait = max(0, int(reset_ts) - int(time.time())) + 1
            log("    Rate limit low (%s remaining), sleeping %ds..." % (remaining, wait))
            time.sleep(wait)


def api_get(url, params=None, headers=None):
    # type: (str, Optional[Dict], Optional[Dict]) -> Optional[requests.Response]
    if headers is None:
        headers = make_headers()
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            time.sleep(REQUEST_DELAY)
            resp = requests.get(url, params=params, headers=headers, timeout=30)
            check_rate_limit(resp)
            if resp.status_code == 403 and "rate limit" in resp.text.lower():
                reset_ts = resp.headers.get("X-RateLimit-Reset")
                if reset_ts:
                    wait = max(0, int(reset_ts) - int(time.time())) + 2
                    log("    Rate limited! Sleeping %ds..." % wait)
                    time.sleep(wait)
                    continue
            if resp.status_code == 422:
                # GitHub returns 422 when page > max available
                return None
            resp.raise_for_status()
            return resp
        except requests.exceptions.RequestException as e:
            log("    Attempt %d/%d failed: %s" % (attempt, MAX_RETRIES, e))
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)
    return None


def save_checkpoint(data):
    # type: (dict) -> None
    with open(CHECKPOINT, "w") as f:
        json.dump(data, f)


def load_checkpoint():
    # type: () -> Optional[dict]
    if os.path.exists(CHECKPOINT):
        with open(CHECKPOINT) as f:
            return json.load(f)
    return None


# ── Step 1: Search community repos ──────────────────────────

def search_repos():
    # type: () -> Dict[str, dict]
    checkpoint = load_checkpoint()
    if checkpoint and "repos" in checkpoint:
        log("  Resuming from checkpoint (%d repos)" % len(checkpoint["repos"]))
        return checkpoint["repos"]

    all_repos = {}  # type: Dict[str, dict]
    for query in SEARCH_QUERIES:
        log("\n  Query: %s" % query)
        page = 1
        count = 0
        while page <= 5 and count < 100:
            resp = api_get(
                "https://api.github.com/search/repositories",
                params={"q": query, "sort": "stars", "order": "desc",
                        "per_page": 100, "page": page},
            )
            if resp is None:
                break
            data = resp.json()
            items = data.get("items", [])
            for item in items:
                fn = item.get("full_name", "")
                if fn not in all_repos:
                    topics = item.get("topics") or []
                    all_repos[fn] = {
                        "full_name": fn,
                        "description": (item.get("description") or "")[:500],
                        "stargazers_count": item.get("stargazers_count", 0),
                        "forks_count": item.get("forks_count", 0),
                        "language": item.get("language") or "",
                        "created_at": item.get("created_at") or "",
                        "updated_at": item.get("updated_at") or "",
                        "topics": ",".join(topics),
                        "open_issues_count": item.get("open_issues_count", 0),
                        "html_url": item.get("html_url") or "",
                    }
                count += 1
            log("    Page %d: %d items (total unique: %d)" % (page, len(items), len(all_repos)))
            if len(items) < 100:
                break
            page += 1

        save_checkpoint({"repos": all_repos})

    return all_repos


# ── Step 2: Star timeline — stream to CSV ────────────────────

def fetch_star_timeline_to_csv(repo, writer):
    # type: (str, csv.DictWriter) -> int
    """Paginate stargazers and write rows as we go. Returns count."""
    count = 0
    page = 1
    headers = make_headers(accept="application/vnd.github.v3.star+json")
    while True:
        resp = api_get(
            "https://api.github.com/repos/%s/stargazers" % repo,
            params={"per_page": 100, "page": page},
            headers=headers,
        )
        if resp is None:
            break
        items = resp.json()
        if not isinstance(items, list) or len(items) == 0:
            break
        for item in items:
            writer.writerow({
                "repo_name": repo,
                "starred_at": item.get("starred_at") or "",
            })
            count += 1
        if len(items) < 100:
            break
        page += 1
        if page % 100 == 0:
            log("    Page %d, %d stars..." % (page, count))
    return count


# ── Step 3: Issues from official repos ──────────────────────

def fetch_issues(repo):
    # type: (str) -> List[Dict]
    issues = []
    page = 1
    max_issues = 500
    while len(issues) < max_issues:
        resp = api_get(
            "https://api.github.com/repos/%s/issues" % repo,
            params={"state": "all", "per_page": 100, "page": page},
        )
        if resp is None:
            break
        items = resp.json()
        if not isinstance(items, list) or len(items) == 0:
            break
        for item in items:
            if item.get("pull_request"):
                continue
            labels = [l.get("name", "") for l in (item.get("labels") or [])]
            body = (item.get("body") or "")[:300]
            issues.append({
                "repo": repo,
                "issue_number": item.get("number"),
                "title": item.get("title") or "",
                "state": item.get("state") or "",
                "created_at": item.get("created_at") or "",
                "closed_at": item.get("closed_at") or "",
                "labels": ",".join(labels),
                "comments": item.get("comments", 0),
                "body": body,
            })
        if len(items) < 100:
            break
        page += 1
    return issues[:max_issues]


# ── Main ────────────────────────────────────────────────────

def main():
    # Step 1
    log("=== Step 1: Search community repos ===")
    repos = search_repos()
    repos_list = sorted(repos.values(), key=lambda r: r.get("stargazers_count", 0), reverse=True)

    with open(REPOS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=REPO_FIELDS)
        writer.writeheader()
        writer.writerows(repos_list)
    log("\nWrote %d repos to %s" % (len(repos_list), REPOS_CSV))

    # Step 2 — stream star timeline to CSV
    log("\n=== Step 2: Star timeline for official repos ===")
    star_counts = {}  # type: Dict[str, int]
    with open(STARS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=STAR_FIELDS)
        writer.writeheader()
        for repo in OFFICIAL_REPOS:
            log("\n  %s" % repo)
            count = fetch_star_timeline_to_csv(repo, writer)
            star_counts[repo] = count
            log("    %d stars collected" % count)
            f.flush()
    total_stars = sum(star_counts.values())
    log("\nWrote %d star events to %s" % (total_stars, STARS_CSV))

    # Step 3
    log("\n=== Step 3: Issues from official repos ===")
    all_issues = []
    for repo in OFFICIAL_REPOS:
        log("\n  %s" % repo)
        issues = fetch_issues(repo)
        all_issues.extend(issues)
        log("    %d issues" % len(issues))

    with open(ISSUES_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=ISSUE_FIELDS)
        writer.writeheader()
        writer.writerows(all_issues)
    log("Wrote %d issues to %s" % (len(all_issues), ISSUES_CSV))

    # Cleanup checkpoint
    if os.path.exists(CHECKPOINT):
        os.remove(CHECKPOINT)

    # Summary
    log("\n" + "=" * 60)
    log("SUMMARY")
    log("=" * 60)
    log("  Total community repos: %d" % len(repos_list))
    log("  Star events:")
    for repo, count in star_counts.items():
        log("    %-45s %d" % (repo, count))
    log("  Total issues:          %d" % len(all_issues))
    log("  Rate limit pauses:     %d" % stats["rate_limit_hits"])
    log("=" * 60)


if __name__ == "__main__":
    main()
