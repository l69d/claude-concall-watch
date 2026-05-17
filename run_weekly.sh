#!/usr/bin/env bash
# Weekly concall-watch run: refresh universe (monthly), check recent earnings,
# fetch + summarize + write to Obsidian for each new transcript.
set -euo pipefail

REPO="$HOME/concall-watch"
PYTHON="${PYTHON:-$HOME/anaconda3/bin/python3}"
LOG_DIR="$REPO/logs"
TODAY=$(date +%Y-%m-%d)
LOG="$LOG_DIR/$TODAY.log"

mkdir -p "$LOG_DIR"

log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }

cd "$REPO"

# --- 1. Refresh universe (only if older than 30 days) ---
UNIV="$REPO/data/universe.json"
NEED_REFRESH=1
if [[ -f "$UNIV" ]]; then
  AGE_DAYS=$(( ($(date +%s) - $(stat -f %m "$UNIV")) / 86400 ))
  if [[ $AGE_DAYS -lt 30 ]]; then
    NEED_REFRESH=0
    log "universe.json is ${AGE_DAYS}d old, skipping refresh"
  fi
fi
if [[ $NEED_REFRESH -eq 1 ]]; then
  log "refreshing universe..."
  "$PYTHON" scripts/refresh_universe.py 2>&1 | tee -a "$LOG"
fi

# --- 2. Find recent earnings reports (last 7 days) ---
CAL_FILE="$REPO/data/.cache/calendar-$TODAY.json"
mkdir -p "$(dirname "$CAL_FILE")"
log "checking earnings calendar..."
"$PYTHON" scripts/check_earnings_calendar.py --days 7 > "$CAL_FILE" 2>>"$LOG"

NUM_REPORTS=$("$PYTHON" -c "import json; print(len(json.load(open('$CAL_FILE'))['reports']))")
log "found $NUM_REPORTS new earnings reports"

if [[ $NUM_REPORTS -eq 0 ]]; then
  log "nothing to do — exit"
  exit 0
fi

# --- 3. For each, fetch + summarize + update Obsidian ---
"$PYTHON" - <<PYEOF | tee -a "$LOG"
import json, subprocess, sys, os
from pathlib import Path

REPO = Path("$REPO")
PY = "$PYTHON"
cal = json.load(open("$CAL_FILE"))
ok = err = 0

for r in cal["reports"]:
    ticker, name, period, region, rdate = r["ticker"], r["name"], r["period"], r["region"], r["report_date"]
    print(f"[run] {ticker} {period} ({region})", flush=True)
    # 1. fetch
    tx = subprocess.run(
        [PY, str(REPO / "scripts/fetch_transcript.py"), "--ticker", ticker, "--period", period, "--region", region],
        capture_output=True, text=True
    )
    if tx.returncode != 0:
        print(f"[run]   fetch failed: {tx.stderr.strip().splitlines()[-1] if tx.stderr else 'unknown'}", flush=True)
        err += 1
        continue
    tx_path = tx.stdout.strip().splitlines()[-1]
    # 2. summarize
    sm = subprocess.run(
        [PY, str(REPO / "scripts/summarize_concall.py"), tx_path, "--ticker", ticker, "--period", period],
        capture_output=True, text=True
    )
    if sm.returncode != 0 or not sm.stdout.strip():
        print(f"[run]   summarize failed", flush=True)
        err += 1
        continue
    sm_path = REPO / "data" / "transcripts" / ticker.replace("/", "_") / f"{period}.summary.md"
    sm_path.write_text(sm.stdout)
    # 3. update obsidian
    up = subprocess.run(
        [PY, str(REPO / "scripts/update_obsidian.py"),
         "--ticker", ticker, "--name", name, "--period", period,
         "--report-date", rdate, "--region", region, "--summary-file", str(sm_path)],
        capture_output=True, text=True
    )
    if up.returncode != 0:
        print(f"[run]   obsidian failed: {up.stderr.strip()}", flush=True)
        err += 1
        continue
    ok += 1
    print(f"[run]   OK", flush=True)

print(f"[run] done — {ok} ok, {err} failed")
PYEOF

log "weekly run complete"
