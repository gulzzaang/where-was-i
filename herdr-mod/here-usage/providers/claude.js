// Claude Code — `claude -p --safe-mode --no-session-persistence` 에 get_usage 제어 요청만 보낸다(모델 호출 없음).
// 계정은 CLAUDE_CONFIG_DIR 로 고른다(helpers/claude-usage.sh 의 첫 인자).
import { makeWindow, okReport, errorReport, unavailableReport, toEpoch, jsonLines } from "../lib/report.js";

const SOURCE = "claude CLI";
const HOUR = 3600;
const WEEK = 7 * 24 * HOUR;

function scopeName(scope) {
  return scope?.model?.display_name || scope?.surface || null;
}

const fiveHour = (percent, resetsAt) => makeWindow({ id: "session", short: "5h", long: "5시간", percent, resetsAt, durationSec: 5 * HOUR });
const weekly = (percent, resetsAt) => makeWindow({ id: "weekly_all", short: "주", long: "주간", percent, resetsAt, durationSec: WEEK });
const scoped = (scope, percent, resetsAt) => makeWindow({ id: `weekly_scoped:${scope}`, short: scope, long: `주간 · ${scope}`, percent, resetsAt, durationSec: WEEK });

function windowFromLimit(l) {
  const kind = String(l.kind ?? "limit");
  const scope = scopeName(l.scope);
  const resetsAt = toEpoch(l.resets_at);
  if (kind === "session") return fiveHour(l.percent, resetsAt);
  if (kind === "weekly_all") return weekly(l.percent, resetsAt);
  if (kind === "weekly_scoped" && scope) return scoped(scope, l.percent, resetsAt);
  const name = scope ?? kind.replace(/_/g, " ");
  return makeWindow({ id: scope ? `${kind}:${scope}` : kind, short: name, long: name, percent: l.percent, resetsAt });
}

function legacyWindows(rl) {
  const out = [];
  if (rl.five_hour?.utilization != null) out.push(fiveHour(rl.five_hour.utilization, toEpoch(rl.five_hour.resets_at)));
  if (rl.seven_day?.utilization != null) out.push(weekly(rl.seven_day.utilization, toEpoch(rl.seven_day.resets_at)));
  const list = Array.isArray(rl.model_scoped) ? rl.model_scoped : [];
  for (const m of list.filter((s) => s?.display_name && s.utilization != null)) out.push(scoped(m.display_name, m.utilization, toEpoch(m.resets_at)));
  return out;
}

export function parse(text, now) {
  const msg = jsonLines(text).find((m) => m.type === "control_response");
  if (!msg) return errorReport(SOURCE, "claude CLI 응답 없음", now);
  const res = msg.response ?? {};
  if (res.subtype !== "success") return errorReport(SOURCE, String(res.error ?? "claude CLI 가 사용량을 못 읽음"), now);
  const body = res.response ?? {};
  const rl = body.rate_limits ?? {};
  const windows = Array.isArray(rl.limits)
    ? rl.limits.filter((l) => l && l.percent != null).map(windowFromLimit)
    : legacyWindows(rl);
  if (windows.length === 0) return unavailableReport(SOURCE, "구독 한도 없음", now);
  return okReport(SOURCE, now, windows, body.subscription_type ?? null);
}

const claude = {
  id: "claude",
  tool: "claude",
  name: "Claude",
  icon: "icons/claude.svg",
  helper: "helpers/claude-usage.sh",
  parse,
};

export default claude;

// 두 번째 계정 — 같은 도우미에 그 폴더를 넘긴다. account: 팝업의 계정 이름, tag: 줄의 짧은 표시.
export function claudeAccount({ id, configDir, account, tag }) {
  return { ...claude, id, configDir, args: [configDir], account, ...(tag ? { tag } : {}) };
}
