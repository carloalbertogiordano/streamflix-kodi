#!/bin/bash
# Starts the packed backend and checks that it answers.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
tar xzf dist/streamflix-backend-linux-x64.tar.gz -C "$work"
STREAMFLIX_BACKEND_PORT=38999 JAVA_TOOL_OPTIONS="-Duser.home=$work" "$work/streamflix-backend/bin/streamflix-backend" > "$work/log" 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null || true; wait $pid 2>/dev/null || true; rm -rf "$work"' EXIT
for _ in $(seq 60); do
    if count=$(curl -fs http://127.0.0.1:38999/api/providers | python3 -c 'import json, sys; print(len(json.load(sys.stdin)))' 2>/dev/null); then
        echo "$count providers"
        [ "$count" -gt 10 ]
        exit
    fi
    sleep 0.5
done
cat "$work/log"
exit 1
