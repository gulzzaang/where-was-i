import { test } from "node:test";
import assert from "node:assert/strict";
import codex from "../providers/codex.js";
import { PROVIDERS } from "../providers/index.js";
import { NOW, read } from "./_util.js";

test("descriptor and registry", () => {
  assert.equal(codex.id, "codex");
  assert.equal(codex.icon, "icons/codex.svg");
  assert.equal(codex.helper, "helpers/codex-limits.sh");
  assert.deepEqual(PROVIDERS.map((p) => p.id), ["claude", "codex", "agy", "opencode-go"]);
});

test("plus fixture → 5h 0, wk 11 with durations from windowDurationMins", () => {
  const r = codex.parse(read("codex-app-server.plus.json"), NOW);
  assert.equal(r.status, "ok");
  assert.deepEqual(r.windows.map((w) => [w.id, w.short, w.percent, w.durationSec]), [
    ["codex:primary", "5h", 0, 18000],
    ["codex:secondary", "주", 11, 604800],
  ]);
  assert.deepEqual(r.windows.map((w) => w.long), ["5시간", "주간"]);
  assert.equal(r.windows[1].resetsAt, 1793944050);
  assert.equal(r.plan, "plus");
  assert.equal(r.source, "codex app-server");
  assert.equal(r.observedAt, NOW);
});

test("multi limit ids → codex first, then 'Spark 5h'", () => {
  const r = codex.parse(read("codex-app-server.multi.json"), NOW);
  assert.deepEqual(r.windows.map((w) => w.id), ["codex:primary", "codex:secondary", "spark:primary"]);
  assert.equal(r.windows[2].short, "Spark 5h");
  assert.equal(r.windows[2].long, "Spark · 5시간");
  assert.equal(r.windows[2].percent, 40);
});

test("session snapshot fallback → error with the snapshot as a dated fallback", () => {
  const text = read("codex-session-snapshot.json");
  const snap = JSON.parse(text).snapshot;
  const r = codex.parse(text, NOW);
  assert.equal(r.status, "error");
  assert.equal(r.message, "Codex app-server 응답 없음");
  assert.deepEqual(r.windows, []);
  assert.equal(r.fallback.status, "ok");
  assert.equal(r.fallback.source, "Codex 세션 기록");
  assert.equal(r.fallback.observedAt, Math.floor(Date.parse(snap.timestamp) / 1000));
  assert.deepEqual(r.fallback.windows.map((w) => w.id), ["codex:primary", "codex:secondary"]);
  assert.equal(r.fallback.windows[0].percent, Math.round(snap.payload.rate_limits.primary.used_percent));
});

test("snapshot without a timestamp → no fallback (never stamped as fresh)", () => {
  const snap = JSON.parse(read("codex-session-snapshot.json")).snapshot;
  delete snap.timestamp;
  const r = codex.parse(JSON.stringify({ snapshot: snap }), NOW);
  assert.equal(r.status, "error");
  assert.equal(r.fallback, undefined);
});

test("garbage → status error", () => {
  assert.equal(codex.parse("{}", NOW).status, "error");
  assert.equal(codex.parse("nope", NOW).status, "error");
});

test("free plan: one 30-day window (43200 min) reads as 월 / 30일, not 720h", () => {
  const reply = JSON.stringify({ id: 2, result: { rateLimits: { limitId: "codex", primary: { usedPercent: 7, windowDurationMins: 43200, resetsAt: 1798633726 }, secondary: null, planType: "free" } } });
  const r = codex.parse(reply, NOW);
  assert.deepEqual(r.windows.map((w) => [w.id, w.short, w.long, w.percent, w.durationSec]), [["codex:primary", "월", "30일", 7, 43200 * 60]]);
  assert.equal(r.plan, "free");
});

test("a second account keeps the parser, asks with its folder and has its own id", async () => {
  const { codexAccount } = await import("../providers/codex.js");
  const p = codexAccount({ id: "codex-2", configDir: "/Users/x/.codex-2", account: "codex-2", tag: "2" });
  assert.deepEqual([p.id, p.tool, p.helper, p.args, p.account, p.tag], ["codex-2", "codex", "helpers/codex-limits.sh", ["/Users/x/.codex-2"], "codex-2", "2"]);
});
