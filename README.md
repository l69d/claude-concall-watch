# concall-watch

A weekly pipeline that tracks the top US, Indian, and Chinese (HK / US-ADR) listed companies by market cap, fetches new earnings call transcripts as they're released, summarizes each one with a **local LLM** (no API key needed), and writes a structured `## Concall log` section to the matching company note in your Obsidian vault.

Pairs with [`/buffett-analyst`](https://github.com/l69d/claude-buffett-analyst) — when that skill runs on a company, it folds the last 4 quarters of concall context into the qualitative analysis.

## What you get

- **Per-company concall log** in your Obsidian vault — last 4–8 quarters, each with: 5 themes, guidance, capex direction, margin commentary, risks, top-3 Q&A, Buffett-lens flags
- **Auto-updated** every Monday morning via `launchd`
- **Manual control** via the `/concall-watch` skill in Claude Code
- **Free** — uses Yahoo Finance for fundamentals and Ollama (qwen2.5:3b) for summarization. No paid APIs.

## Universe

- **US**: Top 100 of S&P 500 by market cap
- **India**: NSE Nifty 100
- **China**: ~50 names — top Hang Seng constituents + US-listed Chinese ADRs (English transcripts only)

Refreshed monthly. Seed lists are in `data/seed/` — easy to edit if you want to track different companies.

## Prerequisites

- [Claude Code](https://docs.anthropic.com/en/docs/claude-code)
- Python 3.8+
- [Ollama](https://ollama.com) installed and running

## Install

```bash
git clone https://github.com/l69d/claude-concall-watch ~/concall-watch
cd ~/concall-watch
pip3 install -r requirements.txt
ollama pull qwen2.5:3b
```

If you also want the `/concall-watch` Claude Code skill:

```bash
mkdir -p ~/.claude/skills/concall-watch
cp -r SKILL.md ~/.claude/skills/concall-watch/   # if shipped
```

## Configure output folder (optional)

By default, notes are written/updated in `~/Obsidian/Consistent Compounding/Companies/`. To use a different folder, set:

```bash
export BUFFETT_VAULT_PATH="/path/to/your/notes/folder"
```

(The same env var that [`buffett-analyst`](https://github.com/l69d/claude-buffett-analyst) uses, so the two skills share notes.)

## Schedule the weekly run

```bash
cp launchd/com.user.concall-watch.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.user.concall-watch.plist
```

Runs every Monday at 7am. Logs land in `logs/<date>.log`. To run it manually:

```bash
./run_weekly.sh
```

## Pipeline

1. `scripts/refresh_universe.py` — pulls S&P 500 from Wikipedia, Nifty 100 + China from seed lists, fetches current market caps via yfinance, ranks and keeps the top N per region. Output: `data/universe.json` (refreshed monthly).
2. `scripts/check_earnings_calendar.py` — queries yfinance for each company's most recent earnings date; returns those that reported in the last 7 days.
3. `scripts/fetch_transcript.py` — country-specific transcript fetchers:
   - **US / US-ADR**: Motley Fool transcript index walk
   - **India** (`.NS`): Screener.in concall summaries (best effort)
   - **HK** (`.HK`): Falls through to the US fetcher via known ADR remap (e.g. `0700.HK` → `TCEHY`); native HKEx PDF parsing not yet implemented
4. `scripts/summarize_concall.py` — local Ollama (`qwen2.5:3b`) call with a Buffett-flavored prompt → structured markdown.
5. `scripts/update_obsidian.py` — appends/updates a `### YYYY-Qx (released <date>)` subsection under `## Concall log` in `Companies/<Name>.md`. Creates a skeleton note if missing.

## Manual control via /concall-watch skill

```
/concall-watch refresh-universe         # rebuild universe.json
/concall-watch fetch AAPL 2026-Q2       # one-off fetch + summarize + write
/concall-watch status                   # last run, universe age, transcripts pending
/concall-watch summary RELIANCE.NS      # print latest concall summary
/concall-watch run-weekly               # run the full weekly pipeline now
```

## Layout

```
concall-watch/
├── scripts/
│   ├── refresh_universe.py
│   ├── check_earnings_calendar.py
│   ├── fetch_transcript.py
│   ├── summarize_concall.py
│   └── update_obsidian.py
├── data/
│   ├── universe.json              # gitignored — regenerated monthly
│   ├── transcripts/<TICKER>/*.txt # gitignored — raw transcripts
│   └── seed/                      # initial seed lists (committed)
├── logs/                          # gitignored
├── launchd/com.user.concall-watch.plist
├── run_weekly.sh
├── requirements.txt
└── README.md
```

## Limitations

- **Transcript coverage** is best-effort. Motley Fool covers ~all S&P 500 + most major ADRs within 24h of a call. Indian coverage via Screener.in is spottier (some companies don't post English transcripts). Native HK transcripts are not yet handled (planned).
- **Local LLM quality**: qwen2.5:3b is a 3B-parameter model — great at structured extraction but won't catch every nuance. If you have an Anthropic API key and prefer Sonnet, swap `call_ollama` in `summarize_concall.py` for a Claude API call.
- **Data freshness**: Yahoo Finance market caps and earnings dates can lag by a few hours after a call. Run the pipeline a day or two after a known release if you don't see results.
- **Not investment advice**: This is an analytical tool. Outputs are LLM-generated summaries of public information; verify against primary sources before acting.

## License

MIT
