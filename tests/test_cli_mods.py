"""README 의 CLI 카드 안내 검증."""
import unittest
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"


class CliModsTests(unittest.TestCase):
    def test_readme_documents_bg_cli(self):
        src = README.read_text(encoding="utf-8")
        self.assertIn("뒤에서 도는 CLI", src)
        self.assertIn("WWI_RELAY", src)
        self.assertIn("WWI_AGY_WATCH", src)


if __name__ == "__main__":
    unittest.main()
