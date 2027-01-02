import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";

export const outputDir = (): string => process.env.OUTPUT_DIR ?? "/tmp";

export const required = (name: string): string => {
  const value = process.env[name];
  if (!value) {
    console.error(`Missing required env var: ${name}`);
    process.exit(1);
  }
  return value;
};

export const writeJson = (filename: string, value: unknown): void => {
  fs.mkdirSync(outputDir(), { recursive: true });
  fs.writeFileSync(
    path.join(outputDir(), filename),
    JSON.stringify(value, null, 2)
  );
};

// Claude Opus 5.5 on the Grok Build CLI. The catalog id `claude-opus-5-5`
// is rejected there; the CLI requires an effort suffix. High is the
// recommended thinking level for this model.
export const GROK_OPUS_MODEL = "claude-opus-5-5-high";

const grokBuildCli = (): string => {
  const local = path.join(os.homedir(), ".local", "bin", "cursor-agent");
  return fs.existsSync(local) ? local : "cursor-agent";
};

// Sandcastle's Cursor provider launches `agent --print`. On this Mac `agent`
// is the grok TUI, so put a shim first on PATH that points `agent` at the
// Grok Build CLI.
const shimAgentOnPath = (cli: string): string => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "grok-build-cli-"));
  fs.symlinkSync(cli, path.join(dir, "agent"));
  process.once("exit", () => {
    fs.rmSync(dir, { recursive: true, force: true });
  });
  const parts = (process.env.PATH ?? "").split(path.delimiter).filter(Boolean);
  return [dir, ...parts.filter((part) => part !== dir)].join(path.delimiter);
};

const requireSubscriptionLogin = (cli: string): void => {
  delete process.env.CURSOR_API_KEY;
  delete process.env.XAI_API_KEY;
  const login = spawnSync(cli, ["status"], { encoding: "utf8" });
  const text = `${login.stdout ?? ""}${login.stderr ?? ""}`;
  if (login.status !== 0 || /not logged in/i.test(text)) {
    console.error("Sign in with cursor-agent login, then retry.");
    process.exit(1);
  }
};

// The one agent every factory workflow runs. It uses the Grok subscription
// login from `cursor-agent login`. Claude Opus 5.5 is a third-party model:
// it bills prepaid credit, not the included Grok pool.
//
// Sandcastle runs the agent with its approval and sandbox checks bypassed, so
// it can use the repository's full toolchain.
export const grokAgent = () => {
  const cli = grokBuildCli();
  requireSubscriptionLogin(cli);
  const pathValue = shimAgentOnPath(cli);
  process.env.PATH = pathValue;
  return sandcastle.cursor(GROK_OPUS_MODEL, {
    env: {
      PATH: pathValue,
    },
  });
};
