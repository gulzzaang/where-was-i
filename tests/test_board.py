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

import pmap  # noqa: E402


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-board-")
        self.home = Path(self.tmp) / "home"
        self.home.mkdir()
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
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_board_rows_picks_next_and_counts_left(self):
        sample_map = {
            "ahead": {
                "items": [
                    {"title": "A", "state": "done"},
                    {"title": "B", "state": "todo"},
                    {"title": "C", "state": "todo"},
                ]
            },
            "now": [{"name": "세션이 직접", "now": "pmap.py 고치는 중"}],
            "phases": [
                {"cards": [{"title": "이전 작업. 설명", "start_ts": 100}]},
                {"cards": [{"title": "최근 작업. 뒷문장", "start_ts": 200}]},
            ],
            "last_words": "첫 문장입니다. 두 번째 문장입니다.",
        }
        sessions = [{"terminal": "t1", "session": "s1", "name": "작업칸", "agent": "claude"}]
        with patch.object(pmap, "session_map", return_value=sample_map):
            rows = pmap.board_rows(sessions)

        self.assertEqual(rows["t1"]["name"], "작업칸")
        self.assertEqual(rows["t1"]["agent"], "claude")
        self.assertEqual(rows["t1"]["next"], "B")
        self.assertEqual(rows["t1"]["left"], 2)
        self.assertEqual(rows["t1"]["now"], "pmap.py 고치는 중")
        self.assertEqual(rows["t1"]["doing"], "최근 작업.")
        self.assertEqual(rows["t1"]["said"], "첫 문장입니다.")
        self.assertEqual(rows["t1"]["since"], 0)

    def test_board_rows_skips_missing_and_duplicate_terminal(self):
        sessions = [
            {"terminal": "t1", "session": "a"},
            {"terminal": "t1", "session": "b"},
            {"terminal": None, "session": "c"},
        ]
        with patch.object(pmap, "session_map", return_value={}) as mock_sm:
            rows = pmap.board_rows(sessions)

        self.assertEqual(list(rows.keys()), ["t1"])
        self.assertEqual(mock_sm.call_count, 1)
        self.assertEqual(mock_sm.call_args[0][0]["session"], "a")

    def test_board_keeps_other_rows_when_one_fails(self):
        sessions = [
            {"terminal": "t1", "session": "a"},
            {"terminal": "t2", "session": "b"},
        ]

        def fake_map(s, argv=None):
            if s["session"] == "a":
                raise RuntimeError("깨진 기록")
            return {"ahead": {"items": [{"title": "다음 할 일", "state": "todo"}]}}

        with patch.object(pmap, "session_map", side_effect=fake_map):
            rows = pmap.board_rows(sessions)

        self.assertIn("err", rows["t1"])
        self.assertTrue(rows["t1"]["err"])
        self.assertEqual(rows["t2"]["next"], "다음 할 일")
        self.assertEqual(rows["t2"]["left"], 1)

    def test_board_since_from_hook_status_ts(self):
        sessions = [{"terminal": "t1", "session": "s1", "agent": "claude"}]
        with patch.object(pmap, "session_map", return_value={}), \
                patch.object(pmap, "read_hook_state", return_value={"status_ts": "2026-12-01T06:18:06.890Z"}):
            rows = pmap.board_rows(sessions)

        self.assertEqual(rows["t1"]["since"], 1796105886890)

    def test_board_since_busy_uses_prompt_ts(self):
        # 작업 중에는 status_ts 가 도구마다 새로 찍힌다 — 턴을 시작한 지시 시각을 쓴다
        sessions = [{"terminal": "t1", "session": "s1", "agent": "claude"}]
        hst = {"status": "busy", "status_ts": "2026-12-01T06:18:06.890Z", "last_prompt_ts": "2026-12-01T06:00:00.000Z"}
        with patch.object(pmap, "session_map", return_value={}), \
                patch.object(pmap, "read_hook_state", return_value=hst):
            rows = pmap.board_rows(sessions)

        self.assertEqual(rows["t1"]["since"], 1796104800000)

    def test_board_cli_reads_sessions_once(self):
        sessions = [{"terminal": "t1", "session": "s1", "name": "칸1", "agent": "claude"}]
        sample_map = {"ahead": {"items": [{"title": "할 일", "state": "todo"}]}}
        buf = io.StringIO()
        with patch.object(pmap, "list_sessions", return_value=sessions) as mock_list, \
                patch.object(pmap, "session_map", return_value=sample_map), \
                contextlib.redirect_stdout(buf):
            rc = pmap.main(["pmap", "board"])

        self.assertEqual(rc, 0)
        self.assertEqual(mock_list.call_count, 1)
        lines = buf.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        out = json.loads(lines[0])
        self.assertIsInstance(out, dict)
        self.assertEqual(out["t1"]["next"], "할 일")


if __name__ == "__main__":
    unittest.main()
