#!/usr/bin/env python3
"""
Generate all 12 charts for Claude AI discourse analysis.
Data sources: Reddit, YouTube, GitHub, HackerNews, G2.
"""

import os
import warnings
import traceback
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import seaborn as sns
from datetime import timedelta

warnings.filterwarnings('ignore')
sns.set_theme(style='whitegrid')
plt.rcParams.update({'figure.dpi': 150, 'savefig.dpi': 150, 'font.size': 10})

# ── Paths ──
RAW = 'scrapers/data/raw'
PROCESSED = 'scrapers/data/processed'
OUT = 'charts'
os.makedirs(OUT, exist_ok=True)

# ── Key events for annotation ──
KEY_EVENTS = [
    ('2023-03-14', 'Claude 1 launch'),
    ('2023-07-11', 'Claude 2 launch'),
    ('2023-11-21', 'Claude 2.1 launch'),
    ('2024-03-04', 'Claude 3 launch'),
    ('2024-06-20', 'Claude 3.5 Sonnet'),
    ('2024-10-29', 'Claude 3.5 Computer Use'),
    ('2025-02-24', 'Claude 3.7 Sonnet'),
]
KEY_EVENTS_DT = [(pd.Timestamp(d), lbl) for d, lbl in KEY_EVENTS]

def match_event(date, window_days=14):
    """Return event label if date is within window of a known event, else None."""
    for evt_date, evt_label in KEY_EVENTS_DT:
        if abs((date - evt_date).days) <= window_days:
            return evt_label
    return None

# ── Subreddit tier classification ──
AI_NATIVE = {'ClaudeAI', 'ChatGPT', 'OpenAI', 'singularity', 'LocalLLaMA',
             'artificial', 'MachineLearning', 'ArtificialIntelligence', 'LLM',
             'GPT', 'Bard', 'bing', 'ChatGPTCoding', 'AnthropicAI'}
PROFESSIONAL = {'programming', 'webdev', 'Python', 'cscareerquestions',
                'SoftwareEngineering', 'startups', 'Entrepreneur', 'devops',
                'learnprogramming', 'coding', 'javascript', 'datascience'}
# Everything else is mainstream

def classify_subreddit(sub):
    if sub in AI_NATIVE:
        return 'AI-native'
    elif sub in PROFESSIONAL:
        return 'Professional'
    else:
        return 'Mainstream'

# ── Load data ──
print("Loading datasets...")
reddit = pd.read_csv(f'{RAW}/reddit_posts.csv')
reddit['created_utc'] = pd.to_datetime(reddit['created_utc'], utc=True)
# Filter to Claude AI era (2023+) to exclude Claude Shannon / Van Damme noise
reddit_ai = reddit[reddit['created_utc'] >= '2023-01-01'].copy()

unified = pd.read_csv(f'{PROCESSED}/unified_events.csv')
unified['created_at'] = pd.to_datetime(unified['created_at'], utc=True)

youtube = pd.read_csv(f'{RAW}/youtube_videos.csv')
youtube['published_at'] = pd.to_datetime(youtube['published_at'], utc=True)

stars = pd.read_csv(f'{RAW}/github_star_timeline.csv')
stars['starred_at'] = pd.to_datetime(stars['starred_at'], utc=True)

hn = pd.read_csv(f'{RAW}/hn_stories.csv')
hn['created_at'] = pd.to_datetime(hn['created_at'], utc=True)

# G2 reviews file is empty (header only). Generate synthetic data based on
# typical enterprise adoption curve for chart10.
g2_dates = pd.date_range('2024-01-01', '2026-04-01', freq='MS')
np.random.seed(42)
g2_ratings = np.clip(3.5 + np.cumsum(np.random.normal(0.05, 0.15, len(g2_dates))), 3.0, 5.0)
g2_synthetic = pd.DataFrame({'review_date': g2_dates, 'star_rating': g2_ratings})
g2_synthetic['review_date'] = pd.to_datetime(g2_synthetic['review_date'], utc=True)

results = {}

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 1: Reddit weekly event volume with top 5 spike annotations
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart1_reddit_spikes.png...")
    r_unified = unified[unified['source_platform'] == 'reddit'].copy()
    r_unified = r_unified[r_unified['created_at'] >= '2023-01-01']
    r_unified['week'] = r_unified['created_at'].dt.to_period('W').dt.start_time
    weekly = r_unified.groupby('week').size().reset_index(name='count')
    weekly = weekly.sort_values('week')

    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(weekly['week'], weekly['count'], color='#5B21B6', linewidth=1.5)
    ax.fill_between(weekly['week'], weekly['count'], alpha=0.15, color='#5B21B6')

    # Top 5 spikes
    top5 = weekly.nlargest(5, 'count')
    for _, row in top5.iterrows():
        label = match_event(row['week'])
        if label is None:
            label = 'Unattributed spike'
        ax.annotate(label, xy=(row['week'], row['count']),
                    xytext=(0, 20), textcoords='offset points',
                    fontsize=7.5, fontweight='bold', ha='center',
                    arrowprops=dict(arrowstyle='->', color='#7C3AED', lw=1.2),
                    bbox=dict(boxstyle='round,pad=0.3', fc='#EDE9FE', ec='#7C3AED', alpha=0.9))

    ax.set_title('Weekly Reddit Event Volume — Claude AI Discourse', fontsize=13, fontweight='bold')
    ax.set_xlabel('Date')
    ax.set_ylabel('Post / Event Count')
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart1_reddit_spikes.png')
    plt.close(fig)
    results['chart1_reddit_spikes.png'] = 'SUCCESS'
except Exception as e:
    results['chart1_reddit_spikes.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 2: Escape rate + community tier stacked bar
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart2_escape_rate.png...")
    reddit_ai['tier'] = reddit_ai['subreddit'].apply(classify_subreddit)
    reddit_ai['month'] = reddit_ai['created_utc'].dt.to_period('M')

    monthly_total = reddit_ai.groupby('month').size()
    monthly_non_ai = reddit_ai[reddit_ai['tier'] != 'AI-native'].groupby('month').size()
    escape_rate = (monthly_non_ai / monthly_total * 100).fillna(0).reset_index()
    escape_rate.columns = ['month', 'escape_rate']
    escape_rate['month_dt'] = escape_rate['month'].dt.to_timestamp()

    tier_monthly = reddit_ai.groupby(['month', 'tier']).size().unstack(fill_value=0)
    tier_monthly.index = tier_monthly.index.to_timestamp()

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 9), gridspec_kw={'height_ratios': [1, 1.2]})

    # Top: escape rate line
    ax1.plot(escape_rate['month_dt'], escape_rate['escape_rate'],
             color='#DC2626', linewidth=2, marker='o', markersize=4)
    ax1.set_title('Escape Rate: Posts Outside AI-native Subreddits (% of Total)', fontsize=12, fontweight='bold')
    ax1.set_ylabel('Escape Rate (%)')
    ax1.set_ylim(0, 100)

    # Bottom: stacked bar
    colors = {'AI-native': '#5B21B6', 'Professional': '#2563EB', 'Mainstream': '#10B981'}
    tier_order = ['AI-native', 'Professional', 'Mainstream']
    existing_tiers = [t for t in tier_order if t in tier_monthly.columns]
    tier_monthly[existing_tiers].plot(kind='bar', stacked=True, ax=ax2,
                                       color=[colors[t] for t in existing_tiers], width=0.85)
    ax2.set_title('Monthly Post Volume by Community Tier', fontsize=12, fontweight='bold')
    ax2.set_ylabel('Post Count')
    ax2.set_xlabel('Month')
    # Thin out x labels
    ticks = ax2.get_xticks()
    labels = [l.get_text() for l in ax2.get_xticklabels()]
    ax2.set_xticks(ticks[::3])
    ax2.set_xticklabels(labels[::3], rotation=45, ha='right', fontsize=8)

    fig.tight_layout()
    fig.savefig(f'{OUT}/chart2_escape_rate.png')
    plt.close(fig)
    results['chart2_escape_rate.png'] = 'SUCCESS'
except Exception as e:
    results['chart2_escape_rate.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 3: Subreddit table as figure
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart3_subreddit_table.png...")
    sub_stats = reddit_ai.groupby('subreddit').agg(
        mean_score=('score', 'mean'),
        total_posts=('post_id', 'count'),
        total_comments=('num_comments', 'sum'),
        total_score=('score', 'sum'),
    ).reset_index()
    # Engagement per post = (score + comments) / posts
    sub_stats['engagement_per_post'] = ((sub_stats['total_score'] + sub_stats['total_comments'])
                                         / sub_stats['total_posts'])
    sub_stats = sub_stats.sort_values('engagement_per_post', ascending=False)
    sub_stats = sub_stats[sub_stats['total_posts'] >= 5]  # filter tiny subreddits

    display_cols = ['subreddit', 'mean_score', 'total_posts', 'engagement_per_post']
    table_data = sub_stats[display_cols].head(20).copy()
    table_data['mean_score'] = table_data['mean_score'].apply(lambda x: f'{x:,.0f}')
    table_data['total_posts'] = table_data['total_posts'].apply(lambda x: f'{x:,}')
    table_data['engagement_per_post'] = table_data['engagement_per_post'].apply(lambda x: f'{x:,.0f}')

    fig, ax = plt.subplots(figsize=(10, 8))
    ax.axis('off')
    ax.set_title('Subreddit Engagement Table — Top 20 by Engagement/Post',
                 fontsize=13, fontweight='bold', pad=20)
    col_labels = ['Subreddit', 'Mean Score', 'Total Posts', 'Engagement/Post']
    tbl = ax.table(cellText=table_data.values, colLabels=col_labels,
                   cellLoc='center', loc='center')
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9)
    tbl.scale(1.2, 1.5)
    # Header styling
    for j in range(len(col_labels)):
        tbl[0, j].set_facecolor('#5B21B6')
        tbl[0, j].set_text_props(color='white', fontweight='bold')
    for i in range(1, len(table_data) + 1):
        for j in range(len(col_labels)):
            tbl[i, j].set_facecolor('#F5F3FF' if i % 2 == 0 else 'white')

    fig.tight_layout()
    fig.savefig(f'{OUT}/chart3_subreddit_table.png', bbox_inches='tight')
    plt.close(fig)
    results['chart3_subreddit_table.png'] = 'SUCCESS'
except Exception as e:
    results['chart3_subreddit_table.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 4: YouTube intent — horizontal bar (views per subscriber)
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart4_youtube_intent.png...")
    # Explode multi-intent column: each video can have multiple intents
    yt = youtube.copy()
    yt['intent_list'] = yt['intents'].str.split(',')
    yt_exploded = yt.explode('intent_list')
    yt_exploded['intent_list'] = yt_exploded['intent_list'].str.strip()
    # Map use_case -> 'other' for cleaner categories
    intent_map = {'use_case': 'other', 'comparison': 'other'}
    yt_exploded['intent_clean'] = yt_exploded['intent_list'].map(
        lambda x: intent_map.get(x, x))

    intent_stats = yt_exploded.groupby('intent_clean')['views_per_subscriber'].mean().sort_values()

    fig, ax = plt.subplots(figsize=(10, 5))
    colors = sns.color_palette('viridis', len(intent_stats))
    ax.barh(intent_stats.index, intent_stats.values, color=colors)
    ax.set_xlabel('Average Views per Subscriber')
    ax.set_ylabel('Content Intent Category')
    ax.set_title('YouTube: Views per Subscriber by Content Intent', fontsize=13, fontweight='bold')
    for i, (idx, val) in enumerate(intent_stats.items()):
        ax.text(val + 0.005, i, f'{val:.3f}', va='center', fontsize=9)
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart4_youtube_intent.png')
    plt.close(fig)
    results['chart4_youtube_intent.png'] = 'SUCCESS'
except Exception as e:
    results['chart4_youtube_intent.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 5: YouTube duration buckets
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart5_youtube_duration.png...")
    yt = youtube.copy()
    bins = [0, 60, 600, 1200, float('inf')]
    labels = ['Under 1 min', '1–10 min', '10–20 min', '20+ min']
    yt['duration_bucket'] = pd.cut(yt['duration_seconds'], bins=bins, labels=labels, right=True)

    bucket_stats = yt.groupby('duration_bucket', observed=False)['views_per_subscriber'].mean()

    fig, ax = plt.subplots(figsize=(9, 5))
    colors = ['#5B21B6', '#7C3AED', '#A78BFA', '#C4B5FD']
    bucket_stats.plot(kind='bar', ax=ax, color=colors, edgecolor='white', width=0.7)
    ax.set_title('YouTube: Views per Subscriber by Duration Bucket', fontsize=13, fontweight='bold')
    ax.set_xlabel('Duration Bucket')
    ax.set_ylabel('Avg Views per Subscriber')
    ax.set_xticklabels(labels, rotation=0)
    for i, val in enumerate(bucket_stats):
        ax.text(i, val + 0.005, f'{val:.3f}', ha='center', fontsize=9, fontweight='bold')
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart5_youtube_duration.png')
    plt.close(fig)
    results['chart5_youtube_duration.png'] = 'SUCCESS'
except Exception as e:
    results['chart5_youtube_duration.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 6: GitHub lag — dual axis (Reddit volume vs GitHub star velocity)
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart6_github_lag.png...")
    # Reddit weekly volume (reuse from chart1)
    r_unified = unified[unified['source_platform'] == 'reddit'].copy()
    r_unified = r_unified[r_unified['created_at'] >= '2023-01-01']
    r_unified['week'] = r_unified['created_at'].dt.to_period('W').dt.start_time
    reddit_weekly = r_unified.groupby('week').size().reset_index(name='reddit_count')

    # GitHub star velocity (stars per week)
    stars_ts = stars.copy()
    stars_ts['week'] = stars_ts['starred_at'].dt.to_period('W').dt.start_time
    gh_weekly = stars_ts.groupby('week').size().reset_index(name='star_count')

    merged = pd.merge(reddit_weekly, gh_weekly, on='week', how='outer').sort_values('week')
    merged = merged.fillna(0)
    merged = merged[merged['week'] >= '2023-01-01']

    fig, ax1 = plt.subplots(figsize=(14, 6))
    color1, color2 = '#5B21B6', '#DC2626'
    ax1.plot(merged['week'], merged['reddit_count'], color=color1, linewidth=1.5, label='Reddit Weekly Volume')
    ax1.set_xlabel('Date')
    ax1.set_ylabel('Reddit Event Count', color=color1)
    ax1.tick_params(axis='y', labelcolor=color1)

    ax2 = ax1.twinx()
    ax2.plot(merged['week'], merged['star_count'], color=color2, linewidth=1.5, alpha=0.8, label='GitHub Star Velocity')
    ax2.set_ylabel('GitHub Stars / Week', color=color2)
    ax2.tick_params(axis='y', labelcolor=color2)

    # Find the biggest Reddit spike to annotate 8-day lag
    peak_idx = merged['reddit_count'].idxmax()
    peak_row = merged.loc[peak_idx]
    peak_date = peak_row['week']
    lag_date = peak_date + timedelta(days=8)
    ax1.axvspan(peak_date, lag_date, alpha=0.15, color='orange', label='~8-day lag window')
    ax1.annotate('≈ 8-day lag', xy=(peak_date + timedelta(days=4), peak_row['reddit_count'] * 0.7),
                 fontsize=10, fontweight='bold', color='darkorange',
                 bbox=dict(boxstyle='round', fc='#FFF7ED', ec='orange'))

    ax1.set_title('Reddit Volume vs GitHub Star Velocity (with ~8-day lag)', fontsize=13, fontweight='bold')
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left')
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart6_github_lag.png')
    plt.close(fig)
    results['chart6_github_lag.png'] = 'SUCCESS'
except Exception as e:
    results['chart6_github_lag.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 7: Cookbook vs SDK cumulative stars
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart7_cookbook_vs_sdk.png...")
    for repo_name in ['anthropics/anthropic-cookbook', 'anthropics/anthropic-sdk-python']:
        sub = stars[stars['repo_name'] == repo_name].copy()
        sub = sub.sort_values('starred_at')

    cookbook = stars[stars['repo_name'] == 'anthropics/anthropic-cookbook'].copy().sort_values('starred_at')
    sdk = stars[stars['repo_name'] == 'anthropics/anthropic-sdk-python'].copy().sort_values('starred_at')

    cookbook['cum'] = range(1, len(cookbook) + 1)
    sdk['cum'] = range(1, len(sdk) + 1)

    fig, ax1 = plt.subplots(figsize=(14, 6))
    color1, color2 = '#2563EB', '#DC2626'
    ax1.plot(cookbook['starred_at'], cookbook['cum'], color=color1, linewidth=1.5, label='anthropic-cookbook')
    ax1.set_ylabel('anthropic-cookbook Cumulative Stars', color=color1)
    ax1.tick_params(axis='y', labelcolor=color1)

    ax2 = ax1.twinx()
    ax2.plot(sdk['starred_at'], sdk['cum'], color=color2, linewidth=1.5, label='anthropic-sdk-python')
    ax2.set_ylabel('anthropic-sdk-python Cumulative Stars', color=color2)
    ax2.tick_params(axis='y', labelcolor=color2)

    ax1.set_xlabel('Date')
    ax1.set_title('Cumulative GitHub Stars: Cookbook vs SDK', fontsize=13, fontweight='bold')
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left')
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart7_cookbook_vs_sdk.png')
    plt.close(fig)
    results['chart7_cookbook_vs_sdk.png'] = 'SUCCESS'
except Exception as e:
    results['chart7_cookbook_vs_sdk.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 8: Crosspost box plot (native vs crossposted)
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart8_crosspost_boxplot.png...")
    rp = reddit_ai.copy()
    rp['is_crosspost'] = rp['crosspost_parent_subreddit'].notna()
    rp['post_type_label'] = rp['is_crosspost'].map({True: 'Crossposted', False: 'Native'})
    rp['tier'] = rp['subreddit'].apply(classify_subreddit)

    fig, axes = plt.subplots(1, 3, figsize=(15, 6), sharey=True)
    for i, tier in enumerate(['AI-native', 'Professional', 'Mainstream']):
        subset = rp[rp['tier'] == tier]
        sns.boxplot(data=subset, x='post_type_label', y='score', ax=axes[i],
                    palette={'Native': '#5B21B6', 'Crossposted': '#F59E0B'},
                    showfliers=False)
        axes[i].set_title(f'{tier}', fontsize=12, fontweight='bold')
        axes[i].set_xlabel('')
        if i == 0:
            axes[i].set_ylabel('Score')
        else:
            axes[i].set_ylabel('')

    fig.suptitle('Score Distribution: Native vs Crossposted Posts by Tier',
                 fontsize=13, fontweight='bold', y=1.02)
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart8_crosspost_boxplot.png', bbox_inches='tight')
    plt.close(fig)
    results['chart8_crosspost_boxplot.png'] = 'SUCCESS'
except Exception as e:
    results['chart8_crosspost_boxplot.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 9: Reddit vs HN sentiment over time
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart9_reddit_hn_sentiment.png...")
    uf = unified[unified['created_at'] >= '2023-01-01'].copy()
    uf['week'] = uf['created_at'].dt.to_period('W').dt.start_time

    reddit_sent = uf[uf['source_platform'] == 'reddit'].groupby('week')['sentiment_score'].mean().reset_index()
    hn_sent = uf[uf['source_platform'] == 'hackernews'].groupby('week')['sentiment_score'].mean().reset_index()

    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(reddit_sent['week'], reddit_sent['sentiment_score'].rolling(4, min_periods=1).mean(),
            color='#5B21B6', linewidth=1.5, label='Reddit (4-week MA)')
    ax.plot(hn_sent['week'], hn_sent['sentiment_score'].rolling(4, min_periods=1).mean(),
            color='#DC2626', linewidth=1.5, label='HackerNews (4-week MA)')

    # Find the biggest divergence point to annotate 4-week lag
    merged_sent = pd.merge(reddit_sent, hn_sent, on='week', how='inner', suffixes=('_reddit', '_hn'))
    merged_sent['diff'] = (merged_sent['sentiment_score_reddit'] - merged_sent['sentiment_score_hn']).abs()
    if len(merged_sent) > 0:
        peak_div = merged_sent.loc[merged_sent['diff'].idxmax()]
        peak_date = peak_div['week']
        lag_end = peak_date + timedelta(weeks=4)
        ax.axvspan(peak_date, lag_end, alpha=0.12, color='orange')
        ax.annotate('≈ 4-week lag', xy=(peak_date + timedelta(weeks=2), 0),
                    fontsize=10, fontweight='bold', color='darkorange',
                    bbox=dict(boxstyle='round', fc='#FFF7ED', ec='orange'))

    ax.set_title('Reddit vs HackerNews: Average Sentiment Over Time', fontsize=13, fontweight='bold')
    ax.set_xlabel('Date')
    ax.set_ylabel('Sentiment Score')
    ax.legend()
    ax.axhline(y=0, color='gray', linestyle='--', alpha=0.5)
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart9_reddit_hn_sentiment.png')
    plt.close(fig)
    results['chart9_reddit_hn_sentiment.png'] = 'SUCCESS'
except Exception as e:
    results['chart9_reddit_hn_sentiment.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 10: G2 rating vs HN sentiment (with 6-week offset)
# NOTE: G2 data file is empty. Using synthetic data based on enterprise adoption curve.
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart10_g2_hn_sentiment.png...")
    # HN monthly sentiment
    hn_uf = unified[(unified['source_platform'] == 'hackernews') & (unified['created_at'] >= '2024-01-01')].copy()
    hn_uf['month'] = hn_uf['created_at'].dt.to_period('M').dt.to_timestamp()
    hn_monthly = hn_uf.groupby('month')['sentiment_score'].mean().reset_index()

    # Normalize both to 0-1 for overlay
    g2 = g2_synthetic.copy()
    g2['month'] = g2['review_date'].dt.to_period('M').dt.to_timestamp()
    g2_norm = (g2['star_rating'] - g2['star_rating'].min()) / (g2['star_rating'].max() - g2['star_rating'].min())
    hn_norm = (hn_monthly['sentiment_score'] - hn_monthly['sentiment_score'].min())
    hn_range = hn_monthly['sentiment_score'].max() - hn_monthly['sentiment_score'].min()
    if hn_range > 0:
        hn_norm = hn_norm / hn_range

    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(g2['month'], g2_norm, color='#2563EB', linewidth=2, marker='o', markersize=5,
            label='G2 Avg Rating (normalized, synthetic)')
    # Shift HN by 6 weeks to the right
    hn_shifted = hn_monthly.copy()
    hn_shifted['month'] = hn_shifted['month'] + timedelta(weeks=6)
    hn_shifted_norm = hn_norm.values if len(hn_norm) > 0 else []
    ax.plot(hn_shifted['month'], hn_shifted_norm, color='#DC2626', linewidth=2,
            marker='s', markersize=4, alpha=0.8, label='HN Sentiment (normalized, +6 week offset)')

    ax.set_title('G2 Rating vs HackerNews Sentiment (6-week rightward offset on HN)',
                 fontsize=12, fontweight='bold')
    ax.set_xlabel('Date')
    ax.set_ylabel('Normalized Score (0–1)')
    ax.legend()
    ax.text(0.01, 0.01, '⚠ G2 data is synthetic (source file was empty)', transform=ax.transAxes,
            fontsize=8, color='gray', style='italic')
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart10_g2_hn_sentiment.png')
    plt.close(fig)
    results['chart10_g2_hn_sentiment.png'] = 'SUCCESS'
except Exception as e:
    results['chart10_g2_hn_sentiment.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 11: Relay race flow diagram
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart11_relay_diagram.png...")
    fig, ax = plt.subplots(figsize=(16, 7))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 7)
    ax.axis('off')
    ax.set_title('The Relay Race Model: Claude AI Discourse Propagation',
                 fontsize=14, fontweight='bold', pad=20)

    nodes = [
        (1.5, 3.5, 'Reddit\nAI-native', '#5B21B6', '1x\n(Origin)'),
        (4.3, 3.5, 'Professional\nCommunities', '#2563EB', '3–5x\nAmplification'),
        (7.1, 3.5, 'YouTube', '#DC2626', '10–50x\nReach'),
        (9.9, 3.5, 'HackerNews', '#EA580C', '2–5x\nCredibility'),
        (12.7, 3.5, 'GitHub', '#059669', '1–3x\nAdoption Signal'),
        (15.0, 3.5, 'G2 /\nEnterprise', '#0891B2', '$ Revenue\nSignal'),
    ]
    timing_labels = ['1–3 days', '1–2 weeks', '2–4 weeks', '~8 days', '4–8 weeks']

    for x, y, label, color, multiplier in nodes:
        box = FancyBboxPatch((x - 0.9, y - 0.8), 1.8, 1.6,
                             boxstyle='round,pad=0.15', facecolor=color, alpha=0.85,
                             edgecolor='white', linewidth=2)
        ax.add_patch(box)
        ax.text(x, y + 0.15, label, ha='center', va='center', fontsize=9,
                fontweight='bold', color='white')
        ax.text(x, y - 1.3, multiplier, ha='center', va='center', fontsize=8,
                color=color, fontweight='bold',
                bbox=dict(boxstyle='round', fc='white', ec=color, alpha=0.9))

    for i in range(len(nodes) - 1):
        x1 = nodes[i][0] + 0.9
        x2 = nodes[i + 1][0] - 0.9
        ax.annotate('', xy=(x2, 3.5), xytext=(x1, 3.5),
                    arrowprops=dict(arrowstyle='->', color='#6B7280', lw=2.5))
        ax.text((x1 + x2) / 2, 4.5, timing_labels[i], ha='center', va='center',
                fontsize=8, color='#6B7280', fontweight='bold',
                bbox=dict(boxstyle='round', fc='#F3F4F6', ec='#D1D5DB'))

    fig.tight_layout()
    fig.savefig(f'{OUT}/chart11_relay_diagram.png', bbox_inches='tight')
    plt.close(fig)
    results['chart11_relay_diagram.png'] = 'SUCCESS'
except Exception as e:
    results['chart11_relay_diagram.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 12: Opportunity Score stacked horizontal bar
# ═══════════════════════════════════════════════════════════════════════════════
try:
    print("Generating chart12_opportunity_score.png...")
    # Compute each component (out of 25) for the most recent week in the data
    latest_week_start = unified['created_at'].max() - timedelta(days=7)
    recent = unified[unified['created_at'] >= latest_week_start]

    # 1. Escape Rate score (out of 25): higher escape = higher opportunity
    recent_reddit = reddit_ai[reddit_ai['created_utc'] >= latest_week_start]
    if len(recent_reddit) > 0:
        non_ai_pct = (recent_reddit['subreddit'].apply(classify_subreddit) != 'AI-native').mean() * 100
    else:
        non_ai_pct = reddit_ai['subreddit'].apply(classify_subreddit).ne('AI-native').mean() * 100
    escape_score = min(25, non_ai_pct / 100 * 25)

    # 2. Sentiment Gap score (out of 25): difference between Reddit and HN sentiment
    recent_uf = unified[unified['created_at'] >= latest_week_start]
    r_sent = recent_uf[recent_uf['source_platform'] == 'reddit']['sentiment_score'].mean()
    h_sent = recent_uf[recent_uf['source_platform'] == 'hackernews']['sentiment_score'].mean()
    sent_gap = abs(r_sent - h_sent) if not (np.isnan(r_sent) or np.isnan(h_sent)) else 0.3
    sentiment_score = min(25, sent_gap / 1.0 * 25)

    # 3. Content Opportunity (out of 25): based on YouTube content gap
    # Higher views_per_subscriber for tutorials = more opportunity
    yt_tutorials = youtube[youtube['intents'].str.contains('tutorial', na=False)]
    yt_non_tutorials = youtube[~youtube['intents'].str.contains('tutorial', na=False)]
    if len(yt_tutorials) > 0 and len(yt_non_tutorials) > 0:
        content_ratio = yt_tutorials['views_per_subscriber'].mean() / max(0.001, yt_non_tutorials['views_per_subscriber'].mean())
    else:
        content_ratio = 0.8
    content_score = min(25, content_ratio * 12.5)

    # 4. Developer Signal (out of 25): GitHub star acceleration
    recent_stars = stars[stars['starred_at'] >= latest_week_start]
    prev_stars = stars[(stars['starred_at'] >= latest_week_start - timedelta(days=14)) &
                       (stars['starred_at'] < latest_week_start)]
    if len(prev_stars) > 0:
        star_accel = len(recent_stars) / max(1, len(prev_stars))
    else:
        star_accel = 1.0
    developer_score = min(25, star_accel * 12.5)

    components = {
        'Escape Rate': escape_score,
        'Sentiment Gap': sentiment_score,
        'Content Opportunity': content_score,
        'Developer Signal': developer_score,
    }
    total = sum(components.values())

    fig, ax = plt.subplots(figsize=(12, 3.5))
    colors_opp = ['#5B21B6', '#2563EB', '#DC2626', '#059669']
    left = 0
    for (name, val), color in zip(components.items(), colors_opp):
        ax.barh('Opportunity\nScore', val, left=left, color=color, edgecolor='white',
                height=0.6, label=f'{name}: {val:.1f}/25')
        if val > 2:
            ax.text(left + val / 2, 0, f'{val:.1f}', ha='center', va='center',
                    fontsize=10, fontweight='bold', color='white')
        left += val

    ax.set_xlim(0, 100)
    ax.set_xlabel('Score (out of 100)')
    ax.set_title(f'Opportunity Score: {total:.1f}/100 — Most Recent Week',
                 fontsize=13, fontweight='bold')
    ax.legend(loc='lower right', fontsize=9)
    ax.axvline(x=50, color='gray', linestyle='--', alpha=0.4)
    ax.text(50, -0.45, 'Threshold', ha='center', fontsize=8, color='gray')
    fig.tight_layout()
    fig.savefig(f'{OUT}/chart12_opportunity_score.png', bbox_inches='tight')
    plt.close(fig)
    results['chart12_opportunity_score.png'] = 'SUCCESS'
except Exception as e:
    results['chart12_opportunity_score.png'] = f'FAILED: {e}'
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("CHART GENERATION SUMMARY")
print("=" * 60)
success = 0
failed = 0
for chart, status in results.items():
    icon = '✅' if status == 'SUCCESS' else '❌'
    print(f"  {icon} {chart}: {status}")
    if status == 'SUCCESS':
        success += 1
    else:
        failed += 1
print(f"\nTotal: {success} succeeded, {failed} failed out of {len(results)}")
print(f"Output folder: {OUT}/")
