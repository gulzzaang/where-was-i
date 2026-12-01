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
