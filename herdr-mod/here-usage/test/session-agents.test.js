import { test } from "node:test";
import assert from "node:assert/strict";
import { SESSION_AGENTS, agentOfApp, agentOfMode, isReadWithoutNumbers, showsModel } from "../lib/session-agents.js";

test("session agents: Herdr's app names map to the helper's modes", () => {
  const modes = Object.fromEntries(Object.entries(SESSION_AGENTS).map(([app, a]) => [app, a.mode]));
  assert.deepEqual(modes, { "claude-code": "claude", codex: "codex", opencode: "opencode", antigravity: "agy" });
});

test("session agents: an app Herdr names that isn't one, or an inherited key, has no agent", () => {
  for (const app of ["gemini", "pi", "constructor", "toString", "", undefined, null]) assert.equal(agentOfApp(app), null, String(app));
  assert.equal(agentOfMode("__proto__"), null);
});

test("session agents: only Codex offers a picker, only Claude tracks an account and is read without numbers", () => {
  const where = (flag) => Object.keys(SESSION_AGENTS).filter((app) => SESSION_AGENTS[app][flag]);
  assert.deepEqual(where("offersPicker"), ["codex"]);
  assert.deepEqual(where("tracksAccount"), ["claude-code"]);
  assert.deepEqual(Object.keys(SESSION_AGENTS).filter((app) => isReadWithoutNumbers(SESSION_AGENTS[app])), ["claude-code"]);
});

test("session agents: the named agents show their model, Claude and Codex keep their line as it was", () => {
  assert.deepEqual(["claude", "codex", "opencode", "pi", "agy", "unknown"].map(showsModel), [false, false, true, false, true, false]);
  assert.equal(agentOfMode("agy").name, "Antigravity");
});
