"""서브에이전트 보기(watch.py, 12-01): 패널 「탭으로 보기」가 띄우는 화면."""
import json
import subprocess
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
