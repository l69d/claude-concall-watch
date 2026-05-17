#!/usr/bin/env python3
"""
Summarize a concall transcript via local Ollama (qwen2.5:7b).
Extracts: 5 themes, guidance, capex direction, margin commentary,
key risks, top 3 Q&A exchanges. Output is structured markdown to stdout.

Usage:
    python3 summarize_concall.py <transcript.txt> [--ticker AAPL] [--period 2026-Q1]
    cat transcript.txt | python3 summarize_concall.py - [--ticker AAPL]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import requests

OLLAMA_URL = "http://localhost:11434/api/generate"
# qwen2.5:3b chosen over 7b for memory-constrained Macs (8GB).
# Still strong at structured summarization. Override with --model.
MODEL = "qwen2.5:3b"

PROMPT_TEMPLATE = """You are a Warren Buffett-style analyst summarizing an earnings call transcript for {ticker} ({period}).

Rules:
- Extract only what management actually said. No speculation.
- Each bullet is one short sentence. Quote numbers from the transcript.
- If a section has no information in the transcript, write "Not discussed."
- Do NOT output placeholders, angle brackets, or template syntax.

Output ONLY the following markdown — fill in real content, do not echo the angle-bracket examples below:

### Key themes
Five short bullets summarizing the most important things management said this quarter.

### Guidance
Numeric guidance for next quarter or full year (revenue, margins, EPS). Quote management. Write "None given" if absent.

### Capex / reinvestment
Where capital is being deployed. Quote dollar figures.

### Margin commentary
What management said about gross/operating margins — direction and drivers.

### Risks called out
Three short bullets — risks management itself acknowledged on the call. If fewer than three were discussed, list only what was said.

### Top 3 Q&A
Three numbered items, each with a one-line Q (analyst topic) and one-line A (mgmt response).

### Buffett-lens flags
Three short bullets answering:
1. Is the moat narrative reinforced or eroded this quarter?
2. Is capital allocation sound (buybacks at sensible prices, debt under control)?
3. Any change to earnings predictability or owner-earnings outlook?

---
TRANSCRIPT (may be truncated):

{transcript}
"""


def call_ollama(prompt: str, model: str = MODEL, num_ctx: int = 8192) -> str:
    r = requests.post(
        OLLAMA_URL,
        json={
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.2,
                "num_ctx": num_ctx,
                "num_predict": 1200,
            },
        },
        timeout=420,
    )
    r.raise_for_status()
    return r.json().get("response", "").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("transcript", help="Path to transcript .txt, or '-' for stdin")
    ap.add_argument("--ticker", default="UNKNOWN")
    ap.add_argument("--period", default="UNKNOWN")
    ap.add_argument("--max-chars", type=int, default=24000)
    ap.add_argument("--model", default=MODEL)
    args = ap.parse_args()

    if args.transcript == "-":
        text = sys.stdin.read()
    else:
        text = Path(args.transcript).read_text()

    if len(text) > args.max_chars:
        print(f"[summarize] truncating transcript from {len(text)} to {args.max_chars} chars", file=sys.stderr)
        text = text[: args.max_chars]

    prompt = PROMPT_TEMPLATE.format(ticker=args.ticker, period=args.period, transcript=text)
    print(f"[summarize] calling {args.model}...", file=sys.stderr)
    out = call_ollama(prompt, model=args.model)
    print(out)


if __name__ == "__main__":
    main()
