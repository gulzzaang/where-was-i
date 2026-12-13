// usage.cache_cost — 이 세션의 캐시 적중률과 추정 비용. 세션 파일(로컬)의 토큰만 쓰고 네트워크는 쓰지 않는다.
// Claude 가격표와 계산식(캐시 쓰기 5분 1.25배 · 1시간 2배)은 herunan/herdr-over9k 의
// over9k-usage/mods/over9k-usage/api-cost.py(MIT, LICENSES/herdr-over9k-MIT.txt)에서 옮겼다.
// 정가 기준 추정이지 청구서가 아니다. Codex 는 가격표 없이 적중률만.

// 백만 토큰당 달러: 입력, 출력, 캐시 읽기.
const PRICES = {
  "Fable 5.1": [10, 50, 0.25], "Fable 5": [10, 50, 1], "Opus 5.5": [4, 20, 0.2],
  "Opus 5": [5, 25, 0.5], "Sonnet 5.5": [2, 10, 0.2], "Sonnet 5": [2, 10, 0.2],
  "Sonnet 4.6": [3, 15, 0.3], "Haiku 5.5": [0.1, 0.5, 0.01], "Haiku 4.5": [1, 5, 0.1],
};
// 표에 없는 모델: 그 계열의 보통 가격.
const FAMILY = { fable: [10, 50, 1], opus: [5, 25, 0.5], sonnet: [3, 15, 0.3], haiku: [1, 5, 0.1] };

// "claude-opus-5-5" → "Opus 5.5"
export function modelName(id) {
  const m = /claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)/.exec(String(id ?? ""));
  if (!m) return null;
  return `${m[1].charAt(0).toUpperCase()}${m[1].slice(1)} ${m[2]}${m[3] ? `.${m[3]}` : ""}`;
}

export function priceOf(id) {
  const name = modelName(id);
  if (!name) return null;
  return PRICES[name] ?? FAMILY[name.split(" ")[0].toLowerCase()] ?? null;
}

// use: { model, input, output, cacheRead, cacheWrite5m, cacheWrite1h } → 달러, 가격을 모르면 null
export function claudeCallCost(use) {
  const p = priceOf(use.model);
  if (!p) return null;
  return (use.input * p[0] + use.output * p[1] + use.cacheRead * p[2] + use.cacheWrite5m * p[0] * 1.25 + use.cacheWrite1h * p[0] * 2) / 1e6;
}

const n = (v) => (Number.isFinite(v) && v > 0 ? v : 0);

// 세션 도우미가 준 use=모델:입력:출력:캐시읽기:캐시쓰기5분:캐시쓰기1시간,… 를 읽는다.
export function parseUses(text) {
  if (!text) return [];
  return String(text).split(",").map((part) => {
    const [model, ...nums] = part.split(":");
    const [input, output, cacheRead, cacheWrite5m, cacheWrite1h] = nums.map((x) => n(Number(x)));
    return /^[A-Za-z0-9._-]+$/.test(model ?? "") ? { model, input: input ?? 0, output: output ?? 0, cacheRead: cacheRead ?? 0, cacheWrite5m: cacheWrite5m ?? 0, cacheWrite1h: cacheWrite1h ?? 0 } : null;
  }).filter(Boolean);
}

// 세션(parseSession 결과) → { hit: 0~1 | null, usd: 달러 | null, partial: 가격 모르는 모델이 섞였나, input, output }
export function cacheCost(s) {
  if (!s) return null;
  if (s.uses?.length) {
    const sum = (k) => s.uses.reduce((a, u) => a + u[k], 0);
    const read = sum("cacheRead");
    const write = sum("cacheWrite5m") + sum("cacheWrite1h");
    const fresh = sum("input");
    const all = read + write + fresh;
    let usd = 0;
    let partial = false;
    for (const u of s.uses) {
      const c = claudeCallCost(u);
      if (c == null) partial = true;
      else usd += c;
    }
    const priced = s.uses.some((u) => priceOf(u.model));
    return { hit: all > 0 ? read / all : null, usd: priced ? usd : null, partial, input: all, output: sum("output") };
  }
  if (s.input > 0) {
    return { hit: Math.min(1, n(s.cached) / s.input), usd: null, partial: false, input: s.input, output: n(s.output) };
  }
  return null;
}
