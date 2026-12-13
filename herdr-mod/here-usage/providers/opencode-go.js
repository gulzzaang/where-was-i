// OpenCode Go — opencode.ai 의 Go 사용량(5시간 굴러가는 창, 주간, 월간). 키는 OpenCode 가 저장한 것을 쓴다.
import { makeWindow, okReport, errorReport, toEpoch } from "../lib/report.js";

const SOURCE = "OpenCode Go API";
const HOUR = 3600;
const DAY = 24 * HOUR;

export const MONTHLY_ID = "monthly";
const METERS = [
  { key: "rolling", id: "session", short: "5h", long: "5시간", durationSec: 5 * HOUR },
  { key: "weekly", id: "weekly", short: "주", long: "주간", durationSec: 7 * DAY },
  { key: "monthly", id: MONTHLY_ID, short: "월", long: "월간", durationSec: 30 * DAY },
];

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const isPercent = (v) => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 100;

function meterWindow(m, meter) {
  const resetsAt = toEpoch(meter?.resetsAt);
  if (!isObj(meter) || !isPercent(meter.percent) || resetsAt == null) return null;
  return makeWindow({ id: m.id, short: m.short, long: m.long, percent: meter.percent, resetsAt, durationSec: m.durationSec });
}

export function parse(text, now) {
  let data;
  try {
    data = JSON.parse(String(text ?? ""));
  } catch {
    data = null;
  }
  if (isObj(data?.error)) return errorReport(SOURCE, String(data.error.message ?? "OpenCode Go 응답 없음"), now);
  const usage = data?.usage;
  if (!isObj(usage)) return errorReport(SOURCE, "OpenCode Go 응답에 사용량 없음", now);
  const windows = METERS.map((m) => meterWindow(m, usage[m.key]));
  if (windows.includes(null)) return errorReport(SOURCE, "OpenCode Go 사용량이 덜 왔음", now);
  return okReport(SOURCE, now, windows);
}

export default {
  id: "opencode-go",
  tool: "opencode-go",
  name: "OpenCode Go",
  icon: "icons/opencode.svg",
  helper: "helpers/opencode-go.sh",
  oneColorGlyph: true,
  parse,
};
