import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("codex-local.mjs", import.meta.url));

function run(t, task, number, login = "ChatGPT") {
    const home = mkdtempSync(join(tmpdir(), "codex-local-test-"));
    t.after(() => rmSync(home, { recursive: true, force: true }));
    function stub(name, code) {
        writeFileSync(join(home, name), "#!/bin/sh\nset -eu\n" + code, {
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
        "codex",
        `
    test -z "\${GH_TOKEN-}\${CODEX_API_KEY-}\${OPENAI_API_KEY-}"
    if [ "$1" = login ]; then echo 'Logged in using ${login}' >&2; exit 0; fi
    echo "$@"
    /bin/cat`,
    );
    return spawnSync(process.execPath, [script, task, number], {
        encoding: "utf8",
        env: {
            PATH: home,
            HOME: home,
            GH_TOKEN: "fake",
            CODEX_API_KEY: "fake",
            OPENAI_API_KEY: "fake",
        },
    });
}

for (const task of ["explore", "decompose", "review", "implement"]) {
    test(task + " uses local ChatGPT and limits write access", (t) => {
        const result = run(t, task, "185");
        assert.equal(result.status, 0, result.stderr);
        assert.match(
            result.stdout,
            task === "implement"
                ? /--sandbox workspace-write/
                : /--sandbox read-only/,
        );
        assert.match(result.stdout, /trusted comment/);
        assert.doesNotMatch(result.stdout, /outsider|factory:status/);
        assert.equal(result.stdout.includes("sample diff"), task === "review");
    });
}

test("rejects a non-ChatGPT login and invalid issue numbers", (t) => {
    assert.match(
        run(t, "explore", "185", "API key").stderr,
        /Sign in with ChatGPT/,
    );
    assert.match(run(t, "implement", "--help").stderr, /Usage/);
});
