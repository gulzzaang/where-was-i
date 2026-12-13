// usage.multi_account — helpers/accounts.py 가 찾은 두 번째 계정 폴더를 읽는다.
// 계정 이름은 기본 계정 「기본」, 나머지는 폴더 이름(.codex-2 → codex-2). 줄에는 짧은 표시(2)만.
export const MAIN_ACCOUNT = "기본";
const EMPTY = { claude: [], codex: [] };

const isRow = (r) => r && typeof r.dir === "string" && r.dir.startsWith("/") && typeof r.name === "string" && r.name !== "";

export function parseAccounts(text) {
  let data;
  try {
    data = JSON.parse(String(text ?? ""));
  } catch {
    return EMPTY;
  }
  const rows = (k) => (Array.isArray(data?.[k]) ? data[k].filter(isRow).map((r) => ({ dir: r.dir, name: r.name, trusted: r.trusted === true, reason: r.reason ?? null })) : []);
  return { claude: rows("claude"), codex: rows("codex") };
}

// "claude-2" → "2", "codex-work" → "work"
export function accountTag(name) {
  const tag = String(name ?? "").replace(/^\.?(claude|codex)-?/i, "").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "").toLowerCase();
  return tag || null;
}

export const trustedOf = (accounts, tool) => (accounts?.[tool] ?? []).filter((r) => r.trusted);

// 세션을 찾을 Claude 폴더 — 믿지 못하는 계정이어도 그 폴더에서 돈 세션은 찾는다(첫 번째가 기본).
export function claudeSessionDirs(accounts) {
  return ["~/.claude", ...(accounts?.claude ?? []).map((r) => r.dir)];
}

// 두 계정의 숫자가 같으면(같은 계정을 두 번 읽은 것) 두 번째는 숨긴다. resets_at 은 몇 초 흔들려서 2분까지 같다고 본다.
const RESET_SLACK_S = 120;
export function sameNumbers(a, b) {
  const wa = a?.windows ?? [];
  const wb = b?.windows ?? [];
  if (!wa.length || wa.length !== wb.length) return false;
  return wa.every((w, i) => {
    const o = wb[i];
    if (w.id !== o.id || w.percent !== o.percent) return false;
    if (w.resetsAt == null || o.resetsAt == null) return w.resetsAt === o.resetsAt;
    return Math.abs(w.resetsAt - o.resetsAt) <= RESET_SLACK_S;
  });
}
