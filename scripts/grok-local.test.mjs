import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
    existsSync,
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
    build: ".sandcastle/agent-workflows/implement-spec/build.ts",
    review: ".sandcastle/agent-workflows/review/review.ts",
};
const factoryFiles = [
    "/tmp/explore/issues.json",
    "/tmp/ticket.md",
    "/tmp/spec.md",
    "/tmp/review-spec.md",
];

function snapshotFactoryFiles() {
    return factoryFiles.map((path) =>
        existsSync(path) ? readFileSync(path, "utf8") : null,
    );
}

function restoreFactoryFiles(saved) {
    factoryFiles.forEach((path, index) => {
        if (saved[index] === null) rmSync(path, { force: true });
        else writeFileSync(path, saved[index]);
    });
}

function run(t, task, number, login = "Logged in as tester@example.com") {
    const home = mkdtempSync(join(tmpdir(), "grok-local-test-"));
    t.after(() => rmSync(home, { recursive: true, force: true }));
    const saved = snapshotFactoryFiles();
    t.after(() => restoreFactoryFiles(saved));
    const bin = join(home, ".local", "bin");
    mkdirSync(bin, { recursive: true });
    const gitLog = join(home, "git.log");
    function stub(name, code) {
        writeFileSync(join(bin, name), "#!/bin/sh\nset -eu\n" + code, {
            mode: 0o700,
        });
    }
    stub(
        "gh",
        `case "$1 $2 $3" in
    "issue list --state") echo '[{"number":185,"title":"Ticket","body":"Body","createdAt":"2027-01-02T00:00:00Z","comments":[{"authorAssociation":"OWNER","author":{"login":"owner"},"createdAt":"2027-01-02T00:00:00Z","body":"trusted comment"},{"authorAssociation":"NONE","author":{"login":"outsider"},"createdAt":"2027-01-02T00:00:00Z","body":"outsider"},{"authorAssociation":"OWNER","author":{"login":"owner"},"createdAt":"2027-01-02T00:00:00Z","body":"<!-- factory:status -->"}]},{"number":186,"title":"Other","body":"Second","createdAt":"2027-01-02T00:00:00Z","comments":[]}]' ;;
    "issue view 185") echo '{"number":185,"title":"Ticket","body":"Body","labels":[],"createdAt":"2027-01-02T00:00:00Z","comments":[{"authorAssociation":"OWNER","author":{"login":"owner"},"createdAt":"2027-01-02T00:00:00Z","body":"trusted comment"},{"authorAssociation":"NONE","author":{"login":"outsider"},"createdAt":"2027-01-02T00:00:00Z","body":"outsider"},{"authorAssociation":"OWNER","author":{"login":"owner"},"createdAt":"2027-01-02T00:00:00Z","body":"<!-- factory:status -->"}]}' ;;
    "issue view 12") echo '{"number":12,"title":"Spec","body":"Spec body"}' ;;
    "issue view 190") echo '{"number":190,"title":"Queue ticket","body":"Part of #12. Do the ticket","labels":[{"name":"spec:12"}],"comments":[{"authorAssociation":"OWNER","author":{"login":"owner"},"createdAt":"2027-01-02T00:00:00Z","body":"trusted comment"}]}' ;;
    "pr view 185") echo '{"number":185,"title":"PR","body":"Closes #12","baseRefName":"main","headRefName":"agent/issue-12","comments":[]}' ;;
    *) exit 1 ;;
  esac`,
    );
    stub(
        "cursor-agent",
        `
    test -z "\${GH_TOKEN-}\${GITHUB_TOKEN-}\${CURSOR_API_KEY-}\${XAI_API_KEY-}\${GROK_AUTH_JSON-}"
    if [ "$1" = status ]; then echo '${login}' >&2; exit 0; fi
    echo "cursor-agent $@"
    `,
    );
    stub(
        "git",
        `
    printf '%s\\n' "$*" >> '${gitLog}'
    case "$1" in
      status) exit 0 ;;
      rev-parse) echo main; exit 0 ;;
      fetch|checkout) exit 0 ;;
      *) exit 0 ;;
    esac
    `,
    );
    stub(
        "npx",
        `
    test -z "\${GH_TOKEN-}\${GITHUB_TOKEN-}\${CURSOR_API_KEY-}\${XAI_API_KEY-}\${GROK_AUTH_JSON-}"
    test "$TOOLS_BIN" = "/tools"
    test "$PYTHON" = "/app/python"
    test "$SPM_HOOK_PYTHON" = "/tools/python"
    echo "$@"
    `,
    );
    const result = spawnSync(process.execPath, [script, task, number], {
        encoding: "utf8",
        env: {
            PATH: bin,
            HOME: home,
            GH_TOKEN: "fake",
            GITHUB_TOKEN: "fake",
            CURSOR_API_KEY: "fake",
            XAI_API_KEY: "fake",
            GROK_AUTH_JSON: "fake",
            TOOLS_BIN: "/tools",
            PYTHON: "/app/python",
            SPM_HOOK_PYTHON: "/tools/python",
        },
    });
    result.gitLog = existsSync(gitLog) ? readFileSync(gitLog, "utf8") : "";
    return result;
}

for (const task of ["explore", "decompose", "review", "implement", "build"]) {
    test(
        task + " runs the Sandcastle factory script on the local login",
        (t) => {
            const number = task === "build" ? "190" : "185";
            const result = run(t, task, number);
            assert.equal(result.status, 0, result.stderr);
            assert.match(result.stdout, new RegExp(`tsx ${sandcastle[task]}`));
            assert.doesNotMatch(result.stdout, /cursor-agent --print/);
        },
    );
}

test("explore writes every open agent:explore issue and drops untrusted comments", (t) => {
    const result = run(t, "explore", "185");
    assert.equal(result.status, 0, result.stderr);
    const batch = JSON.parse(readFileSync("/tmp/explore/issues.json", "utf8"));
    assert.deepEqual(
        batch.map((item) => item.number),
        [185, 186],
    );
    const bodies = batch[0].comments.map((comment) => comment.body);
    assert.deepEqual(bodies, ["trusted comment"]);
});

test("implement writes trusted ticket comments and opens a factory branch", (t) => {
    const result = run(t, "implement", "185");
    assert.equal(result.status, 0, result.stderr);
    const ticket = readFileSync("/tmp/ticket.md", "utf8");
    assert.match(ticket, /trusted comment/);
    assert.doesNotMatch(ticket, /outsider|factory:status/);
    assert.match(result.gitLog, /checkout -b agent\/issue-185-/);
});

test("build writes the ticket and spec and runs implement-spec", (t) => {
    const result = run(t, "build", "190");
    assert.equal(result.status, 0, result.stderr);
    assert.match(readFileSync("/tmp/ticket.md", "utf8"), /trusted comment/);
    assert.match(readFileSync("/tmp/spec.md", "utf8"), /Spec body/);
    assert.match(result.gitLog, /checkout -b agent\/spec-12-ticket-190-/);
});

test("review checks out the pull request branch and writes the ticket spec", (t) => {
    const result = run(t, "review", "185");
    assert.equal(result.status, 0, result.stderr);
    assert.match(
        readFileSync("/tmp/review-spec.md", "utf8"),
        /Ticket #12: Spec/,
    );
    assert.match(result.gitLog, /checkout/);
    assert.match(result.gitLog, /agent\/issue-12/);
});

test("rejects a logged-out Grok Build CLI and invalid issue numbers", (t) => {
    assert.match(
        run(t, "explore", "185", "Not logged in").stderr,
        /Sign in with cursor-agent login/,
    );
    assert.match(run(t, "implement", "--help").stderr, /Usage/);
});
