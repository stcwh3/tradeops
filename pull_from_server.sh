#!/bin/bash
# Run on your own computer, not the server. Copies the server's database and logs here,
# then refreshes the daily report and the README track record so they can be committed.
#
# One-time setup (keeps the server address out of the public repo):
#   echo 'export TRADEOPS_SERVER=trader@<server-ip>' >> ~/.zshrc && source ~/.zshrc
set -euo pipefail
cd "$(dirname "$0")"
: "${TRADEOPS_SERVER:?Set TRADEOPS_SERVER first, e.g. export TRADEOPS_SERVER=trader@<server-ip>}"

mkdir -p logs
scp "$TRADEOPS_SERVER:~/tradeops/tradeops.db" tradeops.db
scp "$TRADEOPS_SERVER:~/tradeops/logs/*.log" logs/ 2>/dev/null || echo "(no logs on the server yet)"
.venv/bin/python3 report.py
.venv/bin/python3 track_record.py
echo
echo "Done. Review, then: git add README.md && git commit -m \"docs: update track record\" && git push"
