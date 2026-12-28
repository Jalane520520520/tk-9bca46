#!/usr/bin/env bash
# Tear down what launch.sh RUN started. Keeps verify-evidence/RUN/.
# Usage: cleanup.sh RUN
# Closes the agent-browser session verify-spm-RUN, sends SIGTERM to the
# recorded pid only if it is still this run's serve.py (never by name), waits
# for the app's temporary data folder to go, then lists the evidence kept.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd -P)"
root="$(cd "$here/../../../.." && pwd -P)"
run="${1:?usage: cleanup.sh RUN}"
ev="$root/verify-evidence/$run"
py="${PYTHON:-python}"
agent-browser --session "verify-spm-$run" close >/dev/null 2>&1 && echo "browser session verify-spm-$run closed"
pid="$(cat "$ev/launch.pid" 2>/dev/null)"
data=""
if [ -s "$ev/state.json" ]; then
  data="$("$py" -c 'import json,sys;print(json.load(open(sys.argv[1]))["data_dir"])' "$ev/state.json")"
fi
if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
  case "$(ps -o command= -p "$pid")" in
    *"verify-spm/scripts/serve.py $ev"*)
      kill -TERM "$pid"
      for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
      if kill -0 "$pid" 2>/dev/null; then echo "pid $pid did not stop; it is still running" >&2; exit 1; fi
      echo "app pid $pid stopped" ;;
    *) echo "pid $pid is no longer this run's server; not touching it" ;;
  esac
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
