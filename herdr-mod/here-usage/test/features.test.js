// Here 기능(usage.*)의 판단 로직 — 퍼센트 방식, 갱신 주기, 알림 선, 계정 찾기, 바닥나는 때, 열린 도구.
process.env.TZ = "UTC";
import { test } from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_OPTIONS, USAGE_FEATURES, readOptions } from "../lib/options.js";
import { DEFAULTS, FEATURES, feature } from "../../_shared/features.js";
import { NOT_INSTALLED_EVERY_S, TICK_MS, everyS, isDue, paused } from "../lib/schedule.js";
import { STORE_KEY, THRESHOLDS, alertKey, checkAlerts, dueThreshold, makeStore, settle } from "../lib/alerts.js";
import { runsOutAt } from "../lib/eta.js";
import { pace, usableMsBetween } from "../lib/pace.js";
import { openTools, toolOf } from "../lib/open-tools.js";
import { accountTag, claudeSessionDirs, parseAccounts, sameNumbers } from "../lib/accounts.js";
import { activeAccountId, marksActiveAccount, providersFor } from "../providers/index.js";
import { makeWindow, okReport, errorReport } from "../lib/report.js";
import claude from "../providers/claude.js";
import agy from "../providers/agy.js";

const NOW = Date.UTC(2026, 11, 13, 12, 0, 0) / 1000;
const H = 3600;

// ── options ────────────────────────────────────────────────────────────────

test("options: every usage.* id in the registry is read, and the defaults match the registry's", () => {
  const usageIds = FEATURES.filter((f) => f.group === "usage").map((f) => f.id).sort();
  assert.deepEqual(Object.values(USAGE_FEATURES).sort(), usageIds);
  for (const [key, id] of Object.entries(USAGE_FEATURES)) assert.equal(DEFAULT_OPTIONS[key], DEFAULTS[id], id);
});

test("usage.pct: used or left, anything else falls back to used", () => {
  const store = { "here.features": { "usage.pct": "left" } };
  const shared = (k) => store[k];
  assert.equal(readOptions((id) => feature(shared, id)).pct, "left");
  store["here.features"]["usage.pct"] = "bogus";
  assert.equal(readOptions((id) => feature(shared, id)).pct, "used");
  assert.equal(readOptions(() => "nonsense").pct, "used");
});

test("usage.refresh: 30, 60 or 300 seconds from the registry's strings; a bad value is 60", () => {
  for (const [v, s] of [["30", 30], ["60", 60], ["300", 300], ["7", 60], [undefined, 60]]) {
    assert.equal(readOptions((id) => (id === "usage.refresh" ? v : undefined)).refreshS, s, String(v));
  }
});

test("options: an unreadable registry (throws) gives the defaults", () => {
  const o = readOptions(() => { throw new Error("no shared"); });
  assert.deepEqual({ ...o, refreshS: undefined }, { ...DEFAULT_OPTIONS, refreshS: undefined });
});

// ── refresh schedule ───────────────────────────────────────────────────────

test("usage.refresh: due once the chosen interval has passed; never read is due at once", () => {
  const o = readOptions((id) => (id === "usage.refresh" ? "30" : undefined));
  assert.equal(TICK_MS, 30000, "the tick is the shortest choice");
  assert.equal(isDue(claude, null, NOW, o), true);
  assert.equal(isDue(claude, NOW - 29, NOW, o), false);
  assert.equal(isDue(claude, NOW - 30, NOW, o), true);
  const five = readOptions((id) => (id === "usage.refresh" ? "300" : undefined));
  assert.equal(isDue(claude, NOW - 120, NOW, five), false);
});

test("usage.refresh: a slow collector (agy) is read at most every 5 minutes, however short the choice", () => {
  const fast = readOptions((id) => (id === "usage.refresh" ? "30" : undefined));
  assert.equal(everyS(agy, fast), 300);
  assert.equal(everyS(claude, fast), 30);
  assert.equal(isDue(agy, NOW - 60, NOW, fast), false);
  assert.equal(everyS(claude, fast, true), NOT_INSTALLED_EVERY_S, "a missing CLI is looked for hourly");
});

test("usage.refresh: paused while the window is hidden; no window (check) counts as shown", () => {
  assert.equal(paused({ visible: false }), true);
  assert.equal(paused({ visible: true }), false);
  assert.equal(paused(null), false);
});

// ── alerts ─────────────────────────────────────────────────────────────────

test("usage.alerts: the lowest line crossed, once; a lower line later fires again", () => {
  assert.deepEqual(THRESHOLDS, [50, 20, 10, 5]);
  assert.equal(dueThreshold(60, undefined), null);
  assert.equal(dueThreshold(49, undefined), 50);
  assert.equal(dueThreshold(49, 50), null, "already told about 50");
  assert.equal(dueThreshold(15, 50), 20);
  assert.equal(dueThreshold(3, undefined), 5, "jumping past several lines tells only the lowest");
  assert.equal(dueThreshold(3, 5), null);
});

const p = { id: "codex-2", name: "Codex", account: "codex-2", configDir: "/Users/x/.codex-2" };
const w = (percent, resetsAt = NOW + 2 * H, id = "codex:primary") => makeWindow({ id, short: "5h", long: "5시간", percent, resetsAt, durationSec: 5 * H });
const ok = (...windows) => okReport("codex app-server", NOW, windows);

test("usage.alerts: one note per window and line, keyed by provider+account and window, with when it resets", () => {
  const first = checkAlerts([{ provider: p, report: ok(w(55)) }], {}, NOW);
  assert.equal(first.notes.length, 1);
  assert.equal(first.notes[0].key, alertKey("codex-2", "codex:primary"));
  assert.equal(first.notes[0].title, "Codex codex-2 5시간 — 남은 양 50% 아래");
  assert.equal(first.notes[0].body, "남은 45% · 리셋까지 2시간");
  assert.equal(first.notes[0].level, "info");
  const again = checkAlerts([{ provider: p, report: ok(w(56)) }], first.store, NOW + 60);
  assert.equal(again.notes.length, 0, "not twice for the same line");
  const lower = checkAlerts([{ provider: p, report: ok(w(91)) }], again.store, NOW + 120);
  assert.deepEqual(lower.notes.map((n) => [n.threshold, n.level]), [[10, "warning"]]);
  const out = checkAlerts([{ provider: p, report: ok(w(100, NOW + 2 * H + 50 * 60)) }], lower.store, NOW + 180);
  assert.deepEqual(out.notes.map((n) => [n.threshold, n.body, n.level]), [[5, "남은 0% · 다시 14:50", "error"]]);
});

test("usage.alerts: after the window resets (its resets_at passed) the lines are armed again", () => {
  const told = checkAlerts([{ provider: p, report: ok(w(85, NOW + 60)) }], {}, NOW).store;
  assert.equal(settle(told[alertKey("codex-2", "codex:primary")], 15, NOW + 61), null, "its reset passed: the record goes");
  const next = checkAlerts([{ provider: p, report: ok(w(85, NOW + 5 * H)) }], told, NOW + 120);
  assert.deepEqual(next.notes.map((n) => n.threshold), [20], "a new window, told again");
});

test("usage.alerts: a rolling window (resets_at moves every read) is not re-told until use falls back", () => {
  let store = checkAlerts([{ provider: p, report: ok(w(85, NOW + 5 * H)) }], {}, NOW).store;
  for (let i = 1; i <= 5; i++) {
    const r = checkAlerts([{ provider: p, report: ok(w(85, NOW + 5 * H + i * 60)) }], store, NOW + i * 60);
    assert.equal(r.notes.length, 0, `read ${i}`);
    store = r.store;
  }
  const relaxed = checkAlerts([{ provider: p, report: ok(w(70, NOW + 6 * H)) }], store, NOW + 600);
  assert.equal(relaxed.notes.length, 0, "back to 30% left: the 50% line is not told again backwards");
  assert.equal(relaxed.store[alertKey("codex-2", "codex:primary")].t, 50, "the record quietly moves up to the line still crossed");
  const again = checkAlerts([{ provider: p, report: ok(w(83, NOW + 6 * H)) }], relaxed.store, NOW + 900);
  assert.deepEqual(again.notes.map((n) => n.threshold), [20], "crossing 20% again is a new crossing");
  const free = checkAlerts([{ provider: p, report: ok(w(10, NOW + 6 * H)) }], again.store, NOW + 1200);
  assert.equal(free.store[alertKey("codex-2", "codex:primary")], undefined, "above every line: the record goes");
});

test("usage.alerts: errors, last-good values and unknown windows never alert", () => {
  assert.equal(checkAlerts([{ provider: p, report: errorReport("x", "y", NOW) }], {}, NOW).notes.length, 0);
  assert.equal(checkAlerts([{ provider: p, report: ok(w(null)) }], {}, NOW).notes.length, 0);
  assert.equal(checkAlerts([{ provider: p, report: ok(w(99, NOW - 1)) }], {}, NOW).notes.length, 0, "a window already reset");
});

test("usage.alerts: the store lives in localStorage under one key, and falls back to memory without it", () => {
  const data = new Map();
  const storage = { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, v) };
  const store = makeStore(storage);
  store.write({ a: { t: 20, r: 1 } });
  assert.deepEqual(JSON.parse(data.get(STORE_KEY)), { a: { t: 20, r: 1 } });
  assert.deepEqual(makeStore(storage).read(), { a: { t: 20, r: 1 }, }, "another copy of the mod reads the same");
  const broken = makeStore({ getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } });
  broken.write({ b: { t: 5, r: null } });
  assert.deepEqual(broken.read(), { b: { t: 5, r: null } });
  const none = makeStore(null);
  assert.deepEqual(none.read(), {});
});

// ── burn ETA ───────────────────────────────────────────────────────────────

test("usage.burn_eta: a 5-hour window at a steady rate runs out before its reset", () => {
  // 시작 3시간 전, 지금 75% → 시간당 25% → 1시간 뒤 바닥(리셋은 2시간 뒤).
  const at = runsOutAt({ percent: 75, resetsAt: NOW + 2 * H, durationSec: 5 * H }, NOW);
  assert.equal(at, NOW + H);
  assert.equal(runsOutAt({ percent: 30, resetsAt: NOW + 2 * H, durationSec: 5 * H }, NOW), null, "lasts to the reset");
});

test("usage.burn_eta: a window just opened is not projected from a few minutes of use", () => {
  const at = runsOutAt({ percent: 10, resetsAt: NOW + 5 * H - 60, durationSec: 5 * H }, NOW);
  assert.equal(at, NOW + 30 * 60 * 9, "elapsed taken as at least 30 minutes");
});

test("usage.burn_eta: weekly windows use the ported pace (usable hours 08–24), unknown or empty ones nothing", () => {
  const week = 7 * 86400;
  const fast = runsOutAt({ percent: 80, resetsAt: NOW + 5 * 86400, durationSec: week }, NOW);
  assert.ok(fast > NOW && fast < NOW + 5 * 86400, String(fast));
  assert.equal(runsOutAt({ percent: 10, resetsAt: NOW + 5 * 86400, durationSec: week }, NOW), null);
  for (const bad of [{ percent: null, resetsAt: NOW + 10, durationSec: 100 }, { percent: 0, resetsAt: NOW + 10, durationSec: 100 }, { percent: 100, resetsAt: NOW + 10, durationSec: 100 }, { percent: 50, resetsAt: null, durationSec: 100 }]) {
    assert.equal(runsOutAt(bad, NOW), null, JSON.stringify(bad));
  }
});

test("pace (ported): usable time skips the night, and a reading at 100% is out", () => {
  const day = Date.UTC(2026, 11, 14, 0, 0, 0);
  assert.equal(usableMsBetween(day, day + 86400000), 16 * 3600000);
  assert.deepEqual(pace(100, day + 86400000, day), { state: "out" });
  assert.equal(pace(50, day - 1, day), null);
});

// ── filter_open ────────────────────────────────────────────────────────────

test("usage.filter_open: panes' app and program key map to our four tools", () => {
  assert.deepEqual(["claude-code", "claude", "codex", "antigravity", "agy", "opencode", "zsh", null].map(toolOf), ["claude", "claude", "codex", "agy", "agy", "opencode-go", null, null]);
  const open = openTools([{ app: null, program: { key: "zsh" } }, { app: "codex", program: { key: "codex" } }], [{ app: "claude-code", program: { key: "claude" } }]);
  assert.deepEqual([...open].sort(), ["claude", "codex"]);
  assert.deepEqual([...openTools(null, undefined)], []);
});

// ── accounts ───────────────────────────────────────────────────────────────

test("usage.multi_account: the helper's JSON is read defensively; tags are short", () => {
  assert.deepEqual(parseAccounts("not json"), { claude: [], codex: [] });
  assert.deepEqual(parseAccounts(JSON.stringify({ claude: [{ dir: "rel", name: "x", trusted: true }, { dir: "/a/.claude-2", name: "claude-2", trusted: true }] })).claude,
    [{ dir: "/a/.claude-2", name: "claude-2", trusted: true, reason: null }]);
  assert.deepEqual(["claude-2", "codex-2", "claude-work", ".codex-team box"].map(accountTag), ["2", "2", "work", "team-box"]);
});

test("usage.multi_account: same numbers means the same account read twice (resets_at may wobble 2 minutes)", () => {
  const a = okReport("x", NOW, [w(10, NOW + 100)]);
  assert.equal(sameNumbers(a, okReport("x", NOW, [w(10, NOW + 160)])), true);
  assert.equal(sameNumbers(a, okReport("x", NOW, [w(10, NOW + 400)])), false);
  assert.equal(sameNumbers(a, okReport("x", NOW, [w(11, NOW + 100)])), false);
  assert.equal(sameNumbers(a, null), false);
});

test("usage.multi_account: the session's Claude folder marks its account when there are two", () => {
  const accounts = { claude: [{ dir: "/Users/x/.claude-2", name: "claude-2", trusted: true }], codex: [] };
  const ps = providersFor(accounts, {});
  const dirs = claudeSessionDirs(accounts);
  assert.deepEqual(dirs, ["~/.claude", "/Users/x/.claude-2"]);
  assert.equal(marksActiveAccount(ps), true);
  assert.equal(activeAccountId(ps, 2, dirs), "claude-2");
  assert.equal(activeAccountId(ps, 1, dirs), "claude");
  assert.equal(activeAccountId(providersFor(null, {}), 1, ["~/.claude"]), null, "one account: no mark");
});
