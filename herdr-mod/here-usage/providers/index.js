// 이 맥에서 쓰는 도구 넷: Claude Code, Codex, Antigravity(agy), OpenCode Go.
// 계정 여러 개(usage.multi_account)가 켜져 있고 믿을 수 있는 두 번째 계정이 있으면 그 도구 바로 뒤에 넣는다.
import claude, { claudeAccount } from "./claude.js";
import codex, { codexAccount } from "./codex.js";
import agy from "./agy.js";
import opencodeGo from "./opencode-go.js";
import { MAIN_ACCOUNT, accountTag, trustedOf } from "../lib/accounts.js";

export const PROVIDERS = [claude, codex, agy, opencodeGo];

const MAKERS = { claude: claudeAccount, codex: codexAccount };

function withAccounts(base, tool, accounts) {
  const extra = trustedOf(accounts, tool);
  if (!extra.length) return [base];
  const made = extra.map((r, i) => MAKERS[tool]({ id: `${tool}-${accountTag(r.name) ?? i + 2}`, configDir: r.dir, account: r.name, tag: accountTag(r.name) ?? String(i + 2) }));
  return [{ ...base, account: MAIN_ACCOUNT }, ...made];
}

export function providersFor(accounts, opts = {}) {
  if (opts.multiAccount === false || !accounts) return PROVIDERS;
  return [
    ...withAccounts(claude, "claude", accounts),
    ...withAccounts(codex, "codex", accounts),
    agy,
    opencodeGo,
  ];
}

const claudesOf = (providers) => providers.filter((p) => p.tool === "claude");

export const marksActiveAccount = (providers) => claudesOf(providers).length >= 2;

// session.sh 가 세션을 찾은 Claude 폴더 순번(1 = 기본) → 그 계정의 제공자 id
export function activeAccountId(providers, place, dirs) {
  if (!marksActiveAccount(providers) || !Number.isInteger(place)) return null;
  const dir = dirs?.[place - 1];
  if (place === 1) return "claude";
  return claudesOf(providers).find((p) => p.configDir === dir)?.id ?? null;
}
