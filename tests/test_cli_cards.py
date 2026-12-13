"""Task 4: relay 진행 읽기 · CLI 카드 · 두 카드 이어 보기 · 메인 세션 줄 bg 라벨 검증."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import pmap  # noqa: E402

# 실제 relay 기록(20261201-1651-wwi-merged)에서 복사한 고정 글자
PROGRESS_IN_IMPL = "\n".join([
    "- 16:52:15 시작 — 저장소 /w · 브랜치 feat/merged-agents · base 1eefd37a90",
    "- 16:52:15 테스트 0 시작",
    "- 16:52:27 테스트 0 통과",
    "- 16:52:34 테스트 먼저 시작(agy gemini-4-neon-high)",
    "- 16:58:21 테스트 먼저 끝 — SUCCESS, 347초",
    "- 16:58:21 테스트 먼저 시작",
    "- 16:58:33 테스트 먼저 실패",
    "- 16:58:33 구현 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
])

PROGRESS_FINISHED = "\n".join([
    PROGRESS_IN_IMPL,
    "- 17:02:44 opencode 구현 끝 — SUCCESS, 251초",
    "- 17:02:44 테스트 1 시작",
    "- 17:02:57 테스트 1 통과",
    "- 17:03:10 리뷰 1 시작(agy gemini-4-neon-high)",
    "- 17:07:33 리뷰 1 끝 — 지적 있음 {'mid': 1}",
    "- 17:07:33 반영1 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
    "- 17:09:13 opencode 반영1 끝 — SUCCESS, 99초",
    "- 17:09:13 테스트 2 시작",
    "- 17:09:25 테스트 2 통과",
    "- 17:09:39 리뷰 2 시작(agy gemini-4-neon-high · 앞 지적 확인 + 이번 diff 만)",
    "- 17:10:50 리뷰 2 끝 — 지적 없음 {}",
    "- 17:10:50 끝 — 끝남",
])

RESULT_MD_FINISHED = "\n".join([
    "# relay 결과 — where was i — 합친 Agents 목록",
    "",
    "- 상태: **끝남**",
    "",
    "## 테스트",
    "- 작업 전: 통과 — `/r/테스트-0.txt`",
    "- 테스트 먼저 쓴 뒤(실패가 정상): 실패 — `/r/테스트-먼저.txt`",
    "- 1차: 통과 — `/r/테스트-1.txt`",
    "- 2차: 통과 — `/r/테스트-2.txt`",
    "",
    "## 리뷰",
    "- 1차: 지적 있음 {'mid': 1} · agy gemini-4-neon-high — `/r/리뷰-1.md`",
    "- 2차: 지적 없음  · agy gemini-4-neon-high — `/r/리뷰-2.md`",
])


def _epoch_and_iso(year, month, day, hour, minute, second):
    ep = datetime(year, month, day, hour, minute, second).timestamp()
    iso = datetime.fromtimestamp(ep, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return ep, iso


class CliCardsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-cli-cards-")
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
            patch.object(pmap, "CODEX_DIR", str(self.home / ".codex" / "sessions")),
            patch.object(pmap, "AGY_ROOTS", [str(self.home / ".gemini" / "antigravity-cli")]),
            patch.object(pmap, "OPENCODE_DB", str(self.home / ".local" / "share" / "opencode" / "opencode.db")),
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

    def test_relay_status_from_progress(self):
        run = Path(self.tmp) / "run-impl"
        run.mkdir()
        (run / "지시서.md").write_text("# where was i — CLI 카드 구현\n\n내용\n", encoding="utf-8")
        (run / "진행.md").write_text(PROGRESS_IN_IMPL + "\n", encoding="utf-8")

        st = pmap.relay_status(str(run))
        self.assertEqual(st["title"], "where was i — CLI 카드 구현")
        self.assertFalse(st["ended"])
        self.assertEqual(st["now"], "구현")
        self.assertEqual(
            [c[0] for c in st["cells"]],
            ["테스트 0", "테스트 먼저", "구현", "테스트", "리뷰", "반영"],
        )
        by_step = {c[0]: c[1] for c in st["cells"]}
        self.assertEqual(by_step["테스트 0"], "done")
        self.assertEqual(by_step["테스트 먼저"], "done")
        self.assertEqual(by_step["구현"], "working")
        self.assertEqual(by_step["테스트"], "todo")
        self.assertEqual(by_step["리뷰"], "todo")
        self.assertEqual(by_step["반영"], "todo")

        # 끝난 relay + 결과.md 한 줄 요약
        run_done = Path(self.tmp) / "run-done"
        run_done.mkdir()
        (run_done / "지시서.md").write_text("# 완료 지시서\n", encoding="utf-8")
        (run_done / "진행.md").write_text(PROGRESS_FINISHED + "\n", encoding="utf-8")
        (run_done / "결과.md").write_text(RESULT_MD_FINISHED + "\n", encoding="utf-8")
        st_done = pmap.relay_status(str(run_done))
        self.assertTrue(st_done["ended"])
        self.assertIn("테스트 통과", st_done["result"])
        self.assertIn("리뷰 지적 없음", st_done["result"])

        # 진행.md 에 화면 확인 줄이 있으면 반영 뒤에 화면 확인 칸
        run_ui = Path(self.tmp) / "run-ui"
        run_ui.mkdir()
        (run_ui / "진행.md").write_text(
            PROGRESS_IN_IMPL + "\n- 17:10:00 화면 확인 시작\n", encoding="utf-8"
        )
        st_ui = pmap.relay_status(str(run_ui))
        self.assertEqual(
            [c[0] for c in st_ui["cells"]],
            ["테스트 0", "테스트 먼저", "구현", "테스트", "리뷰", "반영", "화면 확인"],
        )

    def test_relay_status_partial_files(self):
        # Review Focus 4: 빈 진행.md · 쓰다 만 줄 · 결과.md 없음 · 폴더 없음 → 예외 없이 아는 만큼만
        run_empty = Path(self.tmp) / "run-empty"
        run_empty.mkdir()
        (run_empty / "진행.md").write_text("", encoding="utf-8")
        st1 = pmap.relay_status(str(run_empty))
        self.assertFalse(st1["ended"])
        self.assertEqual(st1["title"], "run-empty")
        self.assertEqual([c[0] for c in st1["cells"]], ["테스트 0", "테스트 먼저", "구현", "테스트", "리뷰", "반영"])

        run_half = Path(self.tmp) / "run-half"
        run_half.mkdir()
        (run_half / "진행.md").write_text("- 16:52:15 테스트 0 통과\n- 16:58:33 구", encoding="utf-8")
        st2 = pmap.relay_status(str(run_half))
        self.assertFalse(st2["ended"])
        self.assertIsInstance(st2["cells"], list)

        missing = Path(self.tmp) / "run-deleted"
        st3 = pmap.relay_status(str(missing))
        self.assertFalse(st3["ended"])
        self.assertEqual(st3["title"], "run-deleted")

    def test_relay_status_start_line_is_not_a_stage(self):
        # 첫 줄 `시작 — … · 테스트 먼저 … · 구현 opencode … · 리뷰 …` 은 단계 줄이 아니다
        run = Path(self.tmp) / "run-start"
        run.mkdir()
        (run / "진행.md").write_text(
            "- 18:17:41 시작 — 저장소 /Users/me/where-was-i · 브랜치 feat/cli-cards · "
            "base ac00c46668 · 테스트 먼저 agy gemini-4-neon-high · "
            "구현 opencode opencode-go/deepseek-v4.1-flash → agy gemini-4-neon-high · "
            "리뷰 agy claude-opus-5-5-high\n",
            encoding="utf-8",
        )
        st = pmap.relay_status(str(run))
        by_step = {c[0]: c[1] for c in st["cells"]}
        self.assertEqual(st["now"], "")
        self.assertEqual(by_step["구현"], "todo")

        # 테스트 0 이 도는 동안에도 구현 칸은 todo (첫 줄의 「구현」 에 걸리지 않는다)
        with open(run / "진행.md", "a", encoding="utf-8") as f:
            f.write("- 18:17:41 테스트 0 시작\n")
        st2 = pmap.relay_status(str(run))
        by_step2 = {c[0]: c[1] for c in st2["cells"]}
        self.assertEqual(st2["now"], "테스트 0")
        self.assertEqual(by_step2["구현"], "todo")

    def test_relay_status_ended_only_on_final_line(self):
        # 지시서 규칙: 진행.md 줄이 `- HH:MM:SS 끝 —` 로 시작할 때만 끝남 (`테스트 먼저 끝 — …` 등은 아님)
        run = Path(self.tmp) / "run-stage-end"
        run.mkdir()
        (run / "진행.md").write_text(
            "\n".join([
                "- 16:52:15 테스트 0 시작",
                "- 16:52:27 테스트 0 통과",
                "- 16:52:34 테스트 먼저 시작(agy gemini-4-neon-high)",
                "- 16:58:21 테스트 먼저 끝 — SUCCESS, 347초",
                "- 17:02:44 opencode 구현 끝 — SUCCESS, 251초",
                "- 17:07:33 리뷰 1 끝 — 지적 있음 {'mid': 1}",
            ]) + "\n",
            encoding="utf-8",
        )
        st = pmap.relay_status(str(run))
        self.assertFalse(st["ended"])

        # `- HH:MM:SS 끝 —` 줄이 붙으면 그때야 ended True
        with open(run / "진행.md", "a", encoding="utf-8") as f:
            f.write("- 17:10:50 끝 — 끝남\n")
        st2 = pmap.relay_status(str(run))
        self.assertTrue(st2["ended"])

    def test_act_tense_round_trip(self):
        self.assertEqual(pmap.codex_act("npm install"), "명령 실행")
        self.assertEqual(pmap.present("명령 실행"), "명령 실행 중")
        self.assertEqual(pmap.present("테스트 실행"), "테스트 실행 중")
        self.assertEqual(pmap.present("pmap.py 고침"), "pmap.py 고치는 중")
        self.assertEqual(pmap.past("명령 실행 중"), "명령 실행")
        self.assertEqual(pmap.past("테스트 실행 중"), "테스트 실행")

    def test_cli_label_format(self):
        self.assertEqual(pmap.cli_label({"kind": "relay"}, "구현 중"), "relay 에 맡김 · 구현 중")
        self.assertEqual(
            pmap.cli_label({"kind": "opencode", "prompt": "코드 고쳐"}, "pmap.py 고치는 중"),
            "OpenCode 에 맡김 · pmap.py 고치는 중",
        )
        self.assertEqual(
            pmap.cli_label({"kind": "codex", "prompt": "테스트"}, "테스트 실행 중"),
            "Codex 에 맡김 · 테스트 실행 중",
        )

        # 지금을 모르면 prompt 앞 40자
        long_prompt = "가나다라마바사아자차카타파하가나다라마바사아자차카타파하가나다라마바사아자차카타파하가나다라마"
        got = pmap.cli_label({"kind": "agy", "prompt": long_prompt}, "")
        self.assertTrue(got.startswith("agy 에 맡김 · "), got)
        tail = got[len("agy 에 맡김 · "):]
        self.assertLessEqual(len(tail), 40)
        self.assertTrue(tail.startswith(long_prompt[:39]), tail)

        self.assertEqual(pmap.cli_label({"kind": "agy", "prompt": "로그인 구조 조사"}, ""), "agy 에 맡김 · 로그인 구조 조사")

    def test_session_map_adds_cli_card_and_keeps_direct(self):
        # CLI working + 그 뒤 새 prompt 로 직접 일하는 중 → Relay 카드 working, 「세션이 직접」 카드 working 둘 다 유지
        run_dir = Path(self.tmp) / "run-live"
        run_dir.mkdir()
        (run_dir / "지시서.md").write_text("# CLI 카드 구현\n", encoding="utf-8")
        (run_dir / "진행.md").write_text(PROGRESS_IN_IMPL + "\n", encoding="utf-8")

        sid = "sess-two-cards"
        tr_dir = Path(pmap.CLAUDE) / "projects" / "-tmp-w"
        tr_dir.mkdir(parents=True)
        tr = tr_dir / f"{sid}.jsonl"

        ep0, ts0 = _epoch_and_iso(2026, 12, 1, 16, 52, 14)
        _, ts1 = _epoch_and_iso(2026, 12, 1, 16, 59, 0)
        _, ts2 = _epoch_and_iso(2026, 12, 1, 16, 59, 5)

        tr_lines = [
            {"type": "user", "timestamp": ts0, "message": {"content": "relay 로 CLI 카드 맡겨 줘"}},
            {"type": "assistant", "timestamp": ts0, "message": {"content": [{"type": "text", "text": "relay 를 띄웠습니다."}]}},
            {"type": "user", "timestamp": ts1, "message": {"content": "README 요약도 같이 고쳐 줘"}},
            {"type": "assistant", "timestamp": ts2, "message": {"content": [
                {"type": "tool_use", "id": "ed-1", "name": "Edit", "input": {"file_path": "/tmp/w/README.md"}},
            ]}},
        ]
        tr.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in tr_lines) + "\n", encoding="utf-8")

        ev_dir = Path(pmap.HOOK_EVENTS)
        ev_dir.mkdir(parents=True, exist_ok=True)
        hook_events = [
            {"ts": ts0, "ev": "session_start", "term": "t42", "cwd": "/tmp/w", "tr": str(tr)},
            {
                "ts": ts0, "ev": "pre_tool", "tool": "Bash", "id": "tu-rel-1",
                "info": {
                    "act": "relay 에 맡기는 중",
                    "cli": {"kind": "relay", "run": str(run_dir), "repo": "/tmp/w", "brief": "지시서.md", "bg": True},
                },
            },
            {"ts": ts0, "ev": "post_tool", "tool": "Bash", "id": "tu-rel-1"},
            {"ts": ts0, "ev": "stop", "last": "relay 를 띄웠습니다."},
            {"ts": ts1, "ev": "prompt", "said": "README 요약도 같이 고쳐 줘"},
            {"ts": ts2, "ev": "pre_tool", "tool": "Edit", "id": "ed-1", "info": {"file": "README.md", "act": "README.md 고치는 중"}},
        ]
        (ev_dir / f"{sid}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in hook_events) + "\n", encoding="utf-8"
        )

        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            f"  200   100 Tue Dec  1 16:52:15 2026 python3 python3 /Users/u/.claude/tools/relay/relay.py --run {run_dir} --repo /tmp/w",
            "  300   200 Tue Dec  1 16:58:33 2026 opencode opencode run -m deepseek-v4.1-flash 구현",
        ])

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "ps" and "-axo" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=ps_text, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        pmap.reset_proc_cache()
        sess = {
            "pid": "100", "session": sid, "name": "작업칸", "named": True,
            "status": "busy", "cwd": "/tmp/w", "terminal": "t42",
            "transcript": str(tr), "hooked": True,
        }
        with patch.object(pmap.subprocess, "run", side_effect=fake_run):
            m = pmap.session_map(sess)

        self.assertEqual(m["status"], "working")
        cards = [c for ph in m.get("phases", []) for c in ph.get("cards", [])]
        relay_cards = [c for c in cards if (c.get("helpers") or [{}])[0].get("kind") == "Relay"]
        direct_cards = [c for c in cards if c.get("direct") or (c.get("helpers") or [{}])[0].get("kind") == "세션"]
        self.assertEqual(len(relay_cards), 1, msg=f"cards: {cards}")
        self.assertEqual(relay_cards[0]["state"], "working")
        self.assertTrue(relay_cards[0]["key"].startswith("cli:"))
        self.assertTrue(any(c["state"] == "working" for c in direct_cards), msg=f"direct cards: {direct_cards}")

        self.assertIn("bg_cli", m)
        self.assertEqual(len(m["bg_cli"]), 1)
        self.assertEqual(m["bg_cli"][0]["label"], "relay 에 맡김 · 구현 중")
        self.assertGreater(m["bg_cli"][0]["since"], 0)
        self.assertTrue(any(n.get("name") == "relay" for n in m.get("now", [])))

        # 세션 본체가 쉬어도(Stop) CLI 가 살아 있으면 working, asking 이면 asking 유지
        _, ts3 = _epoch_and_iso(2026, 12, 1, 17, 0, 0)
        _, ts4 = _epoch_and_iso(2026, 12, 1, 17, 0, 5)
        with open(ev_dir / f"{sid}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ts3, "ev": "stop", "last": "요약 끝"}, ensure_ascii=False) + "\n")
        pmap.reset_proc_cache()
        sess_idle = dict(sess, status="idle")
        with patch.object(pmap.subprocess, "run", side_effect=fake_run):
            m_idle = pmap.session_map(sess_idle)
        self.assertEqual(m_idle["status"], "working")
        self.assertEqual(m_idle["bg_cli"][0]["label"], "relay 에 맡김 · 구현 중")

        with open(ev_dir / f"{sid}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ts4, "ev": "permission", "tool": "Bash", "msg": "권한 확인 기다리는 중"}, ensure_ascii=False) + "\n")
        pmap.reset_proc_cache()
        with patch.object(pmap.subprocess, "run", side_effect=fake_run):
            m_ask = pmap.session_map(sess_idle)
        self.assertEqual(m_ask["status"], "asking")

    def test_session_map_shows_cli_without_hook_record(self):
        # 훅 기록이 없는 스크립트 속 자손 CLI 도 패널 카드로 나온다
        sid = "sess-no-hook"
        tr_dir = Path(pmap.CLAUDE) / "projects" / "-tmp-w"
        tr_dir.mkdir(parents=True)
        tr = tr_dir / f"{sid}.jsonl"
        ep0, ts0 = _epoch_and_iso(2026, 12, 1, 16, 52, 10)
        tr.write_text(json.dumps(
            {"type": "user", "timestamp": ts0, "message": {"content": "스크립트로 agy 띄워 줘"}},
            ensure_ascii=False) + "\n", encoding="utf-8")

        ev_dir = Path(pmap.HOOK_EVENTS)
        ev_dir.mkdir(parents=True, exist_ok=True)
        (ev_dir / f"{sid}.jsonl").write_text(json.dumps(
            {"ts": ts0, "ev": "pre_tool", "tool": "Read", "id": "r1", "info": {"act": "코드 읽는 중"}},
            ensure_ascii=False) + "\n", encoding="utf-8")

        ps_text = "\n".join([
            "  100     1 Tue Dec  1 16:52:10 2026 claude claude",
            '  250   100 Tue Dec  1 16:52:16 2026 agy agy -p "스크립트에서 조사" --model gemini-4-neon-high',
        ])

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "ps" and "-axo" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=ps_text, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        pmap.reset_proc_cache()
        sess = {
            "pid": "100", "session": sid, "name": "작업칸", "named": True,
            "status": "idle", "cwd": "/tmp/w", "terminal": "t42",
            "transcript": str(tr), "hooked": True,
        }
        with patch.object(pmap.subprocess, "run", side_effect=fake_run):
            m = pmap.session_map(sess)

        cards = [c for ph in m.get("phases", []) for c in ph.get("cards", [])]
        untracked = [c for c in cards if c.get("key") == "cli:pid:250"]
        self.assertEqual(len(untracked), 1, msg=f"cards: {cards}")
        self.assertEqual(untracked[0]["helpers"][0]["kind"], "Antigravity")

    def test_board_rows_bg_label(self):
        sessions = [
            {"terminal": "t1", "session": "s1", "name": "칸1", "agent": "claude"},
            {"terminal": "t2", "session": "s2", "name": "칸2", "agent": "claude"},
            {"terminal": "t3", "session": "s3", "name": "칸3", "agent": "claude"},
        ]
        maps = {
            "s1": {
                "bg_cli": [
                    {"label": "relay 에 맡김 · 구현 중", "since": 1796105000000},
                    {"label": "agy 에 맡김 · 넓은 조사", "since": 1796105500000},
                ]
            },
            "s2": {
                "bg_cli": [
                    {"label": "relay 에 맡김 · 구현 중", "since": 1796105000000},
                ]
            },
            "s3": {},
        }
        with patch.object(pmap, "session_map", side_effect=lambda s, argv=None: maps[s["session"]]):
            rows = pmap.board_rows(sessions)

        self.assertEqual(rows["t1"]["bg"], {"label": "relay 에 맡김 · 구현 중 외 1", "since": 1796105000000})
        self.assertEqual(rows["t2"]["bg"], {"label": "relay 에 맡김 · 구현 중", "since": 1796105000000})
        self.assertNotIn("bg", rows["t3"])

    def test_relay_watch_hidden_without_agy_watch(self):
        run_dir = Path(self.tmp) / "run-watch"
        run_dir.mkdir()
        (run_dir / "지시서.md").write_text("# 탭으로 보기 확인용 아주 긴 지시서 제목이 사십 글자를 넘을 때도 잘리는지 본다\n", encoding="utf-8")
        (run_dir / "진행.md").write_text(PROGRESS_IN_IMPL + "\n", encoding="utf-8")
        ep, _ = _epoch_and_iso(2026, 12, 1, 16, 52, 15)

        relay_cli = {
            "id": "tu-w1", "kind": "relay", "state": "working",
            "start": ep, "end": None, "pid": 200,
            "run": str(run_dir), "repo": "/tmp/w", "brief": "지시서.md",
            "prompt": "", "model": "", "bg": True, "children": [],
        }

        missing_watch = str(Path(self.tmp) / "no-such-agy_watch.py")
        with patch.dict(os.environ, {"WWI_AGY_WATCH": missing_watch}):
            cards = pmap.cli_cards([relay_cli])
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["helpers"][0]["kind"], "Relay")
        self.assertIsNone(cards[0]["cli"]["watch"])

        # agy_watch.py 파일이 있으면 watch.argv · name(40자 제한)이 채워진다
        fake_watch = Path(self.tmp) / "agy_watch.py"
        fake_watch.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
        with patch.dict(os.environ, {"WWI_AGY_WATCH": str(fake_watch)}):
            cards2 = pmap.cli_cards([relay_cli])
        watch = cards2[0]["cli"]["watch"]
        self.assertIsInstance(watch, dict)
        self.assertEqual(watch["argv"][:4], ["python3", str(fake_watch), "--run", str(run_dir)])
        self.assertIn("--repo", watch["argv"])
        self.assertIn("/tmp/w", watch["argv"])
        self.assertIn("--title", watch["argv"])
        self.assertTrue(watch["name"].startswith("relay · "))
        self.assertLessEqual(len(watch["name"]), 40)


if __name__ == "__main__":
    unittest.main()


class CliPromptTitleTest(unittest.TestCase):
    """12-13: agy -p "$(cat 지시서.md)" 처럼 셸 치환으로 준 지시는 명령 원문 대신 지시서 첫 제목을 카드 이름으로."""

    def test_reads_brief_heading_or_falls_back(self):
        import pmap
        d = tempfile.mkdtemp(prefix="wwi-cli-title-")
        brief = os.path.join(d, "brief.md")
        with open(brief, "w", encoding="utf-8") as f:
            f.write("# 지시서 — mod 코드 대조\n\n본문\n")
        self.assertEqual(pmap._cli_prompt_title(f'"$(cat {brief})"'), "지시서 — mod 코드 대조")
        self.assertEqual(pmap._cli_prompt_title('"$(cat /no/such/brief.md)"'), "brief.md 지시")
        self.assertEqual(pmap._cli_prompt_title("`cat x`"), "")
        self.assertEqual(pmap._cli_prompt_title("테스트를 고쳐 줘. 그리고 끝"), "테스트를 고쳐 줘.")
