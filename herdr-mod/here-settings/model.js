// Here 설정 — 화면 없이 계산만 하는 부분(줄 목록 · 키보드 이동 · 업데이트 결과 줄이기).
// herdr 를 import 하지 않는다: node --test 로 바로 시험하고, 기능 등록부(GROUPS · FEATURES)는 인자로 받는다.

export const FILES = "files";
export const FILES_LABEL = "업데이트 · 파일";
// 업데이트가 이보다 오래 「도는 중」이면 결과를 못 받은 것으로 본다(exec timeout 120초 + 여유)
export const UPDATE_STALE_MS = 130000;

const isObj = (v) => Boolean(v) && typeof v === "object" && !Array.isArray(v);

/** shared(KEY) 를 값 묶음으로 — 없거나 이상한 값이면 빈 묶음(withFeature 에 글자를 넘기지 않게). */
export const asStore = (v) => (isObj(v) ? v : {});

/** 왼쪽 목록: 기능 묶음들, 맨 끝에 업데이트 · 파일. */
export function pagesOf(groups) {
  return [
    ...(groups ?? []).map((g) => ({ id: g.id, label: g.label, kind: "group" })),
    { id: FILES, label: FILES_LABEL, kind: "files" },
  ];
}

/** 저장된 값 → 보이는 값. features.js 의 feature() 와 같은 규칙(없거나 null 이면 기본값, enum 밖의 값도 기본값). */
export function valueOf(f, stored) {
  const v = isObj(stored) ? stored[f.id] : undefined;
  if (v === undefined || v === null) return f.def;
  if (f.type === "enum" && !(f.choices ?? []).some(([c]) => c === v)) return f.def;
  return v;
}

/** 한 묶음의 줄들. kind: "bool" | "enum". changed: 기본값과 다름. */
export function rowsFor(groupId, features, stored) {
  return (features ?? [])
    .filter((f) => f.group === groupId)
    .map((f) => {
      const value = valueOf(f, stored);
      const kind = f.type === "enum" ? "enum" : "bool";
      return {
        id: f.id,
        label: f.label,
        hint: f.hint ?? "",
        kind,
        choices: kind === "enum" ? f.choices : null,
        value,
        def: f.def,
        changed: value !== f.def,
      };
    });
}

/** 기본값과 다른 기능 id(등록부에 있는 것만, 등록부 순서). */
export function changedIds(features, stored) {
  return (features ?? []).filter((f) => valueOf(f, stored) !== f.def).map((f) => f.id);
}

/** 한 묶음만 기본값으로 — 그 묶음의 값만 지운 새 묶음(setShared 에 그대로 넘긴다). 다른 값은 그대로. */
export function resetGroup(stored, groupId, features) {
  const next = { ...(isObj(stored) ? stored : {}) };
  for (const f of features ?? []) if (f.group === groupId) delete next[f.id];
  return next;
}

/** 기본값 글자: 켜짐 · 꺼짐, enum 은 보이는 말. */
export function defLabel(row) {
  if (row.kind === "enum") return (row.choices ?? []).find(([c]) => c === row.def)?.[1] ?? String(row.def);
  return row.def === true ? "켜짐" : "꺼짐";
}

// 값 바꾸기 ------------------------------------------------------------------------------------

const choiceIndex = (row) => Math.max(0, (row.choices ?? []).findIndex(([c]) => c === row.value));

/** ←/→: enum 은 옆 값(끝에서 멈춤), 켜기/끄기는 ← 꺼짐 · → 켜짐. */
export function stepValue(row, dir) {
  if (row.kind === "enum") {
    const list = row.choices ?? [];
    if (!list.length) return row.value;
    const i = Math.min(list.length - 1, Math.max(0, choiceIndex(row) + (dir < 0 ? -1 : 1)));
    return list[i][0];
  }
  return dir > 0;
}

/** Space · Enter: 켜기/끄기는 뒤집고, enum 은 다음 값(끝에서 처음으로). */
export function pressValue(row) {
  if (row.kind === "enum") {
    const list = row.choices ?? [];
    if (!list.length) return row.value;
    return list[(choiceIndex(row) + 1) % list.length][0];
  }
  return !(row.value === true);
}

// 키보드 ---------------------------------------------------------------------------------------

/** on_key_down 의 이벤트를 짧은 이름으로: "up", "tab", "shift-tab", "space", "enter", "escape", ... */
export function keyName(e) {
  const key = String(e?.key ?? "").toLowerCase();
  if (!key) return String(e?.keystroke ?? "").toLowerCase();
  const m = e?.modifiers ?? {};
  // fn 은 보지 않는다(맥의 화살표 키가 fn 을 같이 실어 보낼 때가 있다)
  if (m.platform || m.control || m.alt) return String(e?.keystroke ?? key).toLowerCase();
  if (key === "tab" && m.shift) return "shift-tab";
  return key;
}

/** 처음 열 때: 첫 묶음의 첫 줄에 초점. zone: "nav"(왼쪽 목록) | "rows"(오른쪽 줄). */
export function initialState(page = 0) {
  return { page, zone: "rows", at: 0, confirm: null };
}

/** 데이터가 바뀌어 줄 수가 줄었을 때 초점을 범위 안으로. */
export function clampState(state, { pages, stops }) {
  const page = Math.min(Math.max(0, pages - 1), Math.max(0, state.page | 0));
  const n = stops?.length ?? 0;
  const at = n ? Math.min(n - 1, Math.max(0, state.at | 0)) : 0;
  const confirm = state.confirm && stops?.[at]?.id === state.confirm ? state.confirm : null;
  return { ...state, page, at, confirm };
}

/**
 * 키 하나를 처리한다. stops 는 지금 쪽의 초점 자리:
 *   { id, kind: "bool" | "enum", value, def, choices }  기능 한 줄
 *   { id, kind: "button", disabled?, confirm? }          버튼(confirm: 한 번 더 눌러야 실행)
 * 돌려주는 것: { state, act, handled }. act 는 null 또는
 *   { type: "close" } · { type: "set", id, value } · { type: "press", id }.
 */
export function navigate(state, key, { pages, stops }) {
  const s = clampState(state, { pages, stops });
  const done = (next, act = null) => ({ state: next, act, handled: true });
  const pass = { state: s, act: null, handled: false };
  const n = stops?.length ?? 0;

  if (key === "escape") {
    if (s.confirm) return done({ ...s, confirm: null });
    return done(s, { type: "close" });
  }
  if (key === "tab" || key === "shift-tab") {
    return done({ ...s, zone: s.zone === "nav" ? "rows" : "nav", confirm: null });
  }

  if (s.zone === "nav") {
    const go = (page) => done({ ...s, page: Math.min(pages - 1, Math.max(0, page)), at: 0, confirm: null });
    if (key === "up" || key === "left") return go(s.page - 1);
    if (key === "down" || key === "right") return go(s.page + 1);
    if (key === "home") return go(0);
    if (key === "end") return go(pages - 1);
    if (key === "enter" || key === "space") return done({ ...s, zone: "rows", at: 0, confirm: null });
    return pass;
  }

  const move = (at) => done({ ...s, at: n ? Math.min(n - 1, Math.max(0, at)) : 0, confirm: null });
  if (key === "up") return move(s.at - 1);
  if (key === "down") return move(s.at + 1);
  if (key === "home") return move(0);
  if (key === "end") return move(n - 1);
  if (!n) return pass;

  const stop = stops[s.at];
  const set = (value) => done(s, value === stop.value ? null : { type: "set", id: stop.id, value });

  if (key === "left" || key === "right") {
    if (stop.kind === "button") return done(s);
    return set(stepValue(stop, key === "left" ? -1 : 1));
  }
  if (key === "space" || key === "enter") {
    if (stop.kind !== "button") return set(pressValue(stop));
    if (stop.disabled) return done({ ...s, confirm: null });
    if (stop.confirm && s.confirm !== stop.id) return done({ ...s, confirm: stop.id });
    return done({ ...s, confirm: null }, { type: "press", id: stop.id });
  }
  if (key === "backspace" || key === "delete") {
    if (stop.kind === "button") return pass;
    return set(stop.def);
  }
  return pass;
}

// 업데이트 · 파일 쪽 ------------------------------------------------------------------------------

/** 출력의 마지막 n 줄(색 코드와 끝의 빈 줄은 뺀다). */
export function tailLines(text, n = 8) {
  const clean = String(text ?? "")
    .replace(/\x1b\[[0-9;?]*[A-Za-z]/g, "")
    .replace(/\r\n?/g, "\n")
    .replace(/\s+$/, "");
  if (!clean) return [];
  return clean.split("\n").slice(-n);
}

/**
 * shared 에 남긴 업데이트 결과를 보이는 상태로.
 * stored: { state: "running" | "done", code?, lines?, at } 또는 없음.
 * 돌려주는 state: "idle" | "running" | "ok" | "failed" | "lost"(도는 중으로 남았는데 너무 오래됨).
 */
export function updateView(stored, now) {
  if (!isObj(stored) || !stored.state) return { state: "idle", lines: [], code: null, at: null };
  const at = Number(stored.at) || null;
  const lines = Array.isArray(stored.lines) ? stored.lines.map(String) : [];
  if (stored.state === "running") {
    if (at && now - at > UPDATE_STALE_MS) return { state: "lost", lines, code: null, at };
    return { state: "running", lines, code: null, at };
  }
  const code = Number.isInteger(stored.code) ? stored.code : null;
  return { state: code === 0 ? "ok" : "failed", lines, code, at };
}

/** "방금" · "3분 전" · "2시간 전" · "4일 전". */
export function ago(ms) {
  const m = Math.floor(Math.max(0, ms) / 60000);
  if (m < 1) return "방금";
  if (m < 60) return `${m}분 전`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h}시간 전` : `${Math.floor(h / 24)}일 전`;
}

/** 집 폴더를 ~ 로. */
export function tildify(path, home) {
  if (!home || !path) return path ?? "";
  if (path === home) return "~";
  return path.startsWith(`${home}/`) ? `~${path.slice(home.length)}` : path;
}

/** pmap.py 의 절대 경로 → 저장소 폴더. 설치가 자리표시를 바꿔 넣지 않았으면(__ 로 시작) fallback. */
export function repoFrom(pmap, fallback) {
  if (!pmap || pmap.startsWith("__")) return fallback;
  const i = pmap.lastIndexOf("/");
  return i > 0 ? pmap.slice(0, i) : fallback;
}

const KEY_GLYPHS = { cmd: "⌘", shift: "⇧", alt: "⌥", ctrl: "⌃", secondary: "⌘" };

/** "cmd-shift-m" → "⌘⇧M". */
export function prettyKey(keys) {
  if (!keys) return "";
  const parts = String(keys).split(/-(?=.)/);
  const last = parts.pop();
  return parts.map((p) => KEY_GLYPHS[p] ?? p).join("") + (last.length === 1 ? last.toUpperCase() : last);
}

/** keys() 목록에서 그 동작에 걸린 키(global 먼저). */
export function keyFor(bindings, action) {
  const hits = (bindings ?? []).filter((b) => b?.action === action);
  return (hits.find((b) => b.section === "global") ?? hits[0])?.keys ?? null;
}
