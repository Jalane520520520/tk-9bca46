import { execFileSync } from "node:child_process";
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

// Use a ChatGPT access token to sign in to an isolated Codex home.
//
// Sandcastle runs the agent with its approval and sandbox checks bypassed, so
// it can use the repository's full toolchain.
export const codexAgent = () => {
  const accessToken = required("CODEX_ACCESS_TOKEN").trim();
  delete process.env.CODEX_ACCESS_TOKEN;
  const codexHome = fs.mkdtempSync(
    path.join(process.env.RUNNER_TEMP ?? os.tmpdir(), "codex-home-")
  );
  process.once("exit", () => {
    fs.rmSync(codexHome, { recursive: true, force: true });
  });
  const env = { CODEX_HOME: codexHome };
  fs.writeFileSync(
    path.join(codexHome, "config.toml"),
    'cli_auth_credentials_store = "file"\n',
    { mode: 0o600 }
  );
  try {
    execFileSync("codex", ["login", "--with-access-token"], {
      env: { ...process.env, ...env },
      input: accessToken,
      stdio: ["pipe", "pipe", "pipe"],
    });
  } catch {
    throw new Error(
      "Codex login failed. Set CODEX_ACCESS_TOKEN to a current ChatGPT access token."
    );
  }

  const sessionsDir = path.join(codexHome, "sessions");
  return sandcastle.codex("gpt-6.1-sol", {
    env,
    sessionStorage: {
      hostSessionsDir: sessionsDir,
      sandboxSessionsDir: sessionsDir,
    },
  });
};
