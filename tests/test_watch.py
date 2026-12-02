"""서브에이전트 보기(watch.py, 12-01): 패널 「탭으로 보기」가 띄우는 화면."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WATCH = str(REPO / "watch.py")


def _agent(sub: Path, aid: str, desc: str, said: str):
    (sub / f"agent-{aid}.meta.json").write_text(json.dumps({"description": desc, "agentType": "Explore"}), encoding="utf-8")
    lines = [
        {"type": "assistant", "timestamp": "2026-12-01T07:46:13.000Z", "message": {"content": [
            {"type": "tool_use", "id": f"r-{aid}", "name": "Read", "input": {"file_path": "/x/README.md"}}]}},
        {"type": "user", "timestamp": "2026-12-01T07:46:14.000Z", "message": {"content": [
            {"type": "tool_result", "tool_use_id": f"r-{aid}", "content": "ok"}]}},
        {"type": "assistant", "timestamp": "2026-12-01T07:46:15.000Z", "message": {"content": [{"type": "text", "text": said}]}},
    ]
    (sub / f"agent-{aid}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sdir = Path(self.tmp.name) / "sess"
        sub = self.sdir / "subagents"
        sub.mkdir(parents=True)
        _agent(sub, "aaa", "업데이트 절 요약", "세 줄로 요약했습니다")
        _agent(sub, "bbb", "docstring 요약", "두 줄로 요약했습니다")

    def run_watch(self, *extra):
        r = subprocess.run([sys.executable, WATCH, "--session-dir", str(self.sdir), "--once", *extra],
                           capture_output=True, text=True, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_one_agent_only(self):
        out = self.run_watch("--agent", "aaa", "--title", "업데이트 절 요약")
        self.assertIn("서브에이전트 진행 — 업데이트 절 요약", out)
        self.assertIn("세 줄로 요약했습니다", out)
        self.assertNotIn("docstring 요약", out)

    def test_all_agents(self):
        out = self.run_watch()
        self.assertIn("업데이트 절 요약", out)
        self.assertIn("docstring 요약", out)
        self.assertNotIn("도우미", out)


class WatchCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir()
        self.env = {
            "HOME": str(self.home),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "WWI_SKIP_LIVE_AGENTS": "1",
        }

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, WATCH, *args],
            capture_output=True, text=True, env=self.env, timeout=10,
        )

    def test_watch_cli_codex_once(self):
        rollout = Path(self.tmp.name) / "rollout-2026-12-01.jsonl"
        lines = [
            {"type": "session_meta", "timestamp": "2026-12-01T08:00:00.000Z", "payload": {"id": "cx-1"}},
            {"type": "event_msg", "timestamp": "2026-12-01T08:00:01.000Z", "payload": {
                "type": "thread_settings_applied", "thread_settings": {"model": "gpt-5.4"},
            }},
            {"type": "event_msg", "timestamp": "2026-12-01T08:00:02.000Z", "payload": {"type": "task_started"}},
            {"type": "event_msg", "timestamp": "2026-12-01T08:00:03.000Z", "payload": {
                "type": "item_completed", "item": {"type": "UserMessage", "content": "README 오타 고쳐줘"},
            }},
            {"type": "response_item", "timestamp": "2026-12-01T08:00:04.000Z", "payload": {
                "type": "custom_tool_call", "call_id": "c1", "input": '{"cmd": "pytest tests/"}',
            }},
            {"type": "response_item", "timestamp": "2026-12-01T08:00:05.000Z", "payload": {
                "type": "custom_tool_call_output", "call_id": "c1", "output": "3 passed",
            }},
            {"type": "response_item", "timestamp": "2026-12-01T08:00:06.000Z", "payload": {
                "type": "message", "role": "assistant", "content": "Codex 테스트를 끝냈습니다.",
            }},
            {"type": "event_msg", "timestamp": "2026-12-01T08:00:07.000Z", "payload": {
                "type": "task_complete", "last_agent_message": "Codex 테스트를 끝냈습니다.",
            }},
        ]
        rollout.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")

        r = self.run_cli("--cli", "codex", "--rollout", str(rollout), "--title", "Codex · 오타 고치기", "--once")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("gpt-5.4", r.stdout)
        self.assertIn("Codex 테스트를 끝냈습니다.", r.stdout)

    def test_watch_cli_opencode_once(self):
        dbp = Path(self.tmp.name) / "opencode.db"
        now_ms = int(time.time() * 1000)
        con = sqlite3.connect(dbp)
        c = con.cursor()
        c.execute(
            "CREATE TABLE session_v2 (id TEXT, parent_id TEXT, directory TEXT, title TEXT, agent TEXT, model TEXT, "
            "time_created INTEGER, time_updated INTEGER, time_busy INTEGER, time_idle INTEGER, idle_outcome TEXT)"
        )
        c.execute(
            "CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, data TEXT)"
        )
        c.execute(
            "INSERT INTO session_v2 VALUES (?, NULL, '/tmp/w', 'CLI 카드', 'build', ?, ?, ?, ?, ?, 'succeeded')",
            ("ses_oc1", json.dumps({"id": "deepseek-v4.1-flash"}), now_ms - 5000, now_ms - 1000, now_ms - 4000, now_ms - 1000),
        )
        c.execute(
            "INSERT INTO session_message VALUES ('m1', 'ses_oc1', 'user', 1, ?, ?)",
            (now_ms - 4500, json.dumps({"text": "카드 고쳐줘"})),
        )
        c.execute(
            "INSERT INTO session_message VALUES ('m2', 'ses_oc1', 'assistant', 2, ?, ?)",
            (now_ms - 2000, json.dumps({
                "model": {"id": "deepseek-v4.1-flash"},
                "content": [{"type": "text", "text": "OpenCode 수정을 마쳤습니다."}],
            })),
        )
        con.commit()
        con.close()

        r = self.run_cli("--cli", "opencode", "--session", "ses_oc1", "--db", str(dbp), "--title", "OpenCode · 카드", "--once")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("deepseek-v4.1-flash", r.stdout)
        self.assertIn("OpenCode 수정을 마쳤습니다.", r.stdout)

    def test_watch_cli_opencode_reads_session_part(self):
        # OpenCode 2.4: message 의 content 는 빈 배열이고 답 글은 session_part 에 따로 있다
        dbp = Path(self.tmp.name) / "opencode-parts.db"
        now_ms = int(time.time() * 1000)
        con = sqlite3.connect(dbp)
        c = con.cursor()
        c.execute(
            "CREATE TABLE session_v2 (id TEXT, parent_id TEXT, directory TEXT, title TEXT, agent TEXT, model TEXT, "
            "time_created INTEGER, time_updated INTEGER, time_busy INTEGER, time_idle INTEGER, idle_outcome TEXT)"
        )
        c.execute("CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, data TEXT)")
        c.execute("CREATE TABLE session_part (message_id TEXT, session_id TEXT, ordinal INTEGER, type TEXT, call_id TEXT, "
                  "time_created INTEGER, time_updated INTEGER, data TEXT)")
        c.execute("INSERT INTO session_v2 VALUES (?, NULL, '/tmp/w', '', 'build', ?, ?, ?, ?, ?, 'succeeded')",
                  ("ses_p", json.dumps({"id": "deepseek-v4.1-flash"}), now_ms - 5000, now_ms - 1000, now_ms - 4000, now_ms - 1000))
        c.execute("INSERT INTO session_message VALUES ('m1', 'ses_p', 'user', 1, ?, ?)", (now_ms - 4500, json.dumps({"text": "함수 찾아줘"})))
        c.execute("INSERT INTO session_message VALUES ('m2', 'ses_p', 'assistant', 2, ?, ?)",
                  (now_ms - 2000, json.dumps({"model": {"id": "deepseek-v4.1-flash"}, "content": []})))
        c.execute("INSERT INTO session_part VALUES ('m2', 'ses_p', 0, 'text', NULL, ?, ?, ?)",
                  (now_ms - 1900, now_ms - 1900, json.dumps({"type": "text", "text": "함수는 3개입니다."})))
        con.commit()
        con.close()

        r = self.run_cli("--cli", "opencode", "--session", "ses_p", "--db", str(dbp), "--once")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("함수는 3개입니다.", r.stdout)

    def test_watch_cli_agy_once(self):
        conv_id = "11111111-2222-3333-4444-555555555555"
        tr = self.home / ".gemini" / "antigravity-cli" / "brain" / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
        tr.parent.mkdir(parents=True)
        lines = [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-12-01T08:00:00Z",
             "content": "<USER_REQUEST>\n결제 조사해줘\n</USER_REQUEST>"},
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-12-01T08:00:10Z",
             "model": "gemini-4-neon-high", "content": "결제 조사를 마쳤습니다."},
        ]
        tr.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")

        r = self.run_cli("--cli", "agy", "--conv", conv_id, "--title", "agy · 결제 조사", "--once")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Gemini 4 Neon", r.stdout)
        self.assertIn("결제 조사를 마쳤습니다.", r.stdout)

    def test_watch_cli_missing_opencode_session(self):
        # DB 는 있지만 --session 이 없으면 빈 지도가 아니라 「기록을 찾지 못했습니다」 한 줄
        dbp = Path(self.tmp.name) / "opencode-empty.db"
        con = sqlite3.connect(dbp)
        c = con.cursor()
        c.execute(
            "CREATE TABLE session_v2 (id TEXT, parent_id TEXT, directory TEXT, title TEXT, agent TEXT, model TEXT, "
            "time_created INTEGER, time_updated INTEGER, time_busy INTEGER, time_idle INTEGER, idle_outcome TEXT)"
        )
        c.execute(
            "CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, data TEXT)"
        )
        con.commit()
        con.close()

        r = self.run_cli("--cli", "opencode", "--session", "missing", "--db", str(dbp), "--once")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("기록을 찾지 못했습니다", r.stdout)

    def test_watch_cli_missing_source(self):
        r = self.run_cli("--cli", "agy", "--conv", "missing-conv-0000", "--once")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("기록을 찾지 못했습니다", r.stdout)


if __name__ == "__main__":
    unittest.main()
