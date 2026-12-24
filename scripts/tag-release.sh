#!/usr/bin/env bash
# Usage: bash scripts/tag-release.sh [COMMIT]   (default: origin/main after a fetch)
# The release step of ticket 69: the version at COMMIT (spm_report/_version.py there)
# gets the git tag vX.Y.Z on COMMIT, pushed to origin. Run it after each merge that
# raised the version. A tag that already names COMMIT is left as it is; a tag of the
# same version on another commit stops the script (a version is released once).
# The commit that brought in 1.14.0 is dabb3b6: bash scripts/tag-release.sh dabb3b6
set -euo pipefail
cd "$(dirname "$0")/.."
if [ $# -eq 0 ]; then
  git fetch -q origin main --tags
fi
commit=$(git rev-parse --verify "${1:-origin/main}^{commit}")
version=$(git show "$commit:spm_report/_version.py" | sed -n 's/^__version__ = "\([0-9]*\.[0-9]*\.[0-9]*\)"$/\1/p')
if [ -z "$version" ]; then
  echo "no MAJOR.MINOR.PATCH version in spm_report/_version.py at $commit" >&2
  exit 1
fi
tag="v$version"
if existing=$(git rev-parse --verify -q "refs/tags/$tag^{commit}"); then
  if [ "$existing" = "$commit" ]; then
    echo "$tag already on $commit"
    exit 0
  fi
  echo "$tag is already on $existing, not $commit: raise the version instead" >&2
  exit 1
fi
git tag -a "$tag" -m "$tag" "$commit"
git push origin "refs/tags/$tag"
echo "$tag on $commit"
