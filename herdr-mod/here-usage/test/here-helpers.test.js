// Here 에서 더하거나 바꾼 도우미 스크립트: agy-usage.sh, codex-limits.sh 의 계정 인자, accounts.py, Claude 세션의 창 크기 · 캐시 토큰.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { HERE, MOD } from "./_util.js";
import { claudeHome, run, session } from "./_helpers.js";
import agy from "../providers/agy.js";
import { parseAccounts } from "../lib/accounts.js";
import { parseSession } from "../lib/session.js";
import { cacheCost } from "../lib/cost.js";

const FAKE_AGY = join(HERE, "fake-cli", "agy");
const FAKE_CODEX = join(HERE, "fake-cli", "codex");
const NOW = Date.UTC(2026, 11, 13, 12, 0, 0) / 1000;

test("agy helper: `agy usage` lines come out as they are, and the parser groups them as G and C/G", () => {
  const r = run("agy-usage.sh", { HERDR_USAGE_AGY_BIN: FAKE_AGY });
  assert.equal(r.status, 0);
  assert.equal(r.stdout.split("\n").filter((l) => l.includes("\t")).length, 4);
  const report = agy.parse(r.stdout, NOW);
  assert.equal(report.status, "ok");
  assert.deepEqual(report.windows.map((w) => [w.id, w.group, w.short, w.percent]), [
    ["gemini-5h", "G", "5h", 57],
    ["gemini-weekly", "G", "주", 16],
    ["3p-5h", "C/G", "5h", null],
    ["3p-weekly", "C/G", "주", 100],
  ]);
});

test("agy helper: not installed → 127; signed out → a sign-in line; nothing printed → 1", () => {
  assert.equal(run("agy-usage.sh", { HERDR_USAGE_AGY_BIN: "/nonexistent/agy", HOME: mkdtempSync(join(tmpdir(), "agy-home-")) }).status, 127);
  const out = run("agy-usage.sh", { HERDR_USAGE_AGY_BIN: FAKE_AGY, FAKE_AGY: "signed-out" });
  assert.equal(out.status, 0);
  assert.equal(agy.parse(out.stdout, NOW).status, "unavailable");
  assert.equal(run("agy-usage.sh", { HERDR_USAGE_AGY_BIN: FAKE_AGY, FAKE_AGY: "silent" }).status, 1);
});

test("agy helper: a hung CLI is stopped at the deadline", { timeout: 20000 }, () => {
  const r = run("agy-usage.sh", { HERDR_USAGE_AGY_BIN: FAKE_AGY, FAKE_AGY: "hang", HERDR_USAGE_AGY_DEADLINE_S: "2" });
  assert.equal(r.status, 1);
  assert.ok(r.ms < 8000, `took ${r.ms} ms`);
});

test("codex helper: the first argument is the account folder, given to codex as CODEX_HOME", () => {
  const home = mkdtempSync(join(tmpdir(), "codex-2-"));
  const r = run("codex-limits.sh", { HERDR_USAGE_CODEX_BIN: FAKE_CODEX, CODEX_HOME: "" }, [home]);
  assert.equal(r.status, 0);
  assert.equal(JSON.parse(r.stdout.trim()).result.codexHome, home);
  assert.equal(run("codex-limits.sh", { HERDR_USAGE_CODEX_BIN: FAKE_CODEX }, ["-x"]).status, 1, "an option-looking folder is refused");
});

test("claude session: one API call spread over several lines is counted once; subagent lines never", () => {
  const r = session(["claude", "123"], { CLAUDE_CONFIG_DIR: claudeHome("claude-session-dup.jsonl") });
  assert.equal(r.status, 0);
  assert.equal(r.stdout, "tokens=250002 calls=1 compactions=0 window=1000000 use=claude-opus-5-5:12:53:259000:200:800,claude-haiku-5-5:5:7:0:0:0\n",
    "context over 200k means the 1M window");
});

test("claude session: settings.json with an [1m] model means a 1M window", () => {
  const dir = claudeHome("claude-session.jsonl");
  writeFileSync(join(dir, "settings.json"), JSON.stringify({ model: "opus[1m]" }));
  assert.match(session(["claude", "123"], { CLAUDE_CONFIG_DIR: dir }).stdout, / window=1000000 /);
});

test("claude session line → cache hit and estimated cost (over9k prices: Opus 5.5 4/20/0.2, 5m write 1.25x, 1h write 2x)", () => {
  const s = parseSession("tokens=250002 calls=1 compactions=0 window=1000000 use=claude-opus-5-5:12:53:259000:200:800,claude-haiku-5-5:5:7:0:0:0", "claude");
  assert.equal(s.window, 1000000);
  const c = cacheCost(s);
  const opus = (12 * 4 + 53 * 20 + 259000 * 0.2 + 200 * 4 * 1.25 + 800 * 4 * 2) / 1e6;
  const haiku = (5 * 0.1 + 7 * 0.5) / 1e6;
  assert.ok(Math.abs(c.usd - (opus + haiku)) < 1e-9, String(c.usd));
  assert.equal(c.partial, false);
  assert.ok(Math.abs(c.hit - 259000 / (12 + 5 + 259000 + 1000)) < 1e-9);
});

// accounts.py — 가짜 HOME 에 계정 폴더를 만들어 돌린다.
function homeWith(files) {
  const home = mkdtempSync(join(tmpdir(), "hu-accounts-"));
  for (const [rel, data] of Object.entries(files)) {
    const f = join(home, rel);
    mkdirSync(join(f, ".."), { recursive: true });
    writeFileSync(f, typeof data === "string" ? data : JSON.stringify(data));
  }
  return home;
}

function discover(home) {
  const r = spawnSync("python3", ["-I", join(MOD, "helpers", "accounts.py")], { env: { ...process.env, HOME: home }, encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  return parseAccounts(r.stdout);
}

const claudeJson = (uuid) => ({ oauthAccount: { accountUuid: uuid, emailAddress: "x@example.com" } });
const codexAuth = (id) => ({ tokens: { account_id: id, access_token: "secret-token" } });

test("accounts: a second Claude folder signed in to the same account (copied .claude.json) is not trusted", () => {
  const home = homeWith({ ".claude.json": claudeJson("u-1"), ".claude-2/.claude.json": claudeJson("u-1"), ".claude/x": "" });
  assert.deepEqual(discover(home).claude, [{ dir: join(home, ".claude-2"), name: "claude-2", trusted: false, reason: "same-account" }]);
});

test("accounts: a second Claude folder with its own account is trusted; one never signed in is not", () => {
  const home = homeWith({ ".claude.json": claudeJson("u-1"), ".claude-2/.claude.json": claudeJson("u-2"), ".claude-work/settings.json": {} });
  const found = discover(home).claude;
  assert.deepEqual(found.map((r) => [r.name, r.trusted, r.reason]), [["claude-2", true, null], ["claude-work", false, "not-signed-in"]]);
});

test("accounts: ~/.codex-2 with its own auth.json is trusted, the same account is not, and no secret is printed", () => {
  const home = homeWith({ ".codex/auth.json": codexAuth("a-1"), ".codex-2/auth.json": codexAuth("a-2"), ".codex-3/auth.json": codexAuth("a-1") });
  const r = spawnSync("python3", ["-I", join(MOD, "helpers", "accounts.py")], { env: { ...process.env, HOME: home }, encoding: "utf8" });
  assert.doesNotMatch(r.stdout, /secret-token|a-1|a-2/);
  assert.deepEqual(parseAccounts(r.stdout).codex.map((x) => [x.name, x.trusted]), [["codex-2", true], ["codex-3", false]]);
});

test("accounts: files named like folders (~/.claude.json.backup) and a bare home are ignored", () => {
  assert.deepEqual(discover(homeWith({ ".claude.json.backup": "{}" })), { claude: [], codex: [] });
});
