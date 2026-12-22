#!/usr/bin/env bash
# Is this pull request ready to ask Jalane to merge? (retro 12-22, finding 3)
# Run it before asking. It prints three things and exits 0 only when all three are clean:
#   1. Comments from people with no answer: any comment newer than the PR's last commit that is not
#      the review agent's and not a reply. A reply starts with what was done, as one word ending in
#      "ed" (or "Done"), and the commit, e.g. "Fixed in 7e6e5e2. ...". "Problem in 7e6e5e2" is not a
#      reply. Older comments count as answered by the push.
#   2. The agent:review verdict: the review agent's comment ("## Standards:") must be newer than
#      the last commit, with no CHANGES REQUESTED.
#   3. CI: there are checks, and every one passed or was skipped.
# The review agent, Jalane and the session agents all post as one GitHub login (FACTORY_PAT), so
# the script tells them apart by what the comment says, not by who posted it.
# Usage: bash scripts/pr-ready.sh PR_NUMBER
set -uo pipefail
pr="${1:?usage: bash scripts/pr-ready.sh PR_NUMBER}"
repo="$(gh repo view --json nameWithOwner -q .nameWithOwner)" || exit 2
last="$(gh pr view "$pr" --json commits -q '.commits[-1].committedDate')" || exit 2
bot_review='The findings this review left for you'
reply='^\\s*(\\w+ed|Done) in [0-9a-f]{7,40}\\b'  # jq string: backslashes doubled
status=0

echo "PR $pr, last commit $last"
echo "== 1. Comments with no answer since the last commit"
unanswered="$(
  set -e
  {
    gh api --paginate "repos/$repo/issues/$pr/comments" \
      --jq ".[] | select(.user.type != \"Bot\") | select(.created_at > \"$last\")
           | select(.body | test(\"## Standards:|factory:status\") | not)
           | select(.body | test(\"$reply\") | not)
           | \"\(.created_at) \(.body | gsub(\"\\n\"; \" \") | .[0:150])\""
    bot_ids="$(gh api --paginate "repos/$repo/pulls/$pr/reviews" \
      --jq "[.[] | select(.body | startswith(\"$bot_review\")) | .id]" | jq -sc 'add // []')"
    gh api --paginate "repos/$repo/pulls/$pr/comments" \
      --jq ".[] | select(.user.type != \"Bot\") | select(.created_at > \"$last\")
           | select([.pull_request_review_id] | inside($bot_ids) | not)
           | select(.body | test(\"$reply\") | not)
           | \"\(.created_at) \(.path):\(.line) \(.body | gsub(\"\\n\"; \" \") | .[0:150])\""
  }
)" || { echo "could not read the comments"; exit 2; }
if [ -n "$unanswered" ]; then printf '%s\n' "$unanswered"; status=1; else echo "none"; fi

echo "== 2. agent:review verdict"
# --paginate runs a --jq filter once per page, so "last" would be per page: slurp the pages instead.
verdict="$(gh api --paginate "repos/$repo/issues/$pr/comments" | jq -rs '
  [.[][] | select(.body | test("## Standards:"))] | last
  | if . == null then "" else "\(.created_at)\t\([.body | scan("## (?:Standards|Spec): [A-Z ]+")] | join(" · "))" end')" \
  || { echo "could not read the review verdict"; exit 2; }
if [ -z "$verdict" ]; then
  echo "no review yet: put the agent:review label on the PR"; status=1
else
  when="${verdict%%$'\t'*}"; what="${verdict#*$'\t'}"
  echo "$when $what"
  if [[ "$when" < "$last" ]]; then echo "older than the last commit: put agent:review on again"; status=1; fi
  if [[ "$what" == *"CHANGES REQUESTED"* ]]; then echo "the review asks for changes"; status=1; fi
fi

echo "== 3. CI"
# Not the exit code: gh exits non-zero while checks are pending. No checks at all is not ready.
checks="$(gh pr checks "$pr" --json name,bucket -q '.[] | "\(.bucket)\t\(.name)"')"
if [ -z "$checks" ]; then echo "no CI checks found"; status=1; fi
bad="$(printf '%s\n' "$checks" | grep -vE '^(pass|skipping)'$'\t' || true)"
echo "$(printf '%s\n' "$checks" | grep -c '^pass') passed"
if [ -n "$bad" ]; then printf '%s\n' "$bad"; status=1; fi

[ "$status" -eq 0 ] && echo "READY to ask for the merge." || echo "NOT READY."
exit "$status"
