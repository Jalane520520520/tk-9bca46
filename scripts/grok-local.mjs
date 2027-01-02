// Run one Sandcastle factory task with this computer's Grok subscription login.
// GitHub is read-only: this command does not post or push.
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const scripts = {
    explore: ".sandcastle/agent-workflows/explore/explore.ts",
    decompose: ".sandcastle/agent-workflows/implement-spec/decompose.ts",
    implement: ".sandcastle/agent-workflows/implement/implement.ts",
    review: ".sandcastle/agent-workflows/review/review.ts",
};

function fail(message) {
    console.error(message);
    process.exit(1);
}

const [task, number, ...extra] = process.argv.slice(2);
if (
    !Object.hasOwn(scripts, task) ||
    !/^[1-9]\d*$/.test(number ?? "") ||
    extra.length
) {
    fail(
        "Usage: node scripts/grok-local.mjs explore|decompose|implement|review NUMBER",
    );
}
if (process.env.GITHUB_ACTIONS) fail("Run this command on your own computer.");

// Only the local Grok subscription login is eligible. Do not inherit API
// billing or GitHub tokens. The grok TUI is a different CLI from cursor-agent.
const env = {};
for (const key of ["HOME", "PATH", "USER", "LANG", "TMPDIR"]) {
    if (process.env[key]) env[key] = process.env[key];
}
const localBin = join(homedir(), ".local", "bin");
env.PATH = `${localBin}:${env.PATH ?? ""}`;
env.NO_OPEN_BROWSER = "1";

const localCli = join(localBin, "cursor-agent");
const cli = existsSync(localCli) ? localCli : "cursor-agent";
const login = spawnSync(cli, ["status"], {
    cwd: root,
    env,
    encoding: "utf8",
});
if (login.status !== 0 || /not logged in/i.test(login.stdout + login.stderr)) {
    fail("Sign in with cursor-agent login, then retry.");
}

const gh = (...args) =>
    execFileSync("gh", args, {
        cwd: root,
        encoding: "utf8",
        maxBuffer: 4 * 1024 * 1024,
    });
const trusted = (comments) =>
    comments
        .filter((c) =>
            ["OWNER", "MEMBER", "COLLABORATOR"].includes(c.authorAssociation),
        )
        .filter((c) => !c.body.includes("<!-- factory:status -->"));
const ticketMarkdown = (item) =>
    `# ${item.title}\n\n${item.body}` +
    (item.comments.length
        ? "\n\n## Comments\n" +
          item.comments
              .map(
                  (c) =>
                      `\n### ${c.author.login} (${c.createdAt})\n\n${c.body}\n`,
              )
              .join("")
        : "");

if (task === "explore") {
    const item = JSON.parse(
        gh(
            "issue",
            "view",
            number,
            "--json",
            "number,title,body,createdAt,comments",
        ),
    );
    item.comments = trusted(item.comments);
    mkdirSync("/tmp/explore", { recursive: true });
    writeFileSync("/tmp/explore/issues.json", JSON.stringify([item]));
} else if (task === "implement") {
    const item = JSON.parse(
        gh(
            "issue",
            "view",
            number,
            "--json",
            "number,title,body,labels,comments",
        ),
    );
    item.comments = trusted(item.comments);
    writeFileSync("/tmp/ticket.md", ticketMarkdown(item));
} else if (task === "decompose") {
    const item = JSON.parse(
        gh("issue", "view", number, "--json", "number,title,body"),
    );
    writeFileSync("/tmp/spec.md", `# ${item.title}\n\n${item.body}`);
} else {
    const pr = JSON.parse(
        gh(
            "pr",
            "view",
            number,
            "--json",
            "number,title,body,baseRefName,headRefName,comments",
        ),
    );
    const closes = pr.body.match(/(?:closes|fixes|resolves) #(\d+)/i);
    if (closes) {
        const issue = JSON.parse(
            gh("issue", "view", closes[1], "--json", "number,title,body"),
        );
        writeFileSync(
            "/tmp/review-spec.md",
            `# Ticket #${issue.number}: ${issue.title}\n\n${issue.body}`,
        );
    } else {
        writeFileSync(
            "/tmp/review-spec.md",
            "No spec available: this PR does not say which ticket it closes.\n",
        );
    }
    env.PR_NUMBER = String(pr.number);
    env.BRANCH = pr.headRefName;
    env.BASE_REF = pr.baseRefName;
}

env.OUTPUT_DIR = mkdtempSync(join(tmpdir(), "grok-local-"));
const result = spawnSync("npx", ["tsx", scripts[task]], {
    cwd: root,
    stdio: ["ignore", "inherit", "inherit"],
    env,
});
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
