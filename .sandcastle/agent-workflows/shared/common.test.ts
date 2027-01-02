import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const launched: Array<{ model: string; pathValue: string | undefined }> = [];

vi.mock("@ai-hero/sandcastle", () => ({
  cursor: (model: string, options: { env?: { PATH?: string } }) => {
    launched.push({ model, pathValue: options.env?.PATH });
    return { model };
  },
}));

const { grokAgent } = await import("./common");

const saved = { ...process.env };
let home = "";

afterEach(() => {
  for (const key of Object.keys(process.env)) {
    if (!(key in saved)) delete process.env[key];
  }
  Object.assign(process.env, saved);
  launched.length = 0;
  if (home) rmSync(home, { recursive: true, force: true });
  home = "";
});

function stubLogin(text: string) {
  home = mkdtempSync(join(tmpdir(), "grok-agent-test-"));
  const bin = join(home, ".local", "bin");
  mkdirSync(bin, { recursive: true });
  writeFileSync(
    join(bin, "cursor-agent"),
    `#!/bin/sh\nif [ "$1" = status ]; then echo '${text}' >&2; exit 0; fi\nexit 0\n`,
    { mode: 0o700 },
  );
  process.env.HOME = home;
  process.env.PATH = `${bin}:${saved.PATH ?? ""}`;
}

describe("grokAgent", () => {
  it("launches Sandcastle cursor on grok-4.7-xhigh after a subscription login", () => {
    stubLogin("Logged in as tester@example.com");
    process.env.CURSOR_API_KEY = "fake";
    process.env.XAI_API_KEY = "fake";
    process.env.GROK_AUTH_JSON = "fake";
    process.env.GH_TOKEN = "fake";
    grokAgent();
    expect(launched).toEqual([
      { model: "grok-4.7-xhigh", pathValue: expect.stringContaining("agent") },
    ]);
    expect(process.env.CURSOR_API_KEY).toBeUndefined();
    expect(process.env.XAI_API_KEY).toBeUndefined();
    expect(process.env.GROK_AUTH_JSON).toBeUndefined();
    expect(process.env.GH_TOKEN).toBeUndefined();
  });

  it("refuses a logged-out CLI that still exits 0", () => {
    stubLogin("Not logged in");
    expect(() => grokAgent()).toThrow(/Sign in with cursor-agent login/);
  });
});
