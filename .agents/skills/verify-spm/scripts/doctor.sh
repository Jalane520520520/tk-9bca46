#!/usr/bin/env bash
# Read-only: is this run's app worth driving? Exit 0 = yes, 1 = no.
# Usage: doctor.sh RUN
# Checks: the recorded pid is alive and is this run's serve.py; that pid owns
# the port; /ping answers; the app runs the commit checked out now; the admin
# account signs in; agent-browser is installed.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd -P)"
root="$(cd "$here/../../../.." && pwd -P)"
run="${1:?usage: doctor.sh RUN}"
ev="$root/verify-evidence/$run"
py="${PYTHON:-python}"
bad=0
check() { if [ "$2" = ok ]; then echo "ok   $1"; else echo "FAIL $1: $2"; bad=1; fi; }
if [ ! -s "$ev/state.json" ]; then
  echo "FAIL state: no $ev/state.json; run launch.sh $run"
  exit 1
fi
get() { "$py" -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$ev/state.json" "$1"; }
url="$(get url)"; port="$(get port)"; pid="$(get pid)"; commit="$(get commit)"
cmd="$(ps -o command= -p "$pid" 2>/dev/null)"
case "$cmd" in
  *"verify-spm/scripts/serve.py $ev"*) check process ok ;;
  "") check process "pid $pid is not running" ;;
  *) check process "pid $pid is something else: $cmd" ;;
esac
owner="$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null | head -1)"
[ "$owner" = "$pid" ] && check port ok || check port "port $port is owned by '${owner:-nobody}', not $pid"
[ "$(curl -s --noproxy '*' --max-time 5 "$url/ping")" = "SPMReport-running" ] && check ping ok || check ping "$url/ping did not answer SPMReport-running"
now="$(git -C "$root" rev-parse HEAD)"
dirty="$(git -C "$root" status --porcelain -- spm_report tests | head -1)"
if [ "$now" != "$commit" ]; then check build "app started on $commit, checkout is now $now: cleanup and launch again"
elif [ -n "$dirty" ]; then echo "note build: spm_report/ or tests/ has uncommitted edits; the app loaded them at launch only"; check build ok
else check build ok; fi
code="$(curl -s --noproxy '*' --max-time 10 -o /dev/null -w '%{http_code}' -D - \
  --data-urlencode user=admin --data-urlencode "password=$(get password)" "$url/login" | grep -ci '^set-cookie:')"
[ "${code:-0}" -ge 1 ] && check login ok || check login "admin could not sign in (no session cookie)"
command -v agent-browser >/dev/null && check agent-browser ok || check agent-browser "not installed: npm install -g agent-browser && agent-browser install"
exit $bad
