// 기능 등록부(features.js)의 usage.* 값을 한 번에 읽어 평범한 묶음으로 — lib 함수들은 이 묶음만 받는다.
// get(id) 는 main.js 가 feature(shared, id) 로 넘긴다(그릴 때 · 갱신할 때마다 새로 읽는다).
export const USAGE_FEATURES = {
  pct: "usage.pct",
  refresh: "usage.refresh",
  resetTime: "usage.reset_time",
  burnEta: "usage.burn_eta",
  alerts: "usage.alerts",
  freshness: "usage.freshness",
  multiAccount: "usage.multi_account",
  panel: "usage.panel",
  sessionCtx: "usage.session_ctx",
  cacheCost: "usage.cache_cost",
  window30d: "usage.window_30d",
  filterOpen: "usage.filter_open",
};

// 등록부를 못 읽을 때(시험 등)의 기본값 — features.js 의 def 와 같게 둔다.
export const DEFAULT_OPTIONS = {
  pct: "used",
  refresh: "60",
  resetTime: true,
  burnEta: true,
  alerts: true,
  freshness: true,
  multiAccount: true,
  panel: true,
  sessionCtx: true,
  cacheCost: true,
  window30d: true,
  filterOpen: false,
};

export function readOptions(get) {
  const out = { ...DEFAULT_OPTIONS };
  for (const [key, id] of Object.entries(USAGE_FEATURES)) {
    let v;
    try {
      v = get ? get(id) : undefined;
    } catch {
      v = undefined;
    }
    if (v !== undefined && v !== null) out[key] = v;
  }
  out.pct = out.pct === "left" ? "left" : "used";
  out.refreshS = [30, 60, 300].includes(Number(out.refresh)) ? Number(out.refresh) : 60;
  return out;
}
