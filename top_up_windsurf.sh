#!/usr/bin/env bash

set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COUNT="${1:-1}"
CONTROL_PORT="${CONTROL_PORT:-3310}"

if [[ "$COUNT" != "1" && "$COUNT" != "3" ]]; then
  echo "Usage: $0 [1|3]" >&2
  exit 1
fi

"$BASE_DIR/start_windsurf_manager.sh"

echo
echo "Starting Windsurf top-up job: count=$COUNT"
curl -sS \
  -X POST \
  -H 'Content-Type: application/json' \
  --data "{\"count\":$COUNT}" \
  "http://127.0.0.1:${CONTROL_PORT}/jobs/register"
echo
echo
echo "Open panel: http://127.0.0.1:${CONTROL_PORT}"
