// Here — 이름 없는 탭에 Claude 세션 상태 · 제목을 붙인다.
// herdr · gpui-kit 을 쓰지 않는 순수 함수라 node 로 그대로 시험한다.
// 12-13: 설정 판 스위치(opts)로 상태 머리 · 티켓 키 · 낱말 경계 줄이기 · 쉘 명령 탭 이름 · 별칭을 고른다.
// opts 를 안 주면 예전 동작 그대로.

const LABEL_BLOCKED = "? 허락 기다림 · ";
const LABEL_BUSY = "▶ 작업 중 · ";
const MAX_NAME = 24;
const SEP = " · ";

// 탭 이름에 붙일 세션 이름. 24자가 넘으면 … 로 자른다.
function labelName(name) {
  const s = Array.from(name || "-");  // 코드 포인트로 센다(이모지가 반으로 끊기지 않게)
  return s.length <= MAX_NAME ? s.join("") : s.slice(0, 23).join("") + "…";
}

// 화면에서 차지하는 폭: 한글 · 한자 · 전각은 2, 나머지는 1.
export function textWidth(s) {
  let w = 0;
  for (const ch of Array.from(s || "")) {
    const c = ch.codePointAt(0);
    w += (c >= 0x1100 && c <= 0x115f) || (c >= 0x2e80 && c <= 0xa4cf) || (c >= 0xac00 && c <= 0xd7a3) ||
      (c >= 0xf900 && c <= 0xfaff) || (c >= 0xfe30 && c <= 0xfe4f) || (c >= 0xff00 && c <= 0xff60) || (c >= 0xffe0 && c <= 0xffe6) ? 2 : 1;
  }
  return w;
}

// 폭 기준으로 줄인다. max 는 코드 포인트 수로 받은 예전 설정값을 폭으로 두 배 해서 쓴다(한글 24자 ≈ 폭 48 이 길어서 1.5배).
// 「회사 · 분류 · 티켓 · 요약」은 앞 분류를 남기고 요약 쪽 낱말 경계에서 자른다.
export function shortName(name, max = MAX_NAME) {
  const limit = Math.round(max * 1.5);
  const s = name || "-";
  if (textWidth(s) <= limit) return s;
  const parts = s.split(SEP);
  // 뒤쪽 조각을 빼 가며 맞춘다(첫 조각 하나는 남긴다)
  while (parts.length > 1 && textWidth(parts.join(SEP) + "…") > limit) {
    const last = parts.pop();
    // 마지막 조각을 통째로 빼기 전에 낱말 경계에서 잘라 넣어 본다
    const words = last.split(/\s+/);
    while (words.length > 1) {
      words.pop();
      const cand = [...parts, words.join(" ")].join(SEP) + "…";
      if (textWidth(cand) <= limit) return cand;
    }
  }
  const joined = parts.join(SEP);
  if (textWidth(joined) <= limit) return joined + (parts.length < s.split(SEP).length ? "…" : "");
  let out = "";
  for (const ch of Array.from(joined)) {
    if (textWidth(out + ch + "…") > limit) break;
    out += ch;
  }
  return out + "…";
}

// 브랜치에서 티켓 키(B-596, ABC-12)를 뽑는다. 기본 브랜치 · HEAD 는 없음.
export function ticketOf(branch) {
  if (!branch || /^(main|master|develop|dev|HEAD|trunk)$/.test(branch)) return null;
  const m = branch.match(/(?:^|[/_-])([A-Za-z][A-Za-z0-9]{0,9}-\d{1,6})(?=$|[/_-])/);
  return m ? m[1].toUpperCase() : null;
}

// 쉘 명령 별칭 — 자주 띄워 두는 것만 짧게. 나머지는 명령 그대로(앞 낱말 두 개).
const ALIASES = [
  [/^(npm|pnpm|yarn|bun) (run )?dev\b/, "dev 서버"],
  [/^(npm|pnpm|yarn|bun) (run )?(start|serve)\b/, "서버"],
  [/^(npm|pnpm|yarn|bun) (run )?(test|vitest|jest)\b|^(npx )?(vitest|jest)\b/, "테스트"],
  [/^(npm|pnpm|yarn|bun) (run )?build\b/, "빌드"],
  [/^(\.\/)?gradlew? .*\b(test)\b/, "gradle 테스트"],
  [/^(\.\/)?gradlew?\b/, "gradle"],
  [/^python3? -m (http\.server|uvicorn)|^uvicorn\b|^flask run\b/, "웹 서버"],
  [/^(n?vim|vi|nano|hx)\b/, "편집"],
  [/^(tail -f|less \+F)\b/, "로그"],
  [/^docker( compose)? (up|logs)\b/, "docker"],
  [/^ssh\b/, "ssh"],
];

// 쉘 탭에 보일 명령 이름. 제목이 경로 · 쉘 이름 · 비어 있으면 null(자동 이름으로).
export function shellLabel(title, alias = true) {
  const t = (title || "").replace(/^[^\p{L}\p{N}./~]+/u, "").trim();
  if (!t || /^[~/]/.test(t) || /^(zsh|bash|fish|sh|-zsh|login)$/.test(t) || /^[\w.-]+@[\w.-]+/.test(t)) return null;
  if (alias) for (const [re, name] of ALIASES) if (re.test(t)) return name;
  const words = t.split(/\s+/).slice(0, 2).join(" ");
  return words.length > 20 ? words.slice(0, 19) + "…" : words;
}

// 이 탭의 Claude 에이전트인가. app 이 없으면 세션 이름을 읽은(address 가 info 에 있는) 것만.
function isClaude(agent, info) {
  if (agent.app === "claude-code") return true;
  return !agent.app && Boolean(info?.[agent.address]);
}

/**
 * 탭마다 바꿀 이름을 고른다. [{ id, name }] — 지금 이름과 같으면 넣지 않는다.
 *
 * tabs: [{ id, name, named }], agents: [{ address, tab, status, app, title }],
 * info: { address: { name, branch } }, ours: { tabId: 우리가 붙인 이름 }.
 * opts(없으면 예전 동작): { status, ticket, shorten, max, shellCmd, alias, panes: [{ tab, terminal, title, program, branch }] }
 * 사람이 붙인 이름(named true 이고 ours 와 다른 이름)은 건드리지 않는다.
 */
export function planTabNames(tabs, agents, info, ours, opts) {
  info = info || {};
  ours = ours || {};
  const o = opts || null;
  const status = o ? o.status !== false : true;
  const max = o && o.max ? Number(o.max) || MAX_NAME : MAX_NAME;
  const fit = (name) => (o && o.shorten ? shortName(name, max) : labelName(name));
  const branchOf = (a) => {
    const p = (o?.panes || []).find((x) => x.terminal === a.address);
    return p?.branch || info?.[a.address]?.branch || null;
  };
  const withTicket = (name, a) => {
    if (!o || !o.ticket) return name;
    const key = ticketOf(branchOf(a));
    return key && !name.toUpperCase().includes(key) ? `${key}${SEP}${name}` : name;
  };

  // 한 탭에 Claude 에이전트가 여럿이면 가장 급한 것(blocked > working > 그 밖)을 고른다
  const urgent = new Map();
  for (const a of agents || []) {
    if (!isClaude(a, info)) continue;
    const rank = a.status === "blocked" ? 2 : a.status === "working" ? 1 : 0;
    const cur = urgent.get(a.tab);
    if (!cur || rank > cur.rank) {
      urgent.set(a.tab, { rank, name: fit(withTicket(info?.[a.address]?.name || a.title || "-", a)) });
    }
  }
  // 에이전트가 없는 탭의 지금 명령(쉘 제목)
  const shellNames = new Map();
  if (o && o.shellCmd) {
    const agentTabs = new Set((agents || []).map((a) => a.tab));
    for (const p of o.panes || []) {
      if (agentTabs.has(p.tab) || shellNames.has(p.tab) || !p.terminal) continue;
      if (p.program && p.program.agent) continue;
      const label = shellLabel(p.title, o.alias !== false);
      if (label) shellNames.set(p.tab, label);
    }
  }

  const out = [];
  for (const tab of tabs || []) {
    const held = ours[tab.id];
    // 이름 없는 탭이거나, 지금 이름이 우리가 붙인 그대로일 때만 바꾼다
    const mine = !tab.named || held === tab.name;
    const top = urgent.get(tab.id);
    if (!top) {
      const sh = shellNames.get(tab.id);
      if (sh && mine) {
        if (sh !== tab.name) out.push({ id: tab.id, name: sh });
        continue;
      }
      // Claude 에이전트가 없어진 탭도 우리가 붙인 이름이면 되돌린다
      if (held === tab.name) out.push({ id: tab.id, name: "" });
      continue;
    }
    if (!mine) continue;
    let want = null;
    if (!status) want = top.name;
    else if (top.rank >= 2) want = LABEL_BLOCKED + top.name;
    else if (top.rank === 1) want = LABEL_BUSY + top.name;
    else if (held !== undefined) want = "";  // 쉬는 탭은 우리가 붙였을 때만 되돌린다
    if (want !== null && want !== tab.name) out.push({ id: tab.id, name: want });
  }
  return out;
}

/**
 * 바뀐 이름을 반영한 새 ours. changes 의 name 이 "" 면 빼고, 아니면 넣는다.
 * 사람이 이름을 바꿔 더는 우리 것이 아닌 id, tabs 에 없는 id 도 뺀다.
 */
export function nextOurs(ours, tabs, changes) {
  const out = { ...(ours || {}) };
  const byId = new Map((tabs || []).map((tab) => [tab.id, tab]));
  for (const id of Object.keys(out)) {
    const tab = byId.get(id);
    if (!tab || (tab.named && tab.name !== out[id])) delete out[id];
  }
  for (const c of changes || []) {
    if (c.name === "") delete out[c.id];
    else out[c.id] = c.name;
  }
  return out;
}

/** 우리가 붙인 탭 이름을 모두 자동으로 되돌리는 변경 목록(설정 판 · 명령 「자동 이름으로」). */
export function resetAll(tabs, ours) {
  return (tabs || []).filter((t) => ours && ours[t.id] !== undefined && ours[t.id] === t.name).map((t) => ({ id: t.id, name: "" }));
}

/** 탭 이름이 어디서 왔는지 한 줄(목록 툴팁). */
export function nameSource(tab, ours) {
  if (!tab) return "";
  if (!tab.named) return "탭 이름: Herdr 자동(프로그램 · 제목)";
  if (ours && ours[tab.id] === tab.name) return "탭 이름: Here 가 붙임(세션 제목 · 상태) · 바꾸면 그대로 둠";
  return "탭 이름: 직접 지은 이름 · Here 가 건드리지 않음";
}
