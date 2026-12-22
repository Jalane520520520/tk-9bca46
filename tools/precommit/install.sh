#!/bin/sh
# Installs .git/hooks/pre-commit as a small stub that runs the tracked script in
# this folder, so the hook follows the branch. Refuses to overwrite another hook;
# running it again is harmless. There is no pre-push hook: CI runs the full suite on
# every pull request and every push to main, so a local copy only made each push wait.
set -eu
here=$(cd "$(dirname "$0")" && pwd -P)
top=$(git -C "$here" rev-parse --show-toplevel)
hooks=$(git -C "$here" rev-parse --path-format=absolute --git-path hooks)
rel=${here#"$top"/}
# Where the checks' tools live (ruff, pyright, lint-imports...); a caller may override.
tools=$HOME/.local/share/spm-precommit-tools/venv/bin
if [ "$rel" = "$here" ]; then
    echo "install: $here is not inside $top" >&2
    exit 1
fi
target="$hooks/pre-commit"
if [ -e "$target" ] && ! grep -q "^# spm-precommit-stub\$" "$target"; then
    echo "install: $target already exists and is not this stub; merge it by hand." >&2
    exit 1
fi
mkdir -p "$hooks"
target="$hooks/pre-commit"
cat > "$target" <<STUB
#!/bin/sh
# spm-precommit-stub
script="\$(git rev-parse --show-toplevel)/$rel/pre-commit"
if [ ! -x "\$script" ]; then
    echo "spm pre-commit: \$script not found on this branch, skipping checks" >&2
    exit 0
fi
TOOLS_BIN="\${TOOLS_BIN:-$tools}"
export TOOLS_BIN
exec "\$script" "\$@"
STUB
chmod +x "$target"
echo "installed $target -> $rel/pre-commit"
# A clone set up before the pre-push hook was removed still has its stub: remove it.
old="$hooks/pre-push"
if [ -e "$old" ] && grep -q "^# spm-prepush-stub\$" "$old"; then
    rm "$old"
    echo "removed the old $old stub"
fi
