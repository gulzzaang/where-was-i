process.env.TZ = "UTC";
import { test } from "node:test";
import assert from "node:assert/strict";
import { DENSITY, NO_READING, barModel, cardModel, chooseDensity, isDuplicateAccount, segmentView, shownPercent, tightest, wanted, windowsFor } from "../lib/view.js";
import { effectivePrefs } from "../lib/prefs.js";
import { DEFAULT_OPTIONS } from "../lib/options.js";
import { makeWindow, okReport, errorReport } from "../lib/report.js";
import { PROVIDERS, providersFor } from "../providers/index.js";
import agy from "../providers/agy.js";
import opencodeGo from "../providers/opencode-go.js";

const NOW = Date.UTC(2026, 11, 13, 12, 0, 0) / 1000;
const H = 3600;
const opts = (o = {}) => ({ ...DEFAULT_OPTIONS, refreshS: 60, ...o });
const prefs = effectivePrefs(null, {});
const win = (percent, extra = {}) => makeWindow({ id: "session", short: "5h", long: "5시간", percent, resetsAt: NOW + 2 * H, durationSec: 5 * H, ...extra });
const st = (windows, at = NOW, extra = {}) => ({ report: okReport("claude CLI", at, windows), lastGood: okReport("claude CLI", at, windows), installed: true, ...extra });

test("usage.pct: used shows what was used, left shows what is left; the colour always follows use", () => {
  const w = win(85);
  const used = segmentView(w, NOW, opts({ pct: "used" }));
  const left = segmentView(w, NOW, opts({ pct: "left" }));
  assert.equal(shownPercent(w, opts({ pct: "left" })), 15);
  assert.equal(used.brief, "85%");
  assert.equal(left.brief, "15%");
  assert.deepEqual([used.level, left.level], ["hot", "hot"]);
  assert.equal(used.fill, 0.85);
  assert.equal(left.fill, 0.15);
  assert.ok(Math.abs(used.tick - 0.6) < 1e-9, "3 of 5 hours gone");
  assert.ok(Math.abs(left.tick - 0.4) < 1e-9, "left mode: the tick is the time left");
});

test("one hero: 80%+ hot, 50–80 warn, below plain, 0% and unknown dimmed", () => {
  assert.deepEqual([80, 79, 50, 49, 1, 0].map((p) => segmentView(win(p), NOW, opts()).level), ["hot", "warn", "warn", "ok", "ok", "zero"]);
  const unknown = segmentView(win(null), NOW, opts());
  assert.deepEqual([unknown.text, unknown.level], [NO_READING, "unknown"]);
});

test("usage.reset_time: 70%+ gets time to reset beside it; an exhausted window says when it is back", () => {
  assert.equal(segmentView(win(69), NOW, opts()).text, "69%");
  assert.equal(segmentView(win(70), NOW, opts()).text, "70% · 2시간");
  const out = segmentView(win(100, { resetsAt: NOW + 2 * H + 50 * 60 }), NOW, opts());
  assert.deepEqual([out.text, out.brief, out.level], ["다시 14:50", "다시 14:50", "hot"]);
});

test("usage.reset_time off: no reset time and no return time, just the number", () => {
  const o = opts({ resetTime: false });
  assert.equal(segmentView(win(90), NOW, o).text, "90%");
  assert.equal(segmentView(win(100), NOW, o).text, "100%");
  const card = cardModel({ claude: st([win(90)]) }, NOW, [PROVIDERS[0]], prefs, null, o);
  assert.equal(card.groups[0].rows[0].left, "");
});

test("a window whose reset passed reads -- until the next reading", () => {
  const s = segmentView(win(40, { resetsAt: NOW - 1 }), NOW, opts());
  assert.deepEqual([s.text, s.expired], [NO_READING, true]);
});

test("usage.burn_eta: the panel row says when the window runs out at this pace; off, it does not", () => {
  // 5시간 창, 3시간 지나 60% → 시간당 20% → 2시간 뒤 100% … 리셋(2시간 뒤)과 같으니 바닥 안 남. 75% 면 1.25시간 뒤.
  const fast = win(75);
  const on = cardModel({ claude: st([fast]) }, NOW, [PROVIDERS[0]], prefs, null, opts());
  assert.equal(on.groups[0].rows[0].detail, "지금 속도면 13:00에 바닥");
  const off = cardModel({ claude: st([fast]) }, NOW, [PROVIDERS[0]], prefs, null, opts({ burnEta: false }));
  assert.equal(off.groups[0].rows[0].detail, "");
  const slow = cardModel({ claude: st([win(30)]) }, NOW, [PROVIDERS[0]], prefs, null, opts());
  assert.equal(slow.groups[0].rows[0].detail, "", "lasts until the reset");
});

test("usage.freshness: a reading older than 15 minutes is dimmed; off, it is not", () => {
  const old = { claude: st([win(10)], NOW - 16 * 60) };
  assert.equal(barModel(old, prefs, NOW, [PROVIDERS[0]], null, opts()).groups[0].dim, true);
  assert.equal(barModel(old, prefs, NOW, [PROVIDERS[0]], null, opts({ freshness: false })).groups[0].dim, false);
  assert.equal(barModel({ claude: st([win(10)], NOW - 60) }, prefs, NOW, [PROVIDERS[0]], null, opts()).groups[0].dim, false);
});

test("usage.freshness: a failed read keeps the last good numbers with their source and age; off, they are dropped", () => {
  const good = okReport("claude CLI", NOW - 30 * 60, [win(42)]);
  const failing = { claude: { report: errorReport("claude CLI", "claude CLI 응답 없음", NOW), lastGood: good, installed: true } };
  const bar = barModel(failing, prefs, NOW, [PROVIDERS[0]], null, opts());
  assert.deepEqual([bar.groups[0].mark, bar.groups[0].dim, bar.groups[0].segments[0].brief], ["!", true, "42%"]);
  const card = cardModel(failing, NOW, [PROVIDERS[0]], prefs, null, opts()).groups[0];
  assert.deepEqual([card.failed, card.status, card.age, card.rows.length], [true, "claude CLI 응답 없음", "마지막 값: claude CLI · 30분 전", 1]);
  const offBar = barModel(failing, prefs, NOW, [PROVIDERS[0]], null, opts({ freshness: false }));
  assert.deepEqual(offBar.groups[0].segments, []);
  assert.equal(cardModel(failing, NOW, [PROVIDERS[0]], prefs, null, opts({ freshness: false })).groups[0].age, null);
});

test("usage.freshness: the panel header shows where the numbers came from and how old they are", () => {
  const g = cardModel({ claude: st([win(10)], NOW - 5 * 60) }, NOW, [PROVIDERS[0]], prefs, null, opts()).groups[0];
  assert.equal(g.status, "claude CLI · 5분 전");
  assert.equal(cardModel({ claude: st([win(10)], NOW - 5 * 60) }, NOW, [PROVIDERS[0]], prefs, null, opts({ freshness: false })).groups[0].status, "");
});

const goReport = () => opencodeGo.parse(JSON.stringify({ usage: {
  rolling: { percent: 10, resetsAt: new Date((NOW + H) * 1000).toISOString() },
  weekly: { percent: 20, resetsAt: new Date((NOW + 3 * 86400) * 1000).toISOString() },
  monthly: { percent: 30, resetsAt: new Date((NOW + 12 * 86400) * 1000).toISOString() },
} }), NOW);

test("usage.window_30d: OpenCode Go's monthly window shows; switched off, it leaves the bar and panel", () => {
  const states = { "opencode-go": { report: goReport(), lastGood: goReport(), installed: true } };
  const ids = (o) => barModel(states, prefs, NOW, [opencodeGo], null, o).groups[0].segments.map((s) => s.id);
  assert.deepEqual(ids(opts()), ["session", "weekly", "monthly"]);
  assert.deepEqual(ids(opts({ window30d: false })), ["session", "weekly"]);
  assert.equal(cardModel(states, NOW, [opencodeGo], prefs, null, opts({ window30d: false })).groups[0].rows.length, 2);
  assert.equal(windowsFor(PROVIDERS[1], [win(1, { id: "monthly" })], opts({ window30d: false })).length, 1, "only OpenCode Go's");
});

test("usage.filter_open: only tools with an open pane are on the bar; off, all are", () => {
  const states = Object.fromEntries(PROVIDERS.map((p) => [p.id, st([win(10)])]));
  const open = new Set(["codex", "agy"]);
  assert.deepEqual(barModel(states, prefs, NOW, PROVIDERS, null, opts({ filterOpen: true }), open).groups.map((g) => g.providerId), ["codex", "agy"]);
  assert.deepEqual(barModel(states, prefs, NOW, PROVIDERS, null, opts({ filterOpen: false }), open).groups.length, 4);
  assert.equal(wanted(prefs, PROVIDERS[0], opts({ filterOpen: true, panel: false }), open), false, "not on the bar and no panel: not read");
  assert.equal(wanted(prefs, PROVIDERS[0], opts({ filterOpen: true, panel: true }), open), true, "the panel still lists it");
});

test("agy: one icon, its pools as G and C/G; the disabled window reads -- and is dimmed", () => {
  const text = "Gemini Models\tWeekly Limit Remaining\t84%\t2026-12-20T03:22:51Z\nGemini Models\tFive Hour Limit Remaining\t43%\t2026-12-13T16:12:36Z\nClaude and GPT models\tWeekly Limit Remaining\t0%\t2026-12-17T08:43:15Z\nClaude and GPT models\tFive Hour Limit Remaining\tdisabled\t\n";
  const r = agy.parse(text, NOW);
  const bar = barModel({ agy: { report: r, lastGood: r, installed: true } }, prefs, NOW, [agy], null, opts()).groups;
  assert.equal(bar.length, 1);
  assert.deepEqual(bar[0].segments.map((s) => [s.group, s.short, s.brief, s.level]), [
    ["G", "5h", "57%", "warn"],
    ["G", "주", "16%", "ok"],
    ["C/G", "5h", NO_READING, "unknown"],
    ["C/G", "주", "다시 목 08:43", "hot"],
  ]);
  const rows = cardModel({ agy: { report: r, lastGood: r, installed: true } }, NOW, [agy], prefs, null, opts()).groups[0].rows;
  assert.deepEqual(rows.map((x) => [x.group, x.long, x.percent]), [["G", "5시간", "57%"], ["G", "주간", "16%"], ["C/G", "5시간", NO_READING], ["C/G", "주간", "100%"]]);
});

test("tightest: the fullest known window, ties broken by the sooner reset", () => {
  const a = win(40, { id: "a" });
  const b = win(70, { id: "b", resetsAt: NOW + 5 * H });
  const c = win(70, { id: "c", resetsAt: NOW + H });
  assert.equal(tightest([a, b, c], NOW).id, "c");
  assert.equal(tightest([win(null, { id: "u" }), a], NOW).id, "a");
});

test("usage.multi_account: the second account is its own group with a short tag; the panel names both", () => {
  const accounts = { claude: [], codex: [{ dir: "/Users/x/.codex-2", name: "codex-2", trusted: true }] };
  const ps = providersFor(accounts, opts());
  assert.deepEqual(ps.map((p) => [p.id, p.account ?? null, p.tag ?? null]), [["claude", null, null], ["codex", "기본", null], ["codex-2", "codex-2", "2"], ["agy", null, null], ["opencode-go", null, null]]);
  const states = { codex: st([win(7, { id: "codex:primary" })]), "codex-2": st([win(0, { id: "codex:primary" })]) };
  const codexes = ps.filter((p) => p.tool === "codex");
  const bar = barModel(states, prefs, NOW, codexes, null, opts());
  assert.deepEqual(bar.groups.map((g) => [g.providerId, g.tag ?? null]), [["codex", null], ["codex-2", "2"]]);
  assert.deepEqual(cardModel(states, NOW, codexes, prefs, null, opts()).groups.map((g) => g.account), ["기본", "codex-2"]);
  assert.equal(providersFor(accounts, opts({ multiAccount: false })), PROVIDERS, "off: one account per tool");
});

test("usage.multi_account: an account whose numbers equal the main one's is hidden as a duplicate", () => {
  const accounts = { claude: [{ dir: "/Users/x/.claude-2", name: "claude-2", trusted: true }], codex: [] };
  const ps = providersFor(accounts, opts()).filter((p) => p.tool === "claude");
  const same = { claude: st([win(10, { resetsAt: NOW + 7200 })]), "claude-2": st([win(10, { resetsAt: NOW + 7230 })]) };
  assert.equal(isDuplicateAccount(ps[1], same, ps, opts()), true);
  assert.deepEqual(barModel(same, prefs, NOW, ps, null, opts()).groups.map((g) => g.providerId), ["claude"]);
  const different = { ...same, "claude-2": st([win(55)]) };
  assert.deepEqual(barModel(different, prefs, NOW, ps, null, opts()).groups.map((g) => g.providerId), ["claude", "claude-2"]);
});

test("usage.multi_account: an untrusted folder never becomes a provider", () => {
  const ps = providersFor({ claude: [{ dir: "/Users/x/.claude-2", name: "claude-2", trusted: false }], codex: [] }, opts());
  assert.deepEqual(ps.map((p) => p.id), ["claude", "codex", "agy", "opencode-go"]);
});

test("density: wide shows bars, then labels go, then reset times; agy's pool labels are counted", () => {
  const states = Object.fromEntries(PROVIDERS.map((p) => [p.id, st([win(75), win(20, { id: "w", short: "주" })])]));
  const model = barModel(states, prefs, NOW, PROVIDERS, null, opts());
  assert.equal(chooseDensity(model, 5000), DENSITY.FULL);
  assert.equal(chooseDensity(model, 600), DENSITY.NO_LABELS);
  assert.equal(chooseDensity(model, 100), DENSITY.BRIEF);
  assert.equal(chooseDensity(model, 5000, false), DENSITY.NO_BARS);
});

test("not installed: nowhere on the bar or in the panel", () => {
  const states = { claude: { report: null, lastGood: null, installed: false } };
  assert.equal(barModel(states, prefs, NOW, [PROVIDERS[0]], null, opts()).empty, true);
  assert.equal(cardModel(states, NOW, [PROVIDERS[0]], prefs, null, opts()).empty, true);
});

test("still loading: the bar shows … and the panel says it is reading", () => {
  const bar = barModel({}, prefs, NOW, [PROVIDERS[0]], null, opts());
  assert.equal(bar.groups[0].mark, "…");
  assert.equal(cardModel({}, NOW, [PROVIDERS[0]], prefs, null, opts()).groups[0].status, "읽는 중…");
});
