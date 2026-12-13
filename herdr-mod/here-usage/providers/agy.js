// Antigravity(agy) — `agy usage` 의 탭 구분 줄(묶음, 창, 남은 %, 리셋 시각).
// 모델 묶음이 둘이고 묶음마다 5시간 · 주간 창이 있다: Gemini 는 「G」, Claude · GPT 는 「C/G」 로
// agy 아이콘 아래에 묶는다(Claude Code 와 헷갈리지 않게). 꺼진 창(disabled)은 0% 가 아니라 「모름」.
import { makeWindow, okReport, errorReport, unavailableReport, toEpoch } from "../lib/report.js";

const SOURCE = "agy CLI";
const HOUR_S = 3600;
const WEEK_S = 7 * 24 * HOUR_S;

export const GROUPS = {
  G: { match: /^gemini/i, prefix: "gemini", label: "G", title: "Gemini 모델" },
  CG: { match: /^claude|gpt/i, prefix: "3p", label: "C/G", title: "Claude · GPT 모델" },
};
const SPANS = [
  { match: /five\s*hour|5\s*h/i, key: "5h", short: "5h", long: "5시간", durationSec: 5 * HOUR_S },
  { match: /week/i, key: "weekly", short: "주", long: "주간", durationSec: WEEK_S },
];
const ORDER = ["gemini-5h", "gemini-weekly", "3p-5h", "3p-weekly"];

const groupOf = (name) => Object.values(GROUPS).find((g) => g.match.test(name.trim())) ?? null;
const spanOf = (name) => SPANS.find((s) => s.match.test(name.trim())) ?? null;

function usedPercent(remaining) {
  const s = String(remaining ?? "").trim();
  if (!s || /disabled/i.test(s)) return null;
  const left = Number(s.replace(/%$/, ""));
  return Number.isFinite(left) ? 100 - left : null;
}

export function parse(text, now) {
  const lines = String(text ?? "").split("\n");
  if (lines.some((l) => /^problem=signed-out/.test(l.trim()))) return unavailableReport(SOURCE, "agy 에 로그인하면 보입니다", now);
  const found = new Map();
  for (const line of lines) {
    const f = line.split("\t");
    if (f.length < 3) continue;
    const g = groupOf(f[0]);
    const span = spanOf(f[1]);
    if (!g || !span) continue;
    const id = `${g.prefix}-${span.key}`;
    found.set(id, makeWindow({
      id,
      short: span.short,
      long: span.long,
      group: g.label,
      percent: usedPercent(f[2]),
      resetsAt: toEpoch((f[3] ?? "").trim() || null),
      durationSec: span.durationSec,
    }));
  }
  if (found.size === 0) return lines.some((l) => l.trim()) ? errorReport(SOURCE, "agy 사용량을 못 읽음", now) : errorReport(SOURCE, "agy 응답 없음", now);
  const windows = [...found.values()].sort((a, b) => ORDER.indexOf(a.id) - ORDER.indexOf(b.id));
  return okReport(SOURCE, now, windows);
}

export const groupTitle = (label) => Object.values(GROUPS).find((g) => g.label === label)?.title ?? label;

export default {
  id: "agy",
  tool: "agy",
  name: "Antigravity",
  icon: "icons/antigravity.svg",
  helper: "helpers/agy-usage.sh",
  // 한 번 읽는 데 몇 초 걸린다 — 갱신 주기를 짧게 해도 5분보다 자주 읽지 않는다.
  minEveryS: 300,
  parse,
};
