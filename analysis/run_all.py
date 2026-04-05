"""
run_all.py — Run the entire Part 2 analysis pipeline in sequence.

Usage:
    python run_all.py           # run everything
    python run_all.py --dry-run # print what would run
"""

import argparse
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "output"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "pipeline_run.log"

SCRIPTS = [
    "analysis/01_temporal_analysis.py",
    "analysis/02_content_format.py",
    "analysis/03_crossover_analysis.py",
    "analysis/04_sentiment_trajectory.py",
    "analysis/05_developer_adoption.py",
    "analysis/06_generate_report.py",
]

OUTPUT_FILES = [
    "output/charts/01_monthly_volume.png",
    "output/charts/01_github_star_curve.png",
    "output/charts/02_reddit_format.png",
    "output/charts/02_title_patterns.png",
    "output/charts/02_youtube_duration.png",
    "output/charts/02_youtube_intent.png",
    "output/charts/03_tier_engagement.png",
    "output/charts/03_crossover_timing.png",
    "output/charts/03_escape_rate.png",
    "output/charts/04_sentiment_timeline.png",
    "output/charts/04_topic_sentiment.png",
    "output/charts/04_hn_comment_sentiment.png",
    "output/charts/05_cumulative_stars.png",
    "output/charts/05_cookbook_sdk_ratio.png",
    "output/charts/05_repo_languages.png",
    "output/charts/05_show_hn_ratio.png",
    "output/reports/01_temporal_findings.txt",
    "output/reports/02_content_findings.txt",
    "output/reports/03_crossover_findings.txt",
    "output/reports/04_sentiment_findings.txt",
    "output/reports/05_developer_findings.txt",
    "output/reports/playbook_analysis.md",
    "output/reports/report_metadata.json",
]


def ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def log_and_print(msg: str, log_fh):
    line = f"[{ts()}] {msg}"
    print(msg)
    log_fh.write(line + "\n")
    log_fh.flush()


def main():
    parser = argparse.ArgumentParser(description="Run Part 2 analysis pipeline")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would run without executing")
    args = parser.parse_args()

    if args.dry_run:
        print("DRY RUN — would execute the following scripts:\n")
        for i, script in enumerate(SCRIPTS, 1):
            print(f"  {i}. python3 {script}")
        print(f"\nOutputs would be written to:")
        for f in OUTPUT_FILES:
            print(f"  {ROOT / f}")
        print(f"\nLog would be written to: {LOG_FILE}")
        sys.exit(0)

    pipeline_start = time.monotonic()
    results = []

    with open(LOG_FILE, "a") as log_fh:
        log_and_print("=" * 60, log_fh)
        log_and_print("PIPELINE START", log_fh)
        log_and_print("=" * 60, log_fh)

        for script in SCRIPTS:
            name = Path(script).name
            log_and_print(f"Running {name}...", log_fh)
            t0 = time.monotonic()

            try:
                proc = subprocess.run(
                    [sys.executable, str(ROOT / script)],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=600,
                )
                elapsed = time.monotonic() - t0

                log_fh.write(proc.stdout)
                if proc.stderr:
                    log_fh.write(proc.stderr)

                if proc.returncode == 0:
                    log_and_print(f"  {name} complete ({elapsed:.1f}s)", log_fh)
                    results.append((name, True, elapsed, None))
                else:
                    err = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "unknown error"
                    log_and_print(f"  {name} FAILED: {err}", log_fh)
                    results.append((name, False, elapsed, err))

            except subprocess.TimeoutExpired:
                elapsed = time.monotonic() - t0
                log_and_print(f"  {name} FAILED: timeout after 600s", log_fh)
                results.append((name, False, elapsed, "timeout"))

            except Exception as e:
                elapsed = time.monotonic() - t0
                log_and_print(f"  {name} FAILED: {e}", log_fh)
                results.append((name, False, elapsed, str(e)))

        total_time = time.monotonic() - pipeline_start

        # Summary
        log_and_print("", log_fh)
        log_and_print("=" * 60, log_fh)
        log_and_print("PIPELINE SUMMARY", log_fh)
        log_and_print("=" * 60, log_fh)

        passed = [r for r in results if r[1]]
        failed = [r for r in results if not r[1]]

        for name, ok, elapsed, err in results:
            status = "PASS" if ok else "FAIL"
            log_and_print(f"  [{status}] {name} ({elapsed:.1f}s)", log_fh)
            if err:
                log_and_print(f"         {err}", log_fh)

        log_and_print(f"\n  Passed: {len(passed)}/{len(results)}", log_fh)
        log_and_print(f"  Failed: {len(failed)}/{len(results)}", log_fh)
        log_and_print(f"  Total runtime: {total_time:.1f}s", log_fh)

        log_and_print(f"\n  Output files:", log_fh)
        for f in OUTPUT_FILES:
            full = ROOT / f
            exists = full.exists()
            marker = "ok" if exists else "MISSING"
            log_and_print(f"    [{marker}] {f}", log_fh)

        log_and_print(f"\n  Final report: output/reports/playbook_analysis.md", log_fh)
        log_and_print(f"  Pipeline log: {LOG_FILE}", log_fh)

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
