import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { session } from "./_helpers.js";

const OWN = "9e53aaf2-0000-4000-8000-000000000001";
const OTHER = "9e53aaf2-0000-4000-8000-000000000002";
const PRIVATE = "private conversation text";

const step = (i, source, type, extra = {}) => ({ step_index: i, source, type, status: "DONE", created_at: "2026-12-08T09:54:35Z", ...extra });
const said = (i) => step(i, "USER_EXPLICIT", "USER_INPUT", { content: PRIVATE });
const reply = (i, input, cached, model = "demo-model", extra = {}) =>
  step(i, "MODEL", "PLANNER_RESPONSE", { model, input_tokens: input, cache_read_tokens: cached, output_tokens: 7, thinking: PRIVATE, tool_calls: [], ...extra });
const STEPS = [
  said(0), reply(1, 1500, 0), step(2, "MODEL", "GENERIC", { content: PRIVATE }),
  step(3, "SYSTEM", "USER_INPUT", { content: PRIVATE }), said(4), reply(5, 600, 4400),
];

function agyHome(conversations) {
  const home = mkdtempSync(join(tmpdir(), "ul-agy-"));
  for (const [id, steps] of Object.entries(conversations)) {
    const logs = join(home, "brain", id, ".system_generated", "logs");
    mkdirSync(logs, { recursive: true });
    if (steps) writeFileSync(join(logs, "transcript.jsonl"), steps.map((s) => `${JSON.stringify(s)}\n`).join(""));
  }
  return home;
}

const openDirs = (home, ...ids) => ids.map((id) => join(home, "brain", id)).concat(join(home, "brain")).join("\n");
const runAgy = (home, open, env = {}) => session(["agy", "4242"], { HERDR_USAGE_AGY_HOME: home, HERDR_USAGE_PROC_OPEN_DIRS: open, ...env });
const noReading = (r) => assert.deepEqual([r.status, r.stdout], [1, ""]);

test("agy session: last reply's context with its cache, the person's messages, the model", () => {
  const home = agyHome({ [OWN]: STEPS });
  assert.equal(runAgy(home, openDirs(home, OWN)).stdout, "tokens=5000 calls=2 model=demo-model\n");
});

test("agy session: prints no conversation text", () => {
  const home = agyHome({ [OWN]: STEPS });
  assert.doesNotMatch(runAgy(home, openDirs(home, OWN)).stdout, /private|conversation/);
});

test("agy session: numbers, type and model only from the step's own fields, never nested or quoted ones", () => {
  const forged = { input_tokens: 999999, cache_read_tokens: 999999, model: "evil", type: "USER_INPUT", source: "USER_EXPLICIT" };
  const quoted = `"input_tokens":888888,"type":"PLANNER_RESPONSE"`;
  const steps = [
    said(0), { before: forged, ...reply(1, 1000, 2000, "demo-model", { tool_calls: [{ args: forged }] }) },
    step(2, "MODEL", "GENERIC", { content: quoted, nested: { ...forged, type: "PLANNER_RESPONSE" } }),
  ];
  const home = agyHome({ [OWN]: steps });
  const r = runAgy(home, openDirs(home, OWN));
  assert.equal(r.stdout, "tokens=3000 calls=1 model=demo-model\n");
  assert.doesNotMatch(r.stdout, /evil|999999|888888/);
});

test("agy session: a model id with other characters is dropped, numbers stay", () => {
  const home = agyHome({ [OWN]: [said(0), reply(1, 1234, 0, "bad id;rm")] });
  assert.equal(runAgy(home, openDirs(home, OWN)).stdout, "tokens=1234 calls=1\n");
});

test("agy session: the same conversation held open twice is one, not ambiguous", () => {
  const home = agyHome({ [OWN]: STEPS });
  assert.match(runAgy(home, `${openDirs(home, OWN)}\n${join(home, "brain", OWN)}`).stdout, /^tokens=5000 /);
});

test("agy session: two conversations held open → nothing, never a guess", () => {
  const home = agyHome({ [OWN]: STEPS, [OTHER]: [reply(0, 77, 0)] });
  noReading(runAgy(home, openDirs(home, OWN, OTHER)));
});

test("agy session: none held open → exit 1, never the newest folder", () => {
  const home = agyHome({ [OWN]: STEPS });
  noReading(runAgy(home, openDirs(home)));
  noReading(runAgy(home, ""));
});

test("agy session: the one held open has no log yet → nothing, not another conversation's", () => {
  const home = agyHome({ [OWN]: null, [OTHER]: STEPS });
  noReading(runAgy(home, openDirs(home, OWN)));
});

test("agy session: no replies yet → exit 1", () => {
  const home = agyHome({ [OWN]: [said(0)] });
  noReading(runAgy(home, openDirs(home, OWN)));
});

function lsofListing(home) {
  const bin = mkdtempSync(join(tmpdir(), "ul-bin-"));
  const listing = `p4242\nf15\nn${join(home, "brain", OWN)}\nf23\nn${join(home, "brain")}\n`;
  writeFileSync(join(bin, "lsof"), `#!/bin/sh\nprintf '%s' '${listing}'\nexit 1\n`, { mode: 0o755 });
  return bin;
}

test("agy session: the conversation folder lsof lists for the process is read, whatever lsof's status", () => {
  const home = agyHome({ [OWN]: STEPS });
  const env = { HERDR_USAGE_AGY_HOME: home, PATH: `${lsofListing(home)}:${process.env.PATH}` };
  assert.equal(session(["agy", "4242"], env).stdout, "tokens=5000 calls=2 model=demo-model\n");
});
