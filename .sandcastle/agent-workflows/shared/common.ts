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

// The one agent every factory workflow runs. CODEX_AUTH_JSON is the auth.json
// created by logging into Codex with ChatGPT. Keep it in a temporary Codex
// home so these jobs use the ChatGPT subscription instead of API billing.
//
// Sandcastle runs the agent with its approval and sandbox checks bypassed, so
// it can use the repository's full toolchain.
export const codexAgent = () => {
  const authJson = required("CODEX_AUTH_JSON");
  const codexHome = fs.mkdtempSync(
    path.join(process.env.RUNNER_TEMP ?? os.tmpdir(), "codex-home-")
  );
  fs.writeFileSync(path.join(codexHome, "auth.json"), authJson, {
    mode: 0o600,
  });
  delete process.env.CODEX_AUTH_JSON;
  process.env.CODEX_HOME = codexHome;
  process.on("exit", () => {
    fs.rmSync(codexHome, { recursive: true, force: true });
  });

  return sandcastle.codex("gpt-6.1-sol", {
    env: { CODEX_HOME: codexHome },
  });
};
