import * as os from "node:os";
import * as path from "node:path";
import * as fs from "node:fs";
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

// Official Grok Build model id for Claude Opus 5.5.
export const GROK_OPUS_MODEL = "claude-opus-5-5";

// Sandcastle's Cursor provider launches `agent --print`. On this Mac `agent`
// is the Grok TUI, so put the Grok Build CLI (`cursor-agent`, also installed
// as `agent`) first on PATH.
const preferGrokBuildCli = (): void => {
  const localBin = path.join(os.homedir(), ".local", "bin");
  const parts = (process.env.PATH ?? "").split(path.delimiter).filter(Boolean);
  process.env.PATH = [localBin, ...parts.filter((part) => part !== localBin)].join(
    path.delimiter
  );
};

// The one agent every factory workflow runs. It authenticates with a Grok
// Build subscription key (CURSOR_API_KEY). Claude Opus 5.5 is a third-party
// model: it bills the account's prepaid credit, not the included Grok pool.
//
// Sandcastle runs the agent with its approval and sandbox checks bypassed, so
// it can use the repository's full toolchain.
export const grokAgent = () => {
  preferGrokBuildCli();
  const apiKey = required("CURSOR_API_KEY").trim();
  return sandcastle.cursor(GROK_OPUS_MODEL, {
    env: {
      CURSOR_API_KEY: apiKey,
      PATH: process.env.PATH ?? "",
    },
  });
};
