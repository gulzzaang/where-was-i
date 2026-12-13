import { test } from "node:test";
import assert from "node:assert/strict";
import { effectivePrefs, inPanel, isFolded, isOnBar, isShown, toggleFolded, toggleOnBar, togglePanel, toggleProvider, toggleShowBars, toggleWindow } from "../lib/prefs.js";

const EMPTY = { hidden: [], hiddenWindows: [], shownWindows: [], showBars: true, sessionOnBar: [], panelHidden: [], folded: [] };

test("layout presets apply until saved prefs exist", () => {
  const props = { hidden: ["codex"], hiddenWindows: ["claude:session"] };
  assert.deepEqual(effectivePrefs(null, props), { ...EMPTY, hidden: ["codex"], hiddenWindows: ["claude:session"] });
  assert.deepEqual(effectivePrefs({ hidden: [], hiddenWindows: [] }, props), EMPTY);
  assert.deepEqual(effectivePrefs(null, {}), EMPTY);
  assert.deepEqual(effectivePrefs(undefined, undefined), EMPTY);
});

test("old usage-limits keys (showResetTime, spendOnBar) are dropped, not carried", () => {
  const p = effectivePrefs({ showResetTime: true, spendOnBar: { pi: true } }, null);
  assert.equal(Object.hasOwn(p, "showResetTime"), false);
  assert.equal(Object.hasOwn(p, "spendOnBar"), false);
});

test("anything not listed is shown, including new windows", () => {
  const p = { hidden: ["codex"], hiddenWindows: ["claude:session"] };
  assert.equal(isShown(p, "claude"), true);
  assert.equal(isShown(p, "codex"), false);
  assert.equal(isShown(p, "claude", "session"), false);
  assert.equal(isShown(p, "claude", "weekly_scoped:Opus"), true);
  assert.equal(isShown(p, "codex", "codex:primary"), false, "window of a hidden provider");
});

test("toggles round-trip and don't mutate", () => {
  const p0 = { hidden: [], hiddenWindows: [] };
  const p1 = toggleProvider(p0, "codex");
  assert.deepEqual(p1.hidden, ["codex"]);
  assert.deepEqual(p0.hidden, []);
  assert.deepEqual(toggleProvider(p1, "codex").hidden, []);
  const p2 = toggleWindow(p0, "claude", "weekly_scoped:Fable");
  assert.deepEqual(p2.hiddenWindows, ["claude:weekly_scoped:Fable"]);
  assert.deepEqual(toggleWindow(p2, "claude", "weekly_scoped:Fable").hiddenWindows, []);
});

test("session numbers stay off the bar until ticked, and a layout can preset them", () => {
  assert.equal(isOnBar(effectivePrefs(null, {}), "context"), false);
  assert.equal(isOnBar(effectivePrefs(null, { sessionOnBar: ["calls"] }), "calls"), true);
  const p1 = toggleOnBar(effectivePrefs(null, {}), "calls");
  assert.equal(isOnBar(p1, "calls"), true);
  assert.equal(isOnBar(toggleOnBar(p1, "calls"), "calls"), false);
});

test("bars show until switched off; toggleShowBars flips only that choice", () => {
  assert.equal(effectivePrefs({ hidden: [], hiddenWindows: [] }, null).showBars, true);
  const p = effectivePrefs({ hidden: ["codex"] }, null);
  const off = toggleShowBars(p);
  assert.deepEqual(off, { ...p, showBars: false });
  assert.equal(toggleShowBars(off).showBars, true);
});

test("panel and fold choices flip and keep the rest", () => {
  let p = effectivePrefs({ hidden: ["codex"], sessionOnBar: ["calls"] }, undefined);
  p = togglePanel(p, "claude"); p = togglePanel(p, "session"); p = toggleFolded(p, "codex");
  assert.equal(inPanel(p, "claude"), false);
  assert.equal(inPanel(p, "session"), false);
  assert.equal(isFolded(p, "codex"), true);
  assert.deepEqual([p.hidden, p.sessionOnBar], [["codex"], ["calls"]]);
  assert.equal(inPanel(togglePanel(p, "claude"), "claude"), true);
});

const OFF_BAR = true;

test("a window off the bar by default: shown only once ticked", () => {
  const p = effectivePrefs(null, undefined);
  assert.equal(isShown(p, "x", "w", OFF_BAR), false);
  const on = toggleWindow(p, "x", "w", OFF_BAR);
  assert.deepEqual([on.shownWindows, on.hiddenWindows], [["x:w"], []]);
  assert.equal(isShown(on, "x", "w", OFF_BAR), true);
  for (const q of [toggleProvider(on, "codex"), toggleShowBars(on), toggleOnBar(on, "calls"), togglePanel(on, "agy"), toggleFolded(on, "claude")]) {
    assert.deepEqual(q.shownWindows, ["x:w"]);
  }
});
