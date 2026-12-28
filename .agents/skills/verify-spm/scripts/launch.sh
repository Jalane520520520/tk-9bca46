#!/usr/bin/env bash
# Start one SPM app for verification and wait until it is usable.
# Usage: launch.sh [RUN] [--sql]    RUN defaults to the current time (YYYYMMDD-HHMMSS).
# --sql: read the local SQL Server from sql_up.py instead of the recorded copy.
# Prints the run's state.json (url, port, pid, data_dir, commit) and exits 0,
# or prints the server log and exits 1.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd -P)"
root="$(cd "$here/../../../.." && pwd -P)"
run="${1:-$(date +%Y%m%d-%H%M%S)}"
ev="$root/verify-evidence/$run"
py="${PYTHON:-python}"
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
    url="$("$py" -c 'import json,sys;print(json.load(open(sys.argv[1]))["url"])' "$ev/state.json")"
    if [ "$(curl -s --noproxy '*' --max-time 5 "$url/ping")" = "SPMReport-running" ]; then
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
