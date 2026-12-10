#!/bin/bash
# Called by cron on weekdays. Runs the bot, waits for fills, syncs, and writes a report.
cd "$(dirname "$0")" || exit 1
mkdir -p logs
LOG="logs/$(date +%Y-%m-%d).log"
{
  echo "=== $(date) ==="
  .venv/bin/python3 bot.py
  sleep 60
  .venv/bin/python3 bot.py --sync-only
  .venv/bin/python3 report.py
  .venv/bin/python3 track_record.py
} >> "$LOG" 2>&1
