import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { HERE } from "./_util.js";
import { FAKE, alive, claudeHome, run, session } from "./_helpers.js";

test("claude helper: bogus bin → exit 127", () => {
  const r = run("claude-usage.sh", { HERDR_USAGE_CLAUDE_BIN: "/nonexistent/claude" });
  assert.equal(r.status, 127);
  assert.equal(r.stdout, "");
});

test("claude helper: skips banner and system events, prints the control_response line", () => {
  const r = run("claude-usage.sh", { HERDR_USAGE_CLAUDE_BIN: FAKE });
  assert.equal(r.status, 0);
  const msg = JSON.parse(r.stdout.trim());
  assert.equal(msg.type, "control_response");
  assert.equal(msg.response.request_id, "here-usage");
  assert.ok(r.ms < 5000, `took ${r.ms} ms`);
  assert.equal(alive("fake-cli/claude"), false, "fake CLI left running");
});

function assertGaveUpInTime(r, leftover, leftoverMessage) {
  assert.deepEqual([r.status, r.stdout], [1, ""]);
  assert.ok(r.ms < 20000, `took ${r.ms} ms`);
  assert.equal(alive(leftover), false, leftoverMessage);
}

test("claude helper: CLI that never answers → exit 1 within 20 s and no leftover process", { timeout: 30000 }, () => {
  const r = run("claude-usage.sh", { HERDR_USAGE_CLAUDE_BIN: FAKE, HANG: "1" });
  assertGaveUpInTime(r, "sleep 60", "hung CLI left running");
});

test("codex helper: bogus bin and no sessions dir → exit 127", () => {
  const r = run("codex-limits.sh", { HERDR_USAGE_CODEX_BIN: "/nonexistent/codex", CODEX_HOME: mkdtempSync(join(tmpdir(), "codex-home-")) });
  assert.equal(r.status, 127);
  assert.equal(r.stdout, "");
});

const FAKE_CODEX = join(HERE, "fake-cli", "codex");

test("codex helper: app-server answers through the pipe → prints the id 2 line, exits by itself", () => {
  const r = run("codex-limits.sh", { HERDR_USAGE_CODEX_BIN: FAKE_CODEX, CODEX_HOME: mkdtempSync(join(tmpdir(), "codex-home-")) });
  assert.equal(r.status, 0);
  assert.equal(JSON.parse(r.stdout.trim()).id, 2);
  assert.ok(r.ms < 5000, `took ${r.ms} ms`);
  assert.equal(alive("fake-cli/codex"), false, "fake app-server left running");
});

test("codex helper: app-server that never answers → exit 1 within 20 s and no leftover process", { timeout: 30000 }, () => {
  const r = run("codex-limits.sh", { HERDR_USAGE_CODEX_BIN: FAKE_CODEX, HANG: "1", CODEX_HOME: mkdtempSync(join(tmpdir(), "codex-home-")) });
  assertGaveUpInTime(r, "sleep 60", "hung app-server left running");
});

test("codex helper: codex missing but session logs exist → exit 127 (not a stale 'ok')", () => {
  const home = mkdtempSync(join(tmpdir(), "codex-home-"));
  mkdirSync(join(home, "sessions", "2026", "11", "04"), { recursive: true });
  const snap = JSON.parse(readFileSync(join(HERE, "fixtures", "codex-session-snapshot.json"), "utf8")).snapshot;
  writeFileSync(join(home, "sessions", "2026", "11", "04", "rollout.jsonl"), `${JSON.stringify(snap)  }\n`);
  const r = run("codex-limits.sh", { HERDR_USAGE_CODEX_BIN: "/nonexistent/codex", CODEX_HOME: home });
  assert.equal(r.status, 127);
  assert.equal(r.stdout, "");
});

test("session helper, claude: numbers from the main thread, not from quoted text or subagents", () => {
  const r = session(["claude", "123"], { CLAUDE_CONFIG_DIR: claudeHome("claude-session.jsonl") });
  assert.equal(r.status, 0);
  assert.equal(r.stdout, "tokens=182010 calls=3 compactions=2 window=200000 lastTrigger=auto lastPre=259912 lastPost=10364 use=claude-opus-5-5:14:198:181000:2100:0\n", "prompts only: the trap line, a string and a text block");
});

test("session helper, claude: right after a compaction the context is what's left", () => {
  const r = session(["claude", "123"], { CLAUDE_CONFIG_DIR: claudeHome("claude-session-compacted.jsonl") });
  assert.match(r.stdout, /^tokens=10364 /);
});

test("session helper, claude: a turn with server tools counts its last request, not their sum", () => {
  const r = session(["claude", "123"], { CLAUDE_CONFIG_DIR: claudeHome("claude-session-iterations.jsonl") });
  assert.match(r.stdout, /^tokens=321002 /);
});

test("session helper, claude: prints no conversation text", () => {
  const r = session(["claude", "123"], { CLAUDE_CONFIG_DIR: claudeHome("claude-session.jsonl") });
  assert.doesNotMatch(r.stdout, /secret/);
});

test("session helper, claude: unknown process → exit 1, no output", () => {
  const r = session(["claude", "999"], { CLAUDE_CONFIG_DIR: claudeHome("claude-session.jsonl") });
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

test("session helper: a pid that isn't a number is refused", () => {
  const r = session(["claude", "../../etc/passwd"], { CLAUDE_CONFIG_DIR: claudeHome("claude-session.jsonl") });
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

function fakeTools(rollout) {
  const dir = mkdtempSync(join(tmpdir(), "ul-bin-"));
  const tool = (name, body) => {
    writeFileSync(join(dir, name), `#!/bin/sh\n${body}\n`, { mode: 0o755 });
  };
  tool("pgrep", 'echo 456');
  const files = [rollout].flat().filter(Boolean).map((f) => `n${f}\\n`).join("");
  tool("lsof", files ? `[ "$4" = 456 ] && printf 'p456\\nn/other/file\\n${files}'` : "exit 1");
  return dir;
}

test("session helper, codex: the file its app-server holds open, last usage and window", () => {
  const home = mkdtempSync(join(tmpdir(), "ul-codex-"));
  const day = join(home, "sessions", "2026", "11", "04");
  mkdirSync(day, { recursive: true });
  const rollout = join(day, "rollout-2026-11-04T12-55-35-abc.jsonl");
  copyFileSync(join(HERE, "fixtures", "codex-rollout.jsonl"), rollout);
  const r = session(["codex", "123"], { PATH: `${fakeTools(rollout)}:${process.env.PATH}` });
  assert.equal(r.status, 0);
  assert.equal(r.stdout, "tokens=115225 window=475000 calls=2 compactions=0\n");
});

test("session helper, codex: no open session file → exit 1, never a guess", () => {
  const r = session(["codex", "123"], { PATH: `${fakeTools(null)}:${process.env.PATH}` });
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

test("session helper, codex: two open files without an exact binding are ambiguous", () => {
  const day = join(mkdtempSync(join(tmpdir(), "ul-codex-")), "sessions", "2026", "11", "04");
  mkdirSync(day, { recursive: true });
  const old = join(day, "rollout-a.jsonl");
  const live = join(day, "rollout-b.jsonl");
  writeFileSync(old, '{"payload":{"type":"token_count","info":{"last_token_usage":{"total_tokens":7},"model_context_window":100}}}\n');
  copyFileSync(join(HERE, "fixtures", "codex-rollout.jsonl"), live);
  utimesSync(old, 1000, 1000);
  const r = session(["codex", "123"], { PATH: `${fakeTools([old, live])}:${process.env.PATH}` });
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

const runSession = (app, pid, env) => session([app, pid], env);

const START = Date.UTC(2026, 10, 2, 10) / 1000;
const HAS_SQLITE = spawnSync("sqlite3", ["-version"], { stdio: "ignore" }).status === 0;
const sqliteTest = (name, fn) => test(name, HAS_SQLITE ? {} : { skip: "sqlite3 not installed" }, fn);

const OC_START = START;
const ocTokens = (input, output = 0) => ({ input, output, reasoning: 0, cache: { read: 0, write: 0 } });
function sq(v) {
  if (v === null) return "NULL";
  if (typeof v === "number") return String(v);
  return `'${String(v).replace(/'/g, "''")}'`;
}

function ocDb(sessions) {
  const file = join(mkdtempSync(join(tmpdir(), "ul-oc-")), "opencode.db");
  let sql = "create table session_v2 (id text primary key, parent_id text, directory text not null, model text, time_created integer not null, time_updated integer not null);\n"
    + "create table session_message (id text primary key, session_id text not null, type text not null, seq integer not null, data text not null);\n";
  for (const s of sessions) {
    const t = (s.updated ?? OC_START + 60) * 1000;
    sql += `insert into session_v2 values (${sq(s.id)}, ${sq(s.parent ?? null)}, ${sq(s.dir ?? "/home/demo/project")}, ${sq(JSON.stringify({ id: s.model ?? "demo-model", providerID: "workspace" }))}, ${t - 30000}, ${t});\n`;
    (s.rows ?? []).forEach(([type, data], i) => {
      sql += `insert into session_message values (${sq(`${s.id}-${i}`)}, ${sq(s.id)}, ${sq(type)}, ${i + 1}, ${sq(JSON.stringify(data))});\n`;
    });
  }
  const r = spawnSync("sqlite3", [file], { input: sql, encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  return file;
}

const OC_ROWS = [
  ["user", {}], ["assistant", { tokens: ocTokens(9000, 12) }],
  ["user", {}], ["assistant", { tokens: ocTokens(17456, 37) }],
  ["user", {}],
];
const OC_OWN = { id: "ses_own", rows: OC_ROWS };
const OC_CHILD = { id: "ses_child", parent: "ses_own", updated: OC_START + 300, rows: [["user", {}], ["assistant", { tokens: ocTokens(99000, 500) }]] };
const OC_ELSEWHERE = { id: "ses_else", dir: "/home/demo/elsewhere", updated: OC_START + 400, rows: [["user", {}], ["assistant", { tokens: ocTokens(88000, 400) }]] };

const ocEnv = (db, extra = {}) => ({ HERDR_USAGE_OPENCODE_DB: db, HERDR_USAGE_PROC_CWD: "/home/demo/project",
  HERDR_USAGE_PROC_START: String(OC_START), HERDR_USAGE_PROC_PEERS: "1", ...extra });

sqliteTest("opencode session: newest reply's context, the person's messages, the model", () => {
  assert.equal(runSession("opencode", "4242", ocEnv(ocDb([OC_OWN]))).stdout, "tokens=17493 calls=3 compactions=0 model=demo-model\n");
});

sqliteTest("opencode session: a subagent's session and another folder's are never picked", () => {
  assert.equal(runSession("opencode", "4242", ocEnv(ocDb([OC_OWN, OC_CHILD, OC_ELSEWHERE]))).stdout, "tokens=17493 calls=3 compactions=0 model=demo-model\n");
});

sqliteTest("opencode session: a reply still being written (no tokens yet) leaves the last context", () => {
  const db = ocDb([{ id: "ses_own", rows: [...OC_ROWS, ["assistant", { tokens: ocTokens(0) }]] }]);
  assert.equal(runSession("opencode", "4242", ocEnv(db)).stdout, "tokens=17493 calls=3 compactions=0 model=demo-model\n");
});

sqliteTest("opencode session: updated before the process started → nothing", () => {
  const r = runSession("opencode", "4242", ocEnv(ocDb([{ ...OC_OWN, updated: OC_START - 600 }])));
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

sqliteTest("opencode session: two candidates and one client → nothing, not the newest", () => {
  const r = runSession("opencode", "4242", ocEnv(ocDb([OC_OWN, { id: "ses_other", updated: OC_START + 120, rows: OC_ROWS }])));
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

sqliteTest("opencode session: two clients in one folder → nothing", () => {
  const r = runSession("opencode", "4242", ocEnv(ocDb([OC_OWN]), { HERDR_USAGE_PROC_PEERS: "2" }));
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

sqliteTest("opencode session: a folder name with a quote is matched, not broken", () => {
  const dir = "/home/demo/it's a project";
  const db = ocDb([{ ...OC_OWN, dir }, { id: "ses_x", dir: "/home/demo/it", updated: OC_START + 100, rows: OC_ROWS }]);
  assert.equal(runSession("opencode", "4242", ocEnv(db, { HERDR_USAGE_PROC_CWD: dir })).stdout, "tokens=17493 calls=3 compactions=0 model=demo-model\n");
});

sqliteTest("opencode session: a model id with other characters is dropped, numbers stay", () => {
  const db = ocDb([{ ...OC_OWN, model: "bad id|x;rm" }]);
  assert.equal(runSession("opencode", "4242", ocEnv(db)).stdout, "tokens=17493 calls=3 compactions=0\n");
});

sqliteTest("opencode session: no sqlite3, or no database → exit 1, no output", () => {
  const db = ocDb([OC_OWN]);
  const a = runSession("opencode", "4242", ocEnv(db, { HERDR_USAGE_SQLITE_BIN: "/nonexistent/sqlite3" }));
  assert.deepEqual([a.status, a.stdout], [1, ""]);
  const b = runSession("opencode", "4242", ocEnv(join(tmpdir(), "ul-no-such-dir", "opencode.db")));
  assert.deepEqual([b.status, b.stdout], [1, ""]);
});

function fakePsAndLsof(procs) {
  const dir = mkdtempSync(join(tmpdir(), "ul-bin-"));
  const tool = (name, body) => writeFileSync(join(dir, name), `#!/bin/sh\n${body}\n`, { mode: 0o755 });
  const list = Object.entries(procs).map(([pid, [command]]) => `${pid} ${command}`).join("\\n");
  const one = Object.entries(procs).map(([pid, [command, args]]) =>
    `  ${pid}) [ "$2" = "comm=" ] && echo '${command}' || echo '${args}' ;;`).join("\n");
  tool("ps", `if [ "$1" = -A ]; then printf '${list}\\n'; exit 0; fi\ncase "$4" in\n${one}\n  *) exit 1 ;;\nesac`);
  tool("lsof", 'printf "p%s\\nn/home/demo/project\\n" "$6"');
  return dir;
}
const ocPeersEnv = (db, procs) => {
  const env = ocEnv(db, { PATH: `${fakePsAndLsof(procs)}:${process.env.PATH}` });
  delete env.HERDR_USAGE_PROC_PEERS;
  return env;
};

sqliteTest("opencode session: the background service in the same folder is not counted as a client", () => {
  const procs = { 4242: ["opencode", "opencode"], 4300: ["opencode", "/usr/local/bin/opencode serve --service"] };
  assert.equal(runSession("opencode", "4242", ocPeersEnv(ocDb([OC_OWN]), procs)).stdout, "tokens=17493 calls=3 compactions=0 model=demo-model\n");
});

sqliteTest("opencode session: a second terminal client in the folder → nothing", () => {
  const procs = { 4242: ["opencode", "opencode"], 4300: ["opencode", "opencode serve --service"], 4301: ["/usr/local/bin/opencode", "/usr/local/bin/opencode -c"] };
  const r = runSession("opencode", "4242", ocPeersEnv(ocDb([OC_OWN]), procs));
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

const OC_COMPACTED_WITH_SUMMARY_CALL_TOKENS = [...OC_ROWS, ["compaction", { status: "completed", reason: "manual", tokens: ocTokens(18084, 181) }]];

sqliteTest("opencode session: right after a compaction the old context isn't shown", () => {
  const r = runSession("opencode", "4242", ocEnv(ocDb([{ id: "ses_own", rows: OC_COMPACTED_WITH_SUMMARY_CALL_TOKENS }])));
  assert.deepEqual([r.status, r.stdout], [1, ""]);
});

sqliteTest("opencode session: compactions are counted, the reply after the last one is the context", () => {
  const rows = [...OC_COMPACTED_WITH_SUMMARY_CALL_TOKENS, ["user", {}], ["assistant", { tokens: ocTokens(2100, 40) }], ["compaction", { status: "failed", tokens: ocTokens(5) }]];
  assert.equal(runSession("opencode", "4242", ocEnv(ocDb([{ id: "ses_own", rows }]))).stdout, "tokens=2140 calls=4 compactions=1 model=demo-model\n");
});

sqliteTest("opencode session: a folder with a space, and one with a colon, find their sessions", () => {
  for (const dir of ["/home/demo/my project", "/home/demo/a:b"]) {
    const db = ocDb([{ ...OC_OWN, dir }]);
    assert.equal(runSession("opencode", "4242", ocEnv(db, { HERDR_USAGE_PROC_CWD: dir })).stdout, "tokens=17493 calls=3 compactions=0 model=demo-model\n", dir);
  }
});

const PID_ABOVE_ANY_PID_MAX = "4194305";

function lsofCwdAsCLocalePrintsIt(printed) {
  const dir = mkdtempSync(join(tmpdir(), "ul-bin-"));
  writeFileSync(join(dir, "lsof"), `#!/bin/sh\nprintf 'p%s\\nfcwd\\nn%s\\n' ${PID_ABOVE_ANY_PID_MAX} '${printed}'\n`, { mode: 0o755 });
  return dir;
}
const lsofEnv = (env, printed) => {
  const e = { ...env, PATH: `${lsofCwdAsCLocalePrintsIt(printed)}:${process.env.PATH}` };
  delete e.HERDR_USAGE_PROC_CWD;
  return e;
};

sqliteTest("opencode session: a folder with a backslash and a percent sign, as lsof prints them, is found", () => {
  const dir = "/home/demo/a\\b 100%d";
  const db = ocDb([{ ...OC_OWN, dir }, { ...OC_ELSEWHERE, dir: "/home/demo/a\\\\b 100%d" }]);
  assert.equal(runSession("opencode", PID_ABOVE_ANY_PID_MAX, lsofEnv(ocEnv(db), "/home/demo/a\\\\b 100%d")).stdout, "tokens=17493 calls=3 compactions=0 model=demo-model\n");
});

