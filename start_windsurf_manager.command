#!/bin/bash

BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$BASE_DIR" || exit 1

./start_windsurf_manager.sh
STATUS=$?

echo
if [ "$STATUS" -eq 0 ]; then
  echo "Opening Windsurf control panel..."
  open "http://127.0.0.1:3310"
fi

echo
read -r -p "Press Enter to close this window..."
exit "$STATUS"
