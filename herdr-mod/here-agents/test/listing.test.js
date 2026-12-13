import { test } from "node:test";
import assert from "node:assert/strict";
import { recordKids, dimLevel, ctxLevel, splitByTab, projectOf, groupByProject, spaceMoves, tipText, byRecent } from "../listing.js";
import { shortName, ticketOf, shellLabel, textWidth, planTabNames, resetAll, nameSource } from "../tabnames.js";

test("records: 일하는 · 막힌 서브에이전트만, 순서 유지", () => {
  const t = { records: { a: { state: "working", title: "찾기" }, b: { state: "done", title: "끝" }, c: { state: "blocked", title: "허락" } } };
  assert.deepEqual(recordKids(t), [{ id: "a", name: "찾기", status: "working" }, { id: "c", name: "허락", status: "blocked" }]);
  assert.deepEqual(recordKids({}), []);
  assert.deepEqual(recordKids(null), []);
});

test("흐림: 대기 · 완료만 15분 · 2시간 단계, 보고 있으면 그대로", () => {
  assert.equal(dimLevel("idle", 10 * 60000, false), 1);
  assert.equal(dimLevel("idle", 20 * 60000, false), 0.75);
  assert.equal(dimLevel("done", 3 * 3600000, false), 0.5);
  assert.equal(dimLevel("idle", 3 * 3600000, true), 1);
  assert.equal(dimLevel("working", 3 * 3600000, false), 1);
});

test("컨텍스트: 50 미만 숨김, 80 이상 위험", () => {
  assert.equal(ctxLevel(42), null);
  assert.equal(ctxLevel(50), "warn");
  assert.equal(ctxLevel(84), "hot");
  assert.equal(ctxLevel(undefined), null);
});

test("분할 칸: 탭마다 가장 급한 것이 앞줄", () => {
  const list = [{ address: "t1", tab: "x", status: "idle" }, { address: "t2", tab: "x", status: "blocked" }, { address: "t3", tab: "y", status: "working" }];
  const { leads, under } = splitByTab(list);
  assert.deepEqual([...leads].sort(), ["t2", "t3"]);
  assert.deepEqual(under.get("t2").map((a) => a.address), ["t1"]);
});

test("저장소 · 워크트리 이름", () => {
  assert.deepEqual(projectOf("/Users/me/.where-was-i/.claude/worktrees/agent-1"), { repo: ".where-was-i", tree: "agent-1" });
  assert.deepEqual(projectOf("/Users/me/Documents/diiver/api", "feat/B-1"), { repo: "api", tree: "feat/B-1" });
  assert.deepEqual(projectOf("/Users/me", "main", "/Users/me"), { repo: "~", tree: "main" });
  assert.equal(projectOf(null).repo, "폴더 모름");
});

test("저장소 묶음: 급한 것이 든 저장소가 위", () => {
  const list = [{ address: "1", cwd: "/a/x", status: "idle" }, { address: "2", cwd: "/a/y", status: "blocked" }];
  const g = groupByProject(list, (a) => projectOf(a.cwd));
  assert.deepEqual(g.map((x) => x.repo), ["y", "x"]);
});

test("스페이스 순서: 바쁜 순으로 옮기는 목록, 같으면 그대로", () => {
  const rank = new Map([["b", 4], ["c", 3]]);
  assert.deepEqual(spaceMoves(["a", "b", "c"], rank), [{ id: "b", index: 0 }, { id: "c", index: 1 }]);
  assert.deepEqual(spaceMoves(["b", "c", "a"], rank), []);
});

test("툴팁 · 최근순", () => {
  assert.equal(tipText({ cwd: "/Users/me/x", branch: "feat/a", ctx: 60, ctxTokens: 120000, source: "탭 이름: …", home: "/Users/me" }), "폴더 ~/x · 브랜치 feat/a\n컨텍스트 60% (120k)\n탭 이름: …");
  assert.deepEqual(byRecent([{ a: 1 }, { a: 3 }], (x) => x.a).map((x) => x.a), [3, 1]);
});

test("탭 이름: 폭 · 티켓 · 쉘 별칭", () => {
  assert.equal(textWidth("ab한"), 4);
  assert.equal(shortName("짧은 이름"), "짧은 이름");
  assert.ok(textWidth(shortName("회사 · 다이버 API · B-596 · 파트너 계정 인수인계 화면 수정", 24)) <= 36);
  assert.equal(ticketOf("feat/B-596-partner"), "B-596");
  assert.equal(ticketOf("main"), null);
  assert.equal(shellLabel("npm run dev"), "dev 서버");
  assert.equal(shellLabel("~/code"), null);
  assert.equal(shellLabel("python3 build.py --fast"), "python3 build.py");
});

test("탭 이름: 상태 끄기 · 티켓 · 쉘 탭 · 되돌리기 · 출처", () => {
  const tabs = [{ id: "a", name: "", named: false }, { id: "b", name: "", named: false }];
  const agents = [{ address: "t1", tab: "a", status: "idle", app: "claude-code" }];
  const opts = { status: false, ticket: true, shorten: true, max: 24, shellCmd: true, alias: true,
    panes: [{ tab: "a", terminal: "t1", branch: "fix/ABC-9" }, { tab: "b", terminal: "t2", title: "npm test", program: { agent: false } }] };
  assert.deepEqual(planTabNames(tabs, agents, { t1: { name: "개인 · 정리" } }, {}, opts),
    [{ id: "a", name: "ABC-9 · 개인 · 정리" }, { id: "b", name: "테스트" }]);
  assert.deepEqual(resetAll([{ id: "a", name: "x", named: true }, { id: "b", name: "y", named: true }], { a: "x", b: "z" }), [{ id: "a", name: "" }]);
  assert.match(nameSource({ id: "a", name: "x", named: true }, { a: "x" }), /Here 가 붙임/);
  assert.match(nameSource({ id: "a", name: "x", named: true }, {}), /직접 지은/);
});
