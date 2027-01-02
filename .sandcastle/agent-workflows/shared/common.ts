import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";

export class SubscriptionLoginError extends Error {}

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

const grokBuildCli = (): string => {
  const local = path.join(os.homedir(), ".local", "bin", "cursor-agent");
  return fs.existsSync(local) ? local : "cursor-agent";
};

const shimAgentOnPath = (cli: string): string => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "grok-build-cli-"));
  fs.symlinkSync(cli, path.join(dir, "agent"));
  process.once("exit", () => {
    fs.rmSync(dir, { recursive: true, force: true });
  });
  const parts = (process.env.PATH ?? "").split(path.delimiter).filter(Boolean);
  return [dir, ...parts.filter((part) => part !== dir)].join(path.delimiter);
};

const stripFactorySecrets = (): void => {
  for (const name of [
    "CURSOR_API_KEY",
    "XAI_API_KEY",
    "GROK_AUTH_JSON",
    "GH_TOKEN",
    "GITHUB_TOKEN",
  ]) {
    delete process.env[name];
  }
};

const requireSubscriptionLogin = (cli: string): void => {
  stripFactorySecrets();
  const login = spawnSync(cli, ["status"], { encoding: "utf8" });
  const text = `${login.stdout ?? ""}${login.stderr ?? ""}`;
  if (
    login.status !== 0 ||
    !/logged in as/i.test(text) ||
    /not logged in/i.test(text)
  ) {
    throw new SubscriptionLoginError(
      "Sign in with cursor-agent login, then retry."
    );
  }
};

export const grokAgent = () => {
  const cli = grokBuildCli();
  requireSubscriptionLogin(cli);
  const pathValue = shimAgentOnPath(cli);
  process.env.PATH = pathValue;
  return sandcastle.cursor("grok-4.7-xhigh", {
    env: {
      PATH: pathValue,
    },
  });
};
