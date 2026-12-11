"""Task 6: 패널 · 왼쪽 목록 mod 와 README 의 CLI 카드 · bg 라벨 반영 검증."""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PANEL_JS = REPO / "herdr-mod" / "where-was-i" / "main.js"
AGENTS_JS = REPO / "herdr-mod" / "where-was-i-agents" / "main.js"
README = REPO / "README.md"


class CliModsTests(unittest.TestCase):
    def test_panel_mod_knows_relay_and_cli_watch(self):
        src = PANEL_JS.read_text(encoding="utf-8")
        self.assertIn('"Relay"', src)
        self.assertIn("k.cli.watch", src)

    def test_agents_mod_uses_bg_label(self):
        src = AGENTS_JS.read_text(encoding="utf-8")
        self.assertIn(".bg", src)
        self.assertIn("effStatus", src)
        self.assertIn("bg.label", src)
        self.assertIn("bg.since", src)

    def test_readme_documents_bg_cli(self):
        src = README.read_text(encoding="utf-8")
        self.assertIn("뒤에서 도는 CLI", src)
        self.assertIn("WWI_RELAY", src)
        self.assertIn("WWI_AGY_WATCH", src)


if __name__ == "__main__":
    unittest.main()


class AgentsFourGroupsTests(unittest.TestCase):
    """12-11: 왼쪽 목록은 네 묶음만 — herdr 기본 목록을 따로 그리지 않는다."""

    def test_four_groups_and_no_base_list(self):
        src = AGENTS_JS.read_text(encoding="utf-8")
        for label in ('"기다리는 중"', '"작업 중"', '"완료"', '"대기"'):
            self.assertIn(label, src)
        self.assertIn('done: "done"', src)
        self.assertIn('idle: "idle"', src)
        self.assertNotIn("wwi-sep", src)  # 기본 목록과 나누던 선
        self.assertNotIn("ag-sort", src)  # 기본 목록 정렬 버튼

    def test_strips_tab_status_prefix_from_row_name(self):
        src = AGENTS_JS.read_text(encoding="utf-8")
        self.assertIn("stripTabStatus", src)


class AgentsBySpaceTests(unittest.TestCase):
    """12-11: 고른 스페이스의 세션만 묶음에, 다른 스페이스의 기다림은 한 줄로."""

    def test_filters_to_active_space_and_shows_other_waits(self):
        src = AGENTS_JS.read_text(encoding="utf-8")
        self.assertIn("a.space === hereSpace", src)
        self.assertIn("otherSpaceWaits", src)
        self.assertIn("기다리는 중 ${blocked}", src)
