// 글자로 바꾸기 — 남은 시간, 시각, 수준(색), 토큰 수, 금액.
// 수준: 80% 이상 쓴 창만 강한 색(hot), 50~80% 는 약한 경고(warn), 나머지는 평범(ok). 모르면 unknown.
const WARN = 50;
const HOT = 80;
const PACE_MARGIN_POINTS = 10;
const DAY_S = 86400;

export function timeLeft(sec) {
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) return "1분 미만";
  const d = Math.floor(s / DAY_S);
  const h = Math.floor((s % DAY_S) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return h > 0 ? `${d}일 ${h}시간` : `${d}일`;
  if (h > 0) return m > 0 ? `${h}시간 ${m}분` : `${h}시간`;
  return `${m}분`;
}

const pad = (n) => String(n).padStart(2, "0");
const hm = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];

// 그 시각을 짧게: 오늘이면 「14:50」, 내일이면 「내일 09:00」, 일주일 안이면 「수 08:43」, 그 뒤면 「12/17 08:43」.
export function clock(epoch, now) {
  const at = new Date(epoch * 1000);
  const today = new Date(now * 1000);
  if (sameDay(at, today)) return hm(at);
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  if (sameDay(at, tomorrow)) return `내일 ${hm(at)}`;
  if (epoch - now < 6 * DAY_S) return `${WEEKDAYS[at.getDay()]} ${hm(at)}`;
  return `${at.getMonth() + 1}/${at.getDate()} ${hm(at)}`;
}

export function tokens(n) {
  if (n < 1000) return String(n);
  if (n < 999500) return `${Math.round(n / 1000)}k`;
  return `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M`;
}

export function usd(v) {
  if (v == null || !Number.isFinite(v)) return null;
  if (v < 0.01) return "$0.01 미만";
  return v >= 100 ? `$${Math.round(v)}` : `$${v.toFixed(2)}`;
}

export function level(percent) {
  if (percent == null) return "unknown";
  if (percent >= HOT) return "hot";
  if (percent >= WARN) return "warn";
  return "ok";
}

function verdict(percent, clockPct) {
  if (percent > clockPct + PACE_MARGIN_POINTS) return "ahead";
  if (percent < clockPct - PACE_MARGIN_POINTS) return "under";
  return "on pace";
}

// 막대 위 눈금: 창의 시간이 얼마나 지났는지(0~1)와, 쓴 양이 그보다 앞서는지.
export function pace(w, now) {
  if (w.percent == null || w.resetsAt == null || !w.durationSec) return null;
  const elapsed = Math.min(1, Math.max(0, 1 - (w.resetsAt - now) / w.durationSec));
  return { elapsed, verdict: verdict(w.percent, elapsed * 100) };
}

export function ago(epoch, now) {
  const s = Math.max(0, now - epoch);
  if (s < 90) return "방금";
  if (s < 3600) return `${Math.round(s / 60)}분 전`;
  if (s < DAY_S) return `${Math.round(s / 3600)}시간 전`;
  return `${Math.round(s / DAY_S)}일 전`;
}
