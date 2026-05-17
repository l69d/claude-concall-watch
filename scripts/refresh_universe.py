#!/usr/bin/env python3
"""
Build data/universe.json — top US (S&P 500 by market cap), top Indian (Nifty 100),
and curated Chinese (HK + ADR) companies.

Usage:
    python3 refresh_universe.py [--us-top 100] [--in-top 100] [--cn-top 50]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

import io

import pandas as pd
import requests
import yfinance as yf

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"
SEED = DATA / "seed"
OUT = DATA / "universe.json"

SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
NIFTY100_URL = "https://en.wikipedia.org/wiki/NIFTY_100"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


def _read_html(url: str) -> list[pd.DataFrame]:
    """Wikipedia blocks pandas' default UA — fetch via requests, parse via pandas."""
    r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    return pd.read_html(io.StringIO(r.text))


def _normalize_us_ticker(t: str) -> str:
    return t.strip().upper().replace(".", "-")


def get_sp500_tickers() -> list[str]:
    tables = _read_html(SP500_URL)
    df = tables[0]
    return [_normalize_us_ticker(s) for s in df["Symbol"].tolist()]


def get_nifty100_tickers() -> list[str]:
    """Return Nifty 100 tickers with .NS suffix for yfinance."""
    try:
        tables = _read_html(NIFTY100_URL)
    except Exception as e:
        print(f"[india] wiki fetch failed ({e}), falling back to seed", file=sys.stderr)
        return _read_seed("india_seed.txt")
    for t in tables:
        cols = [str(c).lower() for c in t.columns]
        if any("symbol" in c for c in cols):
            sym_col = [c for c in t.columns if "symbol" in str(c).lower()][0]
            return [f"{s.strip()}.NS" for s in t[sym_col].dropna().astype(str)]
    print("[india] wiki table shape unexpected, falling back to seed", file=sys.stderr)
    return _read_seed("india_seed.txt")


def get_china_tickers() -> list[str]:
    return _read_seed("china_seed.txt")


def _read_seed(name: str) -> list[str]:
    path = SEED / name
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


def _fetch_one(ticker: str, retries: int = 3, base_delay: float = 8.0) -> Optional[dict]:
    for attempt in range(retries):
        try:
            t = yf.Ticker(ticker)
            info = t.info
            mcap = info.get("marketCap")
            if not mcap or mcap <= 0:
                return None
            return {
                "ticker": ticker,
                "name": info.get("longName") or info.get("shortName") or ticker,
                "sector": info.get("sector"),
                "industry": info.get("industry"),
                "country": info.get("country"),
                "currency": info.get("currency"),
                "exchange": info.get("exchange"),
                "market_cap": int(mcap),
                "website": info.get("website"),
            }
        except Exception as e:
            msg = str(e)
            if "Too Many Requests" in msg or "Rate limit" in msg.lower():
                wait = base_delay * (2 ** attempt)
                print(f"[fetch] {ticker} rate-limited, sleeping {wait:.0f}s (try {attempt+1}/{retries})", file=sys.stderr)
                time.sleep(wait)
                continue
            print(f"[fetch] {ticker} failed: {e}", file=sys.stderr)
            return None
    print(f"[fetch] {ticker} exhausted retries", file=sys.stderr)
    return None


def fetch_market_caps(tickers: list[str], max_workers: int = 8) -> list[dict]:
    rows: list[dict] = []
    print(f"[fetch] fetching {len(tickers)} tickers (workers={max_workers})...", file=sys.stderr)
    start = time.time()
    with cf.ThreadPoolExecutor(max_workers=max_workers) as ex:
        for r in ex.map(_fetch_one, tickers):
            if r:
                rows.append(r)
    print(f"[fetch] got {len(rows)}/{len(tickers)} in {time.time()-start:.1f}s", file=sys.stderr)
    return rows


def tag_country(rows: list[dict], country: str) -> list[dict]:
    for r in rows:
        r["region"] = country
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--us-top", type=int, default=100)
    ap.add_argument("--in-top", type=int, default=100)
    ap.add_argument("--cn-top", type=int, default=50)
    ap.add_argument("--skip-us", action="store_true")
    ap.add_argument("--skip-in", action="store_true")
    ap.add_argument("--skip-cn", action="store_true")
    args = ap.parse_args()

    universe: list[dict] = []

    if not args.skip_us:
        print("[us] reading S&P 500 list...", file=sys.stderr)
        us_seed = get_sp500_tickers()
        us_rows = fetch_market_caps(us_seed)
        us_rows.sort(key=lambda r: r["market_cap"], reverse=True)
        us_top = tag_country(us_rows[: args.us_top], "US")
        universe.extend(us_top)
        print(f"[us] top {len(us_top)} kept", file=sys.stderr)

    if not args.skip_in:
        print("[in] reading Nifty 100 list...", file=sys.stderr)
        in_seed = get_nifty100_tickers()
        in_rows = fetch_market_caps(in_seed)
        in_rows.sort(key=lambda r: r["market_cap"], reverse=True)
        in_top = tag_country(in_rows[: args.in_top], "IN")
        universe.extend(in_top)
        print(f"[in] top {len(in_top)} kept", file=sys.stderr)

    if not args.skip_cn:
        print("[cn] reading China seed list...", file=sys.stderr)
        cn_seed = get_china_tickers()
        # HK tickers rate-limit aggressively — lower concurrency
        cn_rows = fetch_market_caps(cn_seed, max_workers=3)
        cn_rows.sort(key=lambda r: r["market_cap"], reverse=True)
        cn_top = tag_country(cn_rows[: args.cn_top], "CN")
        universe.extend(cn_top)
        print(f"[cn] top {len(cn_top)} kept", file=sys.stderr)

    payload = {
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "counts": {
            "US": sum(1 for r in universe if r["region"] == "US"),
            "IN": sum(1 for r in universe if r["region"] == "IN"),
            "CN": sum(1 for r in universe if r["region"] == "CN"),
        },
        "companies": universe,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, default=str))
    print(f"[done] wrote {OUT} — {sum(payload['counts'].values())} companies", file=sys.stderr)


if __name__ == "__main__":
    main()
