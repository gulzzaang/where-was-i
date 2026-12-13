import { test } from "node:test";
import assert from "node:assert/strict";
import { AGENT_NAMES, parseSession, sessionView, sessionOnBar } from "../lib/session.js";

const CODEX = "tokens=115225 window=475000 calls=4\n";
const CLAUDE = "tokens=182010 calls=32 compactions=2 lastTrigger=auto lastPre=259912 lastPost=10364\n";
const item = (id, rest) => ({ id, label: null, icon: null, fill: null, level: "ok", ...rest });

test("parseSession: reads the helper's line", () => {
  assert.deepEqual(parseSession(CODEX, "codex"), { app: "codex", tokens: 115225, window: 475000, calls: 4, compactions: null, last: null });
  assert.deepEqual(parseSession(CLAUDE, "claude"), { app: "claude", tokens: 182010, window: null, calls: 32, compactions: 2, last: { trigger: "auto", pre: 259912, post: 10364 } });
});

test("parseSession: no compaction yet has a count of 0 and no last", () => {
  const s = parseSession("tokens=5 calls=1 compactions=0\n", "claude");
  assert.deepEqual([s.compactions, s.last], [0, null]);
});

test("parseSession: nothing usable is null, never zeros", () => {
  assert.equal(parseSession("", "claude"), null);
  assert.equal(parseSession("garbage\n", "claude"), null);
  assert.equal(parseSession("calls=3\n", "claude"), null);
});

test("sessionView: a known window gives a percent, bar and level", () => {
  const v = sessionView(parseSession(CODEX, "codex"), "herdr");
  assert.equal(v.title, "herdr");
  assert.deepEqual(v.context, { text: "24%", detail: "115k / 475k", fill: 115225 / 475000, level: "ok" });
  assert.equal(v.calls, "호출 4번");
});

test("sessionView: a nearly full window warns", () => {
  const s = { app: "codex", tokens: 450000, window: 475000, calls: 1, compactions: null, last: null };
  assert.equal(sessionView(s, "x").context.level, "hot");
});

test("sessionView: an unknown window shows tokens, no made-up percent", () => {
  const v = sessionView(parseSession(CLAUDE, "claude"), "x");
  assert.deepEqual(v.context, { text: "182k", detail: null, fill: null, level: "ok" });
});

test("sessionView: compactions spell out the last one", () => {
  const v = sessionView(parseSession(CLAUDE, "claude"), "x");
  assert.equal(v.compactions, "압축 2번");
  assert.equal(v.last, "마지막 압축: auto, 260k → 10k");
});

test("sessionView: singular and zero read right", () => {
  const v = sessionView({ app: "claude", tokens: 1, window: null, calls: 1, compactions: 1, last: null }, "x");
  assert.deepEqual([v.calls, v.compactions], ["호출 1번", "압축 1번"]);
  assert.equal(sessionView({ app: "claude", tokens: 1, window: null, calls: 0, compactions: 0, last: null }, "x").compactions, "압축 0번");
});

test("sessionView: Codex has no compaction line rather than a false 0", () => {
  const v = sessionView(parseSession(CODEX, "codex"), "x");
  assert.deepEqual([v.compactions, v.last], [null, null]);
});

test("sessionView: Codex's measured compactions appear in the panel and bar", () => {
  const s = parseSession("tokens=12345 window=475000 calls=8 compactions=2", "codex");
  assert.equal(sessionView(s, "project").compactions, "압축 2번");
  assert.deepEqual(sessionOnBar(s, { sessionOnBar: ["compactions"] }), [item("compactions", { icon: "compactions", text: "2" })]);
});

test("sessionView: no session means no block", () => {
  assert.equal(sessionView(null, "x"), null);
});

const onBar = (...rows) => ({ sessionOnBar: rows });

test("sessionOnBar: nothing unless ticked", () => {
  assert.deepEqual(sessionOnBar(parseSession(CLAUDE, "claude"), onBar()), []);
  assert.deepEqual(sessionOnBar(null, onBar("context", "calls")), []);
});

test("sessionOnBar: the ticked numbers, in a fixed order", () => {
  assert.deepEqual(sessionOnBar(parseSession(CLAUDE, "claude"), onBar("compactions", "context", "calls")), [
    item("context", { label: "ctx", text: "182k" }),
    item("calls", { icon: "calls", text: "32" }),
    item("compactions", { icon: "compactions", text: "2" }),
  ]);
});

test("sessionOnBar: a known window shows a percent with a fill, and warns", () => {
  assert.deepEqual(sessionOnBar(parseSession(CODEX, "codex"), onBar("context")), [item("context", { label: "ctx", text: "24%", fill: 115225 / 475000 })]);
  const [full] = sessionOnBar(parseSession("tokens=500000 window=475000 calls=1", "codex"), onBar("context"));
  assert.deepEqual([full.level, full.fill], ["hot", 1]);
});

test("sessionOnBar: Codex has no compaction number rather than a false 0", () => {
  assert.deepEqual(sessionOnBar(parseSession(CODEX, "codex"), onBar("compactions")), []);
});

test("opencode: who names the agent and the model; claude and codex have none", () => {
  const s = parseSession("tokens=50500 calls=3 model=demo-model", "opencode");
  assert.equal(s.model, "demo-model");
  assert.equal(sessionView(s, "project").who, "OpenCode · demo-model");
  assert.equal(sessionView(parseSession("tokens=50500 calls=3", "opencode"), "p").who, "OpenCode");
  assert.equal(sessionView(parseSession("tokens=9 calls=1 compactions=0", "claude"), "p").who, null);
  assert.equal(sessionView(parseSession(CODEX, "codex"), "p").who, null);
});

test("opencode: a model id the helper would never print is not shown", () => {
  assert.equal(parseSession("tokens=5 calls=1 model=bad;id", "opencode").model, null);
  assert.equal(AGENT_NAMES.opencode, "OpenCode");
  assert.equal(AGENT_NAMES.pi, undefined);
});

test("antigravity: who names the agent and the model, plain tokens with no window, no compaction number", () => {
  const s = parseSession("tokens=344527 calls=12 model=gemini-4-carbon-high\n", "agy");
  assert.deepEqual(s, { app: "agy", tokens: 344527, window: null, calls: 12, compactions: null, last: null, model: "gemini-4-carbon-high" });
  const v = sessionView(s, "p");
  assert.equal(v.who, "Antigravity · gemini-4-carbon-high");
  assert.deepEqual([v.context.text, v.context.fill, v.compactions], ["345k", null, null]);
  assert.equal(AGENT_NAMES.agy, "Antigravity");
});

test("usage.cache_cost: Claude's use= tokens give a cache line; switched off, no line", () => {
  const s = parseSession("tokens=200 calls=1 compactions=0 window=200000 use=claude-opus-5-5:100:50:900:0:0", "claude");
  assert.equal(s.window, 200000);
  const v = sessionView(s, "p", { cacheCost: true });
  assert.match(v.cache, /^캐시 적중 90% · 추정 \$0\.01 미만 · 입력 1k · 출력 50$/);
  assert.equal(sessionView(s, "p", { cacheCost: false }).cache, null);
  assert.deepEqual(sessionView(s, "p", { cacheCost: true }).context, { text: "0%", detail: "200 / 200k", fill: 200 / 200000, level: "ok" });
});

test("usage.cache_cost: Codex's in/cached/out give a hit rate and no made-up price", () => {
  const s = parseSession("tokens=12345 window=475000 calls=8 compactions=0 in=1000 cached=750 out=20", "codex");
  assert.deepEqual([s.input, s.cached, s.output], [1000, 750, 20]);
  assert.equal(sessionView(s, "p").cache, "캐시 적중 75% · 입력 1k · 출력 20");
});

test("usage.cache_cost: an unpriced model is left out of the cost and marked with +", () => {
  const s = parseSession("tokens=5 calls=1 use=claude-opus-5-5:1000000:0:0:0:0,mystery-model:5:5:5:0:0", "claude");
  assert.match(sessionView(s, "p").cache, /추정 \$4\.00\+/);
});
