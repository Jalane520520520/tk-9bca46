import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("grok-local.mjs", import.meta.url));

function run(t, task, number, login = "Logged in") {
    const home = mkdtempSync(join(tmpdir(), "grok-local-test-"));
    t.after(() => rmSync(home, { recursive: true, force: true }));
    const bin = join(home, ".local", "bin");
    mkdirSync(bin, { recursive: true });
    function stub(name, code) {
        writeFileSync(join(bin, name), "#!/bin/sh\nset -eu\n" + code, {
            mode: 0o700,
        });
    }
    stub(
        "gh",
        `case "$1 $2" in
    "issue view"|"pr view") echo '{"comments":[{"authorAssociation":"OWNER","body":"trusted comment"},{"authorAssociation":"NONE","body":"outsider"},{"authorAssociation":"OWNER","body":"<!-- factory:status -->"}]}' ;;
    "pr diff") echo 'sample diff' ;;
    *) exit 1 ;;
  esac`,
    );
    stub(
        "cursor-agent",
        `
    test -z "\${GH_TOKEN-}\${CURSOR_API_KEY-}\${XAI_API_KEY-}\${GROK_AUTH_JSON-}"
    if [ "$1" = status ]; then echo '${login}' >&2; exit 0; fi
    echo "$@"
    `,
    );
    return spawnSync(process.execPath, [script, task, number], {
        encoding: "utf8",
        env: {
            PATH: bin,
            HOME: home,
            GH_TOKEN: "fake",
            CURSOR_API_KEY: "fake",
            XAI_API_KEY: "fake",
            GROK_AUTH_JSON: "fake",
        },
    });
}

for (const task of ["explore", "decompose", "review", "implement"]) {
    test(
        task + " uses local Grok subscription login and limits write access",
        (t) => {
            const result = run(t, task, "185");
            assert.equal(result.status, 0, result.stderr);
            assert.match(result.stdout, /--model claude-opus-5-5-high/);
            assert.match(
                result.stdout,
                task === "implement" ? /--force/ : /--mode ask/,
            );
            assert.match(result.stdout, /trusted comment/);
            assert.doesNotMatch(result.stdout, /outsider|factory:status/);
            assert.equal(
                result.stdout.includes("sample diff"),
                task === "review",
            );
        },
    );
}

test("rejects a logged-out Grok Build CLI and invalid issue numbers", (t) => {
    assert.match(
        run(t, "explore", "185", "Not logged in").stderr,
        /Sign in with cursor-agent login/,
    );
    assert.match(run(t, "implement", "--help").stderr, /Usage/);
});
