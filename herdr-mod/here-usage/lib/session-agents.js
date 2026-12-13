const agent = (mode, flags = {}) => ({ mode, name: null, offersPicker: false, tracksAccount: false, ...flags });

// herdr 가 받은 에이전트 이름(app) → 세션 도우미(helpers/session.sh)의 모드
export const SESSION_AGENTS = Object.freeze({
  "claude-code": agent("claude", { tracksAccount: true }),
  codex: agent("codex", { offersPicker: true }),
  opencode: agent("opencode", { name: "OpenCode" }),
  antigravity: agent("agy", { name: "Antigravity" }),
});

const BY_MODE = Object.fromEntries(Object.values(SESSION_AGENTS).map((a) => [a.mode, a]));

export const agentOfApp = (app) => (Object.hasOwn(SESSION_AGENTS, app ?? "") ? SESSION_AGENTS[app] : null);
export const agentOfMode = (mode) => (Object.hasOwn(BY_MODE, mode ?? "") ? BY_MODE[mode] : null);
export const showsModel = (mode) => Boolean(agentOfMode(mode)?.name);
export const isReadWithoutNumbers = (a) => a.tracksAccount;
