here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
root="$(cd "$here/../../../.." && pwd -P)"
py="${PYTHON:-python}"

run_folders() {
  run="$1"
  ev="$root/verify-evidence/$run"
}

state_get() {
  "$py" -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$ev/state.json" "$1"
}

is_this_runs_server() {
  case "$(ps -o command= -p "$1" 2>/dev/null)" in
    *"verify-spm/scripts/serve.py $ev"*) return 0 ;;
    *) return 1 ;;
  esac
}

answers_ping() {
  [ "$(curl -s --noproxy '*' --max-time 5 "$1/ping")" = "SPMReport-running" ]
}
