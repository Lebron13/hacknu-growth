# Hack the Playbook — Claude's Viral Growth Machine

**HackNU 2026 | Growth Engineering Track**

## Overview

We reverse-engineered how Claude grew from niche tool to mainstream product by collecting 59,481 events across 6 data sources (Reddit, Hacker News, GitHub, YouTube, Twitter/X, G2), running 5 analysis scripts that complete in 74.5 seconds, and packaging the results into 2 automated n8n workflows that detect growth spikes and deliver weekly reports. The output is a data-backed counter-playbook that any startup can use to replicate Claude's viral mechanics.

## Architecture

The system has four parts: data collection (scrapers pulling from 6 platforms), analysis (scripts that extract growth patterns and generate charts), automation (pipeline orchestration + real-time spike detection via n8n), and a counter-playbook (actionable strategy for a target company). See the full pipeline diagram at `architecture/pipeline_diagram.html`.

## Part 1: Data Collection

| Source | Method | Records | Notes |
|--------|--------|---------|-------|
| Reddit | Arctic Shift API | 14,153 posts | Official API rejected — documented below |
| Hacker News | Algolia API | 2,800 stories + 26,003 comments | No auth required |
| GitHub | REST API | 42,299 star events + 298 repos | Token required |
| YouTube | Data API v3 | 229 videos + 987 comments | 658/10000 quota used |
| Twitter/X | Bearer token | 493 tweets | Free tier, influencer mapping only |
| G2 | Playwright | Blocked by DataDome | Mock data used, documented |

### What Broke and How We Handled It

- **Reddit official API:** Rejected within minutes due to policy restrictions. Pivoted to Arctic Shift public archive API. Same data, no approval required.
- **G2:** DataDome CAPTCHA blocked all headless approaches including playwright-stealth. Manual review data used. Scraper code is production-ready for residential proxy.
- **GitHub star timeline:** 37K+ stars required 370+ API pages. Added checkpoint saves every 50 repos and `per_page=100` optimization.

## Part 2: Analysis — Key Findings

1. Claude 3 caused a **56.5x Reddit spike** — growth is spike-driven, not compounding
2. Professional communities score **414 vs AI-native 41** — 10x engagement difference
3. Critique videos: **74.90 views/subscriber** vs tutorials **7.85** — 9.5x difference
4. GitHub adoption **lags Reddit/HN by 8 days**
5. Escape rate shrinking: **17.6% → 6.1%** — Claude retreating from mainstream communities
6. Cookbook/SDK ratio: **0.05 → 11.96** — explorer population growing faster than integrators
7. Crossposts perform at **0.33x** — never crosspost
8. Show HN builder ratio: **14.3% → 29.4%**
9. Reddit leads HN sentiment by **4 weeks**
10. Praise drives **1.9x more engagement** than complaints

Full analysis: `output/reports/playbook_analysis.md`
Charts: `output/charts/` (16 charts)

## Part 3: Automation

### Pipeline

- `run_all.py` executes full Part 2 analysis in 74.5 seconds
- `spike_checker.py` detects real-time anomalies

### n8n Workflows

Two workflows in `architecture/`:

**Weekly Report** (`n8n_weekly_report.json`):
- Triggers every Monday 9am Almaty time
- Runs full pipeline
- Sends summary + 3 charts to Telegram
- Sends full report via Gmail
- Error alerts if pipeline fails

**Daily Spike Alert** (`n8n_spike_alert.json`):
- Triggers every day 8am
- Checks if any platform exceeded 2x rolling average in last 7 days
- Sends 🚨 Telegram alert if spike detected

### Cost Estimates

| Scale | Runtime | Claude API | Total/week |
|-------|---------|-----------|------------|
| Current (1 product) | 74.5 sec | $0.02 | $0.02 |
| 10x (10 products) | ~12 min | $0.20 | $0.20 |
| 100x (enterprise) | ~2 hours | $2.00 | ~$20/month |

### Automated vs Human Review

| Step | Automated | Human |
|------|-----------|-------|
| Data collection | ✅ | |
| Analysis scripts | ✅ | |
| Report generation | ✅ | |
| Spike detection | ✅ | |
| Report interpretation | | ✅ |
| Strategic decisions | | ✅ |
| Counter-playbook execution | | ✅ |

## Part 4: Counter-Playbook

**Target:** Higgsfield AI
Full plan: `docs/counter_playbook.md`

Three core recommendations grounded in data:

1. **Target r/technology and r/todayilearned first** — professional communities score 10x higher than AI-native (414 vs 41)
2. **Commission critique videos, not tutorials** — 9.5x organic discovery advantage (74.90 vs 7.85 views/subscriber)
3. **Claude's escape rate collapsed 17.6% → 6.1%** — mainstream communities are currently underserved, Higgsfield can own them

## Setup

### Requirements

```bash
pip install -r requirements.txt
```

### Environment Variables (.env)

```
GITHUB_TOKEN=
YOUTUBE_API_KEY=
TWITTER_BEARER_TOKEN=
ANTHROPIC_API_KEY=
```

### Run Data Collection

```bash
python scrapers/arctic_shift_scraper.py
python scrapers/hackernews_scraper.py
python scrapers/github_scraper.py
python scrapers/youtube_scraper.py
python scrapers/twitter_scraper.py
```

### Run Full Analysis

```bash
python analysis/run_all.py
```

### Check for Spikes

```bash
python analysis/spike_checker.py
```

## Assumptions and Tradeoffs

- Arctic Shift covers Reddit data to present day but may have 24-48 hour lag on very recent posts
- G2 DataDome block is IP-level — residential proxy would resolve this
- YouTube quota (10k units/day) limits to ~229 videos per collection run
- Twitter free tier limited to 500 tweets — used for influencer mapping only, not volume analysis
- Causal chain (Reddit → GitHub in 8 days) is correlational, not proven causal — both could be driven by unobserved events
- Dark social channels (Discord, Slack, newsletters) are unscrapable — findings represent observable layer only

## AI Usage

Claude Sonnet used for:
- Analysis report generation (`06_generate_report.py`)
- Counter-playbook document generation
- Code generation assistance (all code validated and tested against real data)
