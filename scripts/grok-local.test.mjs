import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
    mkdirSync,
    mkdtempSync,
    readFileSync,
    rmSync,
    writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("grok-local.mjs", import.meta.url));
const sandcastle = {
    explore: ".sandcastle/agent-workflows/explore/explore.ts",
    decompose: ".sandcastle/agent-workflows/implement-spec/decompose.ts",
    implement: ".sandcastle/agent-workflows/implement/implement.ts",
    review: ".sandcastle/agent-workflows/review/review.ts",
};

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
    "issue view") echo '{"number":185,"title":"Ticket","body":"Body","createdAt":"2027-01-02T00:00:00Z","comments":[{"authorAssociation":"OWNER","author":{"login":"owner"},"createdAt":"2027-01-02T00:00:00Z","body":"trusted comment"},{"authorAssociation":"NONE","author":{"login":"outsider"},"createdAt":"2027-01-02T00:00:00Z","body":"outsider"},{"authorAssociation":"OWNER","author":{"login":"owner"},"createdAt":"2027-01-02T00:00:00Z","body":"<!-- factory:status -->"}]}' ;;
    "pr view") echo '{"number":185,"title":"PR","body":"Closes #12","baseRefName":"main","headRefName":"agent/issue-12","comments":[]}' ;;
    *) exit 1 ;;
  esac`,
    );
    stub(
        "cursor-agent",
        `
    test -z "\${GH_TOKEN-}\${CURSOR_API_KEY-}\${XAI_API_KEY-}\${GROK_AUTH_JSON-}"
    if [ "$1" = status ]; then echo '${login}' >&2; exit 0; fi
    echo "cursor-agent $@"
    `,
    );
    stub(
        "npx",
        `
    test -z "\${GH_TOKEN-}\${CURSOR_API_KEY-}\${XAI_API_KEY-}\${GROK_AUTH_JSON-}"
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
        task + " runs the Sandcastle factory script on the local login",
        (t) => {
            const result = run(t, task, "185");
            assert.equal(result.status, 0, result.stderr);
            assert.match(result.stdout, new RegExp(`tsx ${sandcastle[task]}`));
            assert.doesNotMatch(result.stdout, /cursor-agent --print/);
        },
    );
}

test("common.ts launches Sandcastle cursor on grok-4.7-xhigh", () => {
    const source = readFileSync(
        fileURLToPath(
            new URL(
                "../.sandcastle/agent-workflows/shared/common.ts",
                import.meta.url,
            ),
        ),
        "utf8",
    );
    assert.match(source, /sandcastle\.cursor\("grok-4\.7-xhigh"/);
});

test("rejects a logged-out Grok Build CLI and invalid issue numbers", (t) => {
    assert.match(
        run(t, "explore", "185", "Not logged in").stderr,
        /Sign in with cursor-agent login/,
    );
    assert.match(run(t, "implement", "--help").stderr, /Usage/);
});
