// main.js 를 가짜 herdr(stubs/host.mjs) 위에서 돌린다 — 기능 스위치가 그릴 때 · 읽을 때 정말로 읽히는지.
import "./stubs/hooks.mjs";
import { test } from "node:test";
import assert from "node:assert/strict";
import { fakeCx, host, nodeOf, resetHost, settle } from "./stubs/host.mjs";
import { claudeReply, read } from "./_util.js";

process.env.TZ = "UTC";
let clockMs = Date.UTC(2026, 11, 13, 12, 0, 0);
Date.now = () => clockMs;
const { default: HereUsage } = await import("../main.js");

const ok = (stdout) => ({ code: 0, stdout });
const codexReply = (used, extra = {}) => JSON.stringify({ id: 2, result: { rateLimits: { limitId: "codex", primary: { usedPercent: used, windowDurationMins: 300, resetsAt: Math.floor(clockMs / 1000) + 7200 }, secondary: null, planType: "plus", ...extra } } });
const AGY = "Gemini Models\tWeekly Limit Remaining\t84%\t2026-12-20T03:22:51Z\nGemini Models\tFive Hour Limit Remaining\t43%\t2026-12-13T16:12:36Z\nClaude and GPT models\tWeekly Limit Remaining\t0%\t2026-12-17T08:43:15Z\nClaude and GPT models\tFive Hour Limit Remaining\tdisabled\t\n";
const NO_ACCOUNTS = JSON.stringify({ claude: [], codex: [] });

function answering(over = {}) {
  const known = {
    "claude-usage.sh": () => ok(read("claude-get-usage.max.json")),
    "codex-limits.sh": () => ok(codexReply(20)),
    "agy-usage.sh": () => ok(AGY),
    "opencode-go.sh": () => ok(read("opencode-go-usage.json")),
    "accounts.py": () => ok(NO_ACCOUNTS),
    ...over,
  };
  return async (bin, args) => {
    if (bin === "hc") return ok("{}");
    const name = (args.find((a) => /\.(sh|py)$/.test(a)) ?? "").split("/").pop();
    return known[name] ? known[name](args) : { code: 1, stdout: "" };
  };
}

function start({ features = {}, over = {}, setup } = {}) {
  resetHost();
  host.shared["here.features"] = features;
  host.exec = answering(over);
  setup?.();
  const cx = fakeCx();
  const view = new HereUsage();
  view.init({}, cx);
  return { view, cx };
}

const helperCalls = (name) => host.execs.filter(([, args]) => args.some((a) => String(a).endsWith(name)));

function texts(node, out = []) {
  if (node == null) return out;
  if (typeof node === "string") out.push(node);
  else if (Array.isArray(node)) node.forEach((n) => texts(n, out));
  else if (typeof node === "object") {
    if (node.kind) out.push(`<${node.kind}>`);
    for (const [name, args] of node.calls ?? []) if (["child", "children", "trigger", "content"].includes(name)) texts(args, out);
  }
  return out;
}

const draw = (view, cx) => texts(nodeOf(view.render(cx)));

test("first render reads every tool once, the bar shows them under 「사용」, and helpers are not asked again before the interval", async () => {
  const { view, cx } = start();
  await settle(cx);
  for (const h of ["claude-usage.sh", "codex-limits.sh", "agy-usage.sh", "opencode-go.sh"]) assert.equal(helperCalls(h).length, 1, h);
  const t = draw(view, cx);
  assert.ok(t.includes("사용"), "prefix");
  assert.ok(t.includes("<HoverCard>"), "usage.panel on by default");
  assert.ok(t.includes("G") && t.includes("C/G"), "agy pools");
  assert.ok(t.includes("20%"), "codex");
  host.execs.length = 0;
  view.tick(cx, false);
  await settle(cx);
  assert.equal(host.execs.filter(([b]) => b === "sh").length, 0, "nothing is due yet");
});

test("usage.pct left: the prefix reads 남음 and numbers are what is left", async () => {
  const { view, cx } = start({ features: { "usage.pct": "left" } });
  await settle(cx);
  const t = draw(view, cx);
  assert.ok(t.includes("남음"));
  assert.ok(t.includes("80%"), "codex 20% used → 80% left");
});

test("usage.panel off: no popover, a click on the bar asks for a refresh", async () => {
  const { view, cx } = start({ features: { "usage.panel": false } });
  await settle(cx);
  const t = draw(view, cx);
  assert.equal(t.includes("<HoverCard>"), false);
  const content = host.ids.get("hu-content");
  assert.ok(content.handlers.on_click, "bar is clickable");
});

test("usage.refresh: 60 s by default, 30 s when chosen; agy waits 5 minutes either way", async () => {
  const { view, cx } = start({ features: { "usage.refresh": "30" } });
  await settle(cx);
  host.execs.length = 0;
  clockMs += 30 * 1000;
  view.tick(cx, false);
  await settle(cx);
  assert.equal(helperCalls("claude-usage.sh").length, 1, "claude after 30 s");
  assert.equal(helperCalls("agy-usage.sh").length, 0, "agy not yet");
  clockMs += 300 * 1000;
  view.tick(cx, false);
  await settle(cx);
  assert.equal(helperCalls("agy-usage.sh").length, 1, "agy after 5 minutes");

  const slow = start();
  await settle(slow.cx);
  host.execs.length = 0;
  clockMs += 30 * 1000;
  slow.view.tick(slow.cx, false);
  await settle(slow.cx);
  assert.equal(helperCalls("claude-usage.sh").length, 0, "default 60 s: not after 30 s");
});

test("usage.refresh: paused while the window is hidden, caught up when it shows again", async () => {
  const { view, cx } = start();
  await settle(cx);
  host.execs.length = 0;
  host.window = { visible: false };
  clockMs += 120 * 1000;
  view.tick(cx, false);
  await settle(cx);
  assert.equal(host.execs.length, 0, "nothing read while hidden");
  host.window = { visible: true };
  view.render(cx);
  await settle(cx);
  assert.equal(helperCalls("claude-usage.sh").length, 1, "read on the first render after it shows");
});

test("usage.alerts: crossing a line posts one notify, not again on the next read; off, none", async () => {
  const { view, cx } = start({ over: { "codex-limits.sh": () => ok(codexReply(85)) } });
  await settle(cx);
  const codexNotes = host.notes.filter((n) => n.title.startsWith("Codex"));
  assert.equal(codexNotes.length, 1);
  assert.match(codexNotes[0].title, /^Codex 5시간 — 남은 양 20% 아래$/);
  assert.equal(codexNotes[0].icon, "icons/codex.svg");
  clockMs += 61 * 1000;
  view.tick(cx, false);
  await settle(cx);
  assert.equal(host.notes.filter((n) => n.title.startsWith("Codex")).length, 1, "same line, same window: once");

  const off = start({ features: { "usage.alerts": false }, over: { "codex-limits.sh": () => ok(codexReply(85)) } });
  await settle(off.cx);
  assert.equal(helperCalls("codex-limits.sh").length, 1, "codex was read");
  assert.equal(host.notes.length, 0);
});

test("usage.multi_account: a trusted ~/.codex-2 is read with its folder and shown with its tag; off, never asked", async () => {
  const accounts = JSON.stringify({ claude: [{ dir: "/Users/x/.claude-2", name: "claude-2", trusted: false, reason: "same-account" }], codex: [{ dir: "/Users/x/.codex-2", name: "codex-2", trusted: true }] });
  const { view, cx } = start({ over: { "accounts.py": () => ok(accounts), "codex-limits.sh": (args) => ok(codexReply(args.includes("/Users/x/.codex-2") ? 3 : 20)) } });
  await settle(cx);
  const calls = helperCalls("codex-limits.sh").map(([, args]) => args.slice(1));
  assert.deepEqual(calls.sort(), [[], ["/Users/x/.codex-2"]].sort());
  assert.equal(helperCalls("claude-usage.sh").length, 1, "the untrusted Claude folder is not asked");
  const t = draw(view, cx);
  assert.ok(t.includes("2"), "codex-2 tag");
  assert.ok(t.includes("3%"));

  const off = start({ features: { "usage.multi_account": false }, over: { "accounts.py": () => ok(accounts) } });
  await settle(off.cx);
  assert.equal(helperCalls("accounts.py").length, 0);
  assert.equal(helperCalls("codex-limits.sh").length, 1, "only the main Codex account");
});

test("usage.multi_account: a second Claude account that answers with the main account's numbers is hidden and never alerts", async () => {
  const accounts = JSON.stringify({ claude: [{ dir: "/Users/x/.claude-2", name: "claude-2", trusted: true }], codex: [] });
  const hot = claudeReply({ five_hour: { utilization: 85, resets_at: new Date(clockMs + 7200000).toISOString() } });
  const { view, cx } = start({ over: { "accounts.py": () => ok(accounts), "claude-usage.sh": () => ok(hot) } });
  await settle(cx);
  assert.equal(helperCalls("claude-usage.sh").length, 2, "both folders asked");
  assert.deepEqual(host.notes.filter((n) => n.title.startsWith("Claude")).map((n) => n.title), ["Claude 5시간 — 남은 양 20% 아래"]);
  draw(view, cx);
  assert.ok(host.ids.has("hu-claude"));
  assert.equal(host.ids.has("hu-claude-2"), false);
});

test("usage.filter_open: only tools with an open pane are drawn on the bar", async () => {
  const { view, cx } = start({ features: { "usage.filter_open": true, "usage.panel": false }, setup: () => { host.panes = [{ app: "codex", program: { key: "codex" } }]; } });
  await settle(cx);
  draw(view, cx);
  assert.ok(host.ids.has("hu-codex"));
  assert.equal(host.ids.has("hu-claude"), false);
  assert.equal(helperCalls("claude-usage.sh").length, 0, "no bar and no panel: not read at all");
});

test("herdr-app check: nothing is run", async () => {
  const { view, cx } = start({ setup: () => { host.checking = true; } });
  await settle(cx);
  draw(view, cx);
  await settle(cx);
  assert.equal(host.execs.length, 0);
});
