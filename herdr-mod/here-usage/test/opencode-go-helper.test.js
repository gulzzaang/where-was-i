import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { HERE, MOD } from "./_util.js";

const USAGE = readFileSync(join(HERE, "fixtures", "opencode-go-usage.json"), "utf8").replaceAll("\n", "");
const STALE = "stale-legacy-key";
const q = (v) => `'${String(v).replaceAll("'", "''")}'`;
const keyValue = (key) => ({ type: "key", key });

function credentialRows(rows) {
  const lines = ["create table credential(id text primary key, integration_id text, label text not null, value text not null, active integer, time_created integer not null, time_updated integer not null);"];
  for (const [i, row] of rows.entries()) {
    const active = row.active === undefined ? "null" : Number(row.active);
    lines.push(`insert into credential values ('cred_${i}', ${q(row.integration)}, 'x', ${q(JSON.stringify(row.value))}, ${active}, ${row.created ?? i + 1}, ${row.created ?? i + 1});`);
  }
  return lines.join("\n");
}

function home({ rows = null, legacyKey = STALE } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "ul-opencode-go-"));
  const data = join(dir, ".local", "share", "opencode");
  const bin = join(dir, "bin");
  mkdirSync(data, { recursive: true });
  mkdirSync(bin);
  if (legacyKey) writeFileSync(join(data, "auth.json"), JSON.stringify({ "opencode-go": { type: "api", key: legacyKey } }));
  const db = join(data, "opencode.db");
  const sql = rows ? credentialRows(rows) : "create table session_v2(id text);";
  const made = spawnSync("sqlite3", [db], { input: sql, encoding: "utf8" });
  assert.equal(made.status, 0, made.stderr);
  const sent = join(dir, "sent");
  writeFileSync(join(bin, "curl"), `#!/bin/sh\ncat >"${sent}"\nprintf '%s\\n200' '${USAGE}'\n`, { mode: 0o755 });
  return { dir, db, bin, sent };
}

function run(h, extra = {}) {
  const env = { HOME: h.dir, PATH: `${h.bin}:/usr/bin:/bin`, ...extra };
  const r = spawnSync("sh", [join(MOD, "helpers", "opencode-go.sh")], { env, encoding: "utf8", timeout: 15000 });
  return { ...r, sent: existsSync(h.sent) ? readFileSync(h.sent, "utf8") : "" };
}

const bearer = (r) => /Authorization: Bearer ([^"]*)"/.exec(r.sent)?.[1] ?? null;

test("opencode-go helper: OpenCode 2's stored key wins over a stale auth.json key", () => {
  const h = home({ rows: [{ integration: "opencode-go", value: keyValue("stored-key"), active: true }] });
  const before = readFileSync(h.db);
  const r = run(h);
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(JSON.parse(r.stdout), JSON.parse(USAGE));
  assert.equal(bearer(r), "stored-key");
  assert.deepEqual(readFileSync(h.db), before, "the database is only read");
});

test("opencode-go helper: rows without an active flag, as OpenCode imports them, give the newest", () => {
  const h = home({ rows: [
    { integration: "opencode-go", value: keyValue("older-key"), created: 10 },
    { integration: "opencode-go", value: keyValue("newer-key"), created: 20 },
  ] });
  assert.equal(bearer(run(h)), "newer-key");
});

test("opencode-go helper: the active key wins over a newer one that isn't", () => {
  const h = home({ rows: [
    { integration: "opencode-go", value: keyValue("active-key"), active: true, created: 10 },
    { integration: "opencode-go", value: keyValue("newer-inactive-key"), active: false, created: 20 },
  ] });
  assert.equal(bearer(run(h)), "active-key");
});

test("opencode-go helper: a selected credential that isn't a key doesn't bring back an older key", () => {
  const h = home({ rows: [
    { integration: "opencode-go", value: keyValue("unselected-key"), active: false, created: 10 },
    { integration: "opencode-go", value: { type: "oauth", access: "token", refresh: "r", expires: 0 }, active: true, created: 20 },
    { integration: "opencode", value: keyValue("other-integration-key"), active: true, created: 30 },
  ] });
  assert.equal(bearer(run(h)), STALE);
});

test("opencode-go helper: the key in the environment and the chosen auth file come before the store", () => {
  const h = home({ rows: [{ integration: "opencode-go", value: keyValue("stored-key"), active: true }] });
  assert.equal(bearer(run(h, { HERDR_USAGE_OPENCODE_GO_KEY: "env-key" })), "env-key");
  const chosen = join(h.dir, "chosen.json");
  writeFileSync(chosen, JSON.stringify({ "opencode-go": { type: "api", key: "chosen-file-key" } }));
  assert.equal(bearer(run(h, { HERDR_USAGE_OPENCODE_GO_AUTH: chosen })), "chosen-file-key");
  assert.equal(bearer(run(h, { HERDR_USAGE_OPENCODE_GO_AUTH: join(h.dir, "missing.json") })), "stored-key");
});

test("opencode-go helper: without OpenCode 2's credential table or sqlite3, auth.json is read as before", () => {
  assert.equal(bearer(run(home())), STALE);
  const h = home({ rows: [{ integration: "opencode-go", value: keyValue("stored-key"), active: true }] });
  assert.equal(bearer(run(h, { HERDR_USAGE_SQLITE_BIN: "/nonexistent/sqlite3" })), STALE);
});

test("opencode-go helper: no key anywhere → exit 127 and no request", () => {
  const r = run(home({ legacyKey: null }));
  assert.deepEqual([r.status, r.stdout, r.sent], [127, "", ""]);
});

const HOUR_MS = 3600 * 1000;
const oauth = (expires, metadata = { orgID: "wrk_signed_in", server: "https://opencode.ai/console" }) =>
  ({ type: "oauth", methodID: "device", access: "signed-in-token", refresh: "r", expires, metadata });
const signedIn = (value, rows = []) => home({ legacyKey: null, rows: [...rows, { integration: "opencode", value, active: true, created: 50 }] });
const orgHeader = (r) => /x-opencode-org-id: ([^"]*)"/.exec(r.sent)?.[1] ?? null;

test("opencode-go helper: with no Go key, OpenCode's own sign-in is used with its workspace", () => {
  const r = run(signedIn(oauth(Date.now() + HOUR_MS)));
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual([bearer(r), orgHeader(r)], ["signed-in-token", "wrk_signed_in"]);
  assert.equal(bearer(run(signedIn(oauth(0)))), "signed-in-token", "expires 0 means the issuer gave no lifetime");
  assert.equal(bearer(run(signedIn({ type: "key", key: "console-key" }))), "console-key");
  const retired = oauth(Date.now() + HOUR_MS, { orgID: "wrk_old", server: "https://console.opencode.ai" });
  assert.equal(bearer(run(signedIn(retired))), "signed-in-token", "the retired Console host is the same server");
});

test("opencode-go helper: an expired or soon expiring sign-in is not sent, nor is one for another server", () => {
  const notSent = [
    oauth(Date.now() - HOUR_MS),
    oauth(Date.now() + 60 * 1000),
    oauth(Date.now() + HOUR_MS, { orgID: "wrk_x", server: "https://console.example.com" }),
  ];
  for (const value of notSent) {
    const r = run(signedIn(value));
    assert.deepEqual([r.status, r.sent], [127, ""], JSON.stringify(value));
  }
  const older = { integration: "opencode", value: { type: "key", key: "unselected" }, active: false, created: 1 };
  assert.deepEqual(run(signedIn(oauth(Date.now() - HOUR_MS), [older])).status, 127, "an unselected key doesn't stand in");
});

test("opencode-go helper: a Go key wins over the sign-in, and the workspace setting over the sign-in's", () => {
  const h = home({ rows: [
    { integration: "opencode-go", value: keyValue("go-key"), active: true },
    { integration: "opencode", value: oauth(Date.now() + HOUR_MS), active: true },
  ] });
  const r = run(h);
  assert.deepEqual([bearer(r), orgHeader(r)], ["go-key", null]);
  const chosen = run(signedIn(oauth(Date.now() + HOUR_MS)), { HERDR_USAGE_OPENCODE_GO_ORG: "wrk_chosen" });
  assert.deepEqual([bearer(chosen), orgHeader(chosen)], ["signed-in-token", "wrk_chosen"]);
});
