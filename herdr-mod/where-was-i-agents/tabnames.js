// where was i — 이름 없는 탭에 Claude 세션 상태 · 제목을 붙인다.
// herdr · gpui-kit 을 쓰지 않는 순수 함수라 node 로 그대로 시험한다.

const LABEL_BLOCKED = "? 허락 기다림 · ";
const LABEL_BUSY = "▶ 작업 중 · ";
const MAX_NAME = 24;

// 탭 이름에 붙일 세션 이름. 24자가 넘으면 … 로 자른다.
function labelName(name) {
  const s = Array.from(name || "-");  // 코드 포인트로 센다(이모지가 반으로 끊기지 않게)
  return s.length <= MAX_NAME ? s.join("") : s.slice(0, 23).join("") + "…";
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
 * info: { address: { name } }, ours: { tabId: 우리가 붙인 이름 }.
 * 사람이 붙인 이름(named true 이고 ours 와 다른 이름)은 건드리지 않는다.
 */
export function planTabNames(tabs, agents, info, ours) {
  info = info || {};
  ours = ours || {};

  // 한 탭에 Claude 에이전트가 여럿이면 가장 급한 것(blocked > working > 그 밖)을 고른다
  const urgent = new Map();
  for (const a of agents || []) {
    if (!isClaude(a, info)) continue;
    const rank = a.status === "blocked" ? 2 : a.status === "working" ? 1 : 0;
    const cur = urgent.get(a.tab);
    if (!cur || rank > cur.rank) {
      urgent.set(a.tab, { rank, name: labelName(info?.[a.address]?.name || a.title || "-") });
    }
  }

  const out = [];
  for (const tab of tabs || []) {
    const held = ours[tab.id];
    // 이름 없는 탭이거나, 지금 이름이 우리가 붙인 그대로일 때만 바꾼다
    const mine = !tab.named || held === tab.name;
    const top = urgent.get(tab.id);
    if (!top) {
      // Claude 에이전트가 없어진 탭도 우리가 붙인 이름이면 되돌린다
      if (held === tab.name) out.push({ id: tab.id, name: "" });
      continue;
    }
    if (!mine) continue;
    let want = null;
    if (top.rank >= 2) want = LABEL_BLOCKED + top.name;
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
