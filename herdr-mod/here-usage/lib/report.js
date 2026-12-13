// 제공자 하나를 읽은 결과(report)와 그 안의 한도 창(window) 모양.
// percent 가 null 이면 「모름」(agy 의 꺼진 창 등) — 0% 로 바꾸지 않는다.
const clampPercent = (v) => Math.min(100, Math.max(0, Math.round(Number(v))));

export function makeWindow({ id, short, long, percent, resetsAt = null, durationSec = null, offBarByDefault = false, group = null }) {
  const known = percent != null && Number.isFinite(Number(percent));
  return {
    id,
    short,
    long: long ?? short,
    percent: known ? clampPercent(percent) : null,
    resetsAt: resetsAt == null ? null : Math.floor(Number(resetsAt)),
    durationSec,
    ...(group ? { group } : {}),
    ...(offBarByDefault ? { offBarByDefault: true } : {}),
  };
}

export function okReport(source, now, windows, plan = null, observedAt = now) {
  return { status: "ok", message: null, plan, observedAt, source, windows };
}

export function errorReport(source, message, now) {
  return { status: "error", message, plan: null, observedAt: now, source, windows: [] };
}

export function unavailableReport(source, message, now) {
  return { status: "unavailable", message, plan: null, observedAt: now, source, windows: [] };
}

export function toEpoch(value) {
  if (value == null || value === "") return null;
  if (typeof value === "number") return Number.isFinite(value) ? Math.floor(value) : null;
  const ms = Date.parse(value);
  return Number.isNaN(ms) ? null : Math.floor(ms / 1000);
}

// 묶음이 있는 창(agy 의 G · C/G)은 묶음 이름까지 붙인 이름 — 설정 · 알림처럼 묶음 머리 없이 한 줄로 보일 때.
export const fullLabel = (w) => (w.group ? `${w.group} ${w.long}` : w.long);

export function jsonLines(text) {
  const out = [];
  for (const line of String(text ?? "").split("\n")) {
    const s = line.trim();
    if (!s.startsWith("{")) continue;
    try {
      out.push(JSON.parse(s));
    } catch {}
  }
  return out;
}
