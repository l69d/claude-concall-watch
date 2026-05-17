#!/usr/bin/env python3
"""
Find companies in the universe that reported earnings in the last N days.
Reads data/universe.json, queries yfinance Ticker.earnings_dates,
emits a JSON list of {ticker, name, region, report_date, period} to stdout.

Usage:
    python3 check_earnings_calendar.py [--days 7] [--universe data/universe.json]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import pandas as pd
import yfinance as yf

REPO = Path(__file__).resolve().parent.parent


def _quarter_label(d: datetime) -> str:
    return f"{d.year}-Q{((d.month - 1) // 3) + 1}"


def _last_report(ticker: str, lookback_days: int = 90, retries: int = 3) -> Optional[datetime]:
    """Return the most recent earnings date strictly in the past, or None."""
    for attempt in range(retries):
        try:
            t = yf.Ticker(ticker)
            df = t.earnings_dates
            if df is None or len(df) == 0:
                return None
            # earnings_dates index is tz-aware datetime
            df = df.dropna(how="all")
            now = pd.Timestamp.now(tz=df.index.tz) if df.index.tz else pd.Timestamp.now()
            past = df[df.index < now]
            if len(past) == 0:
                return None
            most_recent = past.index.max()
            return most_recent.to_pydatetime()
        except Exception as e:
            msg = str(e)
            if "Too Many Requests" in msg or "Rate limit" in msg.lower():
                wait = 8.0 * (2 ** attempt)
                time.sleep(wait)
                continue
            return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="Look-back window (days)")
    ap.add_argument("--universe", default=str(REPO / "data" / "universe.json"))
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    universe = json.loads(Path(args.universe).read_text())
    companies = universe["companies"]
    print(f"[cal] checking {len(companies)} companies for earnings in last {args.days}d...", file=sys.stderr)

    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    recent: list[dict] = []

    def _check(c: dict) -> Optional[dict]:
        d = _last_report(c["ticker"])
        if d is None:
            return None
        # normalize to UTC for comparison
        d_utc = d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
        if d_utc < cutoff:
            return None
        return {
            "ticker": c["ticker"],
            "name": c["name"],
            "region": c["region"],
            "report_date": d_utc.date().isoformat(),
            "period": _quarter_label(d_utc),
        }

    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for r in ex.map(_check, companies):
            if r:
                recent.append(r)

    print(f"[cal] {len(recent)} reports in window", file=sys.stderr)
    print(json.dumps({"checked_at": datetime.now(timezone.utc).isoformat(), "reports": recent}, indent=2))


if __name__ == "__main__":
    main()
