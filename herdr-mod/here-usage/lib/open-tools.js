// usage.filter_open — 지금 열린 칸에서 도는 도구만 줄에. panes() · agents() 의 app(에이전트가 알린 이름)과
// program.key(herdr 프로그램 표)를 도구 이름으로 바꾼다. 계정이 여럿이어도 도구는 하나(claude · codex …).
export function toolOf(name) {
  const k = String(name ?? "").toLowerCase();
  if (!k) return null;
  if (k.includes("claude")) return "claude";
  if (k.includes("codex")) return "codex";
  if (k.includes("antigravity") || k === "agy") return "agy";
  if (k.includes("opencode")) return "opencode-go";
  return null;
}

export function openTools(paneList, agentList) {
  const open = new Set();
  for (const x of [...(paneList ?? []), ...(agentList ?? [])]) {
    for (const name of [x?.app, x?.program?.key]) {
      const tool = toolOf(name);
      if (tool) open.add(tool);
    }
  }
  return open;
}

export const toolIdOf = (p) => p.tool ?? p.id;
