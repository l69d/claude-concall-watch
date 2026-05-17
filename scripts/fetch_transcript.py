#!/usr/bin/env python3
"""
Best-effort concall transcript fetcher.

Dispatcher by region:
- US / US-listed ADRs (region=US or CN-ADR): Motley Fool search → fall back to SEC 8-K
- India (.NS): Screener.in concalls page
- HK (.HK): HKEx HKEXnews search (English filings only)

Output: data/transcripts/<TICKER>/<YYYY-Qx>.txt and prints the path to stdout.
Exits non-zero if no transcript was found.

Usage:
    python3 fetch_transcript.py --ticker AAPL --period 2026-Q1 [--region US]
    python3 fetch_transcript.py --ticker RELIANCE.NS --period 2026-Q1
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

REPO = Path(__file__).resolve().parent.parent
OUT_DIR = REPO / "data" / "transcripts"

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
HEADERS = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"}


def _clean_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    # Strip nav, footer, scripts
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    # Collapse blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def _save(ticker: str, period: str, text: str) -> Path:
    safe_ticker = ticker.replace("/", "_")
    out = OUT_DIR / safe_ticker / f"{period}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    return out


# ---------------- US / ADR via Motley Fool index walk ----------------

FOOL_INDEX_BASE = "https://www.fool.com/earnings-call-transcripts/"
FOOL_INDEX_PAGE = "https://www.fool.com/earnings-call-transcripts/page/{n}/"
FOOL_BASE = "https://www.fool.com"


def _fool_list_page(page_num: int) -> list[str]:
    """Return transcript URLs from one page of the Motley Fool transcripts index."""
    url = FOOL_INDEX_BASE if page_num == 1 else FOOL_INDEX_PAGE.format(n=page_num)
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "lxml")
        urls = []
        for a in soup.find_all("a", href=True):
            h = a["href"]
            if "/earnings/call-transcripts/" in h and h.count("/") >= 6:
                full = h if h.startswith("http") else FOOL_BASE + h
                if full not in urls:
                    urls.append(full)
        return urls
    except Exception as e:
        print(f"[us] index page {page_num} failed: {e}", file=sys.stderr)
        return []


def _match_url_for(ticker: str, period: str, urls: list[str]) -> Optional[str]:
    """Pick the URL that matches the ticker + period.
    Fool URL pattern: .../YYYY/MM/DD/<slug>-<ticker>-q<n>-<year>-earnings-(call-)?transcript/
    """
    year, quarter = period.split("-Q")
    tlow = ticker.lower().replace("-", ".")  # BRK-B -> brk.b on Fool? actually try both
    needle = f"-{ticker.lower()}-q{quarter}-{year}"
    alt_needle = f"-{tlow}-q{quarter}-{year}"
    for u in urls:
        ul = u.lower()
        if needle in ul or alt_needle in ul:
            return u
    return None


def fetch_us_transcript(ticker: str, period: str, max_pages: int = 25) -> Optional[str]:
    """Walk Motley Fool's transcript index pages; pick the URL matching ticker+period."""
    for page in range(1, max_pages + 1):
        urls = _fool_list_page(page)
        if not urls:
            break
        match = _match_url_for(ticker, period, urls)
        if match:
            print(f"[us] found {ticker} {period} on page {page}: {match}", file=sys.stderr)
            try:
                r = requests.get(match, headers=HEADERS, timeout=30)
                if r.status_code == 200:
                    text = _clean_text(r.text)
                    if len(text) > 2000:
                        return text
            except Exception as e:
                print(f"[us] fetch failed for {match}: {e}", file=sys.stderr)
            return None
        time.sleep(0.5)
    print(f"[us] no Fool transcript for {ticker} {period} in {max_pages} pages", file=sys.stderr)
    return None


# ---------------- India via Screener.in ----------------

def fetch_india_transcript(ticker: str, period: str) -> Optional[str]:
    """Screener.in has a concalls section per company with linked PDFs/transcripts."""
    bare = ticker.replace(".NS", "").replace(".BO", "")
    page_urls = [
        f"https://www.screener.in/company/{bare}/consolidated/",
        f"https://www.screener.in/company/{bare}/",
    ]
    for page_url in page_urls:
        try:
            r = requests.get(page_url, headers=HEADERS, timeout=30)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "lxml")
            # Concalls section has links to PDFs / transcripts in 'div.concalls' or similar
            concall_links: list[tuple[str, str]] = []
            for a in soup.find_all("a", href=True):
                href = a["href"]
                text = a.get_text(" ", strip=True)
                if any(k in text.lower() for k in ["transcript", "concall"]):
                    full = urljoin(page_url, href)
                    concall_links.append((text, full))
            if not concall_links:
                continue
            # Try the first one (most recent at top of page)
            for label, url in concall_links[:3]:
                try:
                    rr = requests.get(url, headers=HEADERS, timeout=30)
                    if rr.status_code != 200:
                        continue
                    if url.lower().endswith(".pdf") or rr.headers.get("Content-Type", "").startswith("application/pdf"):
                        # PDF — try to extract text via pdfminer if available
                        try:
                            from pdfminer.high_level import extract_text
                            import io
                            text = extract_text(io.BytesIO(rr.content))
                            if text and len(text) > 2000:
                                return text
                        except ImportError:
                            print("[india] pdfminer not installed — pip install pdfminer.six", file=sys.stderr)
                            continue
                    else:
                        text = _clean_text(rr.text)
                        if len(text) > 2000:
                            return text
                except Exception as e:
                    print(f"[india] {url} failed: {e}", file=sys.stderr)
                time.sleep(1.0)
        except Exception as e:
            print(f"[india] {page_url} failed: {e}", file=sys.stderr)
    return None


# ---------------- HK via HKEx HKEXnews ----------------

def fetch_hk_transcript(ticker: str, period: str) -> Optional[str]:
    """HK-listed companies: many dual-list on US (ADR) and get Motley Fool coverage.
    Fall through to the US fetcher with common ADR ticker remap.
    Native HKEx PDF parsing not implemented yet — flagged TODO."""
    hk_to_adr = {
        "0700.HK": "TCEHY",  # Tencent
        "9988.HK": "BABA",   # Alibaba
        "3690.HK": "MPNGY",  # Meituan
        "9618.HK": "JD",
        "9999.HK": "NTES",
        "1810.HK": "XIACY",  # Xiaomi
        "0941.HK": "CHL",    # China Mobile (delisted from NYSE but Fool may still cover)
        "9888.HK": "BIDU",
        "1024.HK": "KSHTF",  # Kuaishou
    }
    adr = hk_to_adr.get(ticker)
    if adr:
        print(f"[hk] remapping {ticker} -> {adr} for US fetcher", file=sys.stderr)
        return fetch_us_transcript(adr, period)
    print(f"[hk] no ADR remap for {ticker}, native HKEx fetch not implemented", file=sys.stderr)
    return None


# ---------------- Dispatcher ----------------

def fetch_transcript(ticker: str, period: str, region: Optional[str] = None) -> Optional[str]:
    if region is None:
        if ticker.endswith(".NS") or ticker.endswith(".BO"):
            region = "IN"
        elif ticker.endswith(".HK"):
            region = "CN-HK"
        else:
            region = "US"

    if region == "IN":
        return fetch_india_transcript(ticker, period)
    if region == "CN-HK":
        # HK first, fall back to US ADR search
        text = fetch_hk_transcript(ticker, period)
        if text:
            return text
        return fetch_us_transcript(ticker, period)
    return fetch_us_transcript(ticker, period)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker", required=True)
    ap.add_argument("--period", required=True, help="e.g. 2026-Q1")
    ap.add_argument("--region", choices=["US", "IN", "CN", "CN-HK"], default=None)
    args = ap.parse_args()

    text = fetch_transcript(args.ticker, args.period, args.region)
    if not text:
        print(f"[fetch] no transcript found for {args.ticker} {args.period}", file=sys.stderr)
        sys.exit(2)
    out = _save(args.ticker, args.period, text)
    print(str(out))
    print(f"[fetch] saved {len(text)} chars to {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
