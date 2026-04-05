"""
spike_checker.py — Real-time spike detection for n8n integration.

Exit codes:
    0 = no spike
    1 = error
    2 = spike detected
"""

import argparse
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_UNIFIED = ROOT / "data" / "processed" / "unified_events.csv"
PLATFORMS = ["reddit", "hackernews", "github", "youtube"]


def load_data():
    df = pd.read_csv(DATA_UNIFIED, low_memory=False)
    df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
    df = df.dropna(subset=["created_at"])
    df = df[df["source_platform"].isin(PLATFORMS)]
    return df


def spike_check(df, now):
    week_ago = now - pd.Timedelta(days=7)
    four_weeks_ago = now - pd.Timedelta(weeks=4)

    last_7 = df[df["created_at"] >= week_ago]
    prev_4w = df[(df["created_at"] >= four_weeks_ago) & (df["created_at"] < week_ago)]

    best_spike = None

    for plat in PLATFORMS:
        current = int(last_7[last_7["source_platform"] == plat].shape[0])
        prev_weeks = prev_4w[prev_4w["source_platform"] == plat]
        prev_weekly = prev_weeks.set_index("created_at").resample("W").size()
        rolling_avg = prev_weekly.mean() if len(prev_weekly) > 0 else 0

        if rolling_avg > 0:
            multiplier = current / rolling_avg
        else:
            multiplier = float("inf") if current > 0 else 0

        if multiplier > 2 and (best_spike is None or multiplier > best_spike["multiplier"]):
            best_spike = {
                "spike_detected": True,
                "platform": plat,
                "current_week": current,
                "rolling_average": round(rolling_avg, 1),
                "multiplier": round(multiplier, 1),
                "alert_message": (
                    f"\U0001f6a8 SPIKE DETECTED \u2014 "
                    f"{plat.capitalize()} discourse up {multiplier:.1f}x "
                    f"in last 7 days. Something is happening now."
                ),
                "detected_at": now.isoformat(),
            }

    if best_spike:
        print(json.dumps(best_spike, indent=2))
        sys.exit(2)
    else:
        print(json.dumps({"spike_detected": False}))
        sys.exit(0)


def summary(df, now):
    week_ago = now - pd.Timedelta(days=7)
    two_weeks_ago = now - pd.Timedelta(days=14)

    last_7 = df[df["created_at"] >= week_ago]
    prev_7 = df[(df["created_at"] >= two_weeks_ago) & (df["created_at"] < week_ago)]

    platforms = {}
    biggest_change = None
    biggest_pct = -999

    for plat in PLATFORMS:
        cur = int(last_7[last_7["source_platform"] == plat].shape[0])
        prev = int(prev_7[prev_7["source_platform"] == plat].shape[0])
        pct = round((cur - prev) / prev * 100, 1) if prev > 0 else (100.0 if cur > 0 else 0.0)
        platforms[plat] = {
            "last_7_days": cur,
            "prev_7_days": prev,
            "change_pct": pct,
        }
        if pct > biggest_pct:
            biggest_pct = pct
            biggest_change = plat

    direction = "up" if biggest_pct >= 0 else "down"
    top_insight = (
        f"{biggest_change.capitalize()} {direction} {abs(biggest_pct):.0f}% week-over-week"
        if biggest_change else "No data"
    )

    result = {
        "period": f"{week_ago.strftime('%Y-%m-%d')} to {now.strftime('%Y-%m-%d')}",
        "platforms": platforms,
        "top_insight": top_insight,
        "report_path": "output/reports/playbook_analysis.md",
        "charts_path": "output/charts/",
    }

    print(json.dumps(result, indent=2))
    sys.exit(0)


def main():
    parser = argparse.ArgumentParser(description="Spike detection for n8n")
    parser.add_argument("--summary", action="store_true",
                        help="Output 7-day comparison summary instead of spike check")
    args = parser.parse_args()

    try:
        now = datetime.now(timezone.utc)
        df = load_data()

        if args.summary:
            summary(df, now)
        else:
            spike_check(df, now)

    except Exception as e:
        print(json.dumps({
            "spike_detected": False,
            "error": f"{type(e).__name__}: {e}",
        }))
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
