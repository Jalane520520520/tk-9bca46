#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "$0")/common.sh"
run_folders "${1:-$(date +%Y%m%d-%H%M%S)}"
if [ -e "$ev/state.json" ]; then
  echo "run $run already exists: pick a new RUN, or run cleanup.sh $run first" >&2
  exit 1
fi
mkdir -p "$ev"
cd "$root"
nohup "$py" "$here/serve.py" "$ev" "${@:2}" >"$ev/server.log" 2>&1 &
echo $! >"$ev/launch.pid"
for _ in $(seq 1 60); do
  if [ -s "$ev/state.json" ]; then
    url="$(state_get url)"
    if answers_ping "$url"; then
      cat "$ev/state.json"
      echo
      echo "ready: run=$run evidence=$ev"
      exit 0
    fi
  fi
  if ! kill -0 "$(cat "$ev/launch.pid")" 2>/dev/null; then break; fi
  sleep 1
done
echo "not ready after 60 s; server log:" >&2
cat "$ev/server.log" >&2
exit 1
