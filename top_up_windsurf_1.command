#!/bin/bash

BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$BASE_DIR" || exit 1

./top_up_windsurf.sh 1
STATUS=$?

echo
read -r -p "Press Enter to close this window..."
exit "$STATUS"
