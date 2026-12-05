"""Rex 터미널 패널(rex/wwi_rex.py)과 훅(wwi_hook.py)의 rex_block 기록 테스트."""
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
REX_DIR = str(REPO / "rex")
for p in (str(REPO), REX_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import wwi_hook  # noqa: E402
import wwi_rex  # noqa: E402

ANSI_RE = re.compile(r"\033\[[0-9;]*[A-Za-z]")
HELP_LINE = "클릭 고르기 · 더블클릭 그 칸으로 · 휠 스크롤 · f 따라가기 · q 닫기"
NO_REX_MSG = "이 세션은 Rex 칸에서 찾지 못했습니다(herdr 등 다른 곳에서 열린 세션)"


def strip_ansi(s):
    return ANSI_RE.sub("", s)


def vis_width(s):
    plain = strip_ansi(s)
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in plain)


def _iso_mins_ago(minutes):
    dt = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _make_state(sessions=None, maps=None, usage=None, where=None, ui=None):
    base_ui = {
        "sel": None,
        "open": False,
        "open_cards": set(),
        "scroll": 0,
        "follow": True,
        "msg": "",
        "here_sid": "",
    }
    if ui:
        base_ui.update(ui)
    return {
        "sessions": sessions if sessions is not None else [],
        "maps": maps if maps is not None else {},
        "usage": usage if usage is not None else [],
        "where": where if where is not None else {},
        "ui": base_ui,
    }


def _sample_card(key="c-1", title="패널 구조 정리", state="working"):
    return {
        "key": key,
        "title": title,
        "state": state,
        "time": "10:00 ~ ",
        "start_ts": _iso_mins_ago(5),
        "cells": [
            ["테스트 작성", "done", "10:05", "짐작"],
            ["구현", "working", "10:12", "짐작"],
        ],
        "done_text": "순수 함수 분리 완료",
        "now_text": "render 분리 중",
        "helpers": [
            {
                "kind": "구현",
                "name": "구현 담당",
                "model": "sonnet-4",
                "state": "working",
                "now": "render 분리 중",
            }
        ],
    }


def _sample_map(status="working", asked=None, last_words="작업을 마쳤습니다", card=None):
    c = card or _sample_card()
    return {
        "cwd": "/tmp/work/where-was-i",
        "started": "12/06",
        "days": 1,
        "helpers": 1,
        "status": status,
        "asked": asked,
        "last_words": last_words,
        "last_words_at": "10:15",
        "now": [{"name": "세션이 직접", "now": "패널 렌더링 정리 중"}],
        "ahead": "설치 스크립트 작성",
        "phases": [
            {
                "name": "1단계 정리",
                "date": "12/06",
                "goal": "화면 그리기와 입력 처리를 순수 함수로 떼기",
                "total": 1,
                "done": 0,
                "state": "working",
                "cards": [c],
            }
        ],
    }


class RexPanelRenderTests(unittest.TestCase):
    def test_pmap_path_is_relative_to_repo_root(self):
        self.assertEqual(Path(wwi_rex.PMAP).resolve(), (REPO / "pmap.py").resolve())

    def test_render_width_never_exceeds_cols_with_long_korean(self):
        long_name = "매우긴한글세션이름입니다화면폭을넘지말고말줄임표로잘려야합니다테스트"
        long_title = "지시내용이매우길어서사십칸을훨씬넘어가는경우에도카드테두리가깨지지않아야한다"
        long_words = "마지막으로한말이아주길어서화면을넘어갈때말줄임표가붙어야합니다"
        long_asked = "이작업을계속진행할까요아니면다른방식으로고쳐야할까요매우긴질문입니다"
        long_now = "아주긴현재작업내용설명입니다화면너비안에딱맞게잘려서보여야합니다"
        long_ahead = "다음할일이매우길게적혀있을때도줄바꿈없이한줄로잘려야합니다"

        now_t = time.time()
        sessions = [
            {"session": "s-blocked", "name": long_name + "1", "status": "blocked", "agent": "claude", "updated": now_t},
            {"session": "s-busy", "name": long_name + "2", "status": "busy", "agent": "claude", "updated": now_t - 10},
            {"session": "s-idle", "name": long_name + "3", "status": "idle", "agent": "codex", "updated": now_t - 600},
        ]
        long_card = {
            "key": "c-long",
            "title": long_title,
            "state": "working",
            "time": "10:00 ~ ",
            "start_ts": _iso_mins_ago(12),
            "cells": [["매우긴단계이름이들어왔을때도폭을넘지않아야함", "done", "10:05", "짐작"]],
            "done_text": "매우긴완료요약문장입니다화면너비를넘어가면안됩니다잘라야합니다",
            "now_text": long_now,
            "helpers": [
                {
                    "kind": "구현",
                    "name": "아주긴서브에이전트이름입니다",
                    "model": "claude-sonnet-4-very-long-model-name",
                    "state": "working",
                    "now": long_now,
                }
            ],
        }
        maps = {
            "s-blocked": {
                **_sample_map(status="blocked", asked=long_asked, last_words=long_words, card=long_card),
                "cwd": "/Users/example/very/deeply/nested/한글작업폴더/where-was-i",
                "now": [{"name": "아주긴담당자이름", "now": long_now}],
                "ahead": long_ahead,
            },
            "s-busy": {
                **_sample_map(status="working", last_words=long_words, card=long_card),
                "now": [{"name": "세션이 직접", "now": long_now}],
                "ahead": long_ahead,
            },
            "s-idle": _sample_map(status="idle", last_words=long_words, card=long_card),
        }
        usage = [
            {
                "provider": "claude",
                "usage": {
                    "primary": {"windowMinutes": 300, "usedPercent": 82},
                    "secondary": {"windowMinutes": 10080, "usedPercent": 45},
                },
            }
        ]
        where = {"s-busy": ("rex-1", "block:busy")}

        for cols in (40, 80, 120):
            for is_open in (False, True):
                state = _make_state(
                    sessions=sessions,
                    maps=maps,
                    usage=usage,
                    where=where,
                    ui={
                        "sel": "s-blocked",
                        "open": is_open,
                        "open_cards": {"c-long"} if is_open else set(),
                        "msg": "매우긴안내메시지입니다사십칸보다길어도줄바꿈이생기지않고잘려야합니다",
                        "here_sid": "s-blocked",
                    },
                )
                lines, _hits = wwi_rex.render(state, cols, 60)
                self.assertTrue(lines)
                for idx, line in enumerate(lines):
                    self.assertNotIn("\n", line, f"cols={cols} open={is_open} line {idx} 에 줄바꿈이 있음")
                    w = vis_width(line)
                    self.assertLessEqual(
                        w,
                        cols,
                        f"cols={cols} open={is_open} line {idx} 폭 {w} > {cols}: {strip_ansi(line)!r}",
                    )
                if cols == 40:
                    self.assertIn("…", "\n".join(strip_ansi(l) for l in lines))

    def test_scroll_clamps_to_rows_with_help_line_and_wheel_bounds(self):
        now_t = time.time()
        sessions = [
            {"session": f"s-{i}", "name": f"세션-{i}", "status": "busy", "agent": "claude", "updated": now_t - i * 10}
            for i in range(8)
        ]
        maps = {
            f"s-{i}": _sample_map(status="working", card=_sample_card(key=f"c-{i}", title=f"작업 지시 {i}"))
            for i in range(8)
        }
        state = _make_state(sessions=sessions, maps=maps, ui={"sel": "s-0"})

        rows = 12
        lines, hits = wwi_rex.render(state, 80, rows)
        self.assertEqual(len(lines), rows)
        self.assertIn(HELP_LINE, strip_ansi(lines[-1]))
        for r in hits:
            self.assertGreaterEqual(r, 0)
            self.assertLess(r, rows - 1)

        # 휠 아래(65) -> scroll 증가
        wwi_rex.handle_mouse(state, 65, 1)
        self.assertGreater(state["ui"]["scroll"], 0)
        scrolled_lines, scrolled_hits = wwi_rex.render(state, 80, rows)
        self.assertEqual(len(scrolled_lines), rows)
        self.assertIn(HELP_LINE, strip_ansi(scrolled_lines[-1]))
        self.assertNotEqual(scrolled_lines[:-1], lines[:-1])
        for r in scrolled_hits:
            self.assertGreaterEqual(r, 0)
            self.assertLess(r, rows - 1)

        # 휠 아래를 많이 보내도 맨 끝을 넘지 않는다
        for _ in range(200):
            wwi_rex.handle_mouse(state, 65, 1)
        wwi_rex.render(state, 80, rows)
        max_scroll = state["ui"]["scroll"]
        self.assertGreater(max_scroll, 0)
        self.assertLess(max_scroll, 200)

        wwi_rex.handle_mouse(state, 65, 1)
        wwi_rex.render(state, 80, rows)
        self.assertEqual(state["ui"]["scroll"], max_scroll)

        # 휠 위(64) -> 0 아래로 내려가지 않는다
        for _ in range(200):
            wwi_rex.handle_mouse(state, 64, 1)
        self.assertEqual(state["ui"]["scroll"], 0)

    def test_status_group_order_blocked_then_busy_then_idle(self):
        now_t = time.time()
        # 일부러 idle -> busy -> blocked 순으로 넣어도 blocked -> busy -> idle 순으로 나와야 한다
        sessions = [
            {"session": "s-idle", "name": "쉬는세션", "status": "idle", "agent": "claude", "updated": now_t - 300},
            {"session": "s-busy", "name": "일하는세션", "status": "busy", "agent": "claude", "updated": now_t - 10},
            {"session": "s-blocked", "name": "대기세션", "status": "blocked", "agent": "claude", "updated": now_t},
        ]
        maps = {
            "s-idle": _sample_map(status="idle", last_words="끝났습니다"),
            "s-busy": _sample_map(status="working"),
            "s-blocked": _sample_map(status="blocked", asked="진행할까요?"),
        }
        state = _make_state(
            sessions=sessions,
            maps=maps,
            where={"s-busy": ("rex-1", "block:busy")},
            ui={"sel": "s-blocked", "here_sid": "s-blocked"},
        )
        lines, hits = wwi_rex.render(state, 80, 60)
        plain = [strip_ansi(l) for l in lines]

        def first_hit(sid):
            rows = [r for r, val in hits.items() if val == ("session", sid)]
            self.assertTrue(rows, f"{sid} 의 hit 줄이 없음")
            return min(rows)

        r_blocked = first_hit("s-blocked")
        r_busy = first_hit("s-busy")
        r_idle = first_hit("s-idle")
        self.assertLess(r_blocked, r_busy)
        self.assertLess(r_busy, r_idle)

        # 상태 표식 및 ↗ · ◀ 여기 확인
        blocked_text = "\n".join(plain[r] for r, v in hits.items() if v == ("session", "s-blocked"))
        busy_text = "\n".join(plain[r] for r, v in hits.items() if v == ("session", "s-busy"))
        idle_text = "\n".join(plain[r] for r, v in hits.items() if v == ("session", "s-idle"))
        self.assertIn("◆", blocked_text)
        self.assertIn("◀ 여기", blocked_text)
        self.assertIn("●", busy_text)
        self.assertIn("↗", busy_text)
        self.assertIn("○", idle_text)

    def test_busy_session_card_uses_rounded_corners(self):
        now_t = time.time()
        sessions = [
            {"session": "s-busy", "name": "카드세션", "status": "busy", "agent": "claude", "updated": now_t},
        ]
        maps = {"s-busy": _sample_map(status="working")}
        state = _make_state(sessions=sessions, maps=maps, ui={"sel": "s-busy"})

        lines, hits = wwi_rex.render(state, 80, 40)
        busy_rows = sorted(r for r, val in hits.items() if val == ("session", "s-busy"))
        self.assertGreaterEqual(len(busy_rows), 3)

        card_lines = [strip_ansi(lines[r]).rstrip() for r in busy_rows]
        self.assertTrue(card_lines[0].startswith("╭"), f"첫 줄이 ╭ 로 시작하지 않음: {card_lines[0]!r}")
        self.assertTrue(card_lines[0].endswith("╮"), f"첫 줄이 ╮ 로 끝나지 않음: {card_lines[0]!r}")
        self.assertTrue(card_lines[-1].startswith("╰"), f"끝 줄이 ╰ 로 시작하지 않음: {card_lines[-1]!r}")
        self.assertTrue(card_lines[-1].endswith("╯"), f"끝 줄이 ╯ 로 끝나지 않음: {card_lines[-1]!r}")
        for mid in card_lines[1:-1]:
            self.assertTrue(mid.startswith("│"), f"중간 줄이 │ 로 시작하지 않음: {mid!r}")
            self.assertTrue(mid.endswith("│"), f"중간 줄이 │ 로 끝나지 않음: {mid!r}")
        self.assertIn("분째", card_lines[0])


class RexPanelInteractionTests(unittest.TestCase):
    def _two_session_state(self):
        now_t = time.time()
        sessions = [
            {"session": "s-1", "name": "첫번째", "status": "busy", "agent": "claude", "updated": now_t},
            {"session": "s-2", "name": "두번째", "status": "idle", "agent": "claude", "updated": now_t - 60},
        ]
        maps = {
            "s-1": _sample_map(status="working"),
            "s-2": _sample_map(status="idle", last_words="두번째 마지막 말"),
        }
        return _make_state(
            sessions=sessions,
            maps=maps,
            where={"s-1": ("rex-1", "block:1")},
            ui={"sel": "s-1", "open": False, "follow": True},
        )

    def test_click_session_selects_opens_disables_follow_and_toggles_close(self):
        state = self._two_session_state()
        _lines, hits = wwi_rex.render(state, 80, 40)

        s2_row = next(r for r, val in hits.items() if val == ("session", "s-2"))
        wwi_rex.handle_mouse(state, 0, s2_row + 1)

        self.assertEqual(state["ui"]["sel"], "s-2")
        self.assertTrue(state["ui"]["open"])
        self.assertFalse(state["ui"]["follow"])

        # 같은 세션을 다시 클릭하면 접힌다(더블클릭 간격 회피)
        _lines2, hits2 = wwi_rex.render(state, 80, 40)
        s2_row2 = next(r for r, val in hits2.items() if val == ("session", "s-2"))
        time.sleep(0.45)
        wwi_rex.handle_mouse(state, 0, s2_row2 + 1)

        self.assertEqual(state["ui"]["sel"], "s-2")
        self.assertFalse(state["ui"]["open"])

    def test_click_detail_card_toggles_open_cards_and_shows_cells_and_helpers(self):
        state = self._two_session_state()
        state["ui"]["sel"] = "s-1"
        state["ui"]["open"] = True

        lines1, hits1 = wwi_rex.render(state, 80, 60)
        card_hits = [(r, val[1]) for r, val in hits1.items() if val[0] == "card"]
        self.assertTrue(card_hits, "펼친 상세에 card hit 이 없음")
        card_row, card_key = card_hits[0]

        before_text = "\n".join(strip_ansi(l) for l in lines1)
        self.assertNotIn("테스트 작성", before_text)

        # 카드 줄 클릭 -> open_cards 에 key 추가 + 아래에 단계(cells)와 helpers 표시
        wwi_rex.handle_mouse(state, 0, card_row + 1)
        self.assertIn(card_key, state["ui"]["open_cards"])

        lines2, hits2 = wwi_rex.render(state, 80, 60)
        card_row2 = next(r for r, val in hits2.items() if val == ("card", card_key))
        below_text = "\n".join(strip_ansi(l) for l in lines2[card_row2 + 1 :])
        self.assertIn("테스트 작성", below_text)
        self.assertIn("10:05", below_text)
        self.assertIn("구현 담당", below_text)
        self.assertIn("sonnet-4", below_text)
        self.assertIn("render 분리 중", below_text)

        # 다시 클릭 -> open_cards 에서 제거되고 접힘
        time.sleep(0.45)
        wwi_rex.handle_mouse(state, 0, card_row2 + 1)
        self.assertNotIn(card_key, state["ui"]["open_cards"])

        lines3, _hits3 = wwi_rex.render(state, 80, 60)
        after_text = "\n".join(strip_ansi(l) for l in lines3)
        self.assertNotIn("테스트 작성", after_text)

    def test_follow_key_and_header_indicator(self):
        state = self._two_session_state()
        lines, _ = wwi_rex.render(state, 80, 40)
        self.assertIn("따라가는 중", strip_ansi(lines[0]))

        # j 키로 다른 세션을 고르면 follow 꺼짐 + 맨 윗줄에 고정
        wwi_rex.handle_key(state, b"j")
        self.assertEqual(state["ui"]["sel"], "s-2")
        self.assertFalse(state["ui"]["follow"])
        lines2, _ = wwi_rex.render(state, 80, 40)
        self.assertIn("고정", strip_ansi(lines2[0]))

        # f 키로 follow 다시 켜짐
        wwi_rex.handle_key(state, b"f")
        self.assertTrue(state["ui"]["follow"])
        lines3, _ = wwi_rex.render(state, 80, 40)
        self.assertIn("따라가는 중", strip_ansi(lines3[0]))

    def test_follow_selects_session_of_focused_block(self):
        state = self._two_session_state()
        state["ui"]["sel"] = "s-2"
        state["ui"]["follow"] = True
        state["focus_block"] = "block:1"  # where 의 s-1 칸

        wwi_rex.render(state, 80, 40)
        self.assertEqual(state["ui"]["sel"], "s-1")

    def test_g_key_on_session_without_rex_block_sets_exact_msg(self):
        state = self._two_session_state()
        state["ui"]["sel"] = "s-2"  # s-2 는 where 에 없음
        state["ui"]["open"] = True
        _lines, hits = wwi_rex.render(state, 80, 40)
        self.assertNotIn(("jump", "s-2"), hits.values())

        wwi_rex.handle_key(state, b"g")
        self.assertEqual(state["ui"]["msg"], NO_REX_MSG)

        # where 에 있는 s-1 을 펼치면 jump hit 이 생긴다
        state["ui"]["sel"] = "s-1"
        _lines2, hits2 = wwi_rex.render(state, 80, 40)
        self.assertIn(("jump", "s-1"), hits2.values())


class RexUsageLinesTests(unittest.TestCase):
    def test_usage_lines_empty_shows_loading(self):
        lines = wwi_rex.usage_lines([])
        self.assertTrue(lines)
        self.assertIn("사용량 읽는 중…", "\n".join(strip_ansi(l) for l in lines))

    def test_usage_lines_color_thresholds_red_95_yellow_75_green_40(self):
        rows_95 = [{"provider": "claude", "usage": {"primary": {"windowMinutes": 300, "usedPercent": 95}}}]
        rows_75 = [{"provider": "claude", "usage": {"primary": {"windowMinutes": 300, "usedPercent": 75}}}]
        rows_40 = [{"provider": "claude", "usage": {"primary": {"windowMinutes": 300, "usedPercent": 40}}}]

        out_95 = "\n".join(wwi_rex.usage_lines(rows_95))
        out_75 = "\n".join(wwi_rex.usage_lines(rows_75))
        out_40 = "\n".join(wwi_rex.usage_lines(rows_40))

        self.assertIn("\033[31m", out_95)
        self.assertIn("\033[33m", out_75)
        self.assertIn("\033[32m", out_40)

    def test_usage_lines_one_window_per_line(self):
        rows = [
            {
                "provider": "claude",
                "usage": {
                    "primary": {"windowMinutes": 300, "usedPercent": 95},
                    "secondary": {"windowMinutes": 10080, "usedPercent": 75},
                },
            }
        ]
        lines = wwi_rex.usage_lines(rows)
        self.assertEqual(len(lines), 2)
        self.assertIn("\033[31m", lines[0])
        self.assertIn("\033[33m", lines[1])


class HookRexBlockMetaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wwi-rex-hook-")
        self.addCleanup(self.tmp.cleanup)
        self.sessions_dir = os.path.join(self.tmp.name, "sessions")

    def test_write_session_meta_records_and_preserves_rex_block(self):
        sid = "sess-rex-meta"
        meta_path = os.path.join(self.sessions_dir, sid + ".json")

        with patch.object(wwi_hook, "SESSIONS_DIR", self.sessions_dir), \
                patch.object(wwi_hook, "find_claude_pid", return_value=4242):
            with patch.dict(os.environ, {"REX_BLOCK": "block:abc"}, clear=False):
                wwi_hook.write_session_meta(sid, {"cwd": "/tmp/work"})

            with open(meta_path, encoding="utf-8") as f:
                meta1 = json.load(f)
            self.assertEqual(meta1.get("rex_block"), "block:abc")

            # REX_BLOCK 환경 변수가 없어도 기존 rex_block 값을 유지한다
            env_without = {k: v for k, v in os.environ.items() if k != "REX_BLOCK"}
            with patch.dict(os.environ, env_without, clear=True):
                wwi_hook.write_session_meta(sid, {"cwd": "/tmp/work"})

            with open(meta_path, encoding="utf-8") as f:
                meta2 = json.load(f)
            self.assertEqual(meta2.get("rex_block"), "block:abc")

    def test_write_session_meta_without_rex_block_is_none(self):
        sid = "sess-no-rex"
        meta_path = os.path.join(self.sessions_dir, sid + ".json")
        env_without = {k: v for k, v in os.environ.items() if k != "REX_BLOCK"}

        with patch.object(wwi_hook, "SESSIONS_DIR", self.sessions_dir), \
                patch.object(wwi_hook, "find_claude_pid", return_value=4242), \
                patch.dict(os.environ, env_without, clear=True):
            wwi_hook.write_session_meta(sid, {"cwd": "/tmp/work"})

        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        self.assertIsNone(meta.get("rex_block"))


if __name__ == "__main__":
    unittest.main()
