"""
06 Generate Playbook Report
- Reads all findings files from output/reports/
- Calls Claude API to synthesise a growth playbook
- Saves playbook_analysis.md and report_metadata.json
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import anthropic
from dotenv import load_dotenv

# ── paths ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "output" / "reports"

FINDINGS_FILES = [
    "01_temporal_findings.txt",
    "02_content_findings.txt",
    "03_crossover_findings.txt",
    "04_sentiment_findings.txt",
    "05_developer_findings.txt",
]

# ── load env ───────────────────────────────────────────────────────────
# Try .env in analysis dir first, then project root
load_dotenv(ROOT / ".env", override=True)
load_dotenv(ROOT.parent / ".env", override=True)

# ═══════════════════════════════════════════════════════════════════════
# Step 1: Read all findings
# ═══════════════════════════════════════════════════════════════════════
print("Step 1: Reading findings files...")

sections = []
for fname in FINDINGS_FILES:
    path = REPORT_DIR / fname
    if path.exists():
        content = path.read_text(encoding="utf-8")
        sections.append(f"--- {fname} ---\n{content}")
        print(f"  Read {fname} ({len(content)} chars)")
    else:
        print(f"  WARNING: {fname} not found, skipping")

all_findings_text = "\n\n".join(sections)
print(f"  Total findings text: {len(all_findings_text)} chars")

# ═══════════════════════════════════════════════════════════════════════
# Step 2: Call Claude API
# ═══════════════════════════════════════════════════════════════════════
print("\nStep 2: Calling Claude API...")

MODEL = "claude-sonnet-4-20250514"

system_prompt = (
    "You are a senior growth engineer writing a competitive intelligence report. "
    "You write in direct, specific language. Every claim must reference a specific number. "
    "Never use vague language like 'significant' or 'notable' without a number attached. "
    "The audience is a growth team at a competing AI company."
)

user_prompt = f"""
Here are the actual findings from our data analysis of Claude's viral growth across \
59,481 public events spanning Reddit, Hacker News, GitHub, YouTube, and Twitter.

FINDINGS FROM DATA:
{all_findings_text}

Write a growth engineering playbook analysis with these exact sections:

1. THE CENTRAL FINDING (2 paragraphs)
   What is the single most important pattern we found? What does it mean for growth?

2. THE RELAY RACE MODEL (3 paragraphs)
   How do the platforms connect causally?
   What is the lag between each node?
   Back every claim with a specific number from the findings.

3. FIVE KEY INSIGHTS (one paragraph each)
   Each must be counterintuitive or non-obvious.
   Each must reference a specific metric.
   Each must end with: "Growth implication: [one sentence]"

4. WHAT DOES NOT WORK (1 paragraph)
   What patterns in the data suggest approaches that look good but don't actually drive engagement?

5. THE REPLICABLE MECHANICS (bullet list)
   Specific, numbered steps a growth team could execute based on what we found.
   Reference the data for each step.
"""

client = anthropic.Anthropic()

message = client.messages.create(
    model=MODEL,
    max_tokens=4000,
    system=system_prompt,
    messages=[{"role": "user", "content": user_prompt}],
)

response_text = message.content[0].text
print(f"  Response received: {len(response_text)} chars")
print(f"  Usage: {message.usage.input_tokens} input, {message.usage.output_tokens} output tokens")

# ═══════════════════════════════════════════════════════════════════════
# Step 3: Save outputs
# ═══════════════════════════════════════════════════════════════════════
print("\nStep 3: Saving outputs...")

# Save playbook
playbook_path = REPORT_DIR / "playbook_analysis.md"
playbook_path.write_text(response_text, encoding="utf-8")
print(f"  Saved {playbook_path}")

# Save metadata
metadata = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "total_events_analyzed": 59481,
    "platforms_covered": ["reddit", "hackernews", "github", "youtube", "twitter"],
    "model_used": MODEL,
    "findings_files_used": FINDINGS_FILES,
    "input_tokens": message.usage.input_tokens,
    "output_tokens": message.usage.output_tokens,
}

metadata_path = REPORT_DIR / "report_metadata.json"
metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
print(f"  Saved {metadata_path}")

print(f"\nReport generated at {playbook_path}")
