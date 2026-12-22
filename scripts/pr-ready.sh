#!/usr/bin/env bash
# Is this pull request ready to ask Jalane to merge? (retro 12-22, finding 3)
# Run it before asking. It prints three things and exits 0 only when all three are clean:
#   1. Comments from people with no answer: any comment newer than the PR's last commit that is not
#      the review agent's and not a reply. A reply starts with what was done and the commit, e.g.
#      "Fixed in 7e6e5e2. ...". Older comments count as answered by the push.
#   2. The agent:review verdict: the review agent's comment ("## Standards:") must be newer than
#      the last commit, with no CHANGES REQUESTED.
#   3. CI: every check passed or was skipped.
# The review agent, Jalane and the session agents all post as one GitHub login (FACTORY_PAT), so
# the script tells them apart by what the comment says, not by who posted it.
# Usage: bash scripts/pr-ready.sh PR_NUMBER
set -uo pipefail
n="${1:?usage: bash scripts/pr-ready.sh PR_NUMBER}"
repo="$(gh repo view --json nameWithOwner -q .nameWithOwner)" || exit 2
last="$(gh pr view "$n" --json commits -q '.commits[-1].committedDate')" || exit 2
bot_review='The findings this review left for you'
reply='^\\s*\\w+ in [0-9a-f]{7,40}\\b'  # jq string: backslashes doubled
rc=0

echo "PR $n, last commit $last"
echo "== 1. Comments with no answer since the last commit"
open="$(
  set -e
  {
    gh api --paginate "repos/$repo/issues/$n/comments" \
      --jq ".[] | select(.user.type != \"Bot\") | select(.created_at > \"$last\")
           | select(.body | test(\"## Standards:|factory:status\") | not)
           | select(.body | test(\"$reply\") | not)
           | \"\(.created_at) \(.body | gsub(\"\\n\"; \" \") | .[0:150])\""
    bot_ids="$(gh api --paginate "repos/$repo/pulls/$n/reviews" \
      --jq "[.[] | select(.body | startswith(\"$bot_review\")) | .id]" | jq -sc 'add // []')"
    gh api --paginate "repos/$repo/pulls/$n/comments" \
      --jq ".[] | select(.user.type != \"Bot\") | select(.created_at > \"$last\")
           | select([.pull_request_review_id] | inside($bot_ids) | not)
           | select(.body | test(\"$reply\") | not)
           | \"\(.created_at) \(.path):\(.line) \(.body | gsub(\"\\n\"; \" \") | .[0:150])\""
  }
)" || { echo "could not read the comments"; exit 2; }
if [ -n "$open" ]; then printf '%s\n' "$open"; rc=1; else echo "none"; fi

echo "== 2. agent:review verdict"
verdict="$(gh api --paginate "repos/$repo/issues/$n/comments" \
  --jq "[.[] | select(.body | test(\"## Standards:\"))] | last
        | if . == null then \"\" else \"\(.created_at)\t\([.body | scan(\"## (?:Standards|Spec): [A-Z ]+\")] | join(\" · \"))\" end")"
if [ -z "$verdict" ]; then
  echo "no review yet: put the agent:review label on the PR"; rc=1
else
  when="${verdict%%$'\t'*}"; what="${verdict#*$'\t'}"
  echo "$when $what"
  if [[ "$when" < "$last" ]]; then echo "older than the last commit: put agent:review on again"; rc=1; fi
  if [[ "$what" == *"CHANGES REQUESTED"* ]]; then echo "the review asks for changes"; rc=1; fi
fi

echo "== 3. CI"
checks="$(gh pr checks "$n" --json name,bucket -q '.[] | "\(.bucket)\t\(.name)"')"
bad="$(printf '%s\n' "$checks" | grep -vE '^(pass|skipping)'$'\t' || true)"
echo "$(printf '%s\n' "$checks" | grep -c '^pass') passed"
if [ -n "$bad" ]; then printf '%s\n' "$bad"; rc=1; fi

[ "$rc" -eq 0 ] && echo "READY to ask for the merge." || echo "NOT READY."
exit "$rc"
