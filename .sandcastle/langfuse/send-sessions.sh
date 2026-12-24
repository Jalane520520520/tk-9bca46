#!/usr/bin/env bash
# Sends the Claude Code sessions this job ran to Langfuse, so each factory run
# shows its turns, tool calls, tokens and time there.
#
# It runs Langfuse's own Claude Code hook (langfuse/Claude-Observability-Plugin
# v1.2.2, MIT) once per session, as a SessionEnd. Sandcastle copies every
# session back to the runner at ~/.claude/projects/<folder>/<id>.jsonl. The
# runner is self-hosted, so that folder may still hold other jobs' sessions:
# only files written since this job's event file are this job's.
#
# Usage: bash .sandcastle/langfuse/send-sessions.sh STEP NUMBER
#   STEP is explore, implement or review; NUMBER is the ticket or PR. They
#   become the trace tags, with the run id, so Langfuse can group by step.
# Secrets never leave: each session is copied with its secrets replaced by
# <REDACTED> (mask.py says what counts), and only that copy goes to the hook. A
# session that cannot be masked is not sent.
#
# Needs LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY. LANGFUSE_BASE_URL defaults
# to the US cloud, where the project is. Without the keys it does nothing. It
# never fails the job: tracing is a side channel.
set -uo pipefail

step="${1:-unknown}"
number="${2:-}"
if [ -z "${LANGFUSE_PUBLIC_KEY:-}" ] || [ -z "${LANGFUSE_SECRET_KEY:-}" ]; then
  echo "Langfuse keys are not set; no traces sent."
  exit 0
fi
export LANGFUSE_BASE_URL="${LANGFUSE_BASE_URL:-https://us.cloud.langfuse.com}"

# Pinned to the v1.2.2 commit and checked byte for byte before it runs.
hook_url="https://raw.githubusercontent.com/langfuse/Claude-Observability-Plugin/b1619f994240ad49de4a97caa01d7d7853944fc0/hooks/langfuse_hook.py"
hook_sha="c6316bcef445b78e622d6f164c861074762fa479126e8f2751393c609bd192e9"
# Everything this step writes goes under the job's temp folder.
work_dir="${RUNNER_TEMP:-/tmp}"
hook="$work_dir/langfuse_hook.py"

if ! curl -fsSL --max-time 30 "$hook_url" -o "$hook" \
  || ! echo "$hook_sha  $hook" | sha256sum -c --quiet -; then
  echo "::warning::Could not get Langfuse's hook at the pinned version; no traces sent."
  exit 0
fi
# Its own environment, so the SDK never touches the machine's Python.
venv="$work_dir/langfuse-venv"
if ! python3 -m venv "$venv" \
  || ! "$venv/bin/python" -m pip install --quiet --disable-pip-version-check "langfuse>=4.7,<5"; then
  echo "::warning::Could not install the Langfuse SDK; no traces sent."
  exit 0
fi

# The hook keeps its log and state in CC_LANGFUSE_STATE_DIR, ~/.claude/state
# by default; one folder per job keeps the log below to this job.
export CC_LANGFUSE_STATE_DIR="$work_dir/langfuse-state"
export CC_LANGFUSE_TRACE_TAGS
CC_LANGFUSE_TRACE_TAGS="$(jq -cn --arg s "$step" --arg n "$number" --arg r "${GITHUB_RUN_ID:-}" \
  '["factory", $s] + (if $n != "" then ["#" + $n] else [] end) + (if $r != "" then ["run-" + $r] else [] end)')"

# The runner writes the event file when the job starts; outside Actions, all.
this_job=()
if [ -f "${GITHUB_EVENT_PATH:-}" ]; then
  this_job=(-newer "$GITHUB_EVENT_PATH")
fi
masked_root="$work_dir/langfuse-masked"
# The hook runs without the tokens mask.py masks, bar the one it signs in with.
unset_for_hook=()
while IFS= read -r name; do
  unset_for_hook+=(-u "$name")
done < <("$venv/bin/python" "$(dirname "$0")/mask.py" --unset-for-hook)
handed=0
# Top-level sessions only: the hook reads each session's subagents itself.
while IFS= read -r transcript; do
  dest="$masked_root/$(basename "$(dirname "$transcript")")"
  if ! masked="$("$venv/bin/python" "$(dirname "$0")/mask.py" "$transcript" "$dest")"; then
    echo "::warning::Could not mask $(basename "$transcript"); not sent."
    continue
  fi
  jq -cn --arg s "$(basename "$transcript" .jsonl)" --arg t "$masked" \
    '{session_id: $s, transcript_path: $t, hook_event_name: "SessionEnd"}' \
    | env "${unset_for_hook[@]}" "$venv/bin/python" "$hook" || true
  handed=$((handed + 1))
done < <(find "$HOME/.claude/projects" -mindepth 2 -maxdepth 2 -name '*.jsonl' \
  "${this_job[@]}" 2>/dev/null)

# The hook exits 0 even when it sends nothing; its log says what it sent.
echo "Handed $handed session(s) to Langfuse's hook, tags $CC_LANGFUSE_TRACE_TAGS."
cat "$CC_LANGFUSE_STATE_DIR/langfuse_hook.log" 2>/dev/null || true
