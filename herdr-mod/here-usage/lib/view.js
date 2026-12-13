// 줄(bar)과 팝업(card)에 그릴 값 — 상태(states) · 설정(prefs) · 기능(opts)에서 평범한 객체로 만든다. 그리기는 ui/.
import { timeLeft, level, pace, ago, clock } from "./format.js";
import { isShown, inPanel, isFolded, effectivePrefs } from "./prefs.js";
import { PROVIDERS } from "../providers/index.js";
import { MONTHLY_ID } from "../providers/opencode-go.js";
import { runsOutAt } from "./eta.js";
import { sameNumbers } from "./accounts.js";
import { toolIdOf } from "./open-tools.js";
import { DEFAULT_OPTIONS } from "./options.js";

const STALE_AFTER_S = 15 * 60;
export const NO_READING = "--";
const FAILED_MARK = "!";
const LOADING_MARK = "…";
// usage.reset_time: 이만큼 쓴 창은 줄의 숫자 옆에 리셋까지 남은 시간을 붙인다.
const RESET_TIME_FROM = 70;

export const DENSITY = { FULL: 0, NO_BARS: 1, NO_LABELS: 2, BRIEF: 3 };

const passed = (w, now) => w.resetsAt != null && w.resetsAt <= now;
const exhausted = (w) => w.percent != null && w.percent >= 100;
const isStale = (reading, now) => now - reading.observedAt > STALE_AFTER_S;
const optsOf = (opts) => opts ?? DEFAULT_OPTIONS;

// usage.pct — 쓴 % 또는 남은 %. 색(수준)은 언제나 쓴 양으로 정한다.
export function shownPercent(w, opts) {
  if (w.percent == null) return null;
  return optsOf(opts).pct === "left" ? 100 - w.percent : w.percent;
}

// 남은 % 로 보일 때는 막대도 남은 양, 눈금도 남은 시간 — 「막대가 눈금보다 짧으면 너무 빨리 쓰는 중」.
const fillOf = (w, opts) => Math.min(1, Math.max(0, (shownPercent(w, opts) ?? 0) / 100));

function tickOf(w, now, opts) {
  const e = pace(w, now)?.elapsed;
  if (e == null) return null;
  return optsOf(opts).pct === "left" ? 1 - e : e;
}

// 0% 는 흐리게(zero), 모르는 값도 흐리게(unknown). 나머지는 쓴 양으로 ok · warn · hot.
const levelOf = (w) => (w.percent === 0 ? "zero" : level(w.percent));

// usage.window_30d 를 끄면 OpenCode Go 월간 창을 뺀다.
export function windowsFor(p, windows, opts) {
  const list = windows ?? [];
  if (optsOf(opts).window30d === false && toolIdOf(p) === "opencode-go") return list.filter((w) => w.id !== MONTHLY_ID);
  return list;
}

export function segmentView(w, now, opts) {
  const o = optsOf(opts);
  const base = { id: w.id, short: w.short, group: w.group ?? null };
  if (w.percent == null || passed(w, now)) {
    return { ...base, text: NO_READING, brief: NO_READING, level: "unknown", fill: 0, tick: null, expired: passed(w, now) };
  }
  if (exhausted(w) && o.resetTime && w.resetsAt != null) {
    const back = `다시 ${clock(w.resetsAt, now)}`;
    return { ...base, text: back, brief: back, level: "hot", fill: fillOf(w, o), tick: null, expired: false };
  }
  const pct = `${shownPercent(w, o)}%`;
  const withReset = o.resetTime && w.resetsAt != null && w.percent >= RESET_TIME_FROM ? `${pct} · ${timeLeft(w.resetsAt - now)}` : pct;
  return { ...base, text: withReset, brief: pct, level: levelOf(w), fill: fillOf(w, o), tick: tickOf(w, now, o), expired: false };
}

const VERDICT_USED = { "on pace": "알맞은 속도입니다", ahead: "너무 빨리 쓰고 있습니다", under: "여유가 있습니다" };

function tickHint(w, p, now, opts) {
  const lines = [];
  if (p) {
    const gone = Math.round(p.elapsed * 100);
    lines.push(optsOf(opts).pct === "left"
      ? `눈금: 창 시간이 ${100 - gone}% 남았습니다. 남은 양 ${100 - w.percent}% — ${VERDICT_USED[p.verdict]}.`
      : `눈금: 창 시간의 ${gone}%가 지났습니다. 쓴 양 ${w.percent}% — ${VERDICT_USED[p.verdict]}.`);
  }
  if (w.resetsAt != null) lines.push(`리셋: ${clock(w.resetsAt, now)}`);
  return lines.length ? lines.join("\n") : null;
}

function cardRow(w, now, opts) {
  const o = optsOf(opts);
  const base = { id: w.id, long: w.long, group: w.group ?? null };
  if (passed(w, now)) {
    return { ...base, percent: NO_READING, level: "unknown", fill: 0, tick: null, hint: null, left: "", detail: "리셋됨, 새 값을 기다리는 중" };
  }
  if (w.percent == null) {
    return { ...base, percent: NO_READING, level: "unknown", fill: 0, tick: null, hint: "지금은 적용되지 않는 창입니다", left: "", detail: "" };
  }
  const eta = o.burnEta ? runsOutAt(w, now) : null;
  let left = "";
  if (o.resetTime && w.resetsAt != null) left = exhausted(w) ? `다시 ${clock(w.resetsAt, now)}` : timeLeft(w.resetsAt - now);
  return {
    ...base,
    percent: `${shownPercent(w, o)}%`,
    level: levelOf(w),
    fill: fillOf(w, o),
    tick: tickOf(w, now, o),
    hint: tickHint(w, pace(w, now), now, o),
    left,
    detail: eta ? `지금 속도면 ${clock(eta, now)}에 바닥` : "",
  };
}

const resetOrLater = (w) => w.resetsAt ?? Infinity;
const known = (w) => w.percent != null;

function closerToRunningOut(w, best, now) {
  if (known(w) !== known(best)) return known(w);
  if (passed(w, now) !== passed(best, now)) return passed(best, now);
  return w.percent > best.percent || (w.percent === best.percent && resetOrLater(w) < resetOrLater(best));
}

export function tightest(windows, now) {
  return (windows ?? []).reduce((best, w) => (best == null || closerToRunningOut(w, best, now) ? w : best), null);
}

const shownReading = (st, opts) => (st?.report?.status === "ok" ? st.report : optsOf(opts).freshness ? st?.lastGood ?? null : null);

// 두 번째 계정의 숫자가 기본 계정과 똑같으면(로그인 안 한 폴더가 기본 계정을 돌려준 것) 그 계정은 숨긴다.
export function isDuplicateAccount(p, states, providers, opts) {
  if (!p.configDir) return false;
  const base = providers.find((x) => x.tool === p.tool && !x.configDir);
  if (!base) return false;
  return sameNumbers(shownReading(states[p.id], opts), shownReading(states[base.id], opts));
}

// usage.panel · usage.filter_open — 이 제공자를 읽을 필요가 있나(줄이나 팝업에 나오나).
export function wanted(prefs, p, opts, open) {
  const o = optsOf(opts);
  if (o.panel && inPanel(prefs, p.id)) return true;
  return isShown(prefs, p.id) && (!o.filterOpen || !open || open.has(toolIdOf(p)));
}

// usage.freshness — 15분 넘은 값은 흐리게, 읽기에 실패하면 마지막 값을 출처 · 나이와 함께.
function readingStatus(report, lastGood, now, opts) {
  const o = optsOf(opts);
  if (report.status === "ok") {
    return { status: o.freshness ? `${report.source} · ${ago(report.observedAt, now)}` : "", failed: false, dim: o.freshness && isStale(report, now), age: null };
  }
  return {
    status: report.message ?? report.status,
    failed: true,
    dim: true,
    age: o.freshness && lastGood ? `마지막 값: ${lastGood.source} · ${ago(lastGood.observedAt, now)}` : null,
  };
}

const LOADING = { status: "읽는 중…", failed: false, dim: false, age: null };

const FOLDED_ROOM_W = 121;
const NAME_CHAR_W = 7.5;
const PLAN_CHAR_W = 6;
const PLAN_PAD_W = 16;
const FOLDED_LABEL_CHAR_W = 9;

function foldedLabel(name, plan, w) {
  if (!w) return null;
  const label = w.group ? `${w.group} ${w.long}` : w.long;
  const header = NAME_CHAR_W * name.length + (plan ? PLAN_CHAR_W * plan.length + PLAN_PAD_W : 0);
  return FOLDED_LABEL_CHAR_W * label.length <= FOLDED_ROOM_W - header ? label : (w.group ? `${w.group} ${w.short}` : w.short);
}

const planOf = (report) => (report?.status === "ok" && report.plan ? String(report.plan) : null);

function limitsGroup(p, st, now, prefs, opts) {
  const { report = null, lastGood = null } = st ?? {};
  const windows = windowsFor(p, shownReading(st, opts)?.windows, opts);
  const closest = tightest(windows, now);
  const plan = planOf(report);
  return {
    providerId: p.id, name: p.name, icon: p.icon, account: p.account ?? null,
    plan,
    ...(report ? readingStatus(report, lastGood, now, opts) : LOADING),
    rows: report ? windows.map((w) => cardRow(w, now, opts)) : [],
    folded: isFolded(prefs, p.id),
    summary: report && closest ? cardRow(closest, now, opts) : null,
    foldedLabel: foldedLabel(p.name, plan, closest),
  };
}

const marked = (p, active) => (p.id === active ? { active: true } : {});
const tagged = (p) => (p.tag ? { tag: p.tag } : {});

export function cardModel(states, now, providers = PROVIDERS, prefs = effectivePrefs(), active = null, opts = DEFAULT_OPTIONS) {
  const groups = providers.map((p) => {
    const st = states[p.id];
    if (!inPanel(prefs, p.id) || st?.installed === false || isDuplicateAccount(p, states, providers, opts)) return null;
    return { ...limitsGroup(p, st, now, prefs, opts), ...marked(p, active) };
  }).filter(Boolean);
  return { groups, empty: groups.length === 0, arrows: groups.length >= 3 };
}

export const PANEL = { LIMITS: "limits", SETTINGS: "settings" };

export const closedSinceLeft = (leftAt, nowMs, closeDelay) => leftAt != null && nowMs - leftAt > closeDelay;

export function panelOnEnter(panel, leftAt, nowMs, closeDelay) {
  return closedSinceLeft(leftAt, nowMs, closeDelay) ? PANEL.LIMITS : panel;
}

export function hoveredAfter(hovered, id, on) {
  if (on) return id;
  return hovered === id ? null : hovered;
}

function barReading(st, opts) {
  const report = st?.report ?? null;
  if (!report) return { mark: LOADING_MARK, source: null };
  if (report.status !== "ok") return { mark: FAILED_MARK, source: optsOf(opts).freshness ? st.lastGood ?? null : null };
  return { mark: null, source: report };
}

function limitsBarGroup(p, st, now, prefs, active, opts) {
  if (!isShown(prefs, p.id) || st?.installed === false) return null;
  const { mark, source } = barReading(st, opts);
  const segments = windowsFor(p, source?.windows, opts)
    .filter((w) => isShown(prefs, p.id, w.id, w.offBarByDefault === true))
    .map((w) => segmentView(w, now, opts));
  const dim = mark === FAILED_MARK || (optsOf(opts).freshness && source != null && isStale(source, now));
  return { providerId: p.id, name: p.name, icon: p.icon, mark, dim, segments, ...tagged(p), ...marked(p, active) };
}

// open: usage.filter_open 일 때 지금 열린 도구들(Set). 없으면 거르지 않는다.
export function barModel(states, prefs, now, providers = PROVIDERS, active = null, opts = DEFAULT_OPTIONS, open = null) {
  const o = optsOf(opts);
  const groups = providers
    .filter((p) => !o.filterOpen || !open || open.has(toolIdOf(p)))
    .filter((p) => !isDuplicateAccount(p, states, providers, o))
    .map((p) => limitsBarGroup(p, states[p.id], now, prefs, active, o))
    .filter(Boolean);
  return { groups, empty: groups.length === 0 };
}

const GROUP_W = 20;
const CHAR_W = 7;
const LABEL_CHAR_W = 6.5;
const SEGMENT_BAR_W = 30;
const GAP_W = 12;
const LABEL_GAP_W = 8;
const POOL_W = 6;

// 한글은 대략 영문 두 글자 폭
const textWidth = (s, w) => [...String(s)].reduce((a, ch) => a + (ch.charCodeAt(0) > 0x2e80 ? w * 1.7 : w), 0);

function segmentWidth(s, density, prev) {
  const pool = s.group && s.group !== prev?.group ? POOL_W + textWidth(s.group, LABEL_CHAR_W) : 0;
  const text = textWidth(density === DENSITY.BRIEF ? s.brief : s.text, CHAR_W) + GAP_W + pool;
  if (density >= DENSITY.NO_LABELS) return text;
  const label = LABEL_GAP_W + textWidth(s.short, LABEL_CHAR_W);
  return density === DENSITY.NO_BARS ? label + text : label + SEGMENT_BAR_W + text;
}

const TAG_GAP_W = 8;
const ACTIVE_DOT_W = 6 + 10;

const tagWidth = (g) => (g.tag != null ? TAG_GAP_W + textWidth(g.tag, LABEL_CHAR_W) : 0);
const activeWidth = (g) => (g.active ? ACTIVE_DOT_W : 0);

const groupWidth = (g, density) => GROUP_W + tagWidth(g) + activeWidth(g) + g.segments.reduce((a, s, i) => a + segmentWidth(s, density, g.segments[i - 1]), 0);

export function chooseDensity(model, widthPx, showBars = true) {
  const steps = showBars ? [DENSITY.FULL, DENSITY.NO_BARS, DENSITY.NO_LABELS, DENSITY.BRIEF] : [DENSITY.NO_BARS, DENSITY.NO_LABELS, DENSITY.BRIEF];
  return steps.find((d) => model.groups.reduce((sum, g) => sum + groupWidth(g, d), 0) <= widthPx) ?? DENSITY.BRIEF;
}

const SESSION_NUMBER_GAP_W = 14;
const SESSION_ICON_W = 18;

function sessionNumberWidth(n) {
  const label = n.label != null ? LABEL_GAP_W + LABEL_CHAR_W * n.label.length : 0;
  const icon = n.icon != null ? SESSION_ICON_W : 0;
  const bar = n.fill != null ? SEGMENT_BAR_W + 5 : 0;
  return CHAR_W * n.text.length + SESSION_NUMBER_GAP_W + label + icon + bar;
}

export function sessionNumbersWidth(numbers) {
  return numbers.reduce((w, n) => w + sessionNumberWidth(n), numbers.length ? SESSION_NUMBER_GAP_W : 0);
}
