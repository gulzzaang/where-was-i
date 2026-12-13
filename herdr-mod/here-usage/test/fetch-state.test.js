import { test } from "node:test";
import assert from "node:assert/strict";
import { NEVER_FETCHED, NOT_FOUND_EXIT_CODE, crashedState, fetchedState, helperArgs } from "../lib/fetch-state.js";
import { okReport } from "../lib/report.js";
import claude, { claudeAccount } from "../providers/claude.js";
import agy from "../providers/agy.js";
import { NOW, read } from "./_util.js";

const reading = okReport("x", NOW - 600, [], null);
const known = { report: reading, lastGood: reading, installed: true };

test("a helper the shell cannot find means the CLI is not installed, the last good reading kept", () => {
  assert.deepEqual(fetchedState(known, claude, { code: NOT_FOUND_EXIT_CODE, stdout: "" }, NOW), { report: null, lastGood: reading, installed: false });
});

test("a helper's output is read by its provider, whatever its exit code", () => {
  const next = fetchedState(NEVER_FETCHED, claude, { code: 0, stdout: read("claude-get-usage.max.json") }, NOW);
  assert.deepEqual([next.report.status, next.installed, next.lastGood], ["ok", true, next.report]);
  const failed = fetchedState(known, agy, { code: 1, stdout: "" }, NOW);
  assert.deepEqual([failed.report.status, failed.lastGood], ["error", reading]);
});

test("a helper that could not run keeps everything else it knew", () => {
  const next = crashedState(known, claude, "cannot run", NOW);
  assert.deepEqual({ ...next, report: null }, { ...known, report: null });
  assert.deepEqual([next.report.status, next.report.message, next.report.source], ["error", "cannot run", claude.helper]);
  assert.equal(crashedState(undefined, claude, new Error("x"), NOW).lastGood, null);
});

test("a second account's folder is the helper's first argument", () => {
  const work = claudeAccount({ id: "claude-2", configDir: "/Users/x/.claude-2", account: "claude-2", tag: "2" });
  assert.deepEqual([helperArgs(work), helperArgs(claude)], [["/Users/x/.claude-2"], []]);
});
