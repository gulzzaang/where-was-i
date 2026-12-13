// Here 설정의 계산 부분 시험 — node --test herdr-mod/here-settings/test/
import test from "node:test";
import assert from "node:assert/strict";
import { GROUPS, FEATURES, DEFAULTS, withFeature } from "../../_shared/features.js";
import {
  FILES,
  FILES_LABEL,
  UPDATE_STALE_MS,
  asStore,
  pagesOf,
  valueOf,
  rowsFor,
  changedIds,
  resetGroup,
  defLabel,
  stepValue,
  pressValue,
  keyName,
  initialState,
  clampState,
  navigate,
  tailLines,
  updateView,
  ago,
  tildify,
  repoFrom,
  prettyKey,
  keyFor,
} from "../model.js";

const feat = (id) => FEATURES.find((f) => f.id === id);
const boolRow = (over = {}) => ({ id: "x.b", kind: "bool", value: true, def: true, choices: null, ...over });
const enumRow = (over = {}) => ({
  id: "x.e",
  kind: "enum",
  value: "b",
  def: "b",
  choices: [["a", "A"], ["b", "B"], ["c", "C"]],
  ...over,
});

// 등록부 ---------------------------------------------------------------------------------------

test("등록부: 모든 기능이 있는 묶음에 속하고 enum 기본값은 고를 수 있는 값", () => {
  const groups = new Set(GROUPS.map((g) => g.id));
  const ids = new Set();
  for (const f of FEATURES) {
    assert.ok(groups.has(f.group), `${f.id} 의 묶음 ${f.group} 없음`);
    assert.ok(!ids.has(f.id), `${f.id} 가 두 번`);
    ids.add(f.id);
    if (f.type === "enum") assert.ok(f.choices.some(([c]) => c === f.def), `${f.id} 기본값이 choices 밖`);
    else assert.equal(typeof f.def, "boolean", `${f.id} 기본값이 켜기/끄기가 아님`);
  }
});

// 쪽 · 줄 ---------------------------------------------------------------------------------------

test("pagesOf: 묶음 순서대로, 맨 끝에 업데이트 · 파일", () => {
  const pages = pagesOf(GROUPS);
  assert.deepEqual(pages.map((p) => p.id), [...GROUPS.map((g) => g.id), FILES]);
  assert.equal(pages.at(-1).label, FILES_LABEL);
  assert.equal(pages.at(-1).kind, "files");
  assert.ok(pages.slice(0, -1).every((p) => p.kind === "group"));
});

test("rowsFor: 값이 없으면 모두 기본값, 바뀐 것 없음", () => {
  const rows = rowsFor("usage", FEATURES, {});
  assert.deepEqual(rows.map((r) => r.id), FEATURES.filter((f) => f.group === "usage").map((f) => f.id));
  assert.ok(rows.every((r) => r.value === DEFAULTS[r.id] && !r.changed));
  const pct = rows.find((r) => r.id === "usage.pct");
  assert.equal(pct.kind, "enum");
  assert.deepEqual(pct.choices, feat("usage.pct").choices);
  const burn = rows.find((r) => r.id === "usage.burn_eta");
  assert.equal(burn.kind, "bool");
  assert.equal(burn.choices, null);
  assert.equal(burn.hint, feat("usage.burn_eta").hint);
  const wait = rowsFor("list", FEATURES, {}).find((r) => r.id === "list.wait_blink");
  assert.equal(wait.hint, "", "hint 가 없으면 빈 글자");
});

test("rowsFor: 저장된 값 반영, enum 밖의 값 · null 은 기본값", () => {
  const stored = { "usage.burn_eta": false, "usage.pct": "left", "usage.refresh": "bogus", "usage.alerts": null };
  const rows = Object.fromEntries(rowsFor("usage", FEATURES, stored).map((r) => [r.id, r]));
  assert.equal(rows["usage.burn_eta"].value, false);
  assert.equal(rows["usage.burn_eta"].changed, true);
  assert.equal(rows["usage.pct"].value, "left");
  assert.equal(rows["usage.pct"].changed, true);
  assert.equal(rows["usage.refresh"].value, "60");
  assert.equal(rows["usage.refresh"].changed, false);
  assert.equal(rows["usage.alerts"].value, true);
});

test("rowsFor · valueOf: shared 가 비었거나 이상한 값이어도 기본값", () => {
  for (const bad of [undefined, null, "x", 3, []]) {
    assert.ok(rowsFor("tab", FEATURES, bad).every((r) => !r.changed));
    assert.equal(valueOf(feat("tab.max"), bad), "24");
  }
});

test("asStore: 값 묶음만 그대로, 나머지는 빈 묶음", () => {
  const ok = { "list.sort": "recent" };
  assert.equal(asStore(ok), ok);
  for (const bad of [undefined, null, "abc", 3, [1]]) assert.deepEqual(asStore(bad), {});
  assert.deepEqual(withFeature(asStore("abc"), "list.sort", "recent"), { "list.sort": "recent" });
});

test("rowsFor: 없는 묶음은 빈 목록", () => {
  assert.deepEqual(rowsFor("nope", FEATURES, {}), []);
});

test("changedIds: 기본값과 다른 등록부 기능만, 모르는 id 는 뺀다", () => {
  const stored = { "list.sort": "recent", "tab.status": true, "gone.feature": 1, "panel.flow": false };
  assert.deepEqual(changedIds(FEATURES, stored), ["list.sort", "panel.flow"]);
  assert.deepEqual(changedIds(FEATURES, {}), []);
});

test("resetGroup: 그 묶음 값만 지우고 나머지는 그대로, 원본은 안 바꿈", () => {
  const stored = { "usage.pct": "left", "usage.burn_eta": false, "list.sort": "recent", "future.x": 1 };
  const next = resetGroup(stored, "usage", FEATURES);
  assert.deepEqual(next, { "list.sort": "recent", "future.x": 1 });
  assert.equal(stored["usage.pct"], "left");
  assert.deepEqual(resetGroup(null, "usage", FEATURES), {});
});

test("withFeature 와 맞물림: 기본값으로 바꾸면 지워진다", () => {
  let stored = withFeature({}, "list.idle_dim", false);
  assert.deepEqual(stored, { "list.idle_dim": false });
  stored = withFeature(stored, "list.idle_dim", true);
  assert.deepEqual(stored, {});
});

test("defLabel: 켜짐 · 꺼짐, enum 은 보이는 말", () => {
  assert.equal(defLabel(boolRow({ def: true })), "켜짐");
  assert.equal(defLabel(boolRow({ def: false })), "꺼짐");
  assert.equal(defLabel(enumRow({ def: "c" })), "C");
});

// 값 바꾸기 ------------------------------------------------------------------------------------

test("stepValue: enum 은 옆 값, 끝에서 멈춤 / 켜기끄기는 ← 꺼짐 → 켜짐", () => {
  assert.equal(stepValue(enumRow({ value: "b" }), 1), "c");
  assert.equal(stepValue(enumRow({ value: "c" }), 1), "c");
  assert.equal(stepValue(enumRow({ value: "b" }), -1), "a");
  assert.equal(stepValue(enumRow({ value: "a" }), -1), "a");
  assert.equal(stepValue(boolRow({ value: true }), -1), false);
  assert.equal(stepValue(boolRow({ value: false }), 1), true);
});

test("pressValue: 켜기끄기는 뒤집고, enum 은 다음 값으로 돌아감", () => {
  assert.equal(pressValue(boolRow({ value: true })), false);
  assert.equal(pressValue(boolRow({ value: false })), true);
  assert.equal(pressValue(enumRow({ value: "b" })), "c");
  assert.equal(pressValue(enumRow({ value: "c" })), "a");
});

// 키보드 ---------------------------------------------------------------------------------------

test("keyName: 짧은 이름, Shift-Tab, 다른 조합키는 keystroke 그대로", () => {
  assert.equal(keyName({ key: "up", modifiers: {} }), "up");
  assert.equal(keyName({ key: "tab", modifiers: { shift: true } }), "shift-tab");
  assert.equal(keyName({ key: "space", keystroke: "space", modifiers: { shift: false } }), "space");
  assert.equal(keyName({ key: "down", keystroke: "down", modifiers: { function: true } }), "down");
  assert.equal(keyName({ key: "w", keystroke: "cmd-w", modifiers: { platform: true } }), "cmd-w");
  assert.equal(keyName({ keystroke: "escape" }), "escape");
  assert.equal(keyName(null), "");
});

const PAGES = 5;
const stopsA = [boolRow({ id: "a", value: true, def: true }), enumRow({ id: "b" }), { id: "reset-group", kind: "button" }];

test("navigate: 처음엔 첫 줄, ↑↓ 는 범위 안에서", () => {
  let s = initialState();
  assert.deepEqual(s, { page: 0, zone: "rows", at: 0, confirm: null });
  let r = navigate(s, "up", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.at, 0);
  assert.ok(r.handled);
  r = navigate(r.state, "down", { pages: PAGES, stops: stopsA });
  r = navigate(r.state, "down", { pages: PAGES, stops: stopsA });
  r = navigate(r.state, "down", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.at, 2);
  assert.equal(navigate(r.state, "home", { pages: PAGES, stops: stopsA }).state.at, 0);
  assert.equal(navigate(s, "end", { pages: PAGES, stops: stopsA }).state.at, 2);
});

test("navigate: Tab · Shift-Tab 으로 왼쪽 목록 ↔ 줄", () => {
  let r = navigate(initialState(), "tab", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.zone, "nav");
  r = navigate(r.state, "shift-tab", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.zone, "rows");
});

test("navigate: 왼쪽 목록에서 ↑↓←→ 는 묶음 바꾸기, 바꾸면 첫 줄로, 끝에서 멈춤", () => {
  let s = { page: 0, zone: "nav", at: 2, confirm: null };
  let r = navigate(s, "right", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.page, 1);
  assert.equal(r.state.at, 0);
  r = navigate(r.state, "down", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.page, 2);
  r = navigate(r.state, "left", { pages: PAGES, stops: stopsA });
  r = navigate(r.state, "up", { pages: PAGES, stops: stopsA });
  r = navigate(r.state, "up", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.page, 0);
  assert.equal(navigate(r.state, "end", { pages: PAGES, stops: stopsA }).state.page, PAGES - 1);
  r = navigate({ ...r.state, page: PAGES - 1 }, "down", { pages: PAGES, stops: stopsA });
  assert.equal(r.state.page, PAGES - 1);
  assert.equal(r.act, null);
});

test("navigate: 왼쪽 목록에서 Enter · Space 는 줄로 들어감", () => {
  for (const k of ["enter", "space"]) {
    const r = navigate({ page: 1, zone: "nav", at: 0, confirm: null }, k, { pages: PAGES, stops: stopsA });
    assert.equal(r.state.zone, "rows");
    assert.equal(r.state.page, 1);
    assert.equal(r.act, null);
  }
});

test("navigate: Space · Enter 로 켜기끄기 뒤집기, enum 은 다음 값", () => {
  const s = initialState();
  assert.deepEqual(navigate(s, "space", { pages: PAGES, stops: stopsA }).act, { type: "set", id: "a", value: false });
  assert.deepEqual(navigate(s, "enter", { pages: PAGES, stops: stopsA }).act, { type: "set", id: "a", value: false });
  assert.deepEqual(navigate({ ...s, at: 1 }, "space", { pages: PAGES, stops: stopsA }).act, { type: "set", id: "b", value: "c" });
});

test("navigate: ←→ 로 enum 값 바꾸기, 끝이면 바꾸지 않음 / 켜기끄기는 방향대로", () => {
  const s = { ...initialState(), at: 1 };
  assert.deepEqual(navigate(s, "right", { pages: PAGES, stops: stopsA }).act, { type: "set", id: "b", value: "c" });
  assert.deepEqual(navigate(s, "left", { pages: PAGES, stops: stopsA }).act, { type: "set", id: "b", value: "a" });
  const atEnd = [stopsA[0], enumRow({ id: "b", value: "c" })];
  const r = navigate(s, "right", { pages: PAGES, stops: atEnd });
  assert.equal(r.act, null);
  assert.ok(r.handled);
  assert.deepEqual(navigate(initialState(), "left", { pages: PAGES, stops: stopsA }).act, { type: "set", id: "a", value: false });
  assert.equal(navigate(initialState(), "right", { pages: PAGES, stops: stopsA }).act, null, "이미 켜짐");
});

test("navigate: Backspace · Delete 는 그 줄만 기본값으로", () => {
  const changed = [boolRow({ id: "a", value: false, def: true })];
  assert.deepEqual(navigate(initialState(), "backspace", { pages: PAGES, stops: changed }).act, { type: "set", id: "a", value: true });
  assert.deepEqual(navigate(initialState(), "delete", { pages: PAGES, stops: changed }).act, { type: "set", id: "a", value: true });
  assert.equal(navigate(initialState(), "backspace", { pages: PAGES, stops: stopsA }).act, null, "이미 기본값");
});

test("navigate: 버튼은 Enter 로 누르고, 꺼진 버튼은 아무것도 안 함, ←→ 는 그대로", () => {
  const s = { ...initialState(), at: 2 };
  assert.deepEqual(navigate(s, "enter", { pages: PAGES, stops: stopsA }).act, { type: "press", id: "reset-group" });
  const off = [stopsA[0], stopsA[1], { id: "reset-group", kind: "button", disabled: true }];
  const r = navigate(s, "enter", { pages: PAGES, stops: off });
  assert.equal(r.act, null);
  assert.ok(r.handled);
  assert.equal(navigate(s, "left", { pages: PAGES, stops: stopsA }).act, null);
});

test("navigate: 한 번 더 물어보는 버튼 — 첫 Enter 는 묻기, 두 번째에 실행, Esc · 이동은 취소", () => {
  const stops = [{ id: "update", kind: "button" }, { id: "reset-all", kind: "button", confirm: true }];
  let r = navigate({ ...initialState(4), at: 1 }, "enter", { pages: PAGES, stops });
  assert.equal(r.state.confirm, "reset-all");
  assert.equal(r.act, null);
  const asked = r.state;
  r = navigate(asked, "space", { pages: PAGES, stops });
  assert.deepEqual(r.act, { type: "press", id: "reset-all" });
  assert.equal(r.state.confirm, null);
  r = navigate(asked, "escape", { pages: PAGES, stops });
  assert.equal(r.state.confirm, null);
  assert.equal(r.act, null, "묻는 중의 Esc 는 닫지 않고 취소만");
  r = navigate(asked, "up", { pages: PAGES, stops });
  assert.equal(r.state.confirm, null);
  assert.equal(r.state.at, 0);
  r = navigate(asked, "tab", { pages: PAGES, stops });
  assert.equal(r.state.confirm, null);
});

test("navigate: Esc 는 닫기, 모르는 키는 넘김", () => {
  assert.deepEqual(navigate(initialState(), "escape", { pages: PAGES, stops: stopsA }).act, { type: "close" });
  assert.deepEqual(navigate({ ...initialState(), zone: "nav" }, "escape", { pages: PAGES, stops: stopsA }).act, { type: "close" });
  const r = navigate(initialState(), "x", { pages: PAGES, stops: stopsA });
  assert.equal(r.handled, false);
  assert.equal(navigate({ ...initialState(), zone: "nav" }, "x", { pages: PAGES, stops: stopsA }).handled, false);
});

test("navigate: 줄이 없는 쪽에서도 깨지지 않음", () => {
  const r = navigate(initialState(), "down", { pages: PAGES, stops: [] });
  assert.equal(r.state.at, 0);
  assert.equal(navigate(initialState(), "space", { pages: PAGES, stops: [] }).act, null);
});

test("clampState: 줄 수 · 쪽 수가 줄면 범위 안으로, 다른 줄의 묻기는 지움", () => {
  assert.deepEqual(clampState({ page: 9, zone: "rows", at: 7, confirm: null }, { pages: 5, stops: stopsA }), {
    page: 4,
    zone: "rows",
    at: 2,
    confirm: null,
  });
  const stops = [{ id: "reset-all", kind: "button", confirm: true }];
  assert.equal(clampState({ page: 0, zone: "rows", at: 0, confirm: "reset-all" }, { pages: 5, stops }).confirm, "reset-all");
  assert.equal(clampState({ page: 0, zone: "rows", at: 0, confirm: "other" }, { pages: 5, stops }).confirm, null);
  assert.equal(clampState({ page: 0, zone: "rows", at: 3, confirm: null }, { pages: 5, stops: [] }).at, 0);
});

// 업데이트 · 파일 ---------------------------------------------------------------------------------

test("tailLines: 마지막 n 줄, 끝의 빈 줄 · 색 코드 · CRLF 정리", () => {
  const text = Array.from({ length: 12 }, (_, i) => `line ${i + 1}`).join("\r\n") + "\n\n";
  assert.deepEqual(tailLines(text, 8), Array.from({ length: 8 }, (_, i) => `line ${i + 5}`));
  assert.deepEqual(tailLines("\x1b[32m✓ ok\x1b[0m\n"), ["✓ ok"]);
  assert.deepEqual(tailLines(""), []);
  assert.deepEqual(tailLines(null), []);
  assert.deepEqual(tailLines("a\nb", 8), ["a", "b"]);
});

test("updateView: 없음 · 도는 중 · 끝 · 실패 · 너무 오래 도는 중", () => {
  const now = 1_000_000_000;
  assert.equal(updateView(null, now).state, "idle");
  assert.equal(updateView({ state: "running", at: now - 1000 }, now).state, "running");
  assert.equal(updateView({ state: "running", at: now - UPDATE_STALE_MS - 1 }, now).state, "lost");
  const ok = updateView({ state: "done", code: 0, lines: ["바뀐 mod 파일: 없음"], at: now }, now);
  assert.deepEqual(ok, { state: "ok", lines: ["바뀐 mod 파일: 없음"], code: 0, at: now });
  assert.equal(updateView({ state: "done", code: 1, lines: [], at: now }, now).state, "failed");
  assert.equal(updateView({ state: "done", code: null, lines: "x", at: now }, now).state, "failed");
  assert.deepEqual(updateView({ state: "done", code: null, lines: "x", at: now }, now).lines, []);
});

test("ago: 방금 · 분 · 시간 · 일", () => {
  assert.equal(ago(10_000), "방금");
  assert.equal(ago(3 * 60_000), "3분 전");
  assert.equal(ago(2 * 3600_000), "2시간 전");
  assert.equal(ago(4 * 86400_000), "4일 전");
  assert.equal(ago(-5), "방금");
});

test("tildify · repoFrom", () => {
  assert.equal(tildify("/Users/a/.config/herdr-app/keys.json", "/Users/a"), "~/.config/herdr-app/keys.json");
  assert.equal(tildify("/Users/a", "/Users/a"), "~");
  assert.equal(tildify("/Users/ab/x", "/Users/a"), "/Users/ab/x");
  assert.equal(tildify("/x", ""), "/x");
  assert.equal(repoFrom("/Users/a/.where-was-i/pmap.py", "/fb"), "/Users/a/.where-was-i");
  assert.equal(repoFrom("__WWI_PMAP__", "/fb"), "/fb");
  assert.equal(repoFrom("", "/fb"), "/fb");
});

test("prettyKey · keyFor", () => {
  assert.equal(prettyKey("cmd-shift-m"), "⌘⇧M");
  assert.equal(prettyKey("cmd-shift-,"), "⌘⇧,");
  assert.equal(prettyKey("ctrl-alt-up"), "⌃⌥up");
  assert.equal(prettyKey(null), "");
  const keys = [
    { section: "layout:main", keys: "cmd-m", action: "mod.open:mod-hub" },
    { section: "global", keys: "cmd-shift-m", action: "mod.open:mod-hub" },
  ];
  assert.equal(keyFor(keys, "mod.open:mod-hub"), "cmd-shift-m");
  assert.equal(keyFor(keys.slice(0, 1), "mod.open:mod-hub"), "cmd-m");
  assert.equal(keyFor(keys, "nope"), null);
  assert.equal(keyFor(null, "nope"), null);
});
