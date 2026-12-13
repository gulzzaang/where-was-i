// Here — 왼쪽 목록의 계산(묶기 · 흐림 · 컨텍스트 · 저장소 묶음 · 스페이스 순서 · 툴팁).
// herdr 를 부르지 않는 순수 함수라 node 로 시험한다.

// Claude Agent 도구 서브에이전트: Herdr 가 터미널의 records 에 { id: { app, state, title } } 로 적는다(문서 없는 칸).
// 끝난 것은 부모가 알려 주므로 일하는 · 막힌 것만, 이름 순서는 Claude 화면 아랫줄 순서(records 순서) 그대로.
export function recordKids(terminal) {
  const recs = terminal && terminal.records;
  if (!recs || typeof recs !== "object") return [];
  return Object.entries(recs)
    .filter(([, r]) => r && r.state !== "done" && r.state !== "idle")
    .map(([id, r]) => ({ id, name: r.title || id, status: r.state === "blocked" || r.state === "error" ? "blocked" : "working" }));
}

// 쉰 시간에 따른 진하기: 대기 · 완료만 15분 넘으면 0.75, 2시간 넘으면 0.5. 보고 있는 칸은 그대로.
export function dimLevel(status, ms, focused) {
  if (focused || (status !== "idle" && status !== "done")) return 1;
  if (ms > 2 * 3600000) return 0.5;
  if (ms > 15 * 60000) return 0.75;
  return 1;
}

// 컨텍스트 %: 50 미만은 안 보임, 50~79 주의, 80 이상 위험.
export function ctxLevel(ctx) {
  if (typeof ctx !== "number" || !isFinite(ctx) || ctx < 50) return null;
  return ctx >= 80 ? "hot" : "warn";
}

const RANK = { blocked: 4, working: 3, done: 2, idle: 1 };
export const rankOf = (status) => RANK[status] ?? 0;

// 한 탭을 나눈 칸들: 탭마다 가장 급한 에이전트를 앞줄로, 나머지는 그 아래 칸 줄로.
// list: [{ address, tab, status }] → { leads: Set<address>, under: Map<leadAddress, agent[]> }
export function splitByTab(list, statusOf = (a) => a.status) {
  const byTab = new Map();
  for (const a of list) {
    if (!byTab.has(a.tab)) byTab.set(a.tab, []);
    byTab.get(a.tab).push(a);
  }
  const leads = new Set();
  const under = new Map();
  for (const members of byTab.values()) {
    const sorted = [...members].sort((x, y) => rankOf(statusOf(y)) - rankOf(statusOf(x)));
    leads.add(sorted[0].address);
    if (sorted.length > 1) under.set(sorted[0].address, sorted.slice(1));
  }
  return { leads, under };
}

// 폴더에서 저장소 · 워크트리 이름. 워크트리 폴더(…/repo/.claude/worktrees/x, …/worktrees/repo/x)는 원래 저장소 아래로.
export function projectOf(cwd, branch, home) {
  if (!cwd) return { repo: "폴더 모름", tree: "" };
  let p = String(cwd).replace(/\/+$/, "");
  const wt = p.match(/^(.*?)\/\.claude\/worktrees\/([^/]+)/) || p.match(/^(.*?)\/worktrees\/[^/]+\/([^/]+)/);
  if (wt) return { repo: wt[1].split("/").pop() || wt[1], tree: wt[2] };
  if (home && (p === home)) return { repo: "~", tree: branch || "" };
  return { repo: p.split("/").pop() || p, tree: branch && !/^(main|master|HEAD)$/.test(branch) ? branch : "" };
}

// 저장소 묶음 순서: 급한 세션이 든 저장소가 위.
export function groupByProject(list, keyOf, statusOf = (a) => a.status) {
  const groups = new Map();
  for (const a of list) {
    const { repo } = keyOf(a);
    if (!groups.has(repo)) groups.set(repo, []);
    groups.get(repo).push(a);
  }
  const top = (ms) => Math.max(...ms.map((a) => rankOf(statusOf(a))));
  return [...groups.entries()]
    .map(([repo, members]) => ({ repo, members: [...members].sort((x, y) => rankOf(statusOf(y)) - rankOf(statusOf(x))) }))
    .sort((x, y) => top(y.members) - top(x.members) || x.repo.localeCompare(y.repo));
}

// 스페이스를 바쁜 순으로: 지금 순서(ids) → 바라는 순서로 가는 space.move 목록. 같은 급이면 원래 순서 유지.
export function spaceMoves(ids, rankBySpace) {
  const want = [...ids].map((id, i) => ({ id, i, r: rankBySpace.get(id) ?? 0 }))
    .sort((x, y) => y.r - x.r || x.i - y.i).map((x) => x.id);
  const cur = [...ids];
  const moves = [];
  for (let i = 0; i < want.length; i++) {
    if (cur[i] === want[i]) continue;
    const from = cur.indexOf(want[i]);
    cur.splice(from, 1);
    cur.splice(i, 0, want[i]);
    moves.push({ id: want[i], index: i });
  }
  return moves;
}

// 줄 툴팁: 폴더 · 브랜치 · 컨텍스트 · 탭 이름 출처.
export function tipText({ cwd, branch, ctx, ctxTokens, source, home }) {
  const lines = [];
  if (cwd) lines.push(`폴더 ${home && cwd.startsWith(home) ? "~" + cwd.slice(home.length) : cwd}${branch && branch !== "HEAD" ? ` · 브랜치 ${branch}` : ""}`);
  if (typeof ctx === "number") lines.push(`컨텍스트 ${ctx}%${ctxTokens ? ` (${Math.round(ctxTokens / 1000)}k)` : ""}`);
  if (source) lines.push(source);
  return lines.join("\n");
}

// 최근순: 바뀐 시각이 최근인 것이 위(기다리는 중도 섞는다 — 묶음 없이 시간만).
export function byRecent(list, atOf) {
  return [...list].sort((x, y) => atOf(y) - atOf(x));
}
