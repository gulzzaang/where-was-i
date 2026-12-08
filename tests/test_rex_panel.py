"""Rex 터미널 패널(rex/wwi_rex.py)과 훅(wwi_hook.py)의 rex_block 기록 테스트."""
import json
import os
import re
import subprocess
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


def _sample_map(status="working", asked=None, last_words="작업을 마쳤습니다", card=None,
                source="hook+log", built="10:15", transcript=None, phases=None):
    c = card or _sample_card()
    default_phases = [
        {
            "name": "1단계 정리",
            "date": "12/06",
            "goal": "화면 그리기와 입력 처리를 순수 함수로 떼기",
            "total": 1,
            "done": 0,
            "state": "working",
            "cards": [c],
        }
    ]
    out = {
        "cwd": "/tmp/work/where-was-i",
        "started": "12/06",
        "days": 1,
        "helpers": 1,
        "status": status,
        "asked": asked,
        "last_words": last_words,
        "last_words_at": "10:15",
        "source": source,
        "built": built,
        "now": [{"name": "세션이 직접", "now": "패널 렌더링 정리 중"}],
        "ahead": "설치 스크립트 작성",
        "phases": phases if phases is not None else default_phases,
    }
    if transcript is not None:
        out["transcript"] = transcript
    return out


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
        self.assertNotIn("10:05", before_text)
        self.assertNotIn("구현 담당", before_text)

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
        self.assertNotIn("10:05", after_text)
        self.assertNotIn("구현 담당", after_text)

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


class RexUsageResetTests(unittest.TestCase):
    def test_reset_label_within_a_day_shows_time_left(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc).timestamp()
        self.assertEqual(wwi_rex.reset_label("2026-12-08T09:43:00Z", now), "1시간 43분 뒤")
        self.assertEqual(wwi_rex.reset_label("2026-12-08T08:25:00Z", now), "25분 뒤")
        self.assertEqual(wwi_rex.reset_label("2026-12-08T10:00:00Z", now), "2시간 뒤")

    def test_reset_label_over_a_day_shows_date(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc).timestamp()
        out = wwi_rex.reset_label("2026-12-10T02:00:00Z", now)
        self.assertRegex(out, r"^12/1[01] \d\d:\d\d$")

    def test_reset_label_missing_or_past_is_empty(self):
        self.assertEqual(wwi_rex.reset_label(None), "")
        self.assertEqual(wwi_rex.reset_label("2000-01-01T00:00:00Z"), "")
        self.assertEqual(wwi_rex.reset_label("not a date"), "")

    def test_usage_line_shows_reset_after_bar(self):
        import time as _t
        from datetime import datetime, timezone
        iso = datetime.fromtimestamp(_t.time() + 3 * 3600 + 90, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = [{"provider": "claude", "usage": {"primary": {"windowMinutes": 300, "usedPercent": 20, "resetsAt": iso}}}]
        line = strip_ansi(wwi_rex.usage_lines(rows)[0])
        self.assertIn("20%", line)
        self.assertIn("3시간 1분 뒤", line)


class RexUsagePlanWindowsTests(unittest.TestCase):
    def _plain(self, rows):
        return [strip_ansi(l) for l in wwi_rex.usage_lines(rows)]

    def test_codex_monthly_only_plan_shows_one_month_line(self):
        rows = [{"provider": "codex", "usage": {"primary": {"windowMinutes": 43200, "usedPercent": 1}, "secondary": None}}]
        lines = self._plain(rows)
        self.assertEqual(len(lines), 1)
        self.assertIn("월", lines[0])

    def test_unknown_window_length_gets_a_name(self):
        self.assertEqual(wwi_rex.win_label(1440), "1일")
        self.assertEqual(wwi_rex.win_label(120), "2시간")

    def test_tertiary_window_is_shown(self):
        rows = [{"provider": "opencodego", "usage": {
            "primary": {"windowMinutes": 300, "usedPercent": 0},
            "secondary": {"windowMinutes": 10080, "usedPercent": 0},
            "tertiary": {"windowMinutes": 43200, "usedPercent": 9}}}]
        lines = self._plain(rows)
        self.assertEqual(len(lines), 3)
        self.assertIn("월", lines[2])

    def test_agy_shows_5h_and_weekly_per_model_group(self):
        def item(i, m, pct, known=True):
            return {"id": i, "usageKnown": known, "window": {"windowMinutes": m, "usedPercent": pct}}
        rows = [{"provider": "antigravity", "usage": {
            "primary": {"windowMinutes": 10080, "usedPercent": 8},
            "secondary": {"windowMinutes": 10080, "usedPercent": 100},
            "extraRateWindows": [
                item("antigravity-quota-summary-gemini-5h", 300, 11),
                item("antigravity-quota-summary-gemini-weekly", 10080, 8),
                item("antigravity-quota-summary-3p-5h", 300, 0, known=False),
                item("antigravity-quota-summary-3p-weekly", 10080, 100)]}}]
        lines = self._plain(rows)
        self.assertEqual(len(lines), 4)
        self.assertIn("agy Gemini", lines[0])
        self.assertIn("5시간", lines[0])
        self.assertIn("11%", lines[0])
        self.assertIn("주", lines[1])
        self.assertIn("agy Claude", lines[2])
        self.assertIn("꺼짐", lines[2])
        self.assertIn("100%", lines[3])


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


class RexPanelDetailTests(unittest.TestCase):
    def _find_row(self, plain, pred, desc):
        for i, line in enumerate(plain):
            if pred(line):
                return i
        self.fail(f"{desc} 줄이 없음:\n" + "\n".join(plain))

    def _done_card(self, key="c-done", title="상세 레이아웃 정리", **extra):
        card = {
            "key": key,
            "title": title,
            "state": "done",
            "time": "15:32 ~ 15:57",
            "cells": [
                ["조사", "done", "15:35", ""],
                ["구현", "working", "15:45", ""],
                ["대기", "todo", "", ""],
            ],
            "done_text": "[설계 문서](https://example.com) 기준으로 상세 영역을 정리했습니다",
            "now_text": "",
            "helpers": [
                {"kind": "구현", "name": "구현 담당", "model": "sonnet-4", "state": "done", "now": "마무리"},
                {"kind": "검토", "name": "검토 담당", "model": "opus-4", "state": "done", "now": "확인"},
            ],
        }
        card.update(extra)
        return card

    def test_default_open_true_shows_detail_without_enter_or_click(self):
        now_t = time.time()
        phases = [
            {
                "name": "설계",
                "date": "12-01",
                "done": 1,
                "total": 1,
                "state": "done",
                "goal": "초기 설계",
                "cards": [self._done_card(key="p0-c0", title="설계 초안")],
            },
            {
                "name": "지시",
                "date": "12-02",
                "done": 1,
                "total": 2,
                "state": "working",
                "goal": "상세 패널 개선",
                "cards": [self._done_card(key="p1-c0", title="카드 상자 구현")],
            },
        ]
        sessions = [
            {"session": "s-1", "name": "첫번째", "status": "busy", "agent": "claude", "updated": now_t},
            {"session": "s-2", "name": "두번째", "status": "idle", "agent": "claude", "updated": now_t - 60},
        ]
        maps = {
            "s-1": _sample_map(status="working", phases=phases, source="hook+log", built="12:30"),
            "s-2": _sample_map(status="idle", last_words="두번째 끝"),
        }
        # ui 에 open 을 지정하지 않아도 기본값 True 로 처음부터 상세가 펼쳐져야 한다
        state = {"sessions": sessions, "maps": maps, "usage": [], "where": {}, "ui": {}}

        lines, hits = wwi_rex.render(state, 80, 60)
        plain = [strip_ansi(l) for l in lines]
        full = "\n".join(plain)

        self.assertTrue(state["ui"]["open"])
        self.assertIn("━━ 첫번째 ", full)
        self.assertIn("1/2", full)
        self.assertIn("[● 12-02 지시]", full)
        self.assertIn("카드 상자 구현", full)

        # 상세는 고른 세션 바로 아래, 다음 세션 위에 위치한다
        s1_last = max(r for r, v in hits.items() if v == ("session", "s-1"))
        s2_first = min(r for r, v in hits.items() if v == ("session", "s-2"))
        title_row = next(i for i, l in enumerate(plain) if l.startswith("━━ 첫번째 "))
        self.assertGreater(title_row, s1_last)
        self.assertLess(title_row, s2_first)

        # 카드 상자 둥근 테두리 확인
        card_rows = sorted(r for r, v in hits.items() if v == ("card", "p1-c0"))
        self.assertGreaterEqual(len(card_rows), 3)
        self.assertTrue(plain[card_rows[0]].startswith("╭"))
        self.assertTrue(plain[card_rows[-1]].startswith("╰"))

        # Enter 로 접고 다시 펼칠 수 있다
        wwi_rex.handle_key(state, "\r")
        self.assertFalse(state["ui"]["open"])
        lines_closed, _ = wwi_rex.render(state, 80, 60)
        self.assertNotIn("━━ 첫번째 ", "\n".join(strip_ansi(l) for l in lines_closed))

        wwi_rex.handle_key(state, "\r")
        self.assertTrue(state["ui"]["open"])

    def test_phase_defaults_to_last_when_map_arrives_after_first_render(self):
        now_t = time.time()
        design_card = self._done_card(key="late-p0", title="설계 초안 작성")
        impl_card = self._done_card(key="late-p1", title="핵심 로직 구현")
        phases = [
            {"name": "설계", "date": "12-01", "done": 1, "total": 1, "state": "done", "goal": "", "cards": [design_card]},
            {"name": "구현", "date": "12-02", "done": 1, "total": 2, "state": "working", "goal": "", "cards": [impl_card]},
        ]
        state = _make_state(
            sessions=[{"session": "s-1", "name": "세션", "status": "busy", "agent": "claude", "updated": now_t}],
            maps={},
            ui={"sel": "s-1", "open": True},
        )

        # 맵이 아직 없을 때 한 번 그리고 나서 맵이 도착해도 기본은 마지막 단계여야 한다
        wwi_rex.render(state, 80, 60)
        self.assertNotIn("_phase_sid", state["ui"])
        state["maps"]["s-1"] = _sample_map(status="working", phases=phases)

        lines, _ = wwi_rex.render(state, 80, 60)
        full = "\n".join(strip_ansi(l) for l in lines)
        self.assertEqual(state["ui"]["phase"], 1)
        self.assertIn("핵심 로직 구현", full)
        self.assertNotIn("설계 초안 작성", full)

    def test_detail_layout_order_status_progress_and_last_words(self):
        now_t = time.time()
        sessions = [{"session": "s-1", "name": "패널세션", "status": "busy", "agent": "claude", "updated": now_t}]
        phases = [
            {
                "name": "구현",
                "date": "12-06",
                "done": 2,
                "total": 5,
                "state": "working",
                "goal": "목표",
                "cards": [self._done_card(key="c-1")],
            }
        ]
        m = _sample_map(status="working", last_words="짧은 마지막 말", phases=phases, source="hook+log", built="14:25")
        m["days"] = 3
        m["helpers"] = 4
        m["last_words_at"] = "14:20"
        state = _make_state(
            sessions=sessions,
            maps={"s-1": m},
            where={"s-1": ("rex-1", "block:1")},
            ui={"sel": "s-1", "open": True},
        )

        lines, hits = wwi_rex.render(state, 80, 60)
        plain = [strip_ansi(l) for l in lines]

        # 1. 제목 줄: ━━ <이름> 뒤를 ━ 로 폭 끝까지 굵게 채움
        r_title = self._find_row(plain, lambda l: l.startswith("━━ 패널세션 "), "제목")
        self.assertEqual(vis_width(lines[r_title]), 80)
        self.assertTrue(plain[r_title].endswith("━"))
        self.assertIn("\033[1m", lines[r_title])

        # 2. 상태 줄 (흐리게)
        r_status = self._find_row(plain, lambda l: "작업 중 · 3일째 · 서브에이전트 4" in l, "상태")
        self.assertIn("\033[2m", lines[r_status])

        # 3. 이동 줄
        r_jump = next(r for r, v in hits.items() if v == ("jump", "s-1"))
        self.assertIn("[ ↗ 이 세션 칸으로 가기 ]", plain[r_jump])

        # 4. 진행 막대: █ 초록, ░ 흐리게, 뒤에 2/5 (완료 아니므로 끝 없음)
        r_prog = self._find_row(plain, lambda l: "█" in l and " 2/5" in l, "진행 막대")
        self.assertIn("░", plain[r_prog])
        self.assertNotIn(" 끝", plain[r_prog])
        self.assertIn("\033[32m", lines[r_prog])
        self.assertIn("\033[2m", lines[r_prog])
        bar_len = plain[r_prog].count("█") + plain[r_prog].count("░")
        self.assertLessEqual(bar_len, 80 - 12)

        # 5. 마지막 말 · 6. 지금 · 다음 · 지나온 길 · 바닥 상태 줄 순서
        r_last = self._find_row(plain, lambda l: "마지막 말 14:20  짧은 마지막 말" in l, "마지막 말")
        r_now = next(i for i, l in enumerate(plain) if "지금" in l and "패널 렌더링 정리 중" in l and i > r_title)
        r_ahead = next(i for i, l in enumerate(plain) if "다음" in l and "설치 스크립트 작성" in l and i > r_title)
        r_road = self._find_row(plain, lambda l: "지나온 길" in l, "지나온 길")
        r_source = self._find_row(plain, lambda l: "훅 + 대화 기록 · 14:25" in l, "바닥 상태")
        self.assertLess(r_title, r_status)
        self.assertLess(r_status, r_jump)
        self.assertLess(r_jump, r_prog)
        self.assertLess(r_prog, r_last)
        self.assertLess(r_last, r_now)
        self.assertLess(r_now, r_ahead)
        self.assertLess(r_ahead, r_road)
        self.assertLess(r_road, r_source)

        # 상태 문구 분기: idle -> 쉬는 중, blocked / asked -> 기다리는 중
        for st, asked, expected in (
            ("idle", None, "쉬는 중 · 2일째 · 서브에이전트 0"),
            ("blocked", None, "기다리는 중 · 2일째 · 서브에이전트 0"),
            ("working", "계속할까요?", "기다리는 중 · 2일째 · 서브에이전트 0"),
        ):
            with self.subTest(status=st, asked=asked):
                m2 = _sample_map(status=st, asked=asked, phases=phases)
                m2["days"] = 2
                m2["helpers"] = 0
                st2 = _make_state(
                    sessions=[{"session": "s-1", "name": "패널세션", "status": "idle", "agent": "claude", "updated": now_t}],
                    maps={"s-1": m2},
                    ui={"sel": "s-1", "open": True},
                )
                l2, _ = wwi_rex.render(st2, 80, 60)
                self.assertIn(expected, "\n".join(strip_ansi(x) for x in l2))

        # done == total 이면 뒤에 " 끝" 이 붙고 ░ 가 없다
        done_phases = [{**phases[0], "done": 3, "total": 3, "state": "done"}]
        st_done = _make_state(
            sessions=sessions,
            maps={"s-1": _sample_map(status="working", phases=done_phases)},
            ui={"sel": "s-1", "open": True},
        )
        l_done, _ = wwi_rex.render(st_done, 80, 60)
        p_done = [strip_ansi(x) for x in l_done]
        prog_line = next(x for x in p_done if " 3/3 끝" in x)
        self.assertIn("█", prog_line)
        self.assertNotIn("░", prog_line)

        # 긴 마지막 말은 최대 2줄로 줄바꿈되고 넘치면 …
        long_last = "매우긴마지막말입니다사십칸화면을훨씬넘어가서두줄로줄바꿈되고그마저도넘치면말줄임표가끝에붙어야합니다계속이어지는긴문장"
        m_long = _sample_map(status="working", last_words=long_last, phases=phases)
        m_long["last_words_at"] = "14:20"
        st_long = _make_state(sessions=sessions, maps={"s-1": m_long}, ui={"sel": "s-1", "open": True})
        l_long, _ = wwi_rex.render(st_long, 40, 60)
        p_long = [strip_ansi(x) for x in l_long]
        idx_last = next(i for i, x in enumerate(p_long) if "마지막 말 14:20" in x)
        idx_now = next(i for i, x in enumerate(p_long) if i > idx_last and "지금" in x)
        last_block = [x for x in p_long[idx_last:idx_now] if x.strip()]
        self.assertEqual(len(last_block), 2)
        self.assertTrue(last_block[-1].rstrip().endswith("…"))

    def test_detail_source_footer_variants(self):
        now_t = time.time()
        sessions = [{"session": "s-1", "name": "세션", "status": "idle", "agent": "claude", "updated": now_t}]
        for source, built, expected in (
            ("hook+log", "15:00", "훅 + 대화 기록 · 15:00"),
            ("db", "15:01", "OpenCode 기록에서 읽음 · 15:01"),
            ("log", "15:02", "대화 기록에서 읽음 · 15:02"),
        ):
            with self.subTest(source=source):
                state = _make_state(
                    sessions=sessions,
                    maps={"s-1": _sample_map(status="idle", source=source, built=built)},
                    ui={"sel": "s-1", "open": True},
                )
                lines, _ = wwi_rex.render(state, 80, 60)
                matched = [l for l in lines if expected in strip_ansi(l)]
                self.assertTrue(matched, f"상태 줄 {expected!r} 이 없음")
                self.assertIn("\033[2m", matched[0])

    def test_phase_chips_render_click_switch_and_reset_on_session_change(self):
        now_t = time.time()
        s1_phases = [
            {
                "name": "설계",
                "date": "12-01",
                "done": 1,
                "total": 1,
                "state": "done",
                "goal": "초기 설계",
                "cards": [self._done_card(key="p0-c0", title="설계 초안 작성")],
            },
            {
                "name": "구현",
                "date": "12-02",
                "done": 1,
                "total": 2,
                "state": "working",
                "goal": "본 구현",
                "cards": [self._done_card(key="p1-c0", title="핵심 로직 구현")],
            },
        ]
        s2_phases = [
            {
                "name": "준비",
                "date": "12-03",
                "done": 1,
                "total": 1,
                "state": "done",
                "goal": "준비",
                "cards": [self._done_card(key="s2-p0", title="두번째 이전 카드")],
            },
            {
                "name": "검증",
                "date": "12-04",
                "done": 0,
                "total": 1,
                "state": "todo",
                "goal": "검증",
                "cards": [self._done_card(key="s2-p1", title="두번째 최신 카드")],
            },
        ]
        sessions = [
            {"session": "s-1", "name": "첫번째", "status": "busy", "agent": "claude", "updated": now_t},
            {"session": "s-2", "name": "두번째", "status": "idle", "agent": "claude", "updated": now_t - 60},
        ]
        state = _make_state(
            sessions=sessions,
            maps={
                "s-1": _sample_map(status="working", phases=s1_phases),
                "s-2": _sample_map(status="idle", phases=s2_phases),
            },
            ui={"sel": "s-1", "open": True},
        )

        lines, hits = wwi_rex.render(state, 80, 60)
        plain = [strip_ansi(l) for l in lines]
        full = "\n".join(plain)

        # 지나온 길 바로 다음 줄에 단계 칩 한 줄
        r_road = next(i for i, l in enumerate(plain) if "지나온 길" in l)
        chip_line_raw = lines[r_road + 1]
        chip_line = plain[r_road + 1]
        self.assertIn("[✓ 12-01 설계]", chip_line)
        self.assertIn("[● 12-02 구현]", chip_line)
        self.assertIn("\033[34m", chip_line_raw)
        # 기본은 마지막 단계(1번) 카드만 보인다
        self.assertIn("핵심 로직 구현", full)
        self.assertNotIn("설계 초안 작성", full)

        # 단계 칩 클릭 -> ui["phase"] 가 바뀌고 그 단계 카드 제목이 보인다
        phase_hits = [(r, val[1]) for r, val in hits.items() if val[0] == "phase"]
        self.assertTrue(phase_hits, "단계 칩 hit 이 없음")
        zero_hits = [(r, v) for r, v in phase_hits if v == 0]
        self.assertTrue(zero_hits, f"0번 단계 칩 hit 이 없음: {phase_hits}")
        chip_row, _ = zero_hits[0]
        wwi_rex.handle_mouse(state, 0, chip_row + 1)
        self.assertEqual(state["ui"].get("phase"), 0)

        lines2, hits2 = wwi_rex.render(state, 80, 60)
        full2 = "\n".join(strip_ansi(l) for l in lines2)
        self.assertIn("설계 초안 작성", full2)
        self.assertNotIn("핵심 로직 구현", full2)

        # 열 좌표를 주면 그 자리의 칩(최신 단계로 되돌아가기 포함)을 고른다
        chip_row2 = next(r for r, v in hits2.items() if v[0] == "phase")
        chip_line2 = strip_ansi(lines2[chip_row2])
        for label, expected in (("[● 12-02 구현]", 1), ("[✓ 12-01 설계]", 0)):
            start_char = chip_line2.index(label)
            x = vis_width(chip_line2[:start_char]) + 1
            wwi_rex.handle_mouse(state, 0, chip_row2 + 1, x)
            self.assertEqual(state["ui"].get("phase"), expected, label)

        # 칩 사이 여백 · 오른쪽 빈 곳을 눌러도 단계가 바뀌지 않는다
        spans = state["ui"]["chip_spans"][chip_row2]
        before = state["ui"].get("phase")
        wwi_rex.handle_mouse(state, 0, chip_row2 + 1, spans[0][1])
        self.assertEqual(state["ui"].get("phase"), before)
        far_x = max(end for _start, end, _i in spans) + 2
        wwi_rex.handle_mouse(state, 0, chip_row2 + 1, far_x)
        self.assertEqual(state["ui"].get("phase"), before)

        # 세션을 바꾸면 기본(마지막 단계)으로 돌아가고 그 밖 상태 칩 표식(·) 확인
        wwi_rex.handle_key(state, "j")
        self.assertEqual(state["ui"]["sel"], "s-2")
        lines3, _ = wwi_rex.render(state, 80, 60)
        full3 = "\n".join(strip_ansi(l) for l in lines3)
        self.assertIn("[· 12-04 검증]", full3)
        self.assertIn("두번째 최신 카드", full3)
        self.assertNotIn("두번째 이전 카드", full3)

        # 한 줄에 안 들어가면 최근 것부터 들어가는 만큼만
        many_phases = [
            {
                "name": f"단계{i}",
                "date": f"12-0{i}",
                "done": 1,
                "total": 1,
                "state": "done",
                "goal": "",
                "cards": [self._done_card(key=f"m-{i}", title=f"카드 {i}")],
            }
            for i in range(1, 6)
        ]
        st_many = _make_state(
            sessions=[sessions[0]],
            maps={"s-1": _sample_map(status="working", phases=many_phases)},
            ui={"sel": "s-1", "open": True},
        )
        l_many, _ = wwi_rex.render(st_many, 40, 60)
        p_many = [strip_ansi(l) for l in l_many]
        r_road_m = next(i for i, l in enumerate(p_many) if "지나온 길" in l)
        chips_narrow = p_many[r_road_m + 1]
        self.assertLessEqual(vis_width(l_many[r_road_m + 1]), 40)
        self.assertIn("[✓ 12-05 단계5]", chips_narrow)
        self.assertNotIn("[✓ 12-01 단계1]", chips_narrow)

    def test_done_working_cards_cells_bg_helpers_max_8_and_none_key(self):
        now_t = time.time()
        sessions = [{"session": "s-1", "name": "세션", "status": "busy", "agent": "claude", "updated": now_t}]

        done_bg_card = self._done_card(
            key="c-bg",
            title="[문서](https://example.com) 정리",
            cli={"kind": "codex", "bg": True, "watch": None},
        )
        working_helper_card = {
            "key": "c-work",
            "title": "진행 중인 작업",
            "state": "working",
            "time": "16:00 ~ ",
            "cells": [],
            "done_text": "",
            "now_text": "",
            "helpers": [
                {"kind": "세션", "name": "세션이 직접", "model": "", "state": "working", "now": "코드 분석 중"},
            ],
        }
        working_nomodel_card = {
            "key": None,
            "title": "모델 없는 맡김",
            "state": "working",
            "time": "16:05 ~ ",
            "cells": [
                ["아주긴첫단계이름", "done", "16:01", ""],
                ["아주긴둘째단계이름", "done", "16:02", ""],
                ["아주긴셋째단계이름", "done", "16:03", ""],
                ["마지막단계", "working", "16:05", ""],
            ],
            "done_text": "",
            "now_text": "직접 작업 중",
            "helpers": [{"kind": "탐색", "name": "탐색기", "model": "", "state": "working", "now": "읽기"}],
        }
        phases = [
            {
                "name": "작업",
                "date": "12-06",
                "done": 1,
                "total": 3,
                "state": "working",
                "goal": "",
                "cards": [done_bg_card, working_helper_card, working_nomodel_card],
            }
        ]
        state = _make_state(
            sessions=sessions,
            maps={"s-1": _sample_map(status="working", phases=phases)},
            ui={"sel": "s-1", "open": True},
        )

        lines, hits = wwi_rex.render(state, 80, 80)
        plain = [strip_ansi(l) for l in lines]

        # done + cli.bg 카드: 초록 ✓, clean 된 제목, 뒤에서 + time, done_text, ▰cells 색, helpers 외 N
        bg_rows = sorted(r for r, v in hits.items() if v == ("card", "c-bg"))
        self.assertTrue(bg_rows)
        bg_raw = [lines[r] for r in bg_rows]
        bg_plain = [plain[r] for r in bg_rows]
        bg_text = "\n".join(bg_plain)
        self.assertIn("✓", bg_plain[0])
        self.assertIn("\033[32m", bg_raw[0])
        self.assertIn("문서 정리", bg_plain[0])
        self.assertNotIn("https://example.com", bg_text)
        self.assertIn("뒤에서 15:32 ~ 15:57", bg_plain[0])
        self.assertIn("설계 문서 기준으로 상세 영역을 정리했습니다", bg_text)
        step_idx = next(i for i, l in enumerate(bg_plain) if "▰조사" in l)
        self.assertIn("▰구현", bg_plain[step_idx])
        self.assertIn("▰대기", bg_plain[step_idx])
        self.assertIn("\033[32m", bg_raw[step_idx])
        self.assertIn("\033[34m", bg_raw[step_idx])
        self.assertIn("\033[2m", bg_raw[step_idx])
        self.assertIn("구현 · sonnet-4 외 1", bg_text)

        # working 카드(now_text 비어 있음 -> working helper 의 now 사용, cells 없음, kind=="세션" 맡김 줄 생략)
        work_rows = sorted(r for r, v in hits.items() if v == ("card", "c-work"))
        self.assertTrue(work_rows)
        work_plain = [plain[r] for r in work_rows]
        work_text = "\n".join(work_plain)
        self.assertIn("●", work_plain[0])
        self.assertIn("\033[34m", lines[work_rows[0]])
        self.assertIn("지금 · 코드 분석 중", work_text)
        self.assertNotIn("▰", work_text)
        self.assertNotIn("세션 ·", work_text)

        # key=None 카드는 <단계 번호>-<카드 번호> key 를 받고, model 없는 helper 는 kind 만 표시
        none_keys = sorted({v[1] for v in hits.values() if v[0] == "card" and v[1] not in ("c-bg", "c-work")})
        self.assertEqual(len(none_keys), 1)
        self.assertRegex(none_keys[0], r"^\d+-\d+$")
        none_rows = sorted(r for r, v in hits.items() if v == ("card", none_keys[0]))
        none_text = "\n".join(plain[r] for r in none_rows)
        self.assertIn("지금 · 직접 작업 중", none_text)
        self.assertIn("탐색", none_text)
        self.assertNotIn("탐색 ·", none_text)

        # 좁은 폭(40)에서 cells 가 넘치면 앞쪽을 잘라 … 로 시작하며 최근 것이 보인다
        l40, h40 = wwi_rex.render(state, 40, 80)
        p40 = [strip_ansi(l) for l in l40]
        nk40 = next(v[1] for v in h40.values() if v[0] == "card" and v[1] not in ("c-bg", "c-work"))
        r40 = sorted(r for r, v in h40.items() if v == ("card", nk40))
        step_narrow = next(p40[r] for r in r40 if "▰" in p40[r])
        self.assertIn("…", step_narrow)
        self.assertIn("▰마지막단계", step_narrow)
        self.assertNotIn("아주긴첫단계이름", step_narrow)

        # 카드가 10개여도 최근 것부터 최대 8개만 표시
        ten_cards = [self._done_card(key=f"k-{i}", title=f"카드-{i}") for i in range(10)]
        st_ten = _make_state(
            sessions=sessions,
            maps={"s-1": _sample_map(status="working", phases=[{**phases[0], "cards": ten_cards}])},
            ui={"sel": "s-1", "open": True},
        )
        l_ten, _ = wwi_rex.render(st_ten, 80, 120)
        p_ten = "\n".join(strip_ansi(l) for l in l_ten)
        self.assertIn("카드-9", p_ten)
        self.assertIn("카드-2", p_ten)
        self.assertNotIn("카드-1", p_ten)
        self.assertNotIn("카드-0", p_ten)
        self.assertLess(p_ten.index("카드-9"), p_ten.index("카드-8"))

        # done 카드의 긴 done_text 는 최대 2줄까지만 표시된다(cells · helpers 없이 확인)
        long_done = {
            "key": "c-done-long",
            "title": "긴 완료 설명",
            "state": "done",
            "time": "16:10 ~ 16:20",
            "cells": [],
            "done_text": "완료요약문이아주길어서사십칸짜리상자안에서두줄을훨씬넘어가더라도최대두줄까지만표시하고넘치는부분은줄임표로끝나야합니다계속이어집니다",
            "now_text": "",
            "helpers": [],
        }
        st_ld = _make_state(
            sessions=sessions,
            maps={"s-1": _sample_map(status="working", phases=[{**phases[0], "cards": [long_done]}])},
            ui={"sel": "s-1", "open": True},
        )
        l_ld, h_ld = wwi_rex.render(st_ld, 40, 60)
        ld_rows = sorted(r for r, v in h_ld.items() if v == ("card", "c-done-long"))
        # 첫 줄(╭) + done_text 최대 2줄 + 끝 줄(╰) = 최대 4줄
        self.assertLessEqual(len(ld_rows), 4)
        self.assertGreaterEqual(len(ld_rows), 3)

    def test_watch_link_visibility_and_click_sets_ui_watch_purely(self):
        now_t = time.time()
        sessions = [{"session": "s-1", "name": "세션", "status": "busy", "agent": "claude", "updated": now_t}]
        cli_watch_card = self._done_card(
            key="c-cli-watch",
            title="코덱스 작업",
            cli={
                "kind": "codex",
                "bg": True,
                "watch": {"argv": ["python3", "watch.py", "--cli", "codex"], "name": "Codex · 코덱스 작업"},
            },
        )
        subagent_watch_card = self._done_card(
            key="c-sub-watch",
            title="서브에이전트 작업",
            helpers=[{"kind": "구현", "name": "탐색기", "model": "sonnet-4", "state": "done", "agent_id": "ag-1"}],
        )
        cli_no_watch_card = self._done_card(
            key="c-cli-nowatch",
            title="볼 수 없는 CLI",
            cli={"kind": "codex", "bg": False, "watch": None},
            helpers=[{"kind": "Codex", "name": "codex", "model": "o3", "state": "done", "agent_id": "ag-x"}],
        )
        session_kind_card = self._done_card(
            key="c-sess-kind",
            title="직접 작업",
            helpers=[{"kind": "세션", "name": "세션이 직접", "model": "", "state": "done", "agent_id": "ag-y"}],
        )
        external_kind_card = self._done_card(
            key="c-external-kind",
            title="외부 CLI 작업",
            helpers=[{"kind": "Codex", "name": "코덱스", "model": "o3", "state": "done", "agent_id": "ag-z"}],
        )
        phases = [
            {
                "name": "단계",
                "date": "12-06",
                "done": 4,
                "total": 4,
                "state": "done",
                "goal": "",
                "cards": [cli_watch_card, subagent_watch_card, cli_no_watch_card, session_kind_card, external_kind_card],
            }
        ]
        state = _make_state(
            sessions=sessions,
            maps={"s-1": _sample_map(status="working", phases=phases, transcript="/tmp/s-1.jsonl")},
            ui={"sel": "s-1", "open": True},
        )

        with patch("subprocess.run") as mock_run:
            lines, hits = wwi_rex.render(state, 80, 100)
            plain = [strip_ansi(l) for l in lines]

            # cli.watch 카드: [탭으로 보기](파랑) 줄의 hit 은 ("watch", key)
            w_rows = [r for r, v in hits.items() if v == ("watch", "c-cli-watch")]
            self.assertEqual(len(w_rows), 1)
            self.assertIn("[탭으로 보기]", plain[w_rows[0]])
            self.assertIn("\033[34m", lines[w_rows[0]])

            # transcript + agent_id 서브에이전트 카드도 [탭으로 보기] 가 보인다
            sub_w_rows = [r for r, v in hits.items() if v == ("watch", "c-sub-watch")]
            self.assertEqual(len(sub_w_rows), 1)
            self.assertIn("[탭으로 보기]", plain[sub_w_rows[0]])

            # cli.watch 없음 / kind=="세션" / 외부 CLI(Codex) 맡김 카드는 watch hit 없음
            self.assertNotIn(("watch", "c-cli-nowatch"), hits.values())
            self.assertNotIn(("watch", "c-sess-kind"), hits.values())
            self.assertNotIn(("watch", "c-external-kind"), hits.values())

            # 클릭하면 ui["watch"] 에 key 를 표시만 하고 subprocess 를 부르지 않는다
            wwi_rex.handle_mouse(state, 0, w_rows[0] + 1)
            self.assertEqual(state["ui"].get("watch"), "c-cli-watch")
            mock_run.assert_not_called()

    def test_turns_collapsed_and_toggle_open_conv(self):
        now_t = time.time()
        last_said = "두 번째 지시는 스물네 글자를 훌쩍 넘어가서 말줄임표가 붙어야 합니다"
        card = self._done_card(
            key="c-turns",
            title="대화 있는 카드",
            turns=[
                {"time": "15:10", "said": "첫 번째 지시입니다", "last": "첫 번째 답변입니다", "state": "done"},
                {"time": "15:25", "said": last_said, "last": "두 번째 답변입니다", "state": "done"},
            ],
        )
        sessions = [{"session": "s-1", "name": "세션", "status": "busy", "agent": "claude", "updated": now_t}]
        phases = [{"name": "단계", "date": "12-06", "done": 1, "total": 1, "state": "done", "goal": "", "cards": [card]}]
        state = _make_state(
            sessions=sessions,
            maps={"s-1": _sample_map(status="working", phases=phases)},
            ui={"sel": "s-1", "open": True},
        )

        lines1, hits1 = wwi_rex.render(state, 80, 60)
        plain1 = [strip_ansi(l) for l in lines1]
        conv_rows = [r for r, v in hits1.items() if v == ("conv", "c-turns")]
        self.assertEqual(len(conv_rows), 1)
        conv_line = plain1[conv_rows[0]]
        self.assertIn("  › 대화 2개  마지막 「", conv_line)
        self.assertIn(f"{last_said[:24]}…", conv_line)
        self.assertNotIn("첫 번째 지시입니다", "\n".join(plain1))

        # 클릭 -> ui["open_conv"] 에 key 추가, ⌄ 로 바뀌고 turns 가 최근 것부터 2줄씩 펼쳐진다
        wwi_rex.handle_mouse(state, 0, conv_rows[0] + 1)
        self.assertIsInstance(state["ui"].get("open_conv"), set)
        self.assertIn("c-turns", state["ui"]["open_conv"])

        lines2, hits2 = wwi_rex.render(state, 80, 60)
        plain2 = [strip_ansi(l) for l in lines2]
        conv_row2 = next(r for r, v in hits2.items() if v == ("conv", "c-turns"))
        self.assertIn("  ⌄ 대화 2개", plain2[conv_row2])

        r_t2_said = next(i for i, l in enumerate(plain2) if l.startswith("    15:25 나: "))
        r_t2_last = next(i for i, l in enumerate(plain2) if l.startswith("         답: 두 번째 답변입니다"))
        r_t1_said = next(i for i, l in enumerate(plain2) if l.startswith("    15:10 나: 첫 번째 지시입니다"))
        r_t1_last = next(i for i, l in enumerate(plain2) if l.startswith("         답: 첫 번째 답변입니다"))
        self.assertLess(conv_row2, r_t2_said)
        self.assertLess(r_t2_said, r_t2_last)
        self.assertLess(r_t2_last, r_t1_said)
        self.assertLess(r_t1_said, r_t1_last)

        # 다시 클릭 -> 접힘
        wwi_rex.handle_mouse(state, 0, conv_row2 + 1)
        self.assertNotIn("c-turns", state["ui"]["open_conv"])
        lines3, _ = wwi_rex.render(state, 80, 60)
        self.assertNotIn("첫 번째 지시입니다", "\n".join(strip_ansi(l) for l in lines3))

    def test_detail_width_and_card_box_exact_width_at_24_40_80(self):
        now_t = time.time()
        sessions = [
            {"session": "s-1", "name": "매우긴한글세션이름테스트입니다", "status": "busy", "agent": "claude", "updated": now_t},
        ]
        card1 = self._done_card(
            key="c-wide-1",
            title="아주긴카드제목입니다스물네칸에서도상자폭이정확히맞아야합니다",
            done_text="완료설명이매우길어서두줄로줄바꿈되고말줄임표가붙어야합니다계속이어집니다",
            cli={
                "kind": "codex",
                "bg": True,
                "watch": {"argv": ["python3", "watch.py"], "name": "Codex · 긴이름"},
            },
            turns=[
                {"time": "15:10", "said": "아주긴사용자질문문장입니다잘려야합니다", "last": "아주긴답변문장입니다잘려야합니다", "state": "done"},
            ],
        )
        card2 = {
            "key": "c-wide-2",
            "title": "작업중인아주긴카드제목입니다",
            "state": "working",
            "time": "16:00 ~ ",
            "cells": [["첫단계이름이길어요", "done", "16:01", ""], ["둘째단계이름이길어요", "working", "16:02", ""]],
            "done_text": "",
            "now_text": "지금진행중인아주긴설명문장입니다",
            "helpers": [{"kind": "구현", "name": "구현담당", "model": "claude-sonnet-4", "state": "working", "now": "작업중"}],
        }
        phases = [
            {"name": "1단계아주긴이름", "date": "12-01", "done": 1, "total": 1, "state": "done", "goal": "", "cards": [card1]},
            {"name": "2단계아주긴이름", "date": "12-02", "done": 1, "total": 2, "state": "working", "goal": "", "cards": [card1, card2]},
        ]
        m = _sample_map(
            status="working",
            last_words="매우긴마지막말입니다폭이제한될때도절대넘치지않아야합니다",
            phases=phases,
            source="hook+log",
            built="16:10",
            transcript="/tmp/s-1.jsonl",
        )
        for cols in (24, 40, 80):
            with self.subTest(cols=cols):
                state = _make_state(
                    sessions=sessions,
                    maps={"s-1": m},
                    where={"s-1": ("rex-1", "block:1")},
                    ui={"sel": "s-1", "open": True, "open_conv": {"c-wide-1"}},
                )
                lines, hits = wwi_rex.render(state, cols, 120)
                for idx, line in enumerate(lines):
                    self.assertNotIn("\n", line)
                    lw = wwi_rex.w(wwi_rex.strip_ansi(line))
                    self.assertLessEqual(lw, cols, f"cols={cols} line {idx} 폭 {lw} > {cols}: {strip_ansi(line)!r}")

                box_rows = [r for r, v in hits.items() if v[0] in ("card", "watch")]
                self.assertTrue(box_rows, f"cols={cols} 에 카드 상자 줄이 없음")
                for r in box_rows:
                    text = strip_ansi(lines[r])
                    lw = wwi_rex.w(wwi_rex.strip_ansi(lines[r]))
                    self.assertEqual(lw, cols, f"cols={cols} 카드 상자 line {r} 폭 {lw} != {cols}: {text!r}")
                    # 상자 테두리가 잘리지 않았는지도 함께 본다(│ 가 … 로 바뀌면 잡힌다)
                    if text.startswith("╭"):
                        self.assertTrue(text.endswith("╮"), f"cols={cols} top line {r}: {text!r}")
                    elif text.startswith("╰"):
                        self.assertTrue(text.endswith("╯"), f"cols={cols} bottom line {r}: {text!r}")
                    else:
                        self.assertTrue(text.startswith("│"), f"cols={cols} body line {r}: {text!r}")
                        self.assertTrue(text.endswith("│"), f"cols={cols} body line {r}: {text!r}")


class RexPanelOpenWatchTests(unittest.TestCase):
    def _state_with_card(self, card, transcript="/tmp/sessions/sess-1.jsonl"):
        phases = [{"name": "단계", "date": "12-06", "done": 0, "total": 1, "state": "working", "goal": "", "cards": [card]}]
        return _make_state(
            sessions=[{"session": "s-1", "name": "세션", "status": "busy", "agent": "claude", "updated": time.time()}],
            maps={"s-1": _sample_map(status="working", phases=phases, transcript=transcript)},
            ui={"sel": "s-1", "open": True},
        )

    def _proc(self, cmd, returncode=0, stdout="", stderr=""):
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)

    def test_open_watch_cli_watch_opens_new_window(self):
        watch_argv = ["python3", str(REPO / "watch.py"), "--cli", "codex", "--rollout", "/tmp/r.jsonl"]
        card = {
            "key": "cli:1",
            "title": "코덱스 실행",
            "state": "working",
            "time": "16:00 ~ ",
            "cells": [],
            "helpers": [],
            "cli": {"kind": "codex", "bg": True, "watch": {"argv": watch_argv, "name": "Codex · 코덱스 실행"}},
        }
        state = self._state_with_card(card)
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[:3] == ["rex", "window", "ls"]:
                return self._proc(cmd, 0, json.dumps({"windows": [{"window_id": "w-0", "label": "다른 창"}]}))
            return self._proc(cmd, 0, "")

        with patch("subprocess.run", side_effect=fake_run):
            wwi_rex.open_watch(state, "s-1", "cli:1")

        self.assertEqual(calls[0], ["rex", "window", "ls", "--json"])
        self.assertEqual(calls[1], ["rex", "window", "new", "Codex · 코덱스 실행", "--", *watch_argv])

    def test_open_watch_focuses_existing_window_with_same_label(self):
        card = {
            "key": "cli:2",
            "title": "코덱스 실행",
            "state": "working",
            "time": "16:00 ~ ",
            "cells": [],
            "helpers": [],
            "cli": {"kind": "codex", "bg": True, "watch": {"argv": ["python3", "watch.py"], "name": "Codex · 코덱스 실행"}},
        }
        state = self._state_with_card(card)
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[:3] == ["rex", "window", "ls"]:
                return self._proc(cmd, 0, json.dumps({"windows": [{"window_id": "w-42", "label": "Codex · 코덱스 실행"}]}))
            return self._proc(cmd, 0, "")

        with patch("subprocess.run", side_effect=fake_run):
            wwi_rex.open_watch(state, "s-1", "cli:2")

        self.assertEqual(calls[0], ["rex", "window", "ls", "--json"])
        self.assertEqual(calls[1], ["rex", "focus", "w-42"])
        self.assertEqual(len(calls), 2)

    def test_open_watch_subagent_single_and_multiple_helpers(self):
        # helper 1개 -> --agent 포함, 이름 "서브에이전트 · <helper 이름>"
        single_card = {
            "key": "c-sub-1",
            "title": "카드 제목",
            "state": "working",
            "time": "16:00 ~ ",
            "cells": [],
            "helpers": [{"kind": "구현", "name": "탐색기", "model": "sonnet-4", "state": "working", "agent_id": "ag-7"}],
        }
        state1 = self._state_with_card(single_card, transcript="/tmp/dir/sess-1.jsonl")
        calls1 = []

        def fake_run1(cmd, **kwargs):
            calls1.append(cmd)
            if cmd[:3] == ["rex", "window", "ls"]:
                return self._proc(cmd, 0, json.dumps({"windows": []}))
            return self._proc(cmd, 0, "")

        with patch("subprocess.run", side_effect=fake_run1):
            wwi_rex.open_watch(state1, "s-1", "c-sub-1")

        self.assertEqual(calls1[1][:4], ["rex", "window", "new", "서브에이전트 · 탐색기"])
        self.assertEqual(calls1[1][4], "--")
        argv1 = calls1[1][5:]
        self.assertEqual(argv1[0], "python3")
        self.assertEqual(Path(argv1[1]).resolve(), (REPO / "watch.py").resolve())
        self.assertIn("--session-dir", argv1)
        self.assertEqual(argv1[argv1.index("--session-dir") + 1], "/tmp/dir/sess-1")
        self.assertIn("--title", argv1)
        self.assertIn("탐색기", argv1[argv1.index("--title") + 1])
        self.assertIn("--agent", argv1)
        self.assertEqual(argv1[argv1.index("--agent") + 1], "ag-7")

        # helper 2개 이상 -> --agent 없음, 이름 40자 이내
        long_title = "아주긴카드제목입니다마흔글자를훨씬넘어가므로잘려야합니다계속이어지는제목"
        multi_card = {
            "key": "c-sub-2",
            "title": long_title,
            "state": "working",
            "time": "16:00 ~ ",
            "cells": [],
            "helpers": [
                {"kind": "구현", "name": "일꾼1", "model": "sonnet-4", "state": "working", "agent_id": "ag-1"},
                {"kind": "검토", "name": "일꾼2", "model": "sonnet-4", "state": "done", "agent_id": "ag-2"},
            ],
        }
        state2 = self._state_with_card(multi_card, transcript="/tmp/dir/sess-1.jsonl")
        calls2 = []

        def fake_run2(cmd, **kwargs):
            calls2.append(cmd)
            if cmd[:3] == ["rex", "window", "ls"]:
                return self._proc(cmd, 0, json.dumps({"windows": []}))
            return self._proc(cmd, 0, "")

        with patch("subprocess.run", side_effect=fake_run2):
            wwi_rex.open_watch(state2, "s-1", "c-sub-2")

        label2 = calls2[1][3]
        self.assertTrue(label2.startswith("서브에이전트 · "))
        self.assertLessEqual(len(label2), 40)
        argv2 = calls2[1][5:]
        self.assertNotIn("--agent", argv2)

    def test_open_watch_failure_sets_msg(self):
        card = {
            "key": "cli:err",
            "title": "실패 테스트",
            "state": "working",
            "time": "16:00 ~ ",
            "cells": [],
            "helpers": [],
            "cli": {"kind": "codex", "bg": True, "watch": {"argv": ["python3", "watch.py"], "name": "Codex · 실패"}},
        }
        state = self._state_with_card(card)

        def fake_run(cmd, **kwargs):
            if cmd[:3] == ["rex", "window", "ls"]:
                return self._proc(cmd, 0, json.dumps({"windows": []}))
            return self._proc(cmd, 1, "", "boom")

        with patch("subprocess.run", side_effect=fake_run):
            wwi_rex.open_watch(state, "s-1", "cli:err")

        self.assertEqual(state["ui"]["msg"], "탭을 열지 못했습니다")


class PlanMapsTests(unittest.TestCase):
    def _sess(self, sid, status="idle", updated=10000, name=None, agent="claude"):
        return {
            "session": sid,
            "name": name or sid,
            "status": status,
            "updated": updated,
            "agent": agent,
        }

    def test_selected_session_5s_and_20s_and_updated_rules(self):
        now = 10000
        # 캐시가 없으면 1시간 넘은 idle 이어도 고른 세션은 읽는다
        old_idle = [self._sess("s-1", status="idle", updated=now - 7200)]
        self.assertEqual(list(wwi_rex.plan_maps(old_idle, {}, "s-1", now)), ["s-1"])

        # updated 가 바뀌면 5초 안 지났어도 바로 읽는다
        s_idle = [self._sess("s-1", status="idle", updated=now - 10)]
        cache_changed = {"s-1": {"updated": now - 20, "at": now - 1, "busy_helpers": False}}
        self.assertEqual(list(wwi_rex.plan_maps(s_idle, cache_changed, "s-1", now)), ["s-1"])

        # busy / blocked 고른 세션: 5초 미만은 건너뛰고 5초 이상이면 읽는다
        for st in ("busy", "blocked"):
            with self.subTest(status=st):
                ss = [self._sess("s-1", status=st, updated=now - 30)]
                c_4s = {"s-1": {"updated": now - 30, "at": now - 4, "busy_helpers": False}}
                c_5s = {"s-1": {"updated": now - 30, "at": now - 5, "busy_helpers": False}}
                self.assertEqual(list(wwi_rex.plan_maps(ss, c_4s, "s-1", now)), [])
                self.assertEqual(list(wwi_rex.plan_maps(ss, c_5s, "s-1", now)), ["s-1"])

        # idle 이어도 busy_helpers 가 참이면 5초 규칙을 따른다
        ss_idle = [self._sess("s-1", status="idle", updated=now - 30)]
        c_helper_4s = {"s-1": {"updated": now - 30, "at": now - 4, "busy_helpers": True}}
        c_helper_5s = {"s-1": {"updated": now - 30, "at": now - 5, "busy_helpers": True}}
        self.assertEqual(list(wwi_rex.plan_maps(ss_idle, c_helper_4s, "s-1", now)), [])
        self.assertEqual(list(wwi_rex.plan_maps(ss_idle, c_helper_5s, "s-1", now)), ["s-1"])

        # idle 이고 busy_helpers 도 거짓이면 20초 미만은 건너뛰고 20초 이상이면 읽는다
        c_idle_5s = {"s-1": {"updated": now - 30, "at": now - 5, "busy_helpers": False}}
        c_idle_19s = {"s-1": {"updated": now - 30, "at": now - 19, "busy_helpers": False}}
        c_idle_20s = {"s-1": {"updated": now - 30, "at": now - 20, "busy_helpers": False}}
        self.assertEqual(list(wwi_rex.plan_maps(ss_idle, c_idle_5s, "s-1", now)), [])
        self.assertEqual(list(wwi_rex.plan_maps(ss_idle, c_idle_19s, "s-1", now)), [])
        self.assertEqual(list(wwi_rex.plan_maps(ss_idle, c_idle_20s, "s-1", now)), ["s-1"])

    def test_other_sessions_only_read_on_miss_or_updated_change(self):
        now = 10000
        sessions = [
            self._sess("s-sel", status="idle", updated=now - 10),
            self._sess("s-busy-same", status="busy", updated=now - 20),
            self._sess("s-blocked-same", status="blocked", updated=now - 25),
            self._sess("s-changed", status="idle", updated=now - 15),
            self._sess("s-new-busy", status="busy", updated=now - 30),
            self._sess("s-new-idle", status="idle", updated=now - 1000),
        ]
        cache = {
            "s-sel": {"updated": now - 10, "at": now - 3, "busy_helpers": False},
            "s-busy-same": {"updated": now - 20, "at": now - 500, "busy_helpers": True},
            "s-blocked-same": {"updated": now - 25, "at": now - 500, "busy_helpers": False},
            "s-changed": {"updated": now - 100, "at": now - 2, "busy_helpers": False},
        }
        got = list(wwi_rex.plan_maps(sessions, cache, "s-sel", now))
        self.assertEqual(set(got), {"s-changed", "s-new-busy", "s-new-idle"})
        self.assertEqual(len(got), 3)

    def test_other_sessions_skip_idle_older_than_1h_and_cap_at_8(self):
        now = 10000
        sessions = [
            self._sess("s-old-idle", status="idle", updated=now - 4000),
            self._sess("s-old-busy", status="busy", updated=now - 4000),
            self._sess("s-fresh-idle", status="idle", updated=now - 1800),
        ]
        got = list(wwi_rex.plan_maps(sessions, {}, None, now))
        self.assertNotIn("s-old-idle", got)
        self.assertEqual(set(got), {"s-old-busy", "s-fresh-idle"})

        # 최근 updated 순 8개까지만 읽는다(정렬되지 않은 입력 포함)
        ten = [self._sess(f"s-{i}", status="busy", updated=now - (10 - i) * 10) for i in range(10)]
        got_ten = list(wwi_rex.plan_maps(ten, {}, None, now))
        self.assertEqual(len(got_ten), 8)
        self.assertEqual(set(got_ten), {f"s-{i}" for i in range(2, 10)})
        self.assertNotIn("s-0", got_ten)
        self.assertNotIn("s-1", got_ten)


class NeedLocateTests(unittest.TestCase):
    """need_locate(state, sessions, now) 테스트.

    state 는 마지막 찾기 시각 `locate_at`, 이전에 본 목록 `sessions`, 알고 있는 칸 `blocks`,
    지금 포커스 칸 `focus_block` 을 사용한다.
    """

    def _state(self, locate_at=1000, sessions=None, blocks=None, focus_block="block:1", where=None):
        sessions = sessions if sessions is not None else [
            {"session": "s-1", "name": "세션1", "status": "busy", "updated": 1000},
        ]
        blocks = blocks if blocks is not None else {"block:1": ("rs-1", "block:1")}
        where = where if where is not None else {"s-1": ("rs-1", "block:1")}
        st = {
            "sessions": sessions,
            "pids": {},
            "blocks": blocks,
            "where": where,
            "focus_block": focus_block,
        }
        if locate_at is not None:
            st["locate_at"] = locate_at
        return st

    def test_false_when_under_30s_no_new_session_and_known_focus(self):
        st = self._state(locate_at=1000, focus_block="block:1")
        sessions = [{"session": "s-1", "name": "세션1", "status": "busy", "updated": 1020}]
        self.assertFalse(wwi_rex.need_locate(st, sessions, 1029))

        st_none_focus = self._state(locate_at=1000, focus_block=None)
        self.assertFalse(wwi_rex.need_locate(st_none_focus, sessions, 1010))

        # 이미 list 에서 본 적 있는 Rex 밖 세션은 새 세션이 아니므로 거짓
        herdr_sessions = [
            {"session": "s-1", "name": "세션1", "status": "busy", "updated": 1000},
            {"session": "s-herdr", "name": "외부세션", "status": "idle", "updated": 990},
        ]
        st_herdr = self._state(locate_at=1000, sessions=herdr_sessions, where={"s-1": ("rs-1", "block:1")})
        self.assertFalse(wwi_rex.need_locate(st_herdr, herdr_sessions, 1005))

    def test_true_when_never_located_or_30s_elapsed(self):
        st_fresh = self._state(locate_at=None, sessions=[], blocks={}, where={}, focus_block=None)
        self.assertTrue(wwi_rex.need_locate(st_fresh, [], 1000))

        st = self._state(locate_at=1000)
        sessions = [{"session": "s-1", "name": "세션1", "status": "busy", "updated": 1020}]
        self.assertTrue(wwi_rex.need_locate(st, sessions, 1030))
        self.assertTrue(wwi_rex.need_locate(st, sessions, 1050))

    def test_true_when_new_session_appears_in_list(self):
        st = self._state(locate_at=1000)
        sessions = [
            {"session": "s-1", "name": "세션1", "status": "busy", "updated": 1000},
            {"session": "s-new", "name": "새세션", "status": "busy", "updated": 1005},
        ]
        self.assertTrue(wwi_rex.need_locate(st, sessions, 1005))

    def test_true_when_focus_block_is_unknown(self):
        st = self._state(
            locate_at=1000,
            blocks={"block:1": ("rs-1", "block:1")},
            focus_block="block:unknown",
        )
        self.assertTrue(wwi_rex.need_locate(st, st["sessions"], 1005))


class PlanLabelsTests(unittest.TestCase):
    def _sess(self, sid, name, status, agent="claude", updated=1000):
        return {"session": sid, "name": name, "status": status, "agent": agent, "updated": updated}

    def test_priority_blocked_over_busy_over_idle_in_same_window(self):
        sessions = [
            self._sess("s-idle", "쉬는작업", "idle"),
            self._sess("s-busy", "일하는작업", "busy"),
            self._sess("s-blocked", "막힌작업", "blocked"),
            self._sess("s-idle2", "쉬는작업2", "idle"),
            self._sess("s-busy2", "일하는작업2", "busy"),
            self._sess("s-unmapped", "외부작업", "blocked"),
        ]
        where = {
            "s-idle": ("rs-1", "b-1"),
            "s-busy": ("rs-1", "b-2"),
            "s-blocked": ("rs-1", "b-3"),
            "s-idle2": ("rs-1", "b-4"),
            "s-busy2": ("rs-1", "b-5"),
        }
        windows = {
            "b-1": ("w-1", "Window 1"),
            "b-2": ("w-1", "Window 1"),
            "b-3": ("w-1", "Window 1"),
            "b-4": ("w-2", "Window 2"),
            "b-5": ("w-2", "Window 2"),
        }
        got = dict(wwi_rex.plan_labels(sessions, where, windows, {}))
        self.assertEqual(
            got,
            {
                "w-1": "? 허락 기다림 · 막힌작업",
                "w-2": "▶ 작업 중 · 일하는작업2",
            },
        )

    def test_preserves_human_assigned_window_names(self):
        sessions = [
            self._sess("s-1", "작업1", "blocked"),
            self._sess("s-2", "작업2", "busy"),
            self._sess("s-3", "작업3", "blocked"),
            self._sess("s-4", "작업4", "idle"),
        ]
        where = {
            "s-1": ("rs-1", "b-1"),
            "s-2": ("rs-1", "b-2"),
            "s-3": ("rs-1", "b-3"),
            "s-4": ("rs-1", "b-4"),
        }
        windows = {
            "b-1": ("w-1", "내 작업실"),
            "b-2": ("w-2", "Window2"),
            "b-3": ("w-3", "사람이 바꾼 이름"),
            "b-4": ("w-4", "직접 붙인 이름"),
        }
        # w-3, w-4 는 ours 에 있더라도 현재 창 이름이 우리가 붙인 이름과 다르면 건드리지 않는다
        ours = {
            "w-3": "▶ 작업 중 · 작업3",
            "w-4": "▶ 작업 중 · 작업4",
        }
        self.assertEqual(list(wwi_rex.plan_labels(sessions, where, windows, ours)), [])

    def test_idle_clears_only_ours_and_unchanged_label_returns_empty(self):
        sessions = [
            self._sess("s-idle-not-ours", "안건드림", "idle"),
            self._sess("s-idle-ours", "되돌릴작업", "idle"),
            self._sess("s-same", "그대로", "busy"),
            self._sess("s-upgrade", "승격", "blocked"),
        ]
        where = {
            "s-idle-not-ours": ("rs-1", "b-1"),
            "s-idle-ours": ("rs-1", "b-2"),
            "s-same": ("rs-1", "b-3"),
            "s-upgrade": ("rs-1", "b-4"),
        }
        windows = {
            "b-1": ("w-1", "Window 1"),
            "b-2": ("w-2", "▶ 작업 중 · 되돌릴작업"),
            "b-3": ("w-3", "▶ 작업 중 · 그대로"),
            "b-4": ("w-4", "▶ 작업 중 · 승격"),
        }
        ours = {
            "w-2": "▶ 작업 중 · 되돌릴작업",
            "w-3": "▶ 작업 중 · 그대로",
            "w-4": "▶ 작업 중 · 승격",
        }
        got = dict(wwi_rex.plan_labels(sessions, where, windows, ours))
        self.assertEqual(
            got,
            {
                "w-2": "",
                "w-4": "? 허락 기다림 · 승격",
            },
        )

        # 이미 같은 label 하나만 있으면 빈 목록을 돌려준다
        same_only = wwi_rex.plan_labels(
            [self._sess("s-same", "그대로", "busy")],
            {"s-same": ("rs-1", "b-3")},
            {"b-3": ("w-3", "▶ 작업 중 · 그대로")},
            {"w-3": "▶ 작업 중 · 그대로"},
        )
        self.assertEqual(list(same_only), [])

    def test_truncates_name_over_24_chars_with_ellipsis(self):
        exact_24_kr = "가" * 24
        exact_24_en = "a" * 24
        long_30 = "긴세션이름테스트용문자열스물네글자넘어가는긴이름입니다추가됨"
        self.assertEqual(len(long_30), 30)

        sessions = [
            self._sess("s-kr24", exact_24_kr, "busy"),
            self._sess("s-en24", exact_24_en, "busy"),
            self._sess("s-long-busy", long_30, "busy"),
            self._sess("s-long-blocked", long_30, "blocked"),
        ]
        where = {
            "s-kr24": ("rs-1", "b-1"),
            "s-en24": ("rs-1", "b-2"),
            "s-long-busy": ("rs-1", "b-3"),
            "s-long-blocked": ("rs-1", "b-4"),
        }
        windows = {
            "b-1": ("w-1", "Window 1"),
            "b-2": ("w-2", "Window 2"),
            "b-3": ("w-3", "Window 3"),
            "b-4": ("w-4", "Window 4"),
        }
        got = dict(wwi_rex.plan_labels(sessions, where, windows, {}))

        self.assertEqual(got["w-1"], f"▶ 작업 중 · {exact_24_kr}")
        self.assertEqual(got["w-2"], f"▶ 작업 중 · {exact_24_en}")

        busy_prefix = "▶ 작업 중 · "
        self.assertTrue(got["w-3"].startswith(busy_prefix))
        trimmed_busy = got["w-3"][len(busy_prefix):]
        self.assertTrue(trimmed_busy.endswith("…"))
        self.assertLessEqual(len(trimmed_busy), 25)
        self.assertGreaterEqual(len(trimmed_busy), 24)
        self.assertTrue(long_30.startswith(trimmed_busy[:-1]))

        blocked_prefix = "? 허락 기다림 · "
        self.assertTrue(got["w-4"].startswith(blocked_prefix))
        trimmed_blocked = got["w-4"][len(blocked_prefix):]
        self.assertTrue(trimmed_blocked.endswith("…"))
        self.assertLessEqual(len(trimmed_blocked), 25)
        self.assertTrue(long_30.startswith(trimmed_blocked[:-1]))


class RexLocationsSkipProcessTests(unittest.TestCase):
    def test_zero_process_calls_when_all_sessions_match_rex_block(self):
        sessions = [
            {"session": "s-1", "name": "세션1", "status": "busy", "updated": 1000},
            {"session": "s-2", "name": "세션2", "status": "idle", "updated": 990},
        ]
        meta_by_sid = {
            "s-1": {"rex_block": "block:1", "pid": 1001},
            "s-2": {"rex_block": "block:2", "pid": 1002},
        }
        calls = []

        def fake_rexj(*args):
            calls.append(args)
            if args == ("ls",):
                return {"sessions": [{"session_id": "rs-1"}]}
            if args == ("block", "ls", "-s", "rs-1"):
                return {
                    "blocks": [
                        {"block_id": "block:1", "flavor": "terminal.shell", "placement": "placed", "window_id": "w-1"},
                        {"block_id": "block:2", "flavor": "terminal.shell", "placement": "placed", "window_id": "w-2"},
                        {"block_id": "block:other", "flavor": "terminal.shell", "placement": "placed", "window_id": "w-3"},
                    ]
                }
            return {}

        with patch.object(wwi_rex, "rexj", side_effect=fake_rexj), \
                patch.object(wwi_rex, "session_meta", side_effect=lambda sid: meta_by_sid.get(sid, {})):
            res = wwi_rex.rex_locations(sessions)

        _pids, blocks = res[0], res[1]
        self.assertEqual(blocks.get("block:1"), ("rs-1", "block:1"))
        self.assertEqual(blocks.get("block:2"), ("rs-1", "block:2"))
        proc_calls = [c for c in calls if c[:2] == ("block", "call")]
        self.assertEqual(proc_calls, [], f"모든 세션이 rex_block 으로 짝이 맞는데 process 를 부름: {proc_calls}")

    def test_skips_process_only_for_rex_block_matched_blocks(self):
        sessions = [
            {"session": "s-1", "name": "세션1", "status": "busy", "updated": 1000},
            {"session": "s-2", "name": "세션2", "status": "busy", "updated": 990},
        ]
        meta_by_sid = {
            "s-1": {"rex_block": "block:1", "pid": 1001},
            "s-2": {"pid": 2002},
        }
        calls = []

        def fake_rexj(*args):
            calls.append(args)
            if args == ("ls",):
                return {"sessions": [{"session_id": "rs-1"}]}
            if args == ("block", "ls", "-s", "rs-1"):
                return {
                    "blocks": [
                        {"block_id": "block:1", "flavor": "terminal.shell", "placement": "placed", "window_id": "w-1"},
                        {"block_id": "block:2", "flavor": "terminal.shell", "placement": "placed", "window_id": "w-2"},
                    ]
                }
            if args == ("block", "call", "-b", "block:2", "process"):
                return {"foreground": {"pid": 2002}, "ancestors": []}
            return {}

        with patch.object(wwi_rex, "rexj", side_effect=fake_rexj), \
                patch.object(wwi_rex, "session_meta", side_effect=lambda sid: meta_by_sid.get(sid, {})):
            res = wwi_rex.rex_locations(sessions)

        pids, blocks = res[0], res[1]
        self.assertEqual(blocks.get("block:1"), ("rs-1", "block:1"))
        self.assertEqual(pids.get(2002), ("rs-1", "block:2"))
        proc_calls = [c for c in calls if c[:2] == ("block", "call")]
        self.assertNotIn(("block", "call", "-b", "block:1", "process"), proc_calls)
        self.assertIn(("block", "call", "-b", "block:2", "process"), proc_calls)


class PureFunctionsNoSubprocessTests(unittest.TestCase):
    def test_pure_functions_do_not_call_subprocess_or_rex(self):
        now = 10000
        sessions = [{"session": "s-1", "name": "세션1", "status": "busy", "agent": "claude", "updated": now}]
        where = {"s-1": ("rs-1", "block:1")}
        windows = {"block:1": ("w-1", "Window 1")}
        state = _make_state(
            sessions=sessions,
            maps={"s-1": _sample_map(status="working")},
            where=where,
            ui={"sel": "s-1", "open": True},
        )
        state["blocks"] = {"block:1": ("rs-1", "block:1")}
        state["locate_at"] = now
        state["focus_block"] = "block:1"

        with patch("subprocess.run", side_effect=AssertionError("subprocess.run 호출 금지")), \
                patch.object(wwi_rex, "rexj", side_effect=AssertionError("rexj 호출 금지")):
            wwi_rex.plan_maps(sessions, {}, "s-1", now)
            wwi_rex.need_locate(state, sessions, now + 5)
            wwi_rex.plan_labels(sessions, where, windows, {})
            lines, hits = wwi_rex.render(state, 80, 40)
            self.assertTrue(lines)
            wwi_rex.handle_key(state, "g")
            row = next(iter(hits))
            wwi_rex.handle_mouse(state, 0, row + 1)


if __name__ == "__main__":
    unittest.main()


class AiTitleTest(unittest.TestCase):
    def test_ai_title_reads_last_title_and_titled_skips_named(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write('{"type":"ai-title","aiTitle":"옛 제목"}\n{"type":"ai-title","aiTitle":"새 \\"제목\\""}\n')
        try:
            self.assertEqual(wwi_rex.ai_title(f.name), '새 "제목"')
            maps = {"a": {"transcript": f.name}, "b": {"transcript": f.name}}
            out = wwi_rex._titled([{"session": "a", "name": "yurip-08"}, {"session": "b", "name": "내 이름", "named": True}], maps)
            self.assertEqual([x["name"] for x in out], ['새 "제목"', "내 이름"])
        finally:
            os.unlink(f.name)
