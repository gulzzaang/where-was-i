// usage.session_ctx — 지금 포커스된 터미널의 에이전트 세션: 컨텍스트 %, 호출 수, 압축 수, (켜져 있으면) 캐시 · 비용.
import { level, tokens, usd } from "./format.js";
import { isOnBar } from "./prefs.js";
import { SESSION_AGENTS, agentOfMode, showsModel } from "./session-agents.js";
import { cacheCost, parseUses } from "./cost.js";

export const AGENT_NAMES = Object.fromEntries(Object.values(SESSION_AGENTS).filter((a) => a.name).map((a) => [a.mode, a.name]));
const MODEL_ID = /^[A-Za-z0-9._:/-]+$/;

export function parseSession(text, app) {
  const f = Object.fromEntries((text ?? "").trim().split(/\s+/).map((kv) => {
    const i = kv.indexOf("=");
    return i < 0 ? [kv, ""] : [kv.slice(0, i), kv.slice(i + 1)];
  }));
  const n = (k) => (/^\d+$/.test(f[k] ?? "") ? Number(f[k]) : null);
  if (!n("tokens")) return null;
  const model = showsModel(app) ? { model: MODEL_ID.test(f.model ?? "") ? f.model : null } : {};
  const uses = parseUses(f.use);
  const counts = n("in") != null ? { input: n("in"), cached: n("cached") ?? 0, output: n("out") ?? 0 } : {};
  return {
    app,
    tokens: n("tokens"),
    window: n("window") || null,
    calls: n("calls") ?? 0,
    compactions: n("compactions"),
    last: f.lastTrigger ? { trigger: f.lastTrigger, pre: n("lastPre"), post: n("lastPost") } : null,
    ...model,
    ...(uses.length ? { uses } : {}),
    ...counts,
  };
}

const percent = (s) => Math.round((s.tokens / s.window) * 100);

function context(s) {
  if (!s.window) return { text: tokens(s.tokens), detail: null, fill: null, level: "ok" };
  const p = percent(s);
  return { text: `${p}%`, detail: `${tokens(s.tokens)} / ${tokens(s.window)}`, fill: Math.min(1, s.tokens / s.window), level: level(p) };
}

function who(s) {
  const name = agentOfMode(s.app)?.name ?? null;
  return name && s.model ? `${name} · ${s.model}` : name;
}

function cacheLine(s) {
  const c = cacheCost(s);
  if (!c) return null;
  const parts = [];
  if (c.hit != null) parts.push(`캐시 적중 ${Math.round(c.hit * 100)}%`);
  if (c.usd != null) parts.push(`추정 ${usd(c.usd)}${c.partial ? "+" : ""}`);
  parts.push(`입력 ${tokens(c.input)} · 출력 ${tokens(c.output)}`);
  return parts.join(" · ");
}

export function sessionView(s, title, opts = {}) {
  if (!s) return null;
  return {
    title,
    who: who(s),
    context: context(s),
    calls: `호출 ${s.calls}번`,
    compactions: s.compactions != null ? `압축 ${s.compactions}번` : null,
    last: s.last ? `마지막 압축: ${s.last.trigger}, ${tokens(s.last.pre)} → ${tokens(s.last.post)}` : null,
    cache: opts.cacheCost === false ? null : cacheLine(s),
  };
}

export function sessionOnBar(s, prefs) {
  if (!s) return [];
  const c = context(s);
  return [
    { id: "context", label: "ctx", icon: null, text: c.text, fill: c.fill, level: c.level },
    { id: "calls", label: null, icon: "calls", text: String(s.calls), fill: null, level: "ok" },
    s.compactions != null ? { id: "compactions", label: null, icon: "compactions", text: String(s.compactions), fill: null, level: "ok" } : null,
  ].filter((n) => n && isOnBar(prefs, n.id));
}
