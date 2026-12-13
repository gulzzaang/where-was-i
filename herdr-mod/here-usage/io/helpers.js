import { appHome, exec, shared } from "herdr";
import { runSh } from "./sh.js";
import { KEY_BINDINGS, codexBinding, sessionReadResult } from "../lib/session-binding.js";
import { MOD } from "../lib/mod.js";
import { helperArgs } from "../lib/fetch-state.js";
import { agentOfApp, isReadWithoutNumbers } from "../lib/session-agents.js";
import { parseAccounts } from "../lib/accounts.js";

const SESSION_HELPER_DEADLINE_MS = 15 * 1000;
const PROVIDER_HELPER_DEADLINE_MS = 40 * 1000;
const NO_SESSION = { session: null, choices: null, manual: false };
const NO_ACCOUNTS = { claude: [], codex: [] };

const helperPath = (helper) => `${appHome()}/mods/${MOD}/${helper}`;
const folderName = (cwd) => (cwd ?? "").split("/").pop();

export function runProviderHelper(p) {
  return runSh([helperPath(p.helper), ...helperArgs(p)], { timeout: PROVIDER_HELPER_DEADLINE_MS });
}

// usage.multi_account — ~/.claude-* · ~/.codex-* 폴더를 찾고 믿을 수 있는 계정인지 가린다(helpers/accounts.py).
export async function discoverAccounts() {
  try {
    const r = await exec("python3", ["-I", helperPath("helpers/accounts.py")], { timeout: 10000 });
    return r.code === 0 ? parseAccounts(r.stdout) : NO_ACCOUNTS;
  } catch {
    return NO_ACCOUNTS;
  }
}

function bindingFor(agent, terminal, pid) {
  if (!agent.offersPicker) return null;
  return codexBinding(shared(KEY_BINDINGS), terminal, pid, shared("patchbay.chat.bindings"), shared("patchbay.sessions")?.boot);
}

export async function readTerminalSession(terminal, { claudeDirs = [], numbers = true } = {}) {
  try {
    const info = JSON.parse((await exec("hc", ["get", terminal])).stdout);
    const agent = agentOfApp(info.status?.app);
    const pid = info.foreground?.pid;
    if (!agent || !pid || (!numbers && !isReadWithoutNumbers(agent))) return NO_SESSION;
    const binding = bindingFor(agent, terminal, pid);
    const args = [helperPath("helpers/session.sh"), agent.mode, String(pid)];
    if (binding) args.push(binding.id, binding.identity);
    if (agent.tracksAccount) args.push(...claudeDirs);
    const result = await runSh(args, { timeout: SESSION_HELPER_DEADLINE_MS });
    return sessionReadResult(result, agent.mode, binding, pid, folderName(info.cwd));
  } catch {
    return NO_SESSION;
  }
}
