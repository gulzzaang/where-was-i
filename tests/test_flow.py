"""flow 명령 · 컨텍스트 % — 지시별 토큰(message.id 한 번) · 도구 에러 · 서브에이전트 짝 · 끼어든 말 · 순서 · limit · 200k/1M."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import flow  # noqa: E402
import pmap  # noqa: E402


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _user(text, ts, **kw):
    d = {"type": "user", "message": {"role": "user", "content": text}, "timestamp": ts,
         "cwd": "/w/repo", "gitBranch": "feat/x", "isSidechain": False}
    d.update(kw)
    return d


def _asst(mid, ts, blocks, out=0, inp=0, cread=0, ccreate=0, model="claude-opus-5-5", side=False):
    return {"type": "assistant", "timestamp": ts, "isSidechain": side, "cwd": "/w/repo", "gitBranch": "feat/x",
            "message": {"id": mid, "role": "assistant", "model": model, "content": blocks,
                        "usage": {"input_tokens": inp, "cache_read_input_tokens": cread,
                                  "cache_creation_input_tokens": ccreate, "output_tokens": out}}}


def _result(tid, ts, text="ok", err=False, side=False):
    b = {"type": "tool_result", "tool_use_id": tid, "content": text}
    if err:
        b["is_error"] = True
    return {"type": "user", "timestamp": ts, "isSidechain": side,
            "message": {"role": "user", "content": [b]}}


def _tool(tid, name, inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


MAIN = [
    {"type": "permission-mode", "permissionMode": "default", "sessionId": "s1"},
    {"type": "custom-title", "customTitle": "흐름 시험", "sessionId": "s1"},
    _user("첫 지시입니다\n둘째 줄", "2026-12-13T01:00:00.000Z", permissionMode="default"),
    # 같은 message.id 가 블록마다 한 줄씩 — usage 가 되풀이된다(가장 큰 값 하나만 센다)
    _asst("m1", "2026-12-13T01:00:05.000Z", [{"type": "text", "text": "먼저 봅니다"}], out=10),
    _asst("m1", "2026-12-13T01:00:06.000Z", [_tool("t1", "Bash", {"command": "false", "description": "실패하는 명령"})], out=50),
    _result("t1", "2026-12-13T01:00:07.000Z", "exit 1", err=True),
    _asst("m2", "2026-12-13T01:00:10.000Z", [_tool("t2", "Edit", {"file_path": "/w/repo/a.py", "old_string": "a", "new_string": "b"})], out=20),
    _result("t2", "2026-12-13T01:00:11.000Z"),
    _asst("m3", "2026-12-13T01:00:20.000Z", [_tool("t3", "Agent", {"description": "조사 도우미", "subagent_type": "Explore", "prompt": "찾아"})], out=5),
    {"type": "attachment", "timestamp": "2026-12-13T01:00:30.000Z", "isSidechain": False,
     "attachment": {"type": "queued_command", "prompt": "중간에 친 말", "origin": {"kind": "human"},
                    "timestamp": "2026-12-13T01:00:30.000Z"}},
    {"type": "attachment", "timestamp": "2026-12-13T01:00:31.000Z", "isSidechain": False,
     "attachment": {"type": "queued_command", "prompt": "<task-notification>\n<task-id>x</task-id>\n</task-notification>",
                    "origin": {"kind": "human"}}},
    _result("t3", "2026-12-13T01:02:00.000Z", "보고: 다 찾았다"),
    _asst("m4", "2026-12-13T01:02:03.000Z", [{"type": "text", "text": "끝났습니다."}], out=30,
          inp=1000, cread=150000, ccreate=1000),
    {"type": "system", "subtype": "turn_duration", "durationMs": 125000, "timestamp": "2026-12-13T01:02:05.000Z",
     "isSidechain": False},
    {"type": "permission-mode", "permissionMode": "auto", "sessionId": "s1"},
    _user("두 번째 지시", "2026-12-13T01:10:00.000Z", permissionMode="auto"),
    _asst("m5", "2026-12-13T01:10:04.000Z", [_tool("t5", "Read", {"file_path": "/w/repo/b.py"})], out=7,
          inp=10, cread=100, ccreate=0),
]

SUB = [
    _user("찾아", "2026-12-13T01:01:00.000Z", isSidechain=True, agentId="abc"),
    _asst("s1", "2026-12-13T01:01:10.000Z", [_tool("g1", "Grep", {"pattern": "x"})], out=11, side=True),
    _result("g1", "2026-12-13T01:01:11.000Z", "no", err=True, side=True),
    _asst("s1", "2026-12-13T01:01:12.000Z", [{"type": "text", "text": "더 본다"}], out=15, side=True),
    _asst("s2", "2026-12-13T01:01:40.000Z", [{"type": "text", "text": "보고"}], out=9, side=True),
]


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wwi-flow-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.cache = self.tmp / "cache"
        self.tr = self.tmp / "proj" / "s1.jsonl"
        _write_jsonl(self.tr, MAIN)
        sub = self.tmp / "proj" / "s1" / "subagents"
        _write_jsonl(sub / "agent-abc.jsonl", SUB)
        (sub / "agent-abc.meta.json").write_text(json.dumps(
            {"agentType": "Explore", "description": "조사 도우미", "toolUseId": "t3", "finished": True}), encoding="utf-8")

    def run_flow(self, **kw):
        args = dict(cache_dir=str(self.cache), sid="s1", live="", alive=False, limit=30, home=str(self.home))
        args.update(kw)
        return flow.build_flow(str(self.tr), **args)

    def test_newest_first_and_limit(self):
        r = self.run_flow()
        self.assertEqual(r["total_prompts"], 2)
        self.assertEqual([p["idx"] for p in r["prompts"]], [2, 1])
        self.assertEqual(r["prompts"][1]["said"], "첫 지시입니다")
        self.assertEqual(r["prompts"][1]["at"], "10:00")  # KST
        r1 = self.run_flow(limit=1)
        self.assertEqual(len(r1["prompts"]), 1)
        self.assertEqual(r1["prompts"][0]["idx"], 2)
        self.assertEqual(r1["total_prompts"], 2)
        self.assertEqual(r["name"], "흐름 시험")

    def test_out_tokens_dedupe_by_message_id(self):
        p1 = self.run_flow()["prompts"][1]
        # m1 은 max(10, 50) = 50 한 번만, + m2 20 + m3 5 + m4 30
        self.assertEqual(p1["out_tokens"], 105)

    def test_tool_counts_errors_files_commands(self):
        r = self.run_flow()
        p1 = r["prompts"][1]
        self.assertEqual(p1["tools"]["Bash"], {"n": 1, "err": 1})
        self.assertEqual(p1["tools"]["Edit"], {"n": 1, "err": 0})
        self.assertEqual(p1["commands"], 1)
        self.assertEqual(p1["files"], {"n": 1, "names": ["a.py"]})
        bash_ev = [e for e in r["events"] if e["kind"] == "tool" and e["label"].startswith("Bash")]
        self.assertTrue(bash_ev and bash_ev[0].get("err"))
        self.assertEqual(p1["reply"], "끝났습니다.")

    def test_subagent_matched_by_tool_use_id(self):
        p1 = self.run_flow()["prompts"][1]
        self.assertEqual(len(p1["subagents"]), 1)
        sa = p1["subagents"][0]
        self.assertEqual(sa["id"], "t3")
        self.assertEqual(sa["agent_id"], "abc")
        self.assertEqual(sa["name"], "조사 도우미")
        self.assertEqual(sa["type"], "Explore")
        self.assertEqual(sa["model"], "claude-opus-5-5")
        self.assertEqual(sa["out_tokens"], 15 + 9)  # s1 은 max(11, 15)
        self.assertEqual(sa["tools"], {"Grep": {"n": 1, "err": 1}})
        self.assertEqual(sa["duration_s"], 40)
        self.assertEqual(sa["state"], "done")

    def test_subagent_running_without_end(self):
        rows = MAIN[:9] + [_asst("m9", "2026-12-13T01:00:21.000Z", [{"type": "text", "text": "기다린다"}], out=1)]
        _write_jsonl(self.tr, rows)
        meta = self.tmp / "proj" / "s1" / "subagents" / "agent-abc.meta.json"
        meta.write_text(json.dumps({"agentType": "Explore", "description": "조사 도우미", "toolUseId": "t3"}), encoding="utf-8")
        r = self.run_flow(alive=True, live="busy")
        sa = r["prompts"][0]["subagents"][0]
        self.assertEqual(sa["state"], "working")
        self.assertIn("quiet_mins", sa)

    def test_queued_messages(self):
        p1 = self.run_flow()["prompts"][1]
        self.assertEqual([q["text"] for q in p1["queued"]], ["중간에 친 말"])
        self.assertEqual(p1["queued"][0]["at"], "10:00")
        self.assertEqual(self.run_flow()["prompts"][0]["queued"], [])

    def test_working_state_and_duration(self):
        r = self.run_flow(alive=True, live="busy", now=flow._ts("2026-12-13T01:10:30.000Z"))
        self.assertEqual(r["prompts"][0]["state"], "working")
        self.assertEqual(r["prompts"][0]["duration_s"], 30)
        self.assertEqual(r["status"], "working")
        self.assertEqual(r["prompts"][1]["state"], "done")
        self.assertEqual(r["prompts"][1]["duration_s"], 125)  # turn_duration
        dead = self.run_flow(alive=False, live="busy")
        self.assertEqual(dead["prompts"][0]["state"], "done")
        self.assertEqual(dead["prompts"][0]["duration_s"], 4)  # 마지막 기록까지

    def test_permission_mode(self):
        r = self.run_flow()
        self.assertEqual(r["permission_mode"], "auto")
        self.assertEqual(r["prompts"][1]["permission_mode"], "default")
        self.assertEqual(r["prompts"][0]["permission_mode"], "auto")

    def test_events_kinds_and_cap(self):
        kinds = {e["kind"] for e in self.run_flow()["events"]}
        self.assertEqual(kinds, {"prompt", "tool", "subagent_start", "subagent_end", "reply"})
        rows = [_user("많이", "2026-12-13T02:00:00.000Z")]
        for i in range(450):
            rows.append(_asst(f"x{i}", "2026-12-13T02:00:01.000Z", [_tool(f"r{i}", "Read", {"file_path": f"/f{i}"})], out=1))
        _write_jsonl(self.tr, rows)
        ev = self.run_flow()["events"]
        self.assertEqual(len(ev), flow.EVENTS_CAP)
        self.assertEqual(ev[-1]["label"], "Read · f449")

    def test_slash_command_counts_as_prompt_but_builtin_does_not(self):
        rows = [
            _user("<command-message>이어서</command-message>\n<command-name>/이어서</command-name>\n<command-args>B-1</command-args>",
                  "2026-12-13T03:00:00.000Z"),
            _user("스킬 본문", "2026-12-13T03:00:00.100Z", isMeta=True),
            _user("<command-name>/model</command-name>\n<command-args></command-args>", "2026-12-13T03:01:00.000Z"),
        ]
        _write_jsonl(self.tr, rows)
        r = self.run_flow()
        self.assertEqual([p["said"] for p in r["prompts"]], ["/이어서 B-1"])

    def test_cache_reused_and_refreshed(self):
        self.run_flow()
        self.assertTrue((self.cache / "s1.flow.json").exists())
        with patch.object(flow, "parse_main", side_effect=AssertionError("다시 읽으면 안 된다")):
            self.assertEqual(self.run_flow()["total_prompts"], 2)
        with open(self.tr, "a", encoding="utf-8") as f:
            f.write(json.dumps(_user("세 번째", "2026-12-13T01:20:00.000Z"), ensure_ascii=False) + "\n")
        self.assertEqual(self.run_flow()["total_prompts"], 3)

    def test_flow_ctx_top_level(self):
        r = self.run_flow()
        # 마지막 응답 m5: 10 + 100 → 200k 창
        self.assertEqual(r["ctx_tokens"], 110)
        self.assertEqual(r["ctx_window"], 200000)
        self.assertEqual(r["ctx"], 0)
        self.assertEqual(r["branch"], "feat/x")
        self.assertEqual(r["cwd"], "/w/repo")


class CtxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wwi-ctx-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        (self.home / ".claude").mkdir(parents=True)
        self.tr = self.tmp / "s.jsonl"
        flow._SETTINGS.clear()

    def test_window_rules(self):
        self.assertEqual(flow.ctx_window("claude-opus-5-5[1m]", 10), 1_000_000)
        self.assertEqual(flow.ctx_window("claude-opus-5-5", 10, "opus[1m]"), 1_000_000)
        self.assertEqual(flow.ctx_window("claude-sonnet-4-6", 10, "opus[1m]"), 200_000)  # 다른 계열
        self.assertEqual(flow.ctx_window("claude-opus-5-5", 150_000, ""), 200_000)
        self.assertEqual(flow.ctx_window("claude-opus-5-5", 250_000, ""), 1_000_000)  # 200k 를 넘었으면 1M

    def test_claude_ctx_200k(self):
        _write_jsonl(self.tr, [
            _user("안녕", "2026-12-13T01:00:00.000Z"),
            _asst("a", "2026-12-13T01:00:01.000Z", [{"type": "text", "text": "네"}], out=5, inp=2000, cread=148000, ccreate=2000),
            _asst("b", "2026-12-13T01:00:02.000Z", [{"type": "text", "text": "x"}], model="<synthetic>"),
            _asst("c", "2026-12-13T01:00:03.000Z", [{"type": "text", "text": "도우미"}], out=1, inp=999999, side=True),
        ])
        got = flow.claude_ctx(str(self.tr), home=str(self.home))
        self.assertEqual(got["ctx_tokens"], 152000)
        self.assertEqual(got["ctx_window"], 200000)
        self.assertEqual(got["ctx"], 76)
        self.assertEqual(got["cwd"], "/w/repo")
        self.assertEqual(got["branch"], "feat/x")

    def test_claude_ctx_1m_from_settings(self):
        (self.home / ".claude" / "settings.json").write_text(json.dumps({"model": "opus[1m]"}), encoding="utf-8")
        _write_jsonl(self.tr, [
            _asst("a", "2026-12-13T01:00:01.000Z", [{"type": "text", "text": "네"}], out=5, inp=2000, cread=148000, ccreate=2000),
        ])
        got = flow.claude_ctx(str(self.tr), home=str(self.home))
        self.assertEqual(got["ctx_window"], 1_000_000)
        self.assertEqual(got["ctx"], 15)

    def test_claude_ctx_missing_usage(self):
        _write_jsonl(self.tr, [_user("안녕", "2026-12-13T01:00:00.000Z", gitBranch="HEAD")])
        got = flow.claude_ctx(str(self.tr), home=str(self.home))
        self.assertNotIn("ctx", got)
        self.assertNotIn("ctx_tokens", got)
        self.assertNotIn("branch", got)  # HEAD 는 브랜치로 치지 않는다
        self.assertEqual(got["cwd"], "/w/repo")
        self.assertEqual(flow.claude_ctx(str(self.tmp / "none.jsonl")), {})

    def test_codex_ctx(self):
        p = self.tmp / "rollout.jsonl"
        _write_jsonl(p, [
            {"type": "event_msg", "payload": {"type": "token_count", "info": {
                "last_token_usage": {"input_tokens": 10000, "cached_input_tokens": 9000, "output_tokens": 50},
                "model_context_window": 258400}}},
            {"type": "event_msg", "payload": {"type": "token_count", "info": {
                "last_token_usage": {"input_tokens": 129200, "cached_input_tokens": 9000, "output_tokens": 50},
                "model_context_window": 258400}}},
            {"type": "event_msg", "payload": {"type": "task_complete"}},
        ])
        self.assertEqual(flow.codex_ctx(str(p)), {"ctx": 50, "ctx_tokens": 129200, "ctx_window": 258400})
        _write_jsonl(p, [{"type": "event_msg", "payload": {"type": "task_started"}}])
        self.assertEqual(flow.codex_ctx(str(p)), {})


class PmapWiringTests(unittest.TestCase):
    """board · flow 명령이 pmap 에 이어졌는지."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wwi-flow-pmap-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        (self.home / ".claude").mkdir(parents=True)
        cache = self.home / ".cache" / "where-was-i"
        hook_dir = cache / "hooks"
        patches = [
            patch.dict(os.environ, {"HOME": str(self.home), "WWI_SKIP_LIVE_AGENTS": "1"}),
            patch.object(pmap, "HOME", str(self.home)),
            patch.object(pmap, "CLAUDE", str(self.home / ".claude")),
            patch.object(pmap, "CACHE", str(cache)),
            patch.object(pmap, "HOOK_DIR", str(hook_dir)),
            patch.object(pmap, "HOOK_SESSIONS", str(hook_dir / "sessions")),
            patch.object(pmap, "HOOK_EVENTS", str(hook_dir / "events")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        flow._SETTINGS.clear()
        self.tr = self.home / ".claude" / "projects" / "-w-repo" / "s1.jsonl"
        _write_jsonl(self.tr, MAIN)

    def test_board_rows_adds_ctx_cwd_branch(self):
        sessions = [{"terminal": "t1", "session": "s1", "name": "칸", "transcript": str(self.tr), "cwd": "/w"},
                    {"terminal": "t2", "session": "codex:r", "agent": "codex", "transcript": str(self.tmp / "none"),
                     "cwd": "/c"}]
        with patch.object(pmap, "session_map", return_value={}):
            rows = pmap.board_rows(sessions)
        self.assertEqual(rows["t1"]["ctx_tokens"], 110)
        self.assertEqual(rows["t1"]["ctx"], 0)
        self.assertEqual(rows["t1"]["cwd"], "/w/repo")  # 대화 기록의 지금 폴더가 먼저
        self.assertEqual(rows["t1"]["branch"], "feat/x")
        self.assertNotIn("ctx", rows["t2"])
        self.assertEqual(rows["t2"]["cwd"], "/c")

    def test_flow_command_by_session(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pmap.main(["pmap.py", "flow", "--session", "s1", "--limit", "1"])
        out = json.loads(buf.getvalue())
        self.assertEqual(out["session"], "s1")
        self.assertEqual(len(out["prompts"]), 1)
        self.assertEqual(out["prompts"][0]["said"], "두 번째 지시")
        self.assertEqual(out["prompts"][0]["state"], "done")  # 떠 있지 않은 세션
        self.assertTrue((self.home / ".cache" / "where-was-i" / "s1.flow.json").exists())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pmap.main(["pmap.py", "flow", "--session", "s1", "--events", "2"])
        out = json.loads(buf.getvalue())
        self.assertEqual(len(out["events"]), 2)
        self.assertEqual(out["events"][-1]["kind"], "tool")  # 마지막 사건 = 두 번째 지시의 Read

    def test_flow_command_rejects_other_agents(self):
        out = pmap.session_flow({"session": "codex:x", "agent": "codex", "transcript": str(self.tr)})
        self.assertEqual(out["error"], "unsupported-agent")


if __name__ == "__main__":
    unittest.main()
