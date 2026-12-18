#!/bin/sh
# Installs .git/hooks/pre-commit and .git/hooks/pre-push as small stubs that run
# the tracked scripts in this folder, so the hooks follow the branch. Refuses to
# overwrite another hook; running it again is harmless.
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
refuse=0
for pair in pre-commit:spm-precommit-stub pre-push:spm-prepush-stub; do
    target="$hooks/${pair%%:*}"
    if [ -e "$target" ] && ! grep -q "^# ${pair##*:}\$" "$target"; then
        echo "install: $target already exists and is not this stub; merge it by hand." >&2
        refuse=1
    fi
done
[ "$refuse" -eq 0 ] || exit 1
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
target="$hooks/pre-push"
cat > "$target" <<STUB
#!/bin/sh
# spm-prepush-stub
script="\$(git rev-parse --show-toplevel)/$rel/pre-push"
if [ ! -x "\$script" ]; then
    echo "spm pre-push: \$script not found on this branch, skipping checks" >&2
    exit 0
fi
TOOLS_BIN="\${TOOLS_BIN:-$tools}"
export TOOLS_BIN
exec "\$script" "\$@"
STUB
chmod +x "$target"
echo "installed $target -> $rel/pre-push"
