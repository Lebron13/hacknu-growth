#!/usr/bin/env python3
"""G2 reviews scraper using Playwright (async) for JS-rendered content.

G2 has aggressive bot detection. This scraper uses stealth techniques
but may still get blocked. If blocked, it exits gracefully and saves
partial data.
"""

import asyncio
import csv
import logging
import os
import random
import re
import sys
from typing import Dict, List

from playwright.async_api import async_playwright, Page, TimeoutError as PwTimeout

try:
    from playwright_stealth import stealth_async
except ImportError:
    stealth_async = None

TARGET_URL = "https://www.g2.com/products/claude-ai/reviews"
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")
OUTPUT_CSV = os.path.join(DATA_DIR, "g2_reviews.csv")
ERROR_LOG = os.path.join(DATA_DIR, "errors.log")
MAX_PAGES = 5

FIELDS = [
    "review_date", "star_rating", "reviewer_title",
    "reviewer_company_size", "use_case", "pros_text",
    "cons_text", "verified",
]

os.makedirs(DATA_DIR, exist_ok=True)

error_logger = logging.getLogger("g2_errors")
error_logger.setLevel(logging.WARNING)
fh = logging.FileHandler(ERROR_LOG, mode="a")
fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
error_logger.addHandler(fh)


def log(msg):
    print(msg)
    sys.stdout.flush()


async def human_delay(lo=1.5, hi=3.0):
    await asyncio.sleep(random.uniform(lo, hi))


async def is_blocked(page):
    # type: (Page) -> bool
    """Check for G2 bot block or Cloudflare challenge."""
    try:
        content = (await page.content()).lower()
        title = (await page.title()).lower()
    except Exception:
        return False

    blocked = (
        "temporarily restricted" in content
        or "unusual activity" in content
        or "just a moment" in title
        or "captcha-delivery.com" in content
        or "challenge" in content
        or "we detected unusual" in content
    )
    if blocked:
        error_logger.warning("Blocked by bot detection at %s" % page.url)
        log("  BLOCKED: Bot detection triggered")
    return blocked


async def scroll_to_load(page):
    # type: (Page) -> None
    no_change = 0
    prev_height = await page.evaluate("document.body.scrollHeight")
    while no_change < 3:
        await page.evaluate("window.scrollBy(0, 600)")
        await asyncio.sleep(1.5)
        new_height = await page.evaluate("document.body.scrollHeight")
        if new_height == prev_height:
            no_change += 1
        else:
            no_change = 0
            prev_height = new_height


async def extract_reviews(page):
    # type: (Page) -> List[Dict]
    reviews = []

    # Try multiple selectors for review cards
    cards = []
    for sel in [
        ".paper.paper--white",
        "[itemprop='review']",
        "[data-testid='review']",
        ".review-card",
        "div[id^='survey-response']",
    ]:
        cards = await page.query_selector_all(sel)
        if cards:
            log("  Found %d cards via '%s'" % (len(cards), sel))
            break

    if not cards:
        log("  No review cards found with any selector")
        return []

    for card in cards:
        try:
            # Star rating
            star_rating = None
            # Try aria-label on stars container
            for sel in ["[class*='star'] .sr-only", "[class*='stars']", "[class*='rating']"]:
                el = await card.query_selector(sel)
                if el:
                    text = (await el.get_attribute("aria-label")) or (await el.inner_text())
                    m = re.search(r"([\d.]+)\s*(?:out of|/|\s*star)", text)
                    if m:
                        star_rating = float(m.group(1))
                        break
            # Fallback: count filled star SVGs
            if star_rating is None:
                filled = await card.query_selector_all("[class*='fill'], .star--filled")
                if filled:
                    star_rating = float(len(filled))

            # Date
            review_date = ""
            time_el = await card.query_selector("time")
            if time_el:
                review_date = (await time_el.get_attribute("datetime")) or ""
                if not review_date:
                    review_date = (await time_el.inner_text()).strip()

            # Reviewer info
            reviewer_title = ""
            for sel in ["[itemprop='jobTitle']", "[class*='reviewer-title']", ".mt-4th"]:
                el = await card.query_selector(sel)
                if el:
                    reviewer_title = (await el.inner_text()).strip()
                    break

            reviewer_company_size = ""
            for sel in ["[class*='company-size']", "[class*='firm-size']", "[class*='business']"]:
                el = await card.query_selector(sel)
                if el:
                    reviewer_company_size = (await el.inner_text()).strip()
                    break

            # Pros / cons / use case — parse full text
            use_case = ""
            pros_text = ""
            cons_text = ""
            full_text = await card.inner_text()
            lines = full_text.split("\n")
            for i, line in enumerate(lines):
                ll = line.lower().strip()
                rest = lines[i + 1].strip() if i + 1 < len(lines) else ""
                if ("like best" in ll or "what do you like" in ll) and rest:
                    pros_text = rest
                elif ("dislike" in ll or "what do you dislike" in ll) and rest:
                    cons_text = rest
                elif ("use" in ll and "for" in ll and "what" in ll) and rest and not use_case:
                    use_case = rest

            # Verified badge
            verified = "verified" in full_text.lower()

            reviews.append({
                "review_date": review_date,
                "star_rating": star_rating,
                "reviewer_title": reviewer_title[:200],
                "reviewer_company_size": reviewer_company_size[:100],
                "use_case": use_case[:1000],
                "pros_text": pros_text[:2000],
                "cons_text": cons_text[:2000],
                "verified": verified,
            })
        except Exception as e:
            error_logger.warning("Card extraction error: %s" % e)
            continue

    return reviews


async def run():
    all_reviews = []  # type: List[Dict]

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="en-US",
            timezone_id="America/New_York",
        )
        page = await context.new_page()

        # Apply stealth if available
        if stealth_async:
            await stealth_async(page)
            log("  Stealth mode enabled")

        # Override webdriver detection
        await page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        """)

        log("=== Navigating to G2 reviews page ===")
        try:
            await page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=30000)
        except PwTimeout:
            log("  Page load timed out, proceeding with what loaded")

        await human_delay(3.0, 5.0)

        if await is_blocked(page):
            log("  Blocked by G2 bot detection — your IP is flagged")
            log("  This is expected; G2 aggressively blocks headless browsers")
            debug_path = os.path.join(DATA_DIR, "g2_debug_blocked.png")
            await page.screenshot(path=debug_path)
            log("  Debug screenshot: %s" % debug_path)
            error_logger.warning("Blocked by G2 bot detection — IP flagged, 0 reviews scraped")
            await browser.close()
            save_results(all_reviews)
            return

        for page_num in range(1, MAX_PAGES + 1):
            log("\n--- Page %d ---" % page_num)

            # Wait for cards
            try:
                await page.wait_for_selector(
                    ".paper.paper--white, [itemprop='review'], [data-testid='review']",
                    timeout=10000,
                )
            except PwTimeout:
                if await is_blocked(page):
                    log("  Blocked by G2 bot detection — your IP is flagged")
                    log("  This is expected; G2 aggressively blocks headless browsers")
                    error_logger.warning("Blocked by G2 bot detection at page %d" % page_num)
                    debug_path = os.path.join(DATA_DIR, "g2_debug_blocked.png")
                    await page.screenshot(path=debug_path)
                    log("  Debug screenshot: %s" % debug_path)
                    await browser.close()
                    save_results(all_reviews)
                    return
                debug_path = os.path.join(DATA_DIR, "g2_debug_page%d.png" % page_num)
                await page.screenshot(path=debug_path)
                log("  No cards found — debug screenshot saved to %s" % debug_path)

            log("  Scrolling to load content...")
            await scroll_to_load(page)
            await human_delay()

            reviews = await extract_reviews(page)
            all_reviews.extend(reviews)
            log("  Extracted %d reviews (total: %d)" % (len(reviews), len(all_reviews)))

            if page_num >= MAX_PAGES:
                break

            # Pagination
            next_clicked = False
            for sel in [
                "a[rel='next']",
                "a[aria-label='Next']",
                ".pagination__arrow--right",
                "[class*='pagination'] a:last-child",
            ]:
                try:
                    btn = await page.query_selector(sel)
                    if btn:
                        cls = (await btn.get_attribute("class")) or ""
                        if "disabled" in cls:
                            continue
                        await btn.click()
                        next_clicked = True
                        log("  Clicked next page")
                        break
                except Exception:
                    continue

            if not next_clicked:
                log("  No next page button — done")
                break

            await human_delay(2.0, 3.5)
            try:
                await page.wait_for_load_state("networkidle", timeout=10000)
            except PwTimeout:
                pass

            if await is_blocked(page):
                break

        await browser.close()

    save_results(all_reviews)


def save_results(reviews):
    # type: (List[Dict]) -> None
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(reviews)
    log("\nWrote %d reviews to %s" % (len(reviews), OUTPUT_CSV))

    log("\n" + "=" * 60)
    log("SUMMARY")
    log("=" * 60)
    log("  Total reviews: %d" % len(reviews))

    ratings = [r["star_rating"] for r in reviews if r.get("star_rating") is not None]
    if ratings:
        log("  Average star rating: %.2f (%d rated)" % (sum(ratings) / len(ratings), len(ratings)))

    dates = [r["review_date"] for r in reviews if r.get("review_date")]
    if dates:
        log("  Date range: %s to %s" % (min(dates), max(dates)))

    verified_count = sum(1 for r in reviews if r.get("verified"))
    log("  Verified reviews: %d" % verified_count)
    log("=" * 60)


def main():
    asyncio.run(run())


if __name__ == "__main__":
    main()
