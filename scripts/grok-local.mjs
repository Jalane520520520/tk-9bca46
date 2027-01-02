import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

class FactoryError extends Error {}

const root = fileURLToPath(new URL("../", import.meta.url));
const scripts = {
    explore: ".sandcastle/agent-workflows/explore/explore.ts",
    decompose: ".sandcastle/agent-workflows/implement-spec/decompose.ts",
    implement: ".sandcastle/agent-workflows/implement/implement.ts",
    build: ".sandcastle/agent-workflows/implement-spec/build.ts",
    review: ".sandcastle/agent-workflows/review/review.ts",
};
const keptEnvironment = [
    "HOME",
    "PATH",
    "USER",
    "LANG",
    "TMPDIR",
    "TOOLS_BIN",
    "PYTHON",
    "SPM_HOOK_PYTHON",
    "PYTHONUTF8",
    "SPM_TEST_DATABASE",
    "HYPOTHESIS_PROFILE",
];

function fail(message) {
    throw new FactoryError(message);
}

function isLoggedIn(text) {
    return /logged in as/i.test(text) && !/not logged in/i.test(text);
}

try {
    const [task, number, ...extra] = process.argv.slice(2);
    if (
        !Object.hasOwn(scripts, task) ||
        !/^[1-9]\d*$/.test(number ?? "") ||
        extra.length
    ) {
        fail(
            "Usage: node scripts/grok-local.mjs explore|decompose|implement|build|review NUMBER",
        );
    }
    if (process.env.GITHUB_ACTIONS)
        fail("Run this command on your own computer.");

    const env = {};
    for (const key of keptEnvironment) {
        if (process.env[key]) env[key] = process.env[key];
    }
    const localBin = join(homedir(), ".local", "bin");
    env.PATH = `${localBin}:${env.TOOLS_BIN ? `${env.TOOLS_BIN}:` : ""}${env.PATH ?? ""}`;
    env.NO_OPEN_BROWSER = "1";

    const localCli = join(localBin, "cursor-agent");
    const cli = existsSync(localCli) ? localCli : "cursor-agent";
    const login = spawnSync(cli, ["status"], {
        cwd: root,
        env,
        encoding: "utf8",
    });
    if (login.status !== 0 || !isLoggedIn(login.stdout + login.stderr)) {
        fail("Sign in with cursor-agent login, then retry.");
    }

    const gh = (...args) =>
        execFileSync("gh", args, {
            cwd: root,
            encoding: "utf8",
            maxBuffer: 4 * 1024 * 1024,
        });
    const git = (...args) =>
        execFileSync("git", args, {
            cwd: root,
            encoding: "utf8",
        });
    const requireCleanTree = () => {
        if (git("status", "--porcelain").trim()) {
            fail("Commit or stash local changes, then retry.");
        }
    };
    const trusted = (comments) =>
        comments
            .filter((comment) =>
                ["OWNER", "MEMBER", "COLLABORATOR"].includes(
                    comment.authorAssociation,
                ),
            )
            .filter(
                (comment) => !comment.body.includes("<!-- factory:status -->"),
            );
    const ticketMarkdown = (item) =>
        `# ${item.title}\n\n${item.body}` +
        (item.comments.length
            ? "\n\n## Comments\n" +
              item.comments
                  .map(
                      (comment) =>
                          `\n### ${comment.author.login} (${comment.createdAt})\n\n${comment.body}\n`,
                  )
                  .join("")
            : "");
    const readTicket = (issueNumber) => {
        const item = JSON.parse(
            gh(
                "issue",
                "view",
                issueNumber,
                "--json",
                "number,title,body,labels,comments",
            ),
        );
        item.comments = trusted(item.comments);
        return item;
    };

    if (task === "explore") {
        const batch = JSON.parse(
            gh(
                "issue",
                "list",
                "--state",
                "open",
                "--label",
                "agent:explore",
                "--limit",
                "100",
                "--json",
                "number,title,body,createdAt,comments",
            ),
        );
        for (const item of batch) item.comments = trusted(item.comments);
        if (!batch.length) fail("No open agent:explore issues.");
        mkdirSync("/tmp/explore", { recursive: true });
        writeFileSync("/tmp/explore/issues.json", JSON.stringify(batch));
    } else if (task === "implement") {
        requireCleanTree();
        writeFileSync("/tmp/ticket.md", ticketMarkdown(readTicket(number)));
        git("checkout", "-b", `agent/issue-${number}-${Date.now()}`);
    } else if (task === "build") {
        requireCleanTree();
        const item = readTicket(number);
        const specNumber = item.body.match(/Part of #(\d+)/);
        if (!specNumber)
            fail("This ticket does not say which spec it is part of.");
        const spec = JSON.parse(
            gh("issue", "view", specNumber[1], "--json", "number,title,body"),
        );
        writeFileSync("/tmp/ticket.md", ticketMarkdown(item));
        writeFileSync("/tmp/spec.md", `# Spec: ${spec.title}\n\n${spec.body}`);
        git(
            "checkout",
            "-b",
            `agent/spec-${spec.number}-ticket-${number}-${Date.now()}`,
        );
    } else if (task === "decompose") {
        const item = JSON.parse(
            gh("issue", "view", number, "--json", "number,title,body"),
        );
        writeFileSync("/tmp/spec.md", `# ${item.title}\n\n${item.body}`);
    } else {
        requireCleanTree();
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
        git("fetch", "origin", pr.headRefName);
        git("fetch", "origin", pr.baseRefName);
        git("checkout", "-B", pr.headRefName, `origin/${pr.headRefName}`);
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
} catch (error) {
    if (error instanceof FactoryError) {
        console.error(error.message);
        process.exitCode = 1;
    } else {
        throw error;
    }
}
