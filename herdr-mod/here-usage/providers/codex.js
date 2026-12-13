// Codex — `codex app-server` 의 account/rateLimits/read. 계정은 CODEX_HOME 으로 고른다(helpers/codex-limits.sh 의 첫 인자).
import { makeWindow, okReport, errorReport, toEpoch, jsonLines } from "../lib/report.js";

const RPC_SOURCE = "codex app-server";
const DEFAULT_LIMIT = "codex";
const RPC_REPLY_ID = 2;
// 분 단위 창 길이 → 이름. 무료 요금제는 30일(43200분) 창 하나뿐이다.
const LONG = { 300: "5시간", 10080: "주간", 43200: "30일" };
const SHORT = { 300: "5h", 10080: "주", 43200: "월" };

function nameOf(mins, slot) {
  if (!mins) return { short: slot, long: slot };
  if (SHORT[mins]) return { short: SHORT[mins], long: LONG[mins] };
  if (mins % 1440 === 0) return { short: `${mins / 1440}일`, long: `${mins / 1440}일` };
  return { short: `${Math.round(mins / 60)}h`, long: `${Math.round(mins / 60)}시간` };
}

function slotWindows(limitId, limitName, slots) {
  const prefix = limitId === "codex" ? null : (limitName || limitId);
  const out = [];
  for (const [slot, w] of slots) {
    if (!w || w.usedPercent == null) continue;
    const mins = Number(w.windowDurationMins) || null;
    const { short, long } = nameOf(mins, slot);
    out.push(makeWindow({
      id: `${limitId}:${slot}`,
      short: prefix ? `${prefix} ${short}` : short,
      long: prefix ? `${prefix} · ${long}` : long,
      percent: w.usedPercent,
      resetsAt: toEpoch(w.resetsAt),
      durationSec: mins ? mins * 60 : null,
    }));
  }
  return out;
}

const defaultLimitFirst = (a, b) => Number(b === DEFAULT_LIMIT) - Number(a === DEFAULT_LIMIT);

function fromRpc(result, now) {
  const byId = result.rateLimitsByLimitId ?? (result.rateLimits ? { [result.rateLimits.limitId ?? "codex"]: result.rateLimits } : {});
  const ids = Object.keys(byId).sort(defaultLimitFirst);
  const windows = ids.flatMap((id) => {
    const r = byId[id];
    return slotWindows(id, r.limitName, [["primary", r.primary], ["secondary", r.secondary]]);
  });
  const plan = result.rateLimits?.planType ?? byId[ids[0]]?.planType ?? null;
  return windows.length ? okReport(RPC_SOURCE, now, windows, plan) : errorReport(RPC_SOURCE, "Codex 응답에 한도 없음", now);
}

function failingWithLoggedSnapshot(snap, now) {
  const failed = errorReport(RPC_SOURCE, "Codex app-server 응답 없음", now);
  const at = toEpoch(snap.timestamp);
  const r = snap.payload?.rate_limits ?? {};
  const camel = (w) => w && { usedPercent: w.used_percent, windowDurationMins: w.window_minutes, resetsAt: w.resets_at };
  const windows = slotWindows(r.limit_id ?? "codex", r.limit_name, [["primary", camel(r.primary)], ["secondary", camel(r.secondary)]]);
  if (at == null || !windows.length) return failed;
  return { ...failed, fallback: okReport("Codex 세션 기록", now, windows, r.plan_type ?? null, at) };
}

export function parse(text, now) {
  for (const m of jsonLines(text)) {
    if (m.id === RPC_REPLY_ID && m.result) return fromRpc(m.result, now);
    if (m.id === RPC_REPLY_ID && m.error) return errorReport(RPC_SOURCE, String(m.error.message ?? "Codex 오류"), now);
    if (m.snapshot) return failingWithLoggedSnapshot(m.snapshot, now);
  }
  return errorReport(RPC_SOURCE, "Codex 응답 없음", now);
}

const codex = {
  id: "codex",
  tool: "codex",
  name: "Codex",
  icon: "icons/codex.svg",
  helper: "helpers/codex-limits.sh",
  parse,
};

export default codex;

export function codexAccount({ id, configDir, account, tag }) {
  return { ...codex, id, configDir, args: [configDir], account, ...(tag ? { tag } : {}) };
}
