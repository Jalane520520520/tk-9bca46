#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "$0")/common.sh"
run_folders "${1:?usage: cleanup.sh RUN}"
agent-browser --session "verify-spm-$run" close >/dev/null 2>&1 && echo "browser session verify-spm-$run closed"
pid="$(cat "$ev/launch.pid" 2>/dev/null)"
data=""
if [ -s "$ev/state.json" ]; then
  data="$(state_get data_dir)"
fi
if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
  if is_this_runs_server "$pid"; then
    kill -TERM "$pid"
    for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    if kill -0 "$pid" 2>/dev/null; then echo "pid $pid did not stop; it is still running" >&2; exit 1; fi
    echo "app pid $pid stopped"
  else
    echo "pid $pid is no longer this run's server; not touching it"
  fi
else
  echo "app already stopped"
fi
if [ -n "$data" ] && [ -e "$data/users.json" ]; then
  echo "app data folder $data is still there (the app was killed, not stopped); removing it"
  rm -rf "$data"
fi
rm -f "$ev/launch.pid" "$ev/state.json"
echo "evidence kept in $ev:"
ls -la "$ev"
