// usage.burn_eta — 지금 쓰는 속도로 이 창이 언제 바닥나는지(epoch 초), 리셋 전에 바닥나지 않으면 null.
// 하루보다 긴 창(주간 · 30일)은 pace.js(쓰는 시간만 세는 방식), 짧은 창(5시간)은 단순 비례.
import { MONTH_MAX_DAYS, PACE_MAX_DAYS, pace } from "./pace.js";

const SHORT_WINDOW_S = 12 * 3600;
// 창이 막 열렸을 때 몇 분 만의 사용으로 터무니없이 이른 시각이 나오지 않게, 지난 시간을 이만큼으로는 본다.
const MIN_ELAPSED_S = 30 * 60;
const MONTH_FROM_S = 8 * 86400;

export function runsOutAt(w, now) {
  if (!w || w.percent == null || w.resetsAt == null || !w.durationSec || w.resetsAt <= now) return null;
  if (w.percent <= 0 || w.percent >= 100) return null;
  if (w.durationSec <= SHORT_WINDOW_S) {
    const start = w.resetsAt - w.durationSec;
    const elapsed = Math.max(now - start, MIN_ELAPSED_S);
    const at = now + ((100 - w.percent) * elapsed) / w.percent;
    return at < w.resetsAt ? Math.floor(at) : null;
  }
  const maxDays = w.durationSec >= MONTH_FROM_S ? MONTH_MAX_DAYS : PACE_MAX_DAYS;
  const p = pace(w.percent, w.resetsAt * 1000, now * 1000, w.durationSec * 1000, maxDays);
  return p?.state === "ok" && p.runsOutAt ? Math.floor(p.runsOutAt / 1000) : null;
}
