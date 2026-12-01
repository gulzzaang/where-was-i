"""Task 3: 프로세스 표 · 자손 CLI 짝짓기 · Claude 아래 CLI 독립 세션 제외 검증."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import pmap  # noqa: E402


def _epoch_and_iso(year, month, day, hour, minute, second):
    """로컬 시각(ps lstart 기준)의 epoch 과 같은 순간의 UTC ISO 문자열을 돌려준다."""
    ep = datetime(year, month, day, hour, minute, second).timestamp()
    iso = datetime.fromtimestamp(ep, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return ep, iso


class CliProcsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-cli-procs-")
        self.home = Path(self.tmp) / "home"
        self.home.mkdir()
        cache = self.home / ".cache" / "where-was-i"
        hook_dir = cache / "hooks"
        self.agy_root = self.home / ".gemini" / "antigravity-cli"
        self.opencode_db = self.home / ".local" / "share" / "opencode" / "opencode.db"
        patches = [
            patch.dict(os.environ, {"HOME": str(self.home), "WWI_SKIP_LIVE_AGENTS": "1"}),
            patch.object(pmap, "HOME", str(self.home)),
            patch.object(pmap, "CLAUDE", str(self.home / ".claude")),
            patch.object(pmap, "CACHE", str(cache)),
            patch.object(pmap, "HOOK_DIR", str(hook_dir)),
            patch.object(pmap, "HOOK_SESSIONS", str(hook_dir / "sessions")),
            patch.object(pmap, "HOOK_EVENTS", str(hook_dir / "events")),
            patch.object(pmap, "CODEX_DIR", str(self.home / ".codex" / "sessions")),
            patch.object(pmap, "AGY_ROOTS", [str(self.agy_root)]),
            patch.object(pmap, "OPENCODE_DB", str(self.opencode_db)),
            patch.object(pmap, "COPILOT_DIR", str(self.home / ".copilot")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._reset_cache)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _reset_cache(self):
        if hasattr(pmap, "reset_proc_cache"):
            pmap.reset_proc_cache()

    def test_proc_table_parses_lstart(self):
        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 /usr/local/bin/claude claude --resume",
            "  200   100 Tue Dec  1 16:52:15 2026 /usr/bin/python3 python3 /Users/u/.claude/tools/relay/relay.py --run /r/a --repo /w",
            "  300   200 Tue Dec  1 16:58:33 2026 /opt/homebrew/bin/opencode opencode run -m deepseek-v4.1-flash 구현",
            "  400     1 Tue Dec  1 16:00:00 2026 /opt/homebrew/bin/opencode opencode serve --service",
        ])
        table = pmap.proc_table(ps_text)
        self.assertEqual(set(table.keys()), {100, 200, 300, 400})

        p200 = table[200]
        expected_start, _ = _epoch_and_iso(2026, 12, 1, 16, 52, 15)
        self.assertEqual(p200["pid"], 200)
        self.assertEqual(p200["ppid"], 100)
        self.assertEqual(p200["comm"], "python3")
        self.assertIn("relay.py", p200["args"])
        self.assertIsInstance(p200["start"], float)
        self.assertAlmostEqual(p200["start"], expected_start, delta=2.0)

        desc = pmap.descendants(table, 100)
        self.assertEqual({p["pid"] for p in desc}, {200, 300})

        self.assertEqual(pmap.cli_kind_of_proc(table[200]), "relay")
        self.assertEqual(pmap.cli_kind_of_proc(table[300]), "opencode")
        self.assertIsNone(pmap.cli_kind_of_proc(table[400]))  # opencode serve 는 제외
        self.assertIsNone(pmap.cli_kind_of_proc(table[100]))

        self.assertTrue(pmap.under_claude(table, 200, {100}))
        self.assertTrue(pmap.under_claude(table, 300, {100}))
        self.assertFalse(pmap.under_claude(table, 400, {100}))

    def test_read_hook_state_collects_clis_and_caps_20(self):
        sid = "sess-hook-clis"
        ev_dir = Path(pmap.HOOK_EVENTS)
        ev_dir.mkdir(parents=True, exist_ok=True)
        lines = []
        # 22개 기록을 넣어 최근 20개만 남는지 확인하고, fg/bg post_tool 동작도 검증
        for i in range(20):
            lines.append({
                "ts": f"2026-12-01T07:00:{i:02d}.000Z", "ev": "pre_tool", "tool": "Bash", "id": f"old-{i}",
                "info": {"act": "agy 에 맡기는 중", "cli": {"kind": "agy", "prompt": f"old {i}", "model": "", "bg": True}},
            })
        lines.extend([
            {
                "ts": "2026-12-01T07:10:00.000Z", "ev": "pre_tool", "tool": "Bash", "id": "tu-fg",
                "info": {"act": "agy 에 맡기는 중", "cli": {"kind": "agy", "prompt": "포그라운드 조사", "model": "gemini-4-neon-high", "bg": False}},
            },
            {
                "ts": "2026-12-01T07:10:15.000Z", "ev": "post_tool", "tool": "Bash", "id": "tu-fg",
            },
            {
                "ts": "2026-12-01T07:11:00.000Z", "ev": "pre_tool", "tool": "Bash", "id": "tu-bg",
                "info": {"act": "relay 에 맡기는 중", "cli": {"kind": "relay", "run": "/r/a", "repo": "/w", "brief": "지시서.md", "bg": True}},
            },
            {
                "ts": "2026-12-01T07:11:02.000Z", "ev": "post_tool", "tool": "Bash", "id": "tu-bg",
            },
        ])
        (ev_dir / f"{sid}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8"
        )
        hst = pmap.read_hook_state(sid)
        self.assertIn("clis", hst)
        self.assertEqual(len(hst["clis"]), 20)
        by_id = {c["id"]: c for c in hst["clis"]}
        self.assertNotIn("old-0", by_id)
        self.assertNotIn("old-1", by_id)
        self.assertEqual(by_id["tu-fg"]["fg_done"], "2026-12-01T07:10:15.000Z")
        self.assertIsNone(by_id["tu-bg"]["fg_done"])

    def test_match_clis_relay_with_children(self):
        ep_start, hook_iso = _epoch_and_iso(2026, 12, 1, 16, 52, 14)
        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            "  200   100 Tue Dec  1 16:52:15 2026 python3 python3 /Users/u/.claude/tools/relay/relay.py --run /r/a --repo /w",
            "  300   200 Tue Dec  1 16:58:33 2026 opencode opencode run -m deepseek-v4.1-flash 구현해줘",
        ])
        table = pmap.proc_table(ps_text)
        hook_clis = [{
            "id": "tu-rel", "ts": hook_iso, "kind": "relay",
            "run": "/r/a", "repo": "/w", "brief": "지시서.md",
            "bg": True, "fg_done": None,
        }]
        res = pmap.match_clis("sid-relay-child", hook_clis, table, 100, ep_start + 400)
        self.assertEqual(len(res), 1)
        item = res[0]
        self.assertEqual(item["id"], "tu-rel")
        self.assertEqual(item["kind"], "relay")
        self.assertEqual(item["state"], "working")
        self.assertEqual(item["pid"], 200)
        self.assertEqual(item["run"], "/r/a")
        self.assertEqual(len(item["children"]), 1)
        self.assertEqual(item["children"][0]["kind"], "opencode")
        self.assertEqual(item["children"][0]["model"], "deepseek-v4.1-flash")
        self.assertEqual(item["children"][0]["pid"], 300)

    def test_match_clis_pairs_each_process_once(self):
        # 같은 종류가 30초 안에 둘 이상 뜨면 프로세스마다 하나씩 짝짓는다(중복 · pid 카드 금지)
        ep, hook1 = _epoch_and_iso(2026, 12, 1, 16, 52, 15)
        _, hook2 = _epoch_and_iso(2026, 12, 1, 16, 52, 20)
        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            '  250   100 Tue Dec  1 16:52:16 2026 agy agy -p "첫째"',
            '  260   100 Tue Dec  1 16:52:21 2026 agy agy -p "둘째"',
        ])
        table = pmap.proc_table(ps_text)
        hooks = [
            {"id": "tu-1", "ts": hook1, "kind": "agy", "prompt": "첫째", "model": "", "bg": True, "fg_done": None},
            {"id": "tu-2", "ts": hook2, "kind": "agy", "prompt": "둘째", "model": "", "bg": True, "fg_done": None},
        ]
        res = pmap.match_clis("sid-two-agy", hooks, table, 100, ep + 30)
        self.assertEqual([r["id"] for r in res], ["tu-1", "tu-2"])
        self.assertEqual([r["pid"] for r in res], [250, 260])
        self.assertFalse(any(str(r["id"]).startswith("pid:") for r in res))

    def test_match_clis_untracked_relay_keeps_run(self):
        # 스크립트 속 relay 도 자기 카드가 되고 --run · --repo 를 읽는다
        ep, _ = _epoch_and_iso(2026, 12, 1, 16, 52, 20)
        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            "  200   100 Tue Dec  1 16:52:15 2026 python3 python3 /Users/u/.claude/tools/relay/relay.py --run /r/a --repo /w",
        ])
        table = pmap.proc_table(ps_text)
        res = pmap.match_clis("sid-untracked-relay", [], table, 100, ep)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["id"], "pid:200")
        self.assertEqual(res[0]["kind"], "relay")
        self.assertEqual(res[0]["run"], "/r/a")
        self.assertEqual(res[0]["repo"], "/w")

    def test_cli_kind_uses_wwi_relay_env(self):
        ps_text = "  200   100 Tue Dec  1 16:52:15 2026 python3 python3 /opt/tools/runner.py --run /r/a"
        table = pmap.proc_table(ps_text)
        self.assertIsNone(pmap.cli_kind_of_proc(table[200]))
        with patch.dict(os.environ, {"WWI_RELAY": "/opt/tools/runner.py"}):
            self.assertEqual(pmap.cli_kind_of_proc(table[200]), "relay")

    def test_match_clis_evidence_rules(self):
        # Review Focus 3: 백그라운드 짧은 CLI(프로세스 못 봄)는 카드 없음, 포그라운드 post_tool 은 done, 한 번 본 뒤 사라지면 done
        ep, hook_iso = _epoch_and_iso(2026, 12, 1, 16, 52, 15)
        _, done_iso = _epoch_and_iso(2026, 12, 1, 16, 52, 25)
        only_claude = pmap.proc_table("  100     1 Tue Dec  1 16:52:10 2026 claude claude")

        # 1) bg agy 훅만 있고 프로세스 한 번도 못 봄 → 빈 목록
        bg_hook = [{
            "id": "tu-bg-miss", "ts": hook_iso, "kind": "agy",
            "prompt": "짧은 조사", "model": "", "bg": True, "fg_done": None,
        }]
        self.assertEqual(pmap.match_clis("sid-ev-bg", bg_hook, only_claude, 100, ep + 30), [])

        # 2) 같은 상황이지만 fg_done 있음 → done 원소
        fg_hook = [{
            "id": "tu-fg-done", "ts": hook_iso, "kind": "agy",
            "prompt": "짧은 조사", "model": "", "bg": False, "fg_done": done_iso,
        }]
        fg_res = pmap.match_clis("sid-ev-fg", fg_hook, only_claude, 100, ep + 30)
        self.assertEqual(len(fg_res), 1)
        self.assertEqual(fg_res[0]["id"], "tu-fg-done")
        self.assertEqual(fg_res[0]["state"], "done")
        self.assertIsNotNone(fg_res[0]["end"])

        # 3) 한 번 본 뒤 사라짐 → done (캐시에 seen 유지)
        with_agy = pmap.proc_table("\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            '  250   100 Tue Dec  1 16:52:16 2026 agy agy -p "짧은 조사"',
        ]))
        seen_res = pmap.match_clis("sid-ev-seen", bg_hook, with_agy, 100, ep + 10)
        self.assertEqual(len(seen_res), 1)
        self.assertEqual(seen_res[0]["state"], "working")
        self.assertEqual(seen_res[0]["pid"], 250)

        gone_res = pmap.match_clis("sid-ev-seen", bg_hook, only_claude, 100, ep + 40)
        self.assertEqual(len(gone_res), 1)
        self.assertEqual(gone_res[0]["state"], "done")
        self.assertIsNotNone(gone_res[0]["end"])

    def test_match_clis_untracked_descendant(self):
        ep, _ = _epoch_and_iso(2026, 12, 1, 16, 52, 20)
        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            "  150   100 Tue Dec  1 16:52:15 2026 bash bash ./run.sh",
            '  260   150 Tue Dec  1 16:52:16 2026 agy agy -p "스크립트에서 실행" --model gemini-4-neon-high',
        ])
        table = pmap.proc_table(ps_text)
        res = pmap.match_clis("sid-untracked", [], table, 100, ep)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["id"], "pid:260")
        self.assertEqual(res[0]["kind"], "agy")
        self.assertEqual(res[0]["state"], "working")
        self.assertEqual(res[0]["pid"], 260)

    def _make_opencode_db(self, rows):
        self.opencode_db.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.opencode_db)
        c = con.cursor()
        c.execute(
            "CREATE TABLE session_v2 (id TEXT, parent_id TEXT, directory TEXT, title TEXT, agent TEXT, model TEXT, "
            "time_created INTEGER, time_updated INTEGER, time_busy INTEGER, time_idle INTEGER, idle_outcome TEXT)"
        )
        c.execute(
            "CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, data TEXT)"
        )
        now_ms = int(time.time() * 1000)
        for sid, title in rows:
            c.execute(
                "INSERT INTO session_v2 VALUES (?, NULL, '/tmp/w', ?, 'build', NULL, ?, ?, ?, ?, 'succeeded')",
                (sid, title, now_ms - 5000, now_ms - 1000, now_ms - 4000, now_ms - 1000),
            )
        con.commit()
        con.close()

    def test_list_sessions_skips_cli_under_claude(self):
        # Review Focus 2: Claude(100) 아래 agy(210, HC_TERMINAL_ID=t42 물려받음)와 relay OpenCode DB 세션은 독립 세션에서 빠진다
        sess_dir = Path(pmap.CLAUDE) / "sessions"
        sess_dir.mkdir(parents=True, exist_ok=True)
        (sess_dir / "100.json").write_text(json.dumps({
            "pid": 100, "sessionId": "claude-main", "name": "메인 세션",
            "status": "idle", "cwd": "/tmp/w", "updatedAt": int(time.time() * 1000),
        }), encoding="utf-8")

        conv_child = "11111111-1111-1111-1111-111111111111"
        conv_indep = "22222222-2222-2222-2222-222222222222"
        tr_child = self.agy_root / "brain" / conv_child / ".system_generated" / "logs" / "transcript.jsonl"
        tr_indep = self.agy_root / "brain" / conv_indep / ".system_generated" / "logs" / "transcript.jsonl"
        tr_child.parent.mkdir(parents=True)
        tr_indep.parent.mkdir(parents=True)
        tr_child.write_text("", encoding="utf-8")
        tr_indep.write_text("", encoding="utf-8")

        self._make_opencode_db([
            ("ses_relay", "relay relay-build"),
            ("ses_indep", "직접 켠 오픈코드"),
        ])

        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            '  210   100 Tue Dec  1 16:52:20 2026 agy agy -p "뒤에서 조사"',
            "  500     1 Tue Dec  1 16:52:25 2026 agy agy",
        ])

        def fake_lsof(pid):
            if str(pid) == "210":
                return ("/tmp/w", [str(tr_child)])
            if str(pid) == "500":
                return ("/tmp/other", [str(tr_indep)])
            return ("", [])

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "ps" and "-axo" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=ps_text, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        pmap.reset_proc_cache()
        with patch.dict(os.environ, {"WWI_SKIP_LIVE_AGENTS": "0"}), \
                patch.object(pmap, "pid_alive", side_effect=lambda p: int(p) in (100, 210, 500)), \
                patch.object(pmap, "terminal_of", side_effect=lambda p: "t42" if int(p) in (100, 210) else "t99"), \
                patch.object(pmap, "_lsof_info", side_effect=fake_lsof), \
                patch.object(pmap.subprocess, "run", side_effect=fake_run):
            sessions = pmap.list_sessions()

        sids = [s["session"] for s in sessions]
        self.assertIn("claude-main", sids)
        self.assertNotIn(f"agy:{conv_child}", sids)
        self.assertIn(f"agy:{conv_indep}", sids)
        self.assertNotIn("opencode:ses_relay", sids)
        self.assertIn("opencode:ses_indep", sids)

    def test_pick_opencode_skips_old_session_same_cwd(self):
        # 리뷰 2: start 가 있는데 시작 시각 창 안에 세션이 없으면 같은 cwd 의 몇 시간 전 세션을 붙이지 않는다
        self._make_opencode_db([("ses_old", "예전 오픈코드")])
        old_ms = int((time.time() - 3 * 3600) * 1000)
        con = sqlite3.connect(self.opencode_db)
        con.execute(
            "UPDATE session_v2 SET time_created=?, time_updated=?, time_busy=0, time_idle=?",
            (old_ms, old_ms, old_ms),
        )
        con.commit()
        con.close()

        start = time.time()  # 방금 뜬 `opencode run` 프로세스
        with patch.object(pmap, "_lsof_info", return_value=("/tmp/w", [])):
            self.assertIsNone(pmap._pick_opencode({}, 300, start))

            # 창 안에서 만들어진 세션은 그대로 고른다(새 세션이 생긴 뒤 다시 찾는 길)
            fresh_ms = int((start + 10) * 1000)
            con = sqlite3.connect(self.opencode_db)
            con.execute(
                "INSERT INTO session_v2 VALUES ('ses_fresh', NULL, '/tmp/w', '새 오픈코드', 'build', NULL, ?, ?, 0, ?, 'succeeded')",
                (fresh_ms, fresh_ms, fresh_ms - 1000),
            )
            con.commit()
            con.close()
            pick = pmap._pick_opencode({}, 300, start)
        self.assertIsNotNone(pick)
        self.assertEqual(pick["id"], "ses_fresh")

    def test_list_sessions_reads_ps_once(self):
        # Review Focus 5: CLI 가 없을 때 pmap list_sessions 는 ps -axo 를 한 번만 부르고 lsof 는 안 부른다
        self._make_opencode_db([])
        ps_text = "  100     1 Tue Dec  1 16:52:10 2026 /bin/zsh zsh"
        calls = []

        def fake_run(cmd, *args, **kwargs):
            calls.append(list(cmd))
            if cmd and cmd[0] == "ps" and "-axo" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=ps_text, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        pmap.reset_proc_cache()
        with patch.dict(os.environ, {"WWI_SKIP_LIVE_AGENTS": "0"}), \
                patch.object(pmap.subprocess, "run", side_effect=fake_run):
            sessions = pmap.list_sessions()

        self.assertEqual(sessions, [])
        ps_axo_calls = [c for c in calls if c and c[0] == "ps" and "-axo" in c]
        lsof_calls = [c for c in calls if c and c[0] == "lsof"]
        self.assertEqual(len(ps_axo_calls), 1, msg=f"ps calls: {calls}")
        self.assertEqual(len(lsof_calls), 0, msg=f"lsof calls: {lsof_calls}")


if __name__ == "__main__":
    unittest.main()
