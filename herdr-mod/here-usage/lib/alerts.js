// usage.alerts — 남은 양이 50 · 20 · 10 · 5% 아래로 내려가면 창마다 한 번씩 notify().
// 「이미 알림」은 localStorage(STORE_KEY)에 { "<제공자·계정>|<창>": { t: 알린 가장 낮은 선, r: 그때의 resets_at } } 로 둔다.
// 다시 알릴 수 있게 되는 때:
//   - 알릴 때 본 resets_at 이 지났을 때(창이 리셋됨) — 기록을 지운다, 또는
//   - 남은 양이 알린 선보다 REARM_MARGIN 이상 다시 올라왔을 때(OpenCode Go 5시간처럼 굴러가는 창은
//     읽을 때마다 resets_at 이 움직여서, resets_at 만 키로 쓰면 매번 다시 알리게 된다) — 기록을 지금 넘어 있는
//     선으로 조용히 낮춰, 그 아래 선을 다시 넘을 때 또 알린다(위쪽 선을 거꾸로 다시 알리지 않는다).
import { clock, timeLeft } from "./format.js";
import { fullLabel } from "./report.js";

export const THRESHOLDS = [50, 20, 10, 5];
export const STORE_KEY = "here-usage.alerts";
const REARM_MARGIN = 5;

export const alertKey = (providerId, windowId) => `${providerId}|${windowId}`;

const lowestCrossed = (remaining) => {
  const crossed = THRESHOLDS.filter((t) => remaining < t);
  return crossed.length ? Math.min(...crossed) : null;
};

// 저장된 기록을 지금 값에 맞춘다 → 새 기록, 또는 null(지움).
export function settle(entry, remaining, now) {
  if (!entry) return null;
  if (entry.r != null && entry.r <= now) return null;
  if (remaining < entry.t + REARM_MARGIN) return entry;
  const still = lowestCrossed(remaining);
  return still == null ? null : { ...entry, t: still };
}

// 지금 남은 양으로 알려야 할 선(가장 낮게 넘은 선), 이미 그 선이나 더 낮은 선을 알렸으면 null.
export function dueThreshold(remaining, told) {
  const lowest = lowestCrossed(remaining);
  if (lowest == null) return null;
  return told != null && told <= lowest ? null : lowest;
}

const LEVEL = { 50: "info", 20: "warning", 10: "warning", 5: "error" };

function note(p, w, t, now) {
  // 기본 계정은 이름만, 두 번째 계정부터 폴더 이름을 붙인다(Codex codex-2).
  const who = p.configDir && p.account ? `${p.name} ${p.account}` : p.name;
  const when = w.resetsAt == null ? null : w.percent >= 100 ? `다시 ${clock(w.resetsAt, now)}` : `리셋까지 ${timeLeft(w.resetsAt - now)}`;
  return {
    title: `${who} ${fullLabel(w)} — 남은 양 ${t}% 아래`,
    body: [`남은 ${Math.max(0, 100 - w.percent)}%`, when].filter(Boolean).join(" · "),
    level: LEVEL[t] ?? "warning",
  };
}

// targets: [{ provider, report }] — report 가 지금 막 읽은 정상 값일 때만 넣는다(마지막 값 · 오류는 빼고).
// → { notes: [{ key, threshold, title, body, level }], store: 새 저장값 }
export function checkAlerts(targets, store, now) {
  const next = {};
  for (const [k, e] of Object.entries(store ?? {})) {
    if (e && typeof e.t === "number" && (e.r == null || e.r > now)) next[k] = e;
  }
  const notes = [];
  for (const { provider, report } of targets) {
    if (report?.status !== "ok") continue;
    for (const w of report.windows ?? []) {
      if (w.percent == null || (w.resetsAt != null && w.resetsAt <= now)) continue;
      const key = alertKey(provider.id, w.id);
      const remaining = 100 - w.percent;
      const kept = settle(next[key], remaining, now);
      if (kept) next[key] = kept;
      else delete next[key];
      const t = dueThreshold(remaining, kept?.t);
      if (t == null) continue;
      next[key] = { t, r: w.resetsAt ?? null };
      notes.push({ key, threshold: t, ...note(provider, w, t, now) });
    }
  }
  return { notes, store: next };
}

// localStorage 가 없거나(시험 · node) 깨졌으면 메모리로 — 알림 판단은 그대로 돈다.
function hostStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

export function makeStore(storage = hostStorage()) {
  let memory = {};
  return {
    read() {
      try {
        const raw = storage?.getItem(STORE_KEY);
        if (raw) return JSON.parse(raw) ?? {};
      } catch {}
      return memory;
    },
    write(value) {
      memory = value;
      try {
        storage?.setItem(STORE_KEY, JSON.stringify(value));
      } catch {}
    },
  };
}
