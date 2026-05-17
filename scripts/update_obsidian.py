#!/usr/bin/env python3
"""
Append/update a concall summary in the company's Obsidian note.
Appends under the `## Concall log` section, with sub-sections per quarter.
If the note doesn't exist, creates a skeleton (just frontmatter + concall log)
that `/buffett-analyst` will fill in on its next run.

Usage:
    python3 update_obsidian.py --ticker AAPL --name "Apple" --period 2026-Q1 \\
            --report-date 2026-04-25 --region US --summary-file <path>
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path

VAULT = Path(
    os.environ.get("BUFFETT_VAULT_PATH")
    or os.path.expanduser("~/Obsidian/Consistent Compounding/Companies")
)

SECTION_HEADER = "## Concall log"


def _company_path(name: str) -> Path:
    return VAULT / f"{name}.md"


def _ensure_skeleton(path: Path, ticker: str, name: str, region: str) -> None:
    """Create a minimal company note if missing. /buffett-analyst will fill out later."""
    if path.exists():
        return
    country_map = {"US": "united-states", "IN": "india", "CN": "china"}
    country_tag = country_map.get(region, region.lower())
    skeleton = f"""---
type: hub
category: company
ticker: {ticker.replace('.NS', '').replace('.HK', '').replace('-', '.')}
tags: [company, {country_tag}]
last_analyzed: null
verdict: null
---

# {name}

## Buffett 5-liner
_Pending — run `/buffett-analyst {name}` to generate._

## Business model
_Pending._

## Moat thesis
_Pending._

## Financial quality
_Pending._

## Valuation
_Pending._

## Risks
_Pending._

## Verdict
_Pending._

## Concall log

## Connected to

## Open questions
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(skeleton)
    print(f"[obsidian] created skeleton: {path}", file=sys.stderr)


def _upsert_quarter(note: str, period: str, report_date: str, summary: str) -> str:
    """Insert/replace the `### {period}` subsection inside `## Concall log`."""
    sub_header = f"### {period} (released {report_date})"
    sub_block = f"{sub_header}\n\n{summary.strip()}\n"

    # Locate `## Concall log` section bounds.
    log_idx = note.find(SECTION_HEADER)
    if log_idx == -1:
        # Append the section at end-of-file
        return note.rstrip() + f"\n\n{SECTION_HEADER}\n\n{sub_block}\n"

    # Find the end of the Concall log section (next H2 or EOF)
    after = note[log_idx + len(SECTION_HEADER):]
    next_h2 = re.search(r"\n## [^\n]", after)
    section_end = log_idx + len(SECTION_HEADER) + (next_h2.start() if next_h2 else len(after))
    section_body = note[log_idx + len(SECTION_HEADER): section_end]

    # Check if this period already has a subsection — replace it
    pattern = re.compile(rf"### {re.escape(period)} \(released [^\n)]*\)\n.*?(?=\n### |\Z)", re.S)
    if pattern.search(section_body):
        new_body = pattern.sub(sub_block.rstrip() + "\n", section_body)
    else:
        # Prepend new quarter at the top of the section (newest first)
        new_body = "\n\n" + sub_block + section_body.lstrip()

    return note[: log_idx + len(SECTION_HEADER)] + new_body + note[section_end:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--period", required=True, help="e.g. 2026-Q1")
    ap.add_argument("--report-date", required=True, help="YYYY-MM-DD")
    ap.add_argument("--region", default="US")
    ap.add_argument("--summary-file", required=True)
    args = ap.parse_args()

    summary = Path(args.summary_file).read_text()
    path = _company_path(args.name)
    _ensure_skeleton(path, args.ticker, args.name, args.region)
    note = path.read_text()
    new = _upsert_quarter(note, args.period, args.report_date, summary)
    path.write_text(new)
    print(f"[obsidian] updated {path}: {args.period}", file=sys.stderr)


if __name__ == "__main__":
    main()
